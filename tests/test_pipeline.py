"""End-to-end and unit tests on tiny hand-built TLC files with known answers.

The fixture deliberately reproduces the real-world quirks we must survive:
  * yellow Jan has passenger_count as int64 + 'airport_fee'
  * yellow Feb has passenger_count as double + 'Airport_fee'   (schema drift)
  * fhvhv timestamps are stored in NANOSECONDS                  (Spark 3.5 can't read natively)
  * one deliberately bad row per quality rule
"""
from datetime import datetime as dt

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import aggregate
import clean
import tlc_common as tc

ZONES_CSV = """LocationID,Borough,Zone,service_zone
1,EWR,Newark Airport,EWR
74,Manhattan,East Harlem North,Boro Zone
75,Manhattan,East Harlem South,Boro Zone
132,Queens,JFK Airport,Airports
138,Queens,LaGuardia Airport,Airports
161,Manhattan,Midtown Center,Yellow Zone
230,Manhattan,Times Sq/Theatre District,Yellow Zone
237,Manhattan,Upper East Side South,Yellow Zone
264,Unknown,N/A,N/A
"""


def _yellow_rows():
    # (pickup, dropoff, distance, fare, tip, total, payment, pu, do)  -> expected reason
    return [
        (dt(2023, 1, 10, 8, 0), dt(2023, 1, 10, 8, 20), 5.0, 20.0, 4.0, 28.0, 1, 132, 230),   # valid (JFK -> Times Sq)
        (dt(2023, 1, 10, 18, 0), dt(2023, 1, 10, 18, 30), 3.0, 15.0, 0.0, 17.0, 2, 161, 237),  # valid (Manhattan)
        (dt(2022, 12, 31, 23, 50), dt(2023, 1, 1, 0, 10), 2.0, 10.0, 0.0, 11.0, 1, 161, 237),  # pickup_outside_file_month
        (dt(2023, 1, 11, 8, 0), dt(2023, 1, 11, 8, 0, 30), 0.2, 3.0, 0.0, 4.0, 1, 161, 237),   # bad_duration
        (dt(2023, 1, 12, 8, 0), dt(2023, 1, 12, 8, 10), 0.0, 5.0, 0.0, 6.0, 1, 161, 237),      # bad_distance
        (dt(2023, 1, 13, 8, 0), dt(2023, 1, 13, 8, 30), 100.0, 90.0, 0.0, 95.0, 1, 161, 237),  # bad_speed (200 mph)
        (dt(2023, 1, 14, 8, 0), dt(2023, 1, 14, 8, 15), 2.0, -5.0, 0.0, -5.0, 4, 161, 237),    # negative_fare
        (dt(2023, 1, 15, 8, 0), dt(2023, 1, 15, 8, 15), 2.0, 10.0, 1.0, 12.0, 1, 264, 237),    # bad_zone
        (None, dt(2023, 1, 16, 8, 15), 2.0, 10.0, 1.0, 12.0, 1, 161, 237),                     # missing_timestamp
    ]


def _write_yellow(path, rows, passenger_type, fee_name):
    df = pd.DataFrame(rows, columns=["tpep_pickup_datetime", "tpep_dropoff_datetime", "trip_distance",
                                     "fare_amount", "tip_amount", "total_amount", "payment_type",
                                     "PULocationID", "DOLocationID"])
    df["passenger_count"] = pd.Series([1] * len(df), dtype=passenger_type)
    df[fee_name] = 0.0
    df["tpep_pickup_datetime"] = pd.to_datetime(df["tpep_pickup_datetime"]).astype("datetime64[us]")
    df["tpep_dropoff_datetime"] = pd.to_datetime(df["tpep_dropoff_datetime"]).astype("datetime64[us]")
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), path)


