"""Job 2: curated trips -> small result CSVs (one per research question).

Output: <out>/results/<table>.csv. These files feed the dashboard and the validation scripts.

Local:    python jobs/aggregate.py --curated data/local_out/curated/trips \
              --zones data/raw/taxi_zone_lookup.csv --out data/local_out
AWS Glue: job nyc-taxi-aggregate (infra/terraform/pipeline.tf), run after clean by infra/run_pipeline.sh
"""
from __future__ import annotations

import argparse
import time

import tlc_common as tc


def run(spark, curated_path: str, zones_path: str, out_base: str) -> list[str]:
    curated = spark.read.parquet(curated_path)
    zones = tc.read_zones(spark, zones_path)
    tables = tc.build_aggregates(curated, zones)
    written = []
    for name, df in tables.items():
        keys = tc.SORT_KEYS[name]
        dest = f"{out_base.rstrip('/')}/results/{name}.csv"
        tc.write_single_csv(spark, df.repartition(1).sortWithinPartitions(*keys), dest)
        print(f"[aggregate] wrote {dest}")
        written.append(dest)
    return written


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)   # Glue passes extra --options; never prefix-match them
    ap.add_argument("--curated", required=True)
    ap.add_argument("--zones", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--master", default=None)
    a, _ = ap.parse_known_args()   # Glue adds its own arguments (--JOB_ID, --TempDir, ...)

    spark = tc.get_spark("tlc-aggregate", a.master)
    t0 = time.time()
    run(spark, a.curated, a.zones, a.out)
    print(f"[aggregate] done in {time.time() - t0:.1f}s")
    spark.stop()


if __name__ == "__main__":
    main()
