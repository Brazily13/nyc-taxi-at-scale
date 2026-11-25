"""Shared logic for the NYC TLC pipeline.

Used by clean.py and aggregate.py (on AWS Glue and locally) and by the tests.
Keeping it in one module means the code under test is exactly the code that runs on the cluster.
"""
from __future__ import annotations

import re
from functools import reduce

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

# ---------------------------------------------------------------------------
# Spark session
# ---------------------------------------------------------------------------

def get_spark(app_name: str, master: str | None = None) -> SparkSession:
    builder = SparkSession.builder.appName(app_name)
    if master:
        builder = builder.master(master)
    return (
        builder
        # TLC timestamps are naive local times: never shift them.
        .config("spark.sql.session.timeZone", "UTC")
        # Rewriting one month only replaces that month's partition.
        .config("spark.sql.sources.partitionOverwriteMode", "dynamic")
        # Some TLC files store timestamps in nanoseconds, which Spark 3.5 can't read
        # natively. Read them as longs and convert in normalize().
        .config("spark.sql.legacy.parquet.nanosAsLong", "true")
        # Each input file holds exactly one (service, year, month), so a write task only
        # ever has one output partition. Stream rows to that partition's file instead of
        # letting Spark sort the whole task first: older Uber/Lyft files are a single
        # 20M-row row group (one task), and sorting that ran out of memory.
        .config("spark.sql.optimizer.plannedWrite.enabled", "false")
        .config("spark.sql.maxConcurrentOutputFileWriters", "4")
        .getOrCreate()
    )


# ---------------------------------------------------------------------------
# Source files
# ---------------------------------------------------------------------------

SERVICES = ("yellow", "green", "fhvhv")
FILE_RE = re.compile(r"(yellow|green|fhvhv)_tripdata_(\d{4})-(\d{2})\.parquet$")


def parse_source_path(path: str) -> tuple[str, int, int] | None:
    """'.../yellow_tripdata_2023-01.parquet' -> ('yellow', 2023, 1)."""
    m = FILE_RE.search(path)
    if not m:
        return None
    return m.group(1), int(m.group(2)), int(m.group(3))


def _hadoop_fs(spark: SparkSession, uri: str):
    jvm = spark.sparkContext._jvm
    path = jvm.org.apache.hadoop.fs.Path(uri)
    return path.getFileSystem(spark.sparkContext._jsc.hadoopConfiguration()), path


def list_source_files(spark: SparkSession, raw_base: str, services, years) -> list[tuple[str, str, int, int]]:
    """List raw monthly files as (path, service, year, month). Works for local paths and s3://."""
    years = set(years)
    found = []
    for service in services:
        pattern = f"{raw_base.rstrip('/')}/{service}/{service}_tripdata_*.parquet"
        fs, glob_path = _hadoop_fs(spark, pattern)
        statuses = fs.globStatus(glob_path) or []
        for st in statuses:
            p = st.getPath().toString()
            parsed = parse_source_path(p)
            if parsed and parsed[1] in years:
                found.append((p, *parsed))
    return sorted(found, key=lambda r: (r[1], r[2], r[3]))


# ---------------------------------------------------------------------------
# Schema normalization
# ---------------------------------------------------------------------------

# canonical column -> source column (looked up case-insensitively, because the
# TLC renamed e.g. airport_fee -> Airport_fee between years).
SOURCE_COLUMNS = {
    "yellow": {
        "pickup_ts": "tpep_pickup_datetime",
        "dropoff_ts": "tpep_dropoff_datetime",
        "pu_zone": "PULocationID",
        "do_zone": "DOLocationID",
        "distance_mi": "trip_distance",
        "fare": "fare_amount",
        "tip": "tip_amount",
        "total": "total_amount",
        "payment_type": "payment_type",
        "passenger_count": "passenger_count",
    },
    "green": {
        "pickup_ts": "lpep_pickup_datetime",
        "dropoff_ts": "lpep_dropoff_datetime",
        "pu_zone": "PULocationID",
        "do_zone": "DOLocationID",
        "distance_mi": "trip_distance",
        "fare": "fare_amount",
        "tip": "tip_amount",
        "total": "total_amount",
        "payment_type": "payment_type",
        "passenger_count": "passenger_count",
    },
    "fhvhv": {
        "pickup_ts": "pickup_datetime",
        "dropoff_ts": "dropoff_datetime",
        "pu_zone": "PULocationID",
        "do_zone": "DOLocationID",
        "distance_mi": "trip_miles",
        "fare": "base_passenger_fare",
        "tip": "tips",
    },
}

