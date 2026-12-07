"""NYC Taxi at Scale: dashboard API (FastAPI).

Runs locally (results from CSV files) and on AWS Lambda behind API Gateway (results from S3).

Environment
  DATA_BACKEND          csv (default) | s3 | athena
  DATA_DIR              folder with <table>.csv            (csv backend; default: ../data/results)
  DATA_BUCKET           bucket holding tables/<table>/<table>.csv   (s3 backend, the production default)
  ATHENA_DATABASE       Glue Data Catalog database, e.g. tlc   (athena backend)
  ATHENA_WORKGROUP      Athena workgroup (holds the encrypted result location and the scan limit)
  COGNITO_REGION        Region of the Cognito user pool (default eu-north-1)
  COGNITO_USER_POOL_ID  e.g. eu-north-1_AbCdEf123
  COGNITO_CLIENT_ID     the web app client; tokens must be issued to it
  COGNITO_JWKS_URL      local/tests only: where to fetch signing keys instead of Cognito
  COGNITO_LOCAL_ENDPOINT  local only: the local Cognito (moto) that /__cognito forwards to
  SERVE_WEB             1 = also serve ../web as the front end (local dev only)
  SERVE_STATIC          1 = serve the site's files in production too (plan B: no CloudFront); never the local login forwarder
  CACHE_TTL_SECONDS     how long result tables stay in memory (default 300)
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response

ROOT = Path(__file__).resolve().parent.parent
DATA_BACKEND = os.getenv("DATA_BACKEND", "csv")
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data" / "results"))
DATA_BUCKET = os.getenv("DATA_BUCKET", "")
ATHENA_DATABASE = os.getenv("ATHENA_DATABASE", "tlc")
ATHENA_WORKGROUP = os.getenv("ATHENA_WORKGROUP", "tlc")
COGNITO_REGION = os.getenv("COGNITO_REGION", "eu-north-1")
COGNITO_USER_POOL_ID = os.getenv("COGNITO_USER_POOL_ID", "")
COGNITO_CLIENT_ID = os.getenv("COGNITO_CLIENT_ID", "")
COGNITO_ISSUER = f"https://cognito-idp.{COGNITO_REGION}.amazonaws.com/{COGNITO_USER_POOL_ID}"
COGNITO_JWKS_URL = os.getenv("COGNITO_JWKS_URL") or f"{COGNITO_ISSUER}/.well-known/jwks.json"
CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "300"))

TABLES = {"dq_summary", "monthly_trips", "hour_dow", "zone_pickups", "zone_month_counts", "borough_stats",
          "tip_by_payment", "speed_by_hour", "airport_trips", "manhattan_trips", "benchmarks", "mr_benchmarks"}
REJECT_REASONS = ["missing_timestamp", "pickup_outside_file_month", "bad_duration",
                  "bad_distance", "bad_speed", "negative_fare", "bad_zone"]
ALLOWED_SERVICES = {"yellow", "green", "fhvhv"}

# Safety guard: the local overrides (signing keys from a local server or the local Cognito, a proxy
# to it) must never be active when serving real data (any cloud backend = production): refuse to start.
if DATA_BACKEND != "csv":
    for _var in ("COGNITO_JWKS_URL", "COGNITO_LOCAL_ENDPOINT", "SERVE_WEB"):
        if os.getenv(_var):
            raise RuntimeError(f"{_var} must not be set in production")

# ---------------------------------------------------------------- logging (JSON -> CloudWatch Logs)
log = logging.getLogger("api")
_h = logging.StreamHandler(sys.stdout)
_h.setFormatter(logging.Formatter("%(message)s"))
log.addHandler(_h)
log.setLevel(logging.INFO)
log.propagate = False

# No interactive docs and no published schema: nothing to help an attacker map the API.
app = FastAPI(title="NYC Taxi at Scale API", docs_url=None, redoc_url=None, openapi_url=None)
# Compress responses: API Gateway does not, and the chart library alone is 4.5 MB (about 1.4 MB gzipped).
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def security_and_logging(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - t0) * 1000
    # Encryption in transit is enforced by the platform (HTTPS only); these headers harden the browser side.
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if not request.url.path.startswith("/api/"):
        # Always revalidate, so new deploys show at once; the versioned Plotly file never changes.
        response.headers["Cache-Control"] = ("public, max-age=31536000, immutable"
                                             if request.url.path.startswith("/vendor/") else "no-cache")
        # Same policy CloudFront sends in production (infra/terraform/app.tf). Locally the login
        # calls go to this server (/__cognito), so 'self' covers them.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
            "img-src 'self' data: blob:; "
            f"connect-src 'self' https://cognito-idp.{COGNITO_REGION}.amazonaws.com; frame-ancestors 'none'")
    if request.url.path.startswith("/api/"):
        # Data may be reused by this browser for 60 s; errors never (a cached 401 or 503 would keep
        # showing after the user signs in again or the results are published).
        response.headers["Cache-Control"] = "private, max-age=60" if response.status_code < 400 else "no-store"
        log.info(json.dumps({"level": "INFO", "message": "request", "path": request.url.path,
                             "status": response.status_code, "latency_ms": round(ms, 1)}))
    return response


# ---------------------------------------------------------------- authentication (Amazon Cognito)
_jwks = None
_jwks_lock = threading.Lock()


def _verify_token(token: str) -> dict:
    """Check a Cognito ID token: RS256 signature from the pool's keys, issuer, audience (our web
    client), expiry, and that it is an ID token (not an access token)."""
    global _jwks
    import jwt
    if not (COGNITO_USER_POOL_ID and COGNITO_CLIENT_ID):
        raise ValueError("authentication is not configured")
    with _jwks_lock:
        if _jwks is None:
            _jwks = jwt.PyJWKClient(COGNITO_JWKS_URL, lifespan=3600, timeout=5)
    key = _jwks.get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=COGNITO_CLIENT_ID,
                        issuer=COGNITO_ISSUER, leeway=30,
                        options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    if claims.get("token_use") != "id":
        raise ValueError("not an ID token")
    return {"uid": claims["sub"], "email": claims.get("email")}


def current_user(request: Request) -> dict:
    """Every data endpoint depends on this: no valid Cognito ID token -> 401."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Login required",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        return _verify_token(header.removeprefix("Bearer ").strip())
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token",
                            headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- data access (cached)
