"""Publish the pipeline's result CSVs as Athena tables (the dashboard API reads these).

  python tools/load_athena.py            # reads config.env (or the same names from the environment)

1. Copies every s3://$DATA_BUCKET/results/<table>.csv to tables/<table>/ (Athena reads a folder per
   table), plus the local benchmark files report/benchmarks.csv and report/mr_benchmarks.csv.
2. (Re)creates one Athena table per file, with column types inferred from the data.
3. Creates curated_trips over the curated Parquet (used by validation/athena_checks.sql).

The live app picks up the new tables when its cache expires (CACHE_TTL_SECONDS).
"""
import io
import os
import time
from pathlib import Path

import boto3
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def config() -> dict:
    env = {}
    path = ROOT / "config.env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"')
    env.update({k: v for k, v in os.environ.items() if k in ("AWS_REGION", "DATA_BUCKET", "ATHENA_WORKGROUP", "ATHENA_DATABASE")})
    return env


CFG = config()
BUCKET, REGION = CFG["DATA_BUCKET"], CFG.get("AWS_REGION", "eu-north-1")
WORKGROUP, DATABASE = CFG.get("ATHENA_WORKGROUP", "tlc"), CFG.get("ATHENA_DATABASE", "tlc")
s3 = boto3.client("s3", region_name=REGION)
athena = boto3.client("athena", region_name=REGION)

ATHENA_TYPE = {"i": "bigint", "u": "bigint", "f": "double", "b": "boolean"}

CURATED_COLUMNS = """company string, pickup_ts timestamp, dropoff_ts timestamp, pu_zone int, do_zone int,
  distance_mi double, fare double, tip double, total double, payment_type int, passenger_count int,
  duration_min double, speed_mph double, tip_pct double, pickup_hour int, pickup_dow int, dq_reason string"""


def run_sql(sql: str) -> None:
    qid = athena.start_query_execution(QueryString=sql, QueryExecutionContext={"Database": DATABASE},
                                       WorkGroup=WORKGROUP)["QueryExecutionId"]
    while True:
        status = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if status["State"] == "SUCCEEDED":
            return
        if status["State"] in ("FAILED", "CANCELLED"):
            raise RuntimeError(f"{status['State']}: {status.get('StateChangeReason')}\n{sql}")
        time.sleep(0.5)


def publish(name: str, body: bytes) -> None:
    df = pd.read_csv(io.BytesIO(body))
    cols = ",\n  ".join(f"`{c}` {ATHENA_TYPE.get(df[c].dtype.kind, 'string')}" for c in df.columns)
    s3.put_object(Bucket=BUCKET, Key=f"tables/{name}/{name}.csv", Body=body)
    run_sql(f"DROP TABLE IF EXISTS `{name}`")
    run_sql(f"""CREATE EXTERNAL TABLE `{name}` (
  {cols})
ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
LOCATION 's3://{BUCKET}/tables/{name}/'
TBLPROPERTIES ('skip.header.line.count'='1', 'serialization.null.format'='')""")
    print(f"== {name}: {len(df)} rows, {len(df.columns)} columns")


def main() -> None:
    listing = s3.list_objects_v2(Bucket=BUCKET, Prefix="results/")
    keys = [o["Key"] for o in listing.get("Contents", []) if o["Key"].endswith(".csv") and o["Key"].count("/") == 1]
    if not keys:
        raise SystemExit(f"no result CSVs in s3://{BUCKET}/results/ (run the pipeline first)")
    for key in sorted(keys):
        publish(Path(key).stem, s3.get_object(Bucket=BUCKET, Key=key)["Body"].read())
    for local in ("benchmarks.csv", "mr_benchmarks.csv"):
        path = ROOT / "report" / local
        if path.exists():
            publish(path.stem, path.read_bytes())

    # Curated trips: partition projection maps service/year/month folders without a crawler.
    run_sql("DROP TABLE IF EXISTS `curated_trips`")
    run_sql(f"""CREATE EXTERNAL TABLE `curated_trips` ({CURATED_COLUMNS})
PARTITIONED BY (service string, year int, month int)
STORED AS PARQUET
LOCATION 's3://{BUCKET}/curated/trips/'
TBLPROPERTIES (
  'projection.enabled'='true',
  'projection.service.type'='enum', 'projection.service.values'='yellow,green,fhvhv',
  'projection.year.type'='integer', 'projection.year.range'='2019,2030',
  'projection.month.type'='integer', 'projection.month.range'='1,12',
  'storage.location.template'='s3://{BUCKET}/curated/trips/service=${{service}}/year=${{year}}/month=${{month}}')""")
    print("== curated_trips (partition projection)")
    print(f"Athena database {DATABASE} is up to date.")


if __name__ == "__main__":
    main()
