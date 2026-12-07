"""Security regression tests for the API.

Unlike test_api.py, token verification is NOT mocked here: the real Cognito check runs (PyJWT,
RS256, issuer, audience, expiry, token_use). The "Cognito" signing key is generated per test run
and its public half is served as a JWKS document by a tiny local HTTP server, so the API fetches
keys exactly as it does from Cognito, and tokens signed with it are what Cognito would issue.
Uses the committed result CSVs in data/results/.
"""
import base64
import http.server
import importlib
import io
import itertools
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import jwt
import pandas as pd
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "data" / "results"
pytestmark = pytest.mark.skipif(not (RESULTS / "dq_summary.csv").exists(), reason="no committed results")

REGION, POOL, CLIENT = "eu-north-1", "eu-north-1_TestPool1", "testclient123"
ISSUER = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL}"
POOL_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ATTACKER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwk(key, kid):
    d = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return {**d, "kid": kid, "alg": "RS256", "use": "sig"}


def token(key=POOL_KEY, kid="pool-key", **overrides):
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": CLIENT, "sub": "user-1", "email": "tester@example.com",
              "token_use": "id", "iat": now, "exp": now + 3600, "auth_time": now, **overrides}
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


@pytest.fixture(scope="module")
def jwks_url():
    body = json.dumps({"keys": [_jwk(POOL_KEY, "pool-key")]}).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/{POOL}/.well-known/jwks.json"
    server.shutdown()


@pytest.fixture(scope="module")
def main_module(jwks_url):
    mp = pytest.MonkeyPatch()
    mp.setenv("DATA_BACKEND", "csv")
    mp.setenv("DATA_DIR", str(RESULTS))
    mp.setenv("COGNITO_REGION", REGION)
    mp.setenv("COGNITO_USER_POOL_ID", POOL)
    mp.setenv("COGNITO_CLIENT_ID", CLIENT)
    mp.setenv("COGNITO_JWKS_URL", jwks_url)           # local server instead of Cognito's https URL
    mp.delenv("SERVE_WEB", raising=False)
    sys.modules.pop("api.main", None)
    m = importlib.import_module("api.main")
    yield m
    mp.undo()
    sys.modules.pop("api.main", None)


@pytest.fixture(scope="module")
def client(main_module):
    return TestClient(main_module.app)


def _status(client, tok):
    return client.get("/api/meta", headers={"Authorization": f"Bearer {tok}"}).status_code


def test_only_successful_api_answers_may_be_cached(client):
    ok = client.get("/api/meta", headers={"Authorization": f"Bearer {token()}"})
    assert ok.status_code == 200 and ok.headers["cache-control"] == "private, max-age=60"
    for headers in ({}, {"Authorization": "Bearer a.b.c"}):
        denied = client.get("/api/meta", headers=headers)
        assert denied.status_code == 401 and denied.headers["cache-control"] == "no-store"


def _b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


def test_valid_cognito_id_token_is_accepted(client):
    assert _status(client, token()) == 200
    me = client.get("/api/me", headers={"Authorization": f"Bearer {token()}"}).json()
    assert me == {"uid": "user-1", "email": "tester@example.com"}


def test_forged_unsigned_token_is_rejected(client):
    """An attacker-made 'alg: none' token with valid-looking claims must not get in."""
    now = int(time.time())
    forged = _b64({"alg": "none", "typ": "JWT", "kid": "pool-key"}) + "." + _b64({
        "iss": ISSUER, "aud": CLIENT, "sub": "attacker", "token_use": "id",
        "iat": now, "exp": now + 3600}) + "."
    assert _status(client, forged) == 401


def test_token_signed_with_wrong_key_is_rejected(client):
    assert _status(client, token(key=ATTACKER_KEY)) == 401                  # attacker key, pool's kid
    assert _status(client, token(key=ATTACKER_KEY, kid="attacker")) == 401  # unknown kid