@pytest.fixture(scope="module")
def pipeline_out(spark, tmp_path_factory):
    root = tmp_path_factory.mktemp("tlc")
    raw = root / "raw"
    for s in ("yellow", "green", "fhvhv"):
        (raw / s).mkdir(parents=True)

    _write_yellow(raw / "yellow" / "yellow_tripdata_2023-01.parquet", _yellow_rows(), "int64", "airport_fee")
    _write_yellow(raw / "yellow" / "yellow_tripdata_2023-02.parquet", [
        (dt(2023, 2, 1, 9, 0), dt(2023, 2, 1, 9, 30), 6.0, 24.0, 6.0, 33.0, 1, 230, 161),
        (dt(2023, 2, 2, 9, 0), dt(2023, 2, 2, 9, 12), 1.0, 8.0, 0.0, 9.0, 2, 237, 161),
    ], "float64", "Airport_fee")

    green = pd.DataFrame({
        "lpep_pickup_datetime": pd.to_datetime(["2023-01-05 12:00"]).astype("datetime64[us]"),
        "lpep_dropoff_datetime": pd.to_datetime(["2023-01-05 12:10"]).astype("datetime64[us]"),
        "passenger_count": [1.0], "trip_distance": [1.5], "fare_amount": [9.0], "tip_amount": [0.0],
        "total_amount": [10.0], "payment_type": [2], "PULocationID": [74], "DOLocationID": [75],
    })
    pq.write_table(pa.Table.from_pandas(green, preserve_index=False),
                   raw / "green" / "green_tripdata_2023-01.parquet")

    fhv = pd.DataFrame({
        "hvfhs_license_num": ["HV0003", "HV0005", "HV0003"],
        "pickup_datetime": pd.to_datetime(["2023-01-20 07:00", "2023-01-20 23:00", "2023-01-21 10:00"]),
        "dropoff_datetime": pd.to_datetime(["2023-01-20 07:40", "2023-01-20 23:20", "2023-01-21 10:30"]),
        "PULocationID": [138, 230, 265], "DOLocationID": [161, 237, 161],
        "trip_miles": [10.0, 2.0, 4.0], "base_passenger_fare": [40.0, 12.0, 20.0],
        "tolls": [6.0, 0.0, 0.0], "bcf": [1.0, 0.5, 0.5], "sales_tax": [3.0, 1.0, 1.5],
        "congestion_surcharge": [2.75, 2.75, 0.0], "airport_fee": [2.5, 0.0, 0.0], "tips": [5.0, 0.0, 0.0],
    })
    # parquet format 2.6 keeps nanosecond timestamps, like some real TLC files.
    pq.write_table(pa.Table.from_pandas(fhv, preserve_index=False),
                   raw / "fhvhv" / "fhvhv_tripdata_2023-01.parquet", version="2.6", coerce_timestamps=None)
    (raw / "ignore_me.txt").write_text("not a trip file")
    (raw / "taxi_zone_lookup.csv").write_text(ZONES_CSV)

    out = root / "out"
    n = clean.run(spark, str(raw), str(out), list(tc.SERVICES), [2023])
    assert n == 4
    aggregate.run(spark, str(out / "curated" / "trips"), str(raw / "taxi_zone_lookup.csv"), str(out))
    results = {p.stem: pd.read_csv(p) for p in (out / "results").glob("*.csv")}
    return {"raw": raw, "out": out, "results": results}


# ---------------------------------------------------------------- unit tests

def test_parse_source_path():
    assert tc.parse_source_path("s3://b/raw/yellow/yellow_tripdata_2023-01.parquet") == ("yellow", 2023, 1)
    assert tc.parse_source_path("/x/fhvhv/fhvhv_tripdata_2025-12.parquet") == ("fhvhv", 2025, 12)
    assert tc.parse_source_path("/x/fhv/fhv_tripdata_2023-01.parquet") is None
    assert tc.parse_source_path("/x/taxi_zone_lookup.csv") is None


def test_parse_years():
    assert tc.parse_years("2019-2021,2024") == [2019, 2020, 2021, 2024]
    assert tc.parse_years("2023") == [2023]


def _ts_frame(spark, rows):
    # Build timestamps inside Spark from strings: Python datetimes would be shifted by
    # the laptop's local timezone, which real Parquet input never is.
    df = spark.createDataFrame(rows, "p string, d string, distance_mi double, fare double, tip double")
    return df.selectExpr("cast(p as timestamp) as pickup_ts", "cast(d as timestamp) as dropoff_ts",
                         "distance_mi", "fare", "tip")


def test_derived_columns(spark):
    df = _ts_frame(spark, [("2023-01-10 08:00:00", "2023-01-10 08:30:00", 3.0, 20.0, 5.0)])
    r = tc.add_derived(df).first()
    assert r.duration_min == 30.0
    assert r.speed_mph == 6.0
    assert r.tip_pct == 25.0
    assert r.pickup_hour == 8
    assert r.pickup_dow == 3          # 10 Jan 2023 was a Tuesday (1 = Sunday)


