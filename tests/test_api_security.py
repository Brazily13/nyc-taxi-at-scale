"""Security regression tests for the API.

Unlike test_api.py, token verification is NOT mocked here: the real firebase-admin check runs
(no emulator), exactly as on Cloud Run. Uses the committed result CSVs in data/results/.
"""
import base64
import importlib
import itertools
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "data" / "results"
pytestmark = pytest.mark.skipif(not (RESULTS / "dq_summary.csv").exists(), reason="no committed results")


@pytest.fixture(scope="module")
def main_module():
    mp = pytest.MonkeyPatch()
    mp.setenv("DATA_BACKEND", "csv")
    mp.setenv("DATA_DIR", str(RESULTS))
    mp.setenv("FIREBASE_PROJECT_ID", "demo-nyc-taxi")
    mp.delenv("FIREBASE_AUTH_EMULATOR_HOST", raising=False)
    sys.modules.pop("api.main", None)
    m = importlib.import_module("api.main")
    yield m
    mp.undo()
    sys.modules.pop("api.main", None)


@pytest.fixture(scope="module")
def client(main_module):
    return TestClient(main_module.app)


def _b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


def test_forged_unsigned_token_is_rejected(client):
    """An attacker-made 'alg: none' token with valid-looking claims must not get in."""
    now = int(time.time())
    forged = _b64({"alg": "none", "typ": "JWT"}) + "." + _b64({
        "iss": "https://securetoken.google.com/demo-nyc-taxi", "aud": "demo-nyc-taxi", "sub": "attacker",
        "user_id": "attacker", "iat": now, "exp": now + 3600, "auth_time": now}) + "."
    assert client.get("/api/meta", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_token_signed_with_wrong_key_is_rejected(client):
    now = int(time.time())
    fake = _b64({"alg": "RS256", "kid": "not-a-google-key", "typ": "JWT"}) + "." + _b64({
        "iss": "https://securetoken.google.com/demo-nyc-taxi", "aud": "demo-nyc-taxi", "sub": "x",
        "iat": now, "exp": now + 3600, "auth_time": now}) + "." + _b64({"sig": "nope"})
    r = client.get("/api/meta", headers={"Authorization": f"Bearer {fake}"})
    assert r.status_code == 401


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


def test_api_refuses_to_start_with_emulator_in_production():
    env = {**os.environ, "DATA_BACKEND": "bigquery", "FIREBASE_AUTH_EMULATOR_HOST": "127.0.0.1:9099"}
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