_cache: dict[str, tuple[float, pd.DataFrame]] = {}
_cache_lock = threading.Lock()
_aws: dict = {}


def _client(name: str):
    if name not in _aws:          # one client per service, reused across Lambda invocations
        import boto3
        _aws[name] = boto3.client(name)
    return _aws[name]


def _athena_table(name: str) -> pd.DataFrame:
    """SELECT * through Athena, then read Athena's (KMS-encrypted) result file from S3."""
    athena = _client("athena")
    for attempt in range(6):      # Athena limits concurrent queries per account: back off and retry
        try:
            qid = athena.start_query_execution(
                QueryString=f'SELECT * FROM "{name}"',   # name is from the TABLES allow-list
                QueryExecutionContext={"Database": ATHENA_DATABASE},
                WorkGroup=ATHENA_WORKGROUP)["QueryExecutionId"]
            break
        except athena.exceptions.TooManyRequestsException:
            time.sleep(min(0.4 * 2 ** attempt, 5))
    else:
        raise RuntimeError("Athena is busy")
    deadline = time.time() + 20
    while True:
        q = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = q["Status"]["State"]
        if state == "SUCCEEDED":
            break
        if state in ("FAILED", "CANCELLED"):
            reason = q["Status"].get("StateChangeReason", "")
            if "does not exist" in reason or "TABLE_NOT_FOUND" in reason:
                return pd.DataFrame()                   # table not loaded yet
            raise RuntimeError(f"Athena query {state}: {reason}")
        if time.time() > deadline:
            athena.stop_query_execution(QueryExecutionId=qid)
            raise TimeoutError("Athena query took too long")
        time.sleep(0.2)
    bucket, key = q["ResultConfiguration"]["OutputLocation"].removeprefix("s3://").split("/", 1)
    return pd.read_csv(_client("s3").get_object(Bucket=bucket, Key=key)["Body"])


def _s3_table(name: str) -> pd.DataFrame:
    """Read the published table file (the same object Athena's table points at) straight from S3.
    Used in production: each new Lambda instance reads ~2 MB once, with no Athena query limit."""
    from botocore.exceptions import ClientError
    try:
        body = _client("s3").get_object(Bucket=DATA_BUCKET, Key=f"tables/{name}/{name}.csv")["Body"]
    except ClientError as e:
        # A table that was never published (e.g. benchmarks before the scaling experiment). Without
        # list permission on that key S3 answers AccessDenied instead of NoSuchKey.
        if e.response["Error"]["Code"] in ("NoSuchKey", "AccessDenied", "404", "403"):
            log.info(json.dumps({"level": "WARNING", "message": "table not published", "table": name}))
            return pd.DataFrame()
        raise
    return pd.read_csv(body)