def test_derived_columns_zero_fare_and_zero_duration(spark):
    df = _ts_frame(spark, [("2023-01-10 08:00:00", "2023-01-10 08:00:00", 3.0, 0.0, 1.0)])
    r = tc.add_derived(df).first()
    assert r.speed_mph is None and r.tip_pct is None   # no divide-by-zero


# ---------------------------------------------------------------- end-to-end

def test_every_reject_reason_counted_once(pipeline_out):
    dq = pipeline_out["results"]["dq_summary"]
    jan = dq[(dq.service == "yellow") & (dq.month == 1)].iloc[0]
    assert jan.total_rows == 9
    assert jan.valid_rows == 2
    for reason in tc.REJECT_REASONS:
        assert jan[reason] == 1, reason


def test_row_accounting_holds_for_every_month(pipeline_out):
    dq = pipeline_out["results"]["dq_summary"]
    assert (dq.total_rows == dq.valid_rows + dq[tc.REJECT_REASONS].sum(axis=1)).all()
    assert len(dq) == 4      # yellow Jan, yellow Feb, green Jan, fhvhv Jan


def test_schema_drift_months_both_loaded(pipeline_out):
    m = pipeline_out["results"]["monthly_trips"]
    y = m[m.service == "yellow"].set_index("month")
    assert y.loc[1, "trips"] == 2 and y.loc[1, "avg_fare"] == 17.5
    assert y.loc[2, "trips"] == 2 and y.loc[2, "avg_fare"] == 16.0


def test_fhvhv_nanosecond_timestamps_companies_and_total(pipeline_out):
    m = pipeline_out["results"]["monthly_trips"]
    f = m[m.service == "fhvhv"].set_index("company")
    assert f.loc["Uber", "trips"] == 1          # second Uber trip has zone 265 -> rejected
    assert f.loc["Lyft", "trips"] == 1
    assert f.loc["Uber", "avg_duration_min"] == 40.0   # proves ns timestamps were converted correctly
    assert f.loc["Uber", "total_revenue"] == pytest.approx(40 + 6 + 1 + 3 + 2.75 + 2.5 + 5)


def test_airports(pipeline_out):
    a = pipeline_out["results"]["airport_trips"]
    got = {(r.service, r.airport): r.trips for r in a.itertuples()}
    assert got == {("yellow", "JFK"): 1, ("fhvhv", "LGA"): 1}


def test_tip_by_payment(pipeline_out):
    t = pipeline_out["results"]["tip_by_payment"]
    y = t[t.service == "yellow"].set_index("payment")
    # credit card: Jan 4/20 = 20 %, Feb 6/24 = 25 %  -> mean 22.5 %
    assert y.loc["Credit card", "trips"] == 2
    assert y.loc["Credit card", "avg_tip_pct"] == 22.5
    assert y.loc["Cash", "avg_tip_pct"] == 0.0


def test_manhattan_trips(pipeline_out):
    m = pipeline_out["results"]["manhattan_trips"]
    jan = m[(m.service == "yellow") & (m.month == 1)].iloc[0]
    assert jan.trips == 1 and jan.avg_speed_mph == 6.0      # 3 mi in 30 min


def test_zone_join_and_hour_dow(pipeline_out):
    z = pipeline_out["results"]["zone_pickups"]
    jfk = z[(z.service == "yellow") & (z.pu_zone == 132)].iloc[0]
    assert jfk.pu_zone_name == "JFK Airport" and jfk.pu_borough == "Queens"
    h = pipeline_out["results"]["hour_dow"]
    assert h[(h.service == "yellow") & (h.pickup_hour == 8)].trips.sum() == 1


def test_zone_month_counts_sum_to_valid_rows(pipeline_out):
    z = pipeline_out["results"]["zone_month_counts"]
    dq = pipeline_out["results"]["dq_summary"]
    assert z.trips.sum() == dq.valid_rows.sum()


def test_rerun_gives_identical_files(spark, pipeline_out, tmp_path):
    """Reproducibility: aggregating the same curated data again yields byte-identical CSVs."""
    out2 = tmp_path / "out2"
    aggregate.run(spark, str(pipeline_out["out"] / "curated" / "trips"),
                  str(pipeline_out["raw"] / "taxi_zone_lookup.csv"), str(out2))
    for p in (pipeline_out["out"] / "results").glob("*.csv"):
        assert p.read_bytes() == (out2 / "results" / p.name).read_bytes(), p.name