@pytest.mark.parametrize("claims", [
    {"exp": int(time.time()) - 120},                       # expired
    {"aud": "some-other-app"},                             # issued to another app client
    {"iss": "https://cognito-idp.eu-north-1.amazonaws.com/eu-north-1_OtherPool"},  # another user pool
    {"token_use": "access"},                               # access token instead of ID token
    {"sub": None},                                         # missing subject
])
def test_tokens_with_wrong_claims_are_rejected(client, claims):
    assert _status(client, token(**claims)) == 401


def test_no_api_schema_or_docs_published(client):
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert client.get(path).status_code == 404, path


def test_unknown_service_is_rejected_cleanly(main_module, client):
    main_module.app.dependency_overrides[main_module.current_user] = lambda: {"uid": "t"}
    try:
        for bad in ("<script>", "\" OR 1=1", "yellow,taxi", "a" * 100):
            r = client.get("/api/monthly", params={"services": bad})
            assert r.status_code == 422, bad
            assert "script" not in r.text.lower() or bad == "<script>" and "<script>" not in r.text
    finally:
        main_module.app.dependency_overrides.clear()


def test_every_endpoint_every_filter_never_errors(main_module, client):
    """Fuzz: all endpoints x all service subsets x all years (+ a year with no data) -> never 5xx."""
    main_module.app.dependency_overrides[main_module.current_user] = lambda: {"uid": "t"}
    try:
        meta = client.get("/api/meta").json()
        years = meta["years"] + [1999]
        subsets = [",".join(c) for n in (1, 2, 3) for c in itertools.combinations(meta["services"], n)]
        endpoints_year = ["/api/heatmap", "/api/zones", "/api/money", "/api/congestion"]
        failures = []
        for s in subsets:
            for path in ("/api/monthly", "/api/airports"):
                if client.get(path, params={"services": s}).status_code >= 500:
                    failures.append((path, s))
            for y in years:
                for path in endpoints_year:
                    if client.get(path, params={"services": s, "year": y}).status_code >= 500:
                        failures.append((path, s, y))
        for path in ("/api/quality", "/api/performance", "/api/me"):
            if client.get(path).status_code >= 500:
                failures.append((path,))
        assert failures == []
    finally:
        main_module.app.dependency_overrides.clear()


@pytest.mark.parametrize("var", ["COGNITO_JWKS_URL", "COGNITO_LOCAL_ENDPOINT", "SERVE_WEB"])
def test_api_refuses_to_start_with_local_overrides_in_production(var):
    env = {**os.environ, "DATA_BACKEND": "athena", var: "1"}
    r = subprocess.run([sys.executable, "-c", "import api.main"], cwd=ROOT, env=env,
                       capture_output=True, text=True)
    assert r.returncode != 0
    assert "must not be set in production" in r.stderr


def test_error_responses_do_not_leak_internals(main_module, client):
    main_module.app.dependency_overrides[main_module.current_user] = lambda: {"uid": "t"}
    try:
        r = client.get("/api/heatmap", params={"year": "x"})
        assert r.status_code == 422
        assert "Traceback" not in r.text and str(ROOT) not in r.text
    finally:
        main_module.app.dependency_overrides.clear()


# ---------------------------------------------------------------- AWS integration (no network)
class _FakeAthena:
    """Throttles the first call, then 'runs' each query and points at a result file in S3."""
    class exceptions:
        class TooManyRequestsException(Exception):
            pass

    def __init__(self):
        self.calls, self.queries = 0, {}

    def start_query_execution(self, QueryString, QueryExecutionContext, WorkGroup):
        self.calls += 1
        if self.calls == 1:
            raise self.exceptions.TooManyRequestsException()
        assert WorkGroup == "tlc" and QueryExecutionContext == {"Database": "tlc"}
        qid = f"q{self.calls}"
        self.queries[qid] = QueryString
        return {"QueryExecutionId": qid}

    def get_query_execution(self, QueryExecutionId):
        sql = self.queries[QueryExecutionId]
        if '"benchmarks"' in sql:
            return {"QueryExecution": {"Status": {"State": "FAILED",
                    "StateChangeReason": "TABLE_NOT_FOUND: line 1:15: Table 'awsdatacatalog.tlc.benchmarks' does not exist"}}}
        return {"QueryExecution": {"Status": {"State": "SUCCEEDED"},
                "ResultConfiguration": {"OutputLocation": f"s3://bucket/athena-results/{QueryExecutionId}.csv"}}}