def _load(name: str) -> pd.DataFrame:
    if DATA_BACKEND == "s3":
        return _s3_table(name)
    if DATA_BACKEND == "athena":
        return _athena_table(name)
    path = DATA_DIR / f"{name}.csv"
    if not path.exists():
        path = ROOT / "report" / f"{name}.csv"      # benchmark files live in report/
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def table(name: str) -> pd.DataFrame:
    assert name in TABLES
    now = time.time()
    with _cache_lock:
        hit = _cache.get(name)
        if hit and now - hit[0] < CACHE_TTL:
            return hit[1]
    df = _load(name)
    with _cache_lock:
        # A missing table is remembered for 60 s only, so newly published results show up quickly
        # (a full table stays for CACHE_TTL_SECONDS).
        _cache[name] = (now - CACHE_TTL + 60 if df.empty else now, df)
    return df


def _filter(df: pd.DataFrame, services: list[str] | None = None, year: int | None = None) -> pd.DataFrame:
    if df.empty:
        return df
    if services:
        df = df[df.service.isin(services)]
    if year is not None and "year" in df.columns:
        df = df[df.year == year]
    return df


def records(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.to_json(orient="records"))


def services_param(services: str | None = Query(None, max_length=64, description="comma-separated: yellow,green,fhvhv")):
    """Allow-list validation: anything but known service names is rejected with 422."""
    if not services:
        return None
    chosen = [s for s in services.split(",") if s]
    if not set(chosen) <= ALLOWED_SERVICES:
        raise HTTPException(status_code=422, detail="services must be a comma-separated list of: yellow, green, fhvhv")
    return chosen


# ---------------------------------------------------------------- endpoints
@app.get("/api/health")
def health():
    """Public: used by the deploy smoke test and quick manual checks."""
    return {"status": "ok", "backend": DATA_BACKEND}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return {"uid": user.get("uid"), "email": user.get("email")}


@app.get("/api/meta")
def meta(user: dict = Depends(current_user)):
    dq = table("dq_summary")
    if dq.empty:
        raise HTTPException(503, "No results loaded yet")
    m = table("monthly_trips")
    return {
        "services": sorted(dq.service.unique().tolist()),
        "years": sorted(int(y) for y in dq.year.unique()),
        "total_rows": int(dq.total_rows.sum()),
        "valid_rows": int(dq.valid_rows.sum()),
        "months": int(len(dq[["year", "month"]].drop_duplicates())),
        "total_revenue": float(m.total_revenue.sum()),
        "first_month": f"{int(dq.year.min())}-{int(dq[dq.year == dq.year.min()].month.min()):02d}",
        "last_month": f"{int(dq.year.max())}-{int(dq[dq.year == dq.year.max()].month.max()):02d}",
        # Which months each service actually has, so the UI can say "no data" instead of showing 0.
        "coverage": {
            svc: {"first": f"{int(g.year.min())}-{int(g[g.year == g.year.min()].month.min()):02d}",
                  "last": f"{int(g.year.max())}-{int(g[g.year == g.year.max()].month.max()):02d}",
                  "years": sorted(int(y) for y in g.year.unique())}
            for svc, g in dq.groupby("service")
        },
    }


@app.get("/api/summary")
def summary(year: int | None = None, services=Depends(services_param), user: dict = Depends(current_user)):
    """KPI numbers for the CURRENT filters (selected services, and one year or all years)."""
    dq = _filter(table("dq_summary"), services, year)
    m = _filter(table("monthly_trips"), services, year)
    total, valid = int(dq.total_rows.sum()), int(dq.valid_rows.sum())
    return {
        "year": year,
        "services": services or sorted(ALLOWED_SERVICES),
        "total_rows": total,
        "valid_rows": valid,
        "reject_rate": round(1 - valid / total, 6) if total else 0.0,
        "months": int(len(dq[["year", "month"]].drop_duplicates())),
        "total_revenue": float(m.total_revenue.sum()) if not m.empty else 0.0,
        "avg_fare": round(float((m.avg_fare * m.trips).sum() / m.trips.sum()), 2) if not m.empty and m.trips.sum() else None,
    }


