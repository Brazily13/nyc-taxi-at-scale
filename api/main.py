"""NYC Taxi at Scale: dashboard API (FastAPI).

Runs locally (results from CSV files) and on Cloud Run (results from BigQuery).

Environment
  DATA_BACKEND          csv (default) | bigquery
  DATA_DIR              folder with <table>.csv            (csv backend; default: ../data/results)
  BQ_DATASET            e.g. my-project.tlc                (bigquery backend)
  FIREBASE_PROJECT_ID   Firebase / Identity Platform project (default: demo-nyc-taxi for the local emulator)
  FIREBASE_AUTH_EMULATOR_HOST  set locally (e.g. 127.0.0.1:9099) so tokens come from the emulator
  SERVE_WEB             1 = also serve ../web as the front end (local dev only)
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
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parent.parent
DATA_BACKEND = os.getenv("DATA_BACKEND", "csv")
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data" / "results"))
BQ_DATASET = os.getenv("BQ_DATASET", "")
FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "demo-nyc-taxi")
CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "300"))

TABLES = {"dq_summary", "monthly_trips", "hour_dow", "zone_pickups", "zone_month_counts", "borough_stats",
          "tip_by_payment", "speed_by_hour", "airport_trips", "manhattan_trips", "benchmarks", "mr_benchmarks"}
REJECT_REASONS = ["missing_timestamp", "pickup_outside_file_month", "bad_duration",
                  "bad_distance", "bad_speed", "negative_fare", "bad_zone"]
ALLOWED_SERVICES = {"yellow", "green", "fhvhv"}

# Safety guard: the Auth emulator disables token signature checks. It must never be active
# when serving real data (BigQuery backend = production), so refuse to start in that case.
if DATA_BACKEND == "bigquery" and os.getenv("FIREBASE_AUTH_EMULATOR_HOST"):
    raise RuntimeError("FIREBASE_AUTH_EMULATOR_HOST must not be set in production")

# ---------------------------------------------------------------- logging (JSON -> Cloud Logging)
log = logging.getLogger("api")
_h = logging.StreamHandler(sys.stdout)
_h.setFormatter(logging.Formatter("%(message)s"))
log.addHandler(_h)
log.setLevel(logging.INFO)

# No interactive docs and no published schema: nothing to help an attacker map the API.
app = FastAPI(title="NYC Taxi at Scale API", docs_url=None, redoc_url=None, openapi_url=None)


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
        response.headers["Cache-Control"] = "no-cache"   # always revalidate, so new deploys show at once
        # Same policy Firebase Hosting sends in production (web/firebase.json), plus the local emulator.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' https://www.gstatic.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; "
            "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com "
            "http://127.0.0.1:9099; frame-ancestors 'none'")
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, max-age=60"
        log.info(json.dumps({"severity": "INFO", "message": "request", "path": request.url.path,
                             "status": response.status_code, "latency_ms": round(ms, 1)}))
    return response


# ---------------------------------------------------------------- authentication
_firebase_ready = False
_firebase_lock = threading.Lock()


def _verify_firebase_token(token: str) -> dict:
    global _firebase_ready
    import firebase_admin
    from firebase_admin import auth
    with _firebase_lock:
        if not _firebase_ready:
            firebase_admin.initialize_app(options={"projectId": FIREBASE_PROJECT_ID})
            _firebase_ready = True
    return auth.verify_id_token(token)


def current_user(request: Request) -> dict:
    """Every data endpoint depends on this: no valid Firebase ID token -> 401."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Login required",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        return _verify_firebase_token(header.removeprefix("Bearer ").strip())
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token",
                            headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- data access (cached)
_cache: dict[str, tuple[float, pd.DataFrame]] = {}
_cache_lock = threading.Lock()


def _load(name: str) -> pd.DataFrame:
    if DATA_BACKEND == "bigquery":
        from google.cloud import bigquery
        client = bigquery.Client()
        try:
            return client.query(f"SELECT * FROM `{BQ_DATASET}.{name}`").to_dataframe(create_bqstorage_client=False)
        except Exception as e:  # table not loaded yet
            if "Not found" in str(e):
                return pd.DataFrame()
            raise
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
        _cache[name] = (now, df)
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
    """Public: used by the uptime check and the deploy smoke test."""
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
    log.error(json.dumps({"severity": "ERROR", "message": "unhandled", "path": request.url.path,
                          "error": repr(exc)}))
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


# ---------------------------------------------------------------- local dev: serve the front end too
if os.getenv("SERVE_WEB") == "1":
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=ROOT / "web" / "public", html=True), name="web")
