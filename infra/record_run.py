"""Append one pipeline run (timings + cost) to report/benchmarks.csv.

Glue (plan A) bills per second (1-minute minimum per job run) for each DPU: a G.1X worker is 1 DPU,
a G.2X worker is 2. EC2 (plan B) bills the instance per second for as long as it runs (start-up,
download, Spark, upload). Prices: eu-north-1 on-demand list prices from the AWS Price List API
(Dec 2026); the EBS disk (200 GB gp3 for about an hour) adds well under $0.05 and is ignored.
"""
import argparse
import csv
import json
import os

PRICE_PER_DPU_HOUR = 0.44          # USD, AWS Glue Spark jobs (standard execution class)
DPU_PER_WORKER = {"G.1X": 1, "G.2X": 2, "G.4X": 4, "G.8X": 8}
# USD per hour, Linux. The free plan allows only Free Tier eligible types (the flex ones below).
EC2_PRICE_PER_HOUR = {"c7i-flex.large": 0.09077, "m7i-flex.large": 0.10175,
                      "m7i.large": 0.1071, "m7i.xlarge": 0.2142, "m7i.2xlarge": 0.4284}


def record(row: dict, out: str) -> None:
    new = not os.path.exists(out)
    with open(out, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
    print("recorded:", row)


def ec2_main(a) -> None:
    st = json.load(open(a.ec2_status))
    ok = st["state"] == "SUCCEEDED"
    record({
        "run_id": a.run_id, "config": a.config, "vcpus": st["vcpus"], "workers": 1,
        "worker_type": st["instance_type"], "years": st["years"], "services": st["services"],
        "clean_s": st["clean_s"] if ok else None, "aggregate_s": st["aggregate_s"] if ok else None,
        "wall_s_incl_startup": a.wall_seconds,
        "est_cost_usd": round(a.wall_seconds / 3600 * EC2_PRICE_PER_HOUR.get(st["instance_type"], 0), 3),
        "all_jobs_done": ok,
    }, a.out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["glue", "ec2"], default="glue")
    for a in ("run-id", "config", "out"):
        ap.add_argument(f"--{a}", required=True)
    for a in ("worker-type", "years", "services"):
        ap.add_argument(f"--{a}")
    ap.add_argument("--vcpus", type=int)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--wall-seconds", type=int, required=True)
    ap.add_argument("--runs", nargs="+", help="Glue: get-job-run JSON files of this pipeline run")
    ap.add_argument("--ec2-status", help="EC2: the status.json the instance uploaded")
    a = ap.parse_args()
    if a.engine == "ec2":
        return ec2_main(a)

    by_step, cost, states = {}, 0.0, []
    for path in a.runs:
        if not os.path.exists(path):
            continue
        run = json.load(open(path))["JobRun"]
        step = "clean" if run["JobName"].endswith("clean") else "aggregate"
        seconds = run.get("ExecutionTime", 0)                       # time the job actually ran
        dpu_seconds = run.get("DPUSeconds") or seconds * a.workers * DPU_PER_WORKER.get(a.worker_type, 1)
        cost += max(dpu_seconds, 60 * a.workers) / 3600 * PRICE_PER_DPU_HOUR
        by_step[step] = seconds if run["JobRunState"] == "SUCCEEDED" else None
        states.append(run["JobRunState"])

    row = {
        "run_id": a.run_id, "config": a.config, "vcpus": a.vcpus, "workers": a.workers,
        "worker_type": a.worker_type, "years": a.years, "services": a.services,
        "clean_s": by_step.get("clean"), "aggregate_s": by_step.get("aggregate"),
        "wall_s_incl_startup": a.wall_seconds,
        "est_cost_usd": round(cost, 3),
        "all_jobs_done": len(states) == 2 and all(s == "SUCCEEDED" for s in states),
    }
    record(row, a.out)


if __name__ == "__main__":
    main()