@app.get("/api/monthly")
def monthly(services=Depends(services_param), user: dict = Depends(current_user)):
    m = _filter(table("monthly_trips"), services)
    out = m.groupby(["year", "month", "service", "company"], as_index=False).agg(
        trips=("trips", "sum"), avg_fare=("avg_fare", "mean"), revenue=("total_revenue", "sum"))
    out["date"] = out.year.astype(str) + "-" + out.month.map("{:02d}".format)
    return records(out.sort_values(["date", "company"]))


@app.get("/api/heatmap")
def heatmap(year: int, services=Depends(services_param), user: dict = Depends(current_user)):
    h = _filter(table("hour_dow"), services, year)
    out = h.groupby(["pickup_dow", "pickup_hour"], as_index=False).trips.sum()
    return records(out)


@app.get("/api/zones")
def zones(year: int, services=Depends(services_param), limit: int = Query(20, ge=1, le=263),
          user: dict = Depends(current_user)):
    z = _filter(table("zone_pickups"), services, year)
    out = (z.groupby(["pu_zone", "pu_zone_name", "pu_borough"], as_index=False).trips.sum()
           .nlargest(limit, "trips"))
    return records(out)


@app.get("/api/airports")
def airports(services=Depends(services_param), user: dict = Depends(current_user)):
    a = _filter(table("airport_trips"), services)
    out = a.groupby(["year", "month", "airport"], as_index=False).trips.sum()
    out["date"] = out.year.astype(str) + "-" + out.month.map("{:02d}".format)
    return records(out.sort_values(["date", "airport"]))


@app.get("/api/money")
def money(year: int, services=Depends(services_param), user: dict = Depends(current_user)):
    b = _filter(table("borough_stats"), services, year)
    b = b[b.pu_borough.notna() & ~b.pu_borough.isin(["Unknown", "N/A"])]
    t = _filter(table("tip_by_payment"), services, year)
    return {"boroughs": records(b), "tips": records(t)}


@app.get("/api/congestion")
def congestion(year: int, services=Depends(services_param), user: dict = Depends(current_user)):
    mh = _filter(table("manhattan_trips"), services).copy()
    mh["date"] = mh.year.astype(str) + "-" + mh.month.map("{:02d}".format)
    s = _filter(table("speed_by_hour"), services, year)
    s = s[s.pu_borough.isin(["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"])]
    s = s.assign(w=s.avg_speed_mph * s.trips).groupby(["pu_borough", "pickup_hour"], as_index=False)[
        ["w", "trips"]].sum()
    s["avg_speed_mph"] = (s.w / s.trips).round(3)
    return {"manhattan": records(mh.sort_values(["service", "date"])),
            "speed_by_hour": records(s.drop(columns="w"))}


@app.get("/api/quality")
def quality(user: dict = Depends(current_user)):
    dq = table("dq_summary")
    by_reason = dq.groupby("service")[REJECT_REASONS].sum().reset_index().melt(
        id_vars="service", var_name="reason", value_name="rows")
    per_month = dq.assign(reject_rate=(1 - dq.valid_rows / dq.total_rows).round(5))
    return {"by_reason": records(by_reason), "months": records(per_month)}


@app.get("/api/performance")
def performance(user: dict = Depends(current_user)):
    return {"benchmarks": records(table("benchmarks")), "mapreduce": records(table("mr_benchmarks"))}


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.error(json.dumps({"level": "ERROR", "message": "unhandled", "path": request.url.path,
                          "error": repr(exc)}))
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


# ---------------------------------------------------------------- local dev: serve the front end too
if os.getenv("SERVE_WEB") == "1":
    from fastapi.staticfiles import StaticFiles

    _local_cognito = os.getenv("COGNITO_LOCAL_ENDPOINT")
    if _local_cognito:
        # The local Cognito (moto) has no CORS support, so the page sends its login calls here
        # (same origin) and this forwards them. Never enabled in production (see the guard above).
        @app.post("/__cognito")
        async def local_cognito(request: Request):
            import httpx
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.post(_local_cognito, content=await request.body(), headers={
                    "Content-Type": "application/x-amz-json-1.1",
                    "X-Amz-Target": request.headers.get("x-amz-target", "")})
            return Response(content=r.content, status_code=r.status_code,
                            media_type="application/x-amz-json-1.1")

    app.mount("/", StaticFiles(directory=ROOT / "web" / "public", html=True), name="web")

# ---------------------------------------------------------------- plan B: the Lambda serves the site too
# Without CloudFront, API Gateway sends GET / and GET /{proxy+} here. Files only: no login forwarder.
elif os.getenv("SERVE_STATIC") == "1":
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=ROOT / "web" / "public", html=True), name="web")