class _FakeS3:
    def get_object(self, Bucket, Key):
        assert Bucket == "bucket" and Key.startswith("athena-results/")
        # Athena quotes every value in its result CSV; pandas must still get numbers back.
        return {"Body": io.BytesIO(b'"service","year","trips"\n"yellow","2024","10"\n"green","2024","5"\n')}


def test_athena_backend_retries_throttling_and_reads_results(monkeypatch):
    monkeypatch.setenv("DATA_BACKEND", "csv")
    sys.modules.pop("api.main", None)
    m = importlib.import_module("api.main")
    fake = _FakeAthena()
    monkeypatch.setattr(m, "DATA_BACKEND", "athena")
    monkeypatch.setattr(m, "_aws", {"athena": fake, "s3": _FakeS3()})
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    df = m._load("hour_dow")
    assert fake.calls == 2                                   # throttled once, then retried
    assert df.trips.tolist() == [10, 5] and df.year.dtype.kind == "i"
    assert m._load("benchmarks").empty                       # table not loaded yet -> empty, not an error
    sys.modules.pop("api.main", None)


class _FakeS3Tables:
    """S3 holding one published table; anything else is missing (S3 says AccessDenied without list rights)."""
    def __init__(self):
        from botocore.exceptions import ClientError
        self.ClientError = ClientError

    def get_object(self, Bucket, Key):
        assert Bucket == "data-bucket"
        if Key == "tables/hour_dow/hour_dow.csv":
            return {"Body": io.BytesIO(b"service,year,pickup_dow,pickup_hour,trips\nyellow,2024,2,8,60\n")}
        raise self.ClientError({"Error": {"Code": "AccessDenied", "Message": "Access Denied"}}, "GetObject")


def test_s3_backend_reads_published_tables(monkeypatch):
    monkeypatch.setenv("DATA_BACKEND", "csv")
    sys.modules.pop("api.main", None)
    m = importlib.import_module("api.main")
    monkeypatch.setattr(m, "DATA_BACKEND", "s3")
    monkeypatch.setattr(m, "DATA_BUCKET", "data-bucket")
    monkeypatch.setattr(m, "_aws", {"s3": _FakeS3Tables()})
    df = m._load("hour_dow")
    assert df.trips.tolist() == [60] and df.pickup_hour.dtype.kind == "i"
    assert m._load("benchmarks").empty                       # never published -> empty, not a 500
    sys.modules.pop("api.main", None)


@pytest.mark.parametrize("backend", ["s3", "athena"])
def test_cloud_backends_count_as_production(backend):
    env = {**os.environ, "DATA_BACKEND": backend, "SERVE_WEB": "1"}
    r = subprocess.run([sys.executable, "-c", "import api.main"], cwd=ROOT, env=env,
                       capture_output=True, text=True)
    assert r.returncode != 0 and "must not be set in production" in r.stderr


def test_missing_table_is_not_cached_for_long(monkeypatch):
    """Regression: an empty answer (results not published yet) was cached for an hour."""
    monkeypatch.setenv("DATA_BACKEND", "csv")
    sys.modules.pop("api.main", None)
    m = importlib.import_module("api.main")
    monkeypatch.setattr(m, "CACHE_TTL", 3600)
    calls = []
    frames = iter([pd.DataFrame(), pd.DataFrame({"a": [1]})])
    monkeypatch.setattr(m, "_load", lambda name: calls.append(name) or next(frames))
    clock = [1000.0]
    monkeypatch.setattr(m.time, "time", lambda: clock[0])
    assert m.table("dq_summary").empty
    clock[0] += 61                                   # a minute later the table has been published
    assert m.table("dq_summary").a.tolist() == [1]
    clock[0] += 600                                  # a full table stays cached
    assert m.table("dq_summary").a.tolist() == [1] and len(calls) == 2
    sys.modules.pop("api.main", None)