FHVHV_TOTAL_PARTS = ("base_passenger_fare", "tolls", "bcf", "sales_tax",
                     "congestion_surcharge", "airport_fee", "tips")

FHVHV_COMPANIES = {"HV0002": "Juno", "HV0003": "Uber", "HV0004": "Via", "HV0005": "Lyft"}

UNIFIED_SCHEMA = [
    ("company", "string"),
    ("pickup_ts", "timestamp"),
    ("dropoff_ts", "timestamp"),
    ("pu_zone", "int"),
    ("do_zone", "int"),
    ("distance_mi", "double"),
    ("fare", "double"),
    ("tip", "double"),
    ("total", "double"),
    ("payment_type", "int"),
    ("passenger_count", "int"),
    ("service", "string"),
    ("year", "int"),
    ("month", "int"),
]


def _col(df: DataFrame, name: str) -> Column | None:
    """Return the column matching `name` case-insensitively, or None if the file lacks it."""
    lookup = {c.lower(): c for c in df.columns}
    actual = lookup.get(name.lower())
    return F.col(f"`{actual}`") if actual else None


def _as_timestamp(df: DataFrame, name: str) -> Column:
    c = _col(df, name)
    if c is None:
        return F.lit(None).cast("timestamp")
    dtype = dict(df.dtypes)[[x for x in df.columns if x.lower() == name.lower()][0]]
    if dtype in ("bigint", "int"):          # nanosecond timestamps read as long
        return (c / F.lit(1_000_000_000)).cast("timestamp")
    return c.cast("timestamp")


def normalize(df: DataFrame, service: str, year: int, month: int) -> DataFrame:
    """Map one raw monthly file to the unified schema, whatever its column types and names."""
    mapping = SOURCE_COLUMNS[service]
    exprs = {}
    for canonical, ctype in UNIFIED_SCHEMA:
        if canonical in ("pickup_ts", "dropoff_ts"):
            exprs[canonical] = _as_timestamp(df, mapping[canonical])
        elif canonical in mapping:
            c = _col(df, mapping[canonical])
            exprs[canonical] = (c if c is not None else F.lit(None)).cast(ctype)
        else:
            exprs[canonical] = F.lit(None).cast(ctype)

    if service == "fhvhv":
        lic = _col(df, "hvfhs_license_num")
        company = F.lit("Other HVFHV")
        if lic is not None:
            for code, name in FHVHV_COMPANIES.items():
                company = F.when(lic == code, F.lit(name)).otherwise(company)
        exprs["company"] = company
        parts = [_col(df, p) for p in FHVHV_TOTAL_PARTS]
        exprs["total"] = reduce(lambda a, b: a + b,
                                [F.coalesce(p.cast("double"), F.lit(0.0)) for p in parts if p is not None])
    else:
        exprs["company"] = F.lit(f"{service.capitalize()} taxi")

    exprs["service"] = F.lit(service)
    exprs["year"] = F.lit(year).cast("int")
    exprs["month"] = F.lit(month).cast("int")
    return df.select(*[exprs[name].alias(name) for name, _ in UNIFIED_SCHEMA])


# ---------------------------------------------------------------------------
# Derived columns and data quality
# ---------------------------------------------------------------------------

def add_derived(df: DataFrame) -> DataFrame:
    duration_min = (F.col("dropoff_ts").cast("long") - F.col("pickup_ts").cast("long")) / 60.0
    return (
        df.withColumn("duration_min", duration_min)
        .withColumn("speed_mph", F.when(F.col("duration_min") > 0,
                                        F.col("distance_mi") / (F.col("duration_min") / 60.0)))
        .withColumn("tip_pct", F.when(F.col("fare") > 0, F.col("tip") / F.col("fare") * 100.0))
        .withColumn("pickup_hour", F.hour("pickup_ts"))
        .withColumn("pickup_dow", F.dayofweek("pickup_ts"))      # 1 = Sunday ... 7 = Saturday
    )


