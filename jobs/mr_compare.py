"""Spark side of the Spark-vs-MapReduce comparison.

  export : curated valid trips for one service/year -> plain CSV lines 'year,month,pu_zone'
           (the input BOTH engines read, so the comparison is fair)
  count  : the same "trips per month per pickup zone" count in Spark, written as
           'YYYY-MM,zone<TAB>count' text, the exact format the MapReduce reducer emits
"""
from __future__ import annotations

import argparse
import time

from pyspark.sql import functions as F

import tlc_common as tc


def export(spark, curated: str, dest: str, service: str, year: int) -> None:
    (spark.read.parquet(curated)
     .filter((F.col("service") == service) & (F.col("year") == year) & F.col("dq_reason").isNull())
     .select("year", "month", "pu_zone")
     .write.mode("overwrite").csv(dest))


def count(spark, src: str, dest: str) -> None:
    df = spark.read.csv(src, schema="year int, month int, pu_zone int")
    key = F.concat_ws(",", F.format_string("%d-%02d", "year", "month"), F.col("pu_zone").cast("string"))
    (df.groupBy(key.alias("key")).count()
     .select(F.concat_ws("\t", "key", F.col("count").cast("string")).alias("value"))
     .orderBy("value")
     .write.mode("overwrite").text(dest))


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)   # Glue passes extra --options; never prefix-match them
    ap.add_argument("mode", choices=["export", "count"])
    ap.add_argument("--src", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--service", default="yellow")
    ap.add_argument("--year", type=int, default=2023)
    ap.add_argument("--master", default=None)
    a, _ = ap.parse_known_args()
    spark = tc.get_spark(f"tlc-mr-{a.mode}", a.master)
    t0 = time.time()
    if a.mode == "export":
        export(spark, a.src, a.dest, a.service, a.year)
    else:
        count(spark, a.src, a.dest)
    print(f"[mr_compare {a.mode}] done in {time.time() - t0:.1f}s")
    spark.stop()


if __name__ == "__main__":
    main()