def test_plan_b_lambda_serves_the_site_with_security_headers(monkeypatch):
    """SERVE_STATIC=1 (no CloudFront): pages come from the API, with CSP, and it is allowed in production."""
    monkeypatch.setenv("DATA_BACKEND", "s3")
    monkeypatch.setenv("SERVE_STATIC", "1")
    for var in ("SERVE_WEB", "COGNITO_LOCAL_ENDPOINT", "COGNITO_JWKS_URL"):
        monkeypatch.delenv(var, raising=False)
    sys.modules.pop("api.main", None)
    m = importlib.import_module("api.main")
    c = TestClient(m.app)
    page = c.get("/")
    assert page.status_code == 200 and "<html" in page.text.lower()
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-cache"
    vendor = c.get("/vendor/PLOTLY-LICENSE.txt")
    assert vendor.status_code == 200 and "immutable" in vendor.headers["cache-control"]
    assert c.post("/__cognito").status_code in (404, 405)        # no login forwarder in production
    assert c.get("/api/meta").status_code == 401                  # data still needs a login
    sys.modules.pop("api.main", None)


def test_plan_b_compresses_big_files_through_lambda(monkeypatch):
    """The 4.5 MB chart library must come back gzipped and base64-flagged through API Gateway + Lambda."""
    monkeypatch.setenv("DATA_BACKEND", "s3")
    monkeypatch.setenv("SERVE_STATIC", "1")
    for var in ("SERVE_WEB", "COGNITO_LOCAL_ENDPOINT", "COGNITO_JWKS_URL"):
        monkeypatch.delenv(var, raising=False)
    for mod in ("api.main", "api.lambda_handler"):
        sys.modules.pop(mod, None)
    h = importlib.import_module("api.lambda_handler").handler
    path = "/vendor/plotly-2.35.2.min.js"
    r = h({"version": "2.0", "routeKey": "GET /{proxy+}", "rawPath": path, "rawQueryString": "",
           "headers": {"host": "x.execute-api.eu-north-1.amazonaws.com", "accept-encoding": "gzip, br"},
           "requestContext": {"http": {"method": "GET", "path": path, "protocol": "HTTP/1.1",
                                       "sourceIp": "203.0.113.1", "userAgent": "pytest"},
                              "requestId": "r2", "stage": "$default"}, "isBase64Encoded": False}, None)
    assert r["statusCode"] == 200 and r["headers"]["content-encoding"] == "gzip" and r["isBase64Encoded"]
    raw = (ROOT / "web" / "public" / path.lstrip("/")).stat().st_size
    assert len(base64.b64decode(r["body"])) < raw / 2           # well under half the size
    assert len(r["body"]) < 6 * 1024 * 1024                     # Lambda's response limit
    for mod in ("api.main", "api.lambda_handler"):
        sys.modules.pop(mod, None)


def test_lambda_handler_serves_api_gateway_events(monkeypatch):
    """The exact event shape API Gateway (HTTP API, payload v2) sends to Lambda."""
    monkeypatch.setenv("DATA_BACKEND", "csv")
    for mod in ("api.main", "api.lambda_handler"):
        sys.modules.pop(mod, None)
    h = importlib.import_module("api.lambda_handler").handler
    def event(path):
        return {"version": "2.0", "routeKey": f"GET {path}", "rawPath": path, "rawQueryString": "",
                "headers": {"host": "example.execute-api.eu-north-1.amazonaws.com"},
                "requestContext": {"http": {"method": "GET", "path": path, "protocol": "HTTP/1.1",
                                            "sourceIp": "203.0.113.1", "userAgent": "pytest"},
                                   "requestId": "r1", "stage": "$default"},
                "isBase64Encoded": False}
    ok = h(event("/api/health"), None)
    assert ok["statusCode"] == 200 and json.loads(ok["body"])["status"] == "ok"
    assert ok["headers"]["strict-transport-security"].startswith("max-age=")
    assert h(event("/api/meta"), None)["statusCode"] == 401
    for mod in ("api.main", "api.lambda_handler"):
        sys.modules.pop(mod, None)
