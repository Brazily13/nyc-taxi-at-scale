"""Validation checks on the result CSVs. Prints PASS/FAIL/SKIP per check; exits 1 on any FAIL.

  python validation/check_results.py --results dashboard/data \
      [--raw-counts report/raw_counts.csv] [--dashboard-data dashboard/data]

Checks
  accounting     total_rows == valid_rows + sum(rejections), every month
  reject_rate    rejected share per month < 5 % (months above are listed for the report)
  raw_counts     Spark totals == Parquet-metadata totals (independent count), every month
  consistency    zone_month_counts and monthly_trips both sum to the valid row count
  covid_drop     yellow April 2020 at least 80 % below April 2019          (if data present)
  rush_hours     weekday yellow peak hour falls in commute/evening window   (if data present)
  airports_top   JFK and LGA are in the top 15 yellow pickup zones          (if data present)
  manhattan_top  Manhattan has the most yellow pickups                     (if data present)
  dashboard      dashboard/data files are byte-identical to results files
"""
import argparse
import hashlib
import sys
from pathlib import Path

import pandas as pd

REASONS = ["missing_timestamp", "pickup_outside_file_month", "bad_duration",
           "bad_distance", "bad_speed", "negative_fare", "bad_zone"]
status = []


def report(name, ok, detail="", warn_only=False):
    tag = "SKIP" if ok is None else ("PASS" if ok else ("WARN" if warn_only else "FAIL"))
    status.append(tag)
    print(f"[{tag}] {name:14s} {detail}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--raw-counts")
    ap.add_argument("--dashboard-data")
    ap.add_argument("--max-reject-rate", type=float, default=0.05)
    a = ap.parse_args()
    R = {p.stem: pd.read_csv(p) for p in Path(a.results).glob("*.csv")}

    dq = R["dq_summary"]
    bad = dq[dq.total_rows != dq.valid_rows + dq[REASONS].sum(axis=1)]
    report("accounting", bad.empty, f"{len(dq)} months checked" + ("" if bad.empty else f", {len(bad)} broken"))

    rate = 1 - dq.valid_rows / dq.total_rows
    high = dq[rate > a.max_reject_rate].assign(reject_rate=rate.round(4))
    report("reject_rate", high.empty,
           f"overall {1 - dq.valid_rows.sum() / dq.total_rows.sum():.2%}"
           + ("" if high.empty else f"; explain in report: {high[['service', 'year', 'month', 'reject_rate']].to_dict('records')}"),
           warn_only=True)

    if a.raw_counts:
        raw = pd.read_csv(a.raw_counts)
        m = dq.merge(raw, on=["service", "year", "month"], how="outer", indicator=True)
        mism = m[(m._merge != "both") | (m.total_rows != m.raw_rows)]
        report("raw_counts", mism.empty, f"{len(m)} months, total {int(raw.raw_rows.sum()):,} rows"
               + ("" if mism.empty else f"; mismatches: {mism.to_dict('records')[:5]}"))
    else:
        report("raw_counts", None, "pass --raw-counts to enable")

    valid = dq.valid_rows.sum()
    ok = R["zone_month_counts"].trips.sum() == valid == R["monthly_trips"].trips.sum()
    report("consistency", ok, f"valid rows {valid:,}")

    mt = R["monthly_trips"]
    y = mt[mt.service == "yellow"].groupby(["year", "month"]).trips.sum()
    if (2019, 4) in y and (2020, 4) in y:
        drop = 1 - y[(2020, 4)] / y[(2019, 4)]
        report("covid_drop", drop >= 0.80, f"April 2020 vs 2019: -{drop:.1%}")
    else:
        report("covid_drop", None, "needs yellow 2019-04 and 2020-04")

    h = R["hour_dow"]
    wk = h[(h.service == "yellow") & h.pickup_dow.between(2, 6)].groupby("pickup_hour").trips.sum()
    if wk.sum() > 10_000:
        peak = int(wk.idxmax())
        report("rush_hours", 7 <= peak <= 20, f"weekday peak hour = {peak}:00")
    else:
        report("rush_hours", None, "not enough yellow data")

    z = R["zone_pickups"]
    zy = z[z.service == "yellow"].groupby("pu_zone").trips.sum().nlargest(15)
    if len(zy) >= 15:
        report("airports_top", {132, 138} <= set(zy.index), f"top-15 yellow zones: {list(zy.index)}")
        b = z[z.service == "yellow"].groupby("pu_borough").trips.sum()
        report("manhattan_top", b.idxmax() == "Manhattan", f"top borough = {b.idxmax()}")
    else:
        report("airports_top", None, "not enough yellow data")
        report("manhattan_top", None, "not enough yellow data")

    if a.dashboard_data and Path(a.dashboard_data).resolve() != Path(a.results).resolve():
        md5 = lambda p: hashlib.md5(p.read_bytes()).hexdigest()
        diffs = [p.name for p in Path(a.results).glob("*.csv")
                 if not (Path(a.dashboard_data) / p.name).exists() or md5(p) != md5(Path(a.dashboard_data) / p.name)]
        report("dashboard", not diffs, "identical" if not diffs else f"differ: {diffs}")
    else:
        report("dashboard", None, "pass --dashboard-data (different folder) to enable")

    print(f"\n{status.count('PASS')} passed, {status.count('FAIL')} failed, "
          f"{status.count('WARN')} warnings, {status.count('SKIP')} skipped")
    sys.exit(1 if "FAIL" in status else 0)


if __name__ == "__main__":
    main()
