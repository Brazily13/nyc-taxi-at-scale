"""Job 1: raw monthly TLC Parquet -> one curated, partitioned dataset.

Every input row is kept; rows failing a quality rule get a dq_reason (null = valid).
This makes the row accounting check possible: total = valid + sum(rejected).

Local:    python jobs/clean.py --raw data/raw --out data/local_out --years 2023
AWS Glue: job nyc-taxi-clean (infra/terraform/pipeline.tf) with s3:// paths; started by infra/run_pipeline.sh
"""
from __future__ import annotations

import argparse
import time
from functools import reduce

from pyspark.sql import DataFrame

import tlc_common as tc


def run(spark, raw_base: str, out_base: str, services, years) -> int:
    files = tc.list_source_files(spark, raw_base, services, years)
    if not files:
        raise SystemExit(f"No input files under {raw_base} for services={services} years={years}")
    print(f"[clean] {len(files)} monthly files")

    # Read each file on its own: column types differ between years, so reading
    # them all at once fails. Each file is cast to the unified schema, then unioned.
    frames = [tc.normalize(spark.read.parquet(path), svc, y, m) for path, svc, y, m in files]
    trips = reduce(DataFrame.unionByName, frames)
    trips = tc.tag_quality(tc.add_derived(trips))

    (trips.write.mode("overwrite")
     .partitionBy("service", "year", "month")
     .parquet(f"{out_base.rstrip('/')}/curated/trips"))
    return len(files)


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)   # Glue passes extra --options; never prefix-match them
    ap.add_argument("--raw", required=True, help="base path holding <service>/<service>_tripdata_YYYY-MM.parquet")
    ap.add_argument("--out", required=True, help="base output path (curated/ is created under it)")
    ap.add_argument("--services", default=",".join(tc.SERVICES))
    ap.add_argument("--years", default="2019-2026", help="e.g. 2019-2025 or 2023,2024")
    ap.add_argument("--master", default=None, help="only for local runs, e.g. local[*]")
    a, _ = ap.parse_known_args()   # Glue adds its own arguments (--JOB_ID, --TempDir, ...)

    spark = tc.get_spark("tlc-clean", a.master)
    t0 = time.time()
    n = run(spark, a.raw, a.out, a.services.split(","), tc.parse_years(a.years))
    print(f"[clean] done: {n} files in {time.time() - t0:.1f}s")
    spark.stop()


if __name__ == "__main__":
    main()