# Ordered: each row gets the FIRST rule it fails. Every condition is null-safe
# (nulls are caught by earlier rules), so a row can never slip through as "valid" by accident.
REJECT_REASONS = ["missing_timestamp", "pickup_outside_file_month", "bad_duration",
                  "bad_distance", "bad_speed", "negative_fare", "bad_zone"]


def quality_rules() -> list[tuple[str, Column]]:
    rules = [
        ("missing_timestamp", F.col("pickup_ts").isNull() | F.col("dropoff_ts").isNull()),
        ("pickup_outside_file_month", (F.year("pickup_ts") != F.col("year"))
                                      | (F.month("pickup_ts") != F.col("month"))),
        ("bad_duration", (F.col("duration_min") < 1) | (F.col("duration_min") > 360)),
        ("bad_distance", F.col("distance_mi").isNull() | (F.col("distance_mi") <= 0)
                         | (F.col("distance_mi") > 200)),
        ("bad_speed", F.col("speed_mph") > 80),
        ("negative_fare", F.col("fare").isNull() | (F.col("fare") < 0)),
        ("bad_zone", F.col("pu_zone").isNull() | F.col("do_zone").isNull()
                     | ~F.col("pu_zone").between(1, 263) | ~F.col("do_zone").between(1, 263)),
    ]
    assert [r for r, _ in rules] == REJECT_REASONS
    return rules


def tag_quality(df: DataFrame) -> DataFrame:
    reason = F.lit(None).cast("string")
    for name, bad in reversed(quality_rules()):
        reason = F.when(bad, F.lit(name)).otherwise(reason)
    return df.withColumn("dq_reason", reason)


# ---------------------------------------------------------------------------
# Aggregates (one output table per research question)
# ---------------------------------------------------------------------------

PAYMENT_TYPES = {0: "Flex fare", 1: "Credit card", 2: "Cash", 3: "No charge",
                 4: "Dispute", 5: "Unknown", 6: "Voided"}
AIRPORTS = {132: "JFK", 138: "LGA", 1: "EWR"}


def read_zones(spark: SparkSession, path: str) -> DataFrame:
    return (spark.read.option("header", True).csv(path)
            .select(F.col("LocationID").cast("int").alias("LocationID"),
                    F.col("Borough").alias("Borough"), F.col("Zone").alias("Zone")))


def _r(col: Column, digits: int = 4) -> Column:
    return F.round(col, digits)


