"""API tests: authentication is enforced, endpoints return correct numbers, security headers are set."""
import importlib
import sys

import pandas as pd
import pytest
from fastapi.testclient import TestClient

REASONS = ["missing_timestamp", "pickup_outside_file_month", "bad_duration",
           "bad_distance", "bad_speed", "negative_fare", "bad_zone"]


@pytest.fixture(scope="module")
def client(tmp_path_factory, monkeypatch_module):
    d = tmp_path_factory.mktemp("results")
    dq = pd.DataFrame([
        dict(service="yellow", year=2024, month=1, total_rows=110, valid_rows=100, **{r: 0 for r in REASONS}),
        dict(service="fhvhv", year=2024, month=1, total_rows=205, valid_rows=200, **{r: 0 for r in REASONS}),
    ])
    dq.loc[0, "bad_distance"] = 10
    dq.loc[1, "bad_zone"] = 5
    dq.to_csv(d / "dq_summary.csv", index=False)
    pd.DataFrame([
        dict(service="yellow", company="Yellow taxi", year=2024, month=1, trips=100, avg_fare=20.0,
             avg_distance_mi=3.0, avg_duration_min=15.0, total_revenue=2500.0),
        dict(service="fhvhv", company="Uber", year=2024, month=1, trips=150, avg_fare=25.0,
             avg_distance_mi=4.0, avg_duration_min=18.0, total_revenue=4500.0),
        dict(service="fhvhv", company="Lyft", year=2024, month=1, trips=50, avg_fare=24.0,
             avg_distance_mi=4.0, avg_duration_min=18.0, total_revenue=1400.0),
    ]).to_csv(d / "monthly_trips.csv", index=False)
    pd.DataFrame([dict(service="yellow", year=2024, pickup_dow=2, pickup_hour=8, trips=60),
                  dict(service="fhvhv", year=2024, pickup_dow=2, pickup_hour=8, trips=40)]
                 ).to_csv(d / "hour_dow.csv", index=False)
    pd.DataFrame([dict(service="yellow", year=2024, pu_zone=132, pu_zone_name="JFK Airport",
                       pu_borough="Queens", trips=70, avg_fare=60.0),
                  dict(service="fhvhv", year=2024, pu_zone=132, pu_zone_name="JFK Airport",
                       pu_borough="Queens", trips=30, avg_fare=70.0),
                  dict(service="yellow", year=2024, pu_zone=237, pu_zone_name="Upper East Side South",
                       pu_borough="Manhattan", trips=30, avg_fare=12.0)]
                 ).to_csv(d / "zone_pickups.csv", index=False)

    monkeypatch_module.setenv("DATA_BACKEND", "csv")
    monkeypatch_module.setenv("DATA_DIR", str(d))
    sys.modules.pop("api.main", None)
    main = importlib.import_module("api.main")
    # Tests don't talk to Firebase: accept the token "good", reject everything else.
    def fake_verify(token):
        if token != "good":
            raise ValueError("bad token")
        return {"uid": "u1", "email": "tester@example.com"}
    monkeypatch_module.setattr(main, "_verify_firebase_token", fake_verify)
    return TestClient(main.app)


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


AUTH = {"Authorization": "Bearer good"}


def test_health_is_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@pytest.mark.parametrize("path", ["/api/meta", "/api/monthly", "/api/heatmap?year=2024",
                                  "/api/zones?year=2024", "/api/quality", "/api/me", "/api/summary"])
def test_data_endpoints_require_login(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer forged"}).status_code == 401


def test_meta(client):
    m = client.get("/api/meta", headers=AUTH).json()
    assert m["total_rows"] == 315 and m["valid_rows"] == 300
    assert m["services"] == ["fhvhv", "yellow"] and m["years"] == [2024]


def test_summary_follows_filters(client):
    """KPIs must change with the year and service filters (regression: they used to be global)."""
    all_ = client.get("/api/summary", headers=AUTH).json()
    assert all_["total_rows"] == 315 and all_["valid_rows"] == 300
    y = client.get("/api/summary?services=yellow&year=2024", headers=AUTH).json()
    assert y["total_rows"] == 110 and y["valid_rows"] == 100 and y["total_revenue"] == 2500.0
    assert y["avg_fare"] == 20.0 and y["months"] == 1
    none = client.get("/api/summary?year=1999", headers=AUTH).json()
    assert none["total_rows"] == 0 and none["reject_rate"] == 0.0 and none["avg_fare"] is None


def test_monthly_and_service_filter(client):
    rows = client.get("/api/monthly", headers=AUTH).json()
    assert {r["company"]: r["trips"] for r in rows} == {"Yellow taxi": 100, "Uber": 150, "Lyft": 50}
    rows = client.get("/api/monthly?services=yellow", headers=AUTH).json()
    assert [r["company"] for r in rows] == ["Yellow taxi"]


def test_zones_sum_across_services(client):
    rows = client.get("/api/zones?year=2024&limit=1", headers=AUTH).json()
    assert rows == [{"pu_zone": 132, "pu_zone_name": "JFK Airport", "pu_borough": "Queens", "trips": 100}]


def test_heatmap(client):
    assert client.get("/api/heatmap?year=2024", headers=AUTH).json() == \
        [{"pickup_dow": 2, "pickup_hour": 8, "trips": 100}]


def test_quality(client):
    q = client.get("/api/quality", headers=AUTH).json()
    got = {(r["service"], r["reason"]): r["rows"] for r in q["by_reason"] if r["rows"]}
    assert got == {("yellow", "bad_distance"): 10, ("fhvhv", "bad_zone"): 5}


def test_security_headers(client):
    h = client.get("/api/health").headers
    assert h["strict-transport-security"].startswith("max-age=")
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"


def test_bad_input_is_rejected(client):
    assert client.get("/api/heatmap?year=abc", headers=AUTH).status_code == 422
    assert client.get("/api/zones?year=2024&limit=9999", headers=AUTH).status_code == 422


def test_meta_reports_coverage_per_service(client):
    cov = client.get("/api/meta", headers=AUTH).json()["coverage"]
    assert cov["yellow"] == {"first": "2024-01", "last": "2024-01", "years": [2024]}
    assert set(cov) == {"yellow", "fhvhv"}