def build_aggregates(curated: DataFrame, zones: DataFrame) -> dict[str, DataFrame]:
    """Return {table_name: DataFrame}. `curated` holds ALL rows incl. rejected ones."""
    out: dict[str, DataFrame] = {}

    # --- data-quality accounting (uses all rows) ---
    dq = curated.groupBy("service", "year", "month").agg(
        F.count("*").alias("total_rows"),
        F.sum(F.when(F.col("dq_reason").isNull(), 1).otherwise(0)).alias("valid_rows"),
        *[F.sum(F.when(F.col("dq_reason") == r, 1).otherwise(0)).alias(r) for r in REJECT_REASONS],
    )
    out["dq_summary"] = dq

    # --- everything below uses valid rows only ---
    pu = zones.select(F.col("LocationID").alias("pu_zone"), F.col("Borough").alias("pu_borough"),
                      F.col("Zone").alias("pu_zone_name"))
    do = zones.select(F.col("LocationID").alias("do_zone"), F.col("Borough").alias("do_borough"))
    t = (curated.filter(F.col("dq_reason").isNull())
         .join(F.broadcast(pu), "pu_zone", "left")
         .join(F.broadcast(do), "do_zone", "left"))

    out["monthly_trips"] = t.groupBy("service", "company", "year", "month").agg(
        F.count("*").alias("trips"),
        _r(F.avg("fare")).alias("avg_fare"),
        _r(F.avg("distance_mi")).alias("avg_distance_mi"),
        _r(F.avg("duration_min")).alias("avg_duration_min"),
        _r(F.sum("total"), 2).alias("total_revenue"),
    )

    out["hour_dow"] = t.groupBy("service", "year", "pickup_dow", "pickup_hour").agg(
        F.count("*").alias("trips"))

    out["zone_pickups"] = t.groupBy("service", "year", "pu_zone", "pu_zone_name", "pu_borough").agg(
        F.count("*").alias("trips"), _r(F.avg("fare")).alias("avg_fare"))

    out["zone_month_counts"] = t.groupBy("service", "year", "month", "pu_zone").agg(
        F.count("*").alias("trips"))

    out["borough_stats"] = t.groupBy("service", "year", "pu_borough").agg(
        F.count("*").alias("trips"),
        _r(F.avg("fare")).alias("avg_fare"),
        # ratio of sums, not mean of ratios: very short trips would otherwise explode the average
        _r(F.sum("fare") / F.sum("distance_mi")).alias("avg_fare_per_mile"),
        _r(F.avg("speed_mph")).alias("avg_speed_mph"),
        _r(F.avg("distance_mi")).alias("avg_distance_mi"),
    )

    pay_label = F.lit("Other")
    for code, label in PAYMENT_TYPES.items():
        pay_label = F.when(F.col("payment_type") == code, F.lit(label)).otherwise(pay_label)
    out["tip_by_payment"] = (t.filter(F.col("service").isin("yellow", "green"))
                             .withColumn("payment", pay_label)
                             .groupBy("service", "year", "payment")
                             .agg(F.count("*").alias("trips"), _r(F.avg("tip_pct")).alias("avg_tip_pct")))

    out["speed_by_hour"] = t.groupBy("service", "year", "pu_borough", "pickup_hour").agg(
        F.count("*").alias("trips"), _r(F.avg("speed_mph")).alias("avg_speed_mph"))

    airport = F.lit(None).cast("string")
    for zid, name in reversed(list(AIRPORTS.items())):
        airport = F.when((F.col("pu_zone") == zid) | (F.col("do_zone") == zid), F.lit(name)).otherwise(airport)
    out["airport_trips"] = (t.withColumn("airport", airport).filter(F.col("airport").isNotNull())
                            .groupBy("service", "year", "month", "airport")
                            .agg(F.count("*").alias("trips"), _r(F.avg("fare")).alias("avg_fare")))

    out["manhattan_trips"] = (t.filter((F.col("pu_borough") == "Manhattan") & (F.col("do_borough") == "Manhattan"))
                              .groupBy("service", "year", "month")
                              .agg(F.count("*").alias("trips"),
                                   _r(F.avg("speed_mph")).alias("avg_speed_mph"),
                                   _r(F.avg("duration_min")).alias("avg_duration_min")))
    return out


# Sort keys so every run writes byte-identical files (needed for the reproducibility check).
SORT_KEYS = {
    "dq_summary": ["service", "year", "month"],
    "monthly_trips": ["service", "company", "year", "month"],
    "hour_dow": ["service", "year", "pickup_dow", "pickup_hour"],
    "zone_pickups": ["service", "year", "pu_zone"],
    "zone_month_counts": ["service", "year", "month", "pu_zone"],
    "borough_stats": ["service", "year", "pu_borough"],
    "tip_by_payment": ["service", "year", "payment"],
    "speed_by_hour": ["service", "year", "pu_borough", "pickup_hour"],
    "airport_trips": ["service", "year", "month", "airport"],
    "manhattan_trips": ["service", "year", "month"],
}


def write_single_csv(spark: SparkSession, df: DataFrame, dest: str) -> None:
    """Write `df` as ONE csv file at exactly `dest` (e.g. s3://b/results/monthly_trips.csv)."""
    tmp = dest + "._tmp"
    # coalesce (not repartition) keeps the sort order the caller applied.
    df.coalesce(1).write.mode("overwrite").option("header", True).csv(tmp)
    fs, tmp_path = _hadoop_fs(spark, tmp)
    jvm = spark.sparkContext._jvm
    part = [s.getPath() for s in fs.listStatus(tmp_path) if s.getPath().getName().startswith("part-")][0]
    dest_path = jvm.org.apache.hadoop.fs.Path(dest)
    fs.delete(dest_path, False)
    fs.rename(part, dest_path)
    fs.delete(tmp_path, True)


def parse_years(spec: str) -> list[int]:
    """'2019-2021,2024' -> [2019, 2020, 2021, 2024]."""
    years: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            years.extend(range(int(a), int(b) + 1))
        elif part:
            years.append(int(part))
    return years
