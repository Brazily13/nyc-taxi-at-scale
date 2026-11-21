"""Append one pipeline run (timings + estimated cost) to report/benchmarks.csv.

Prices are approximate us-central1 on-demand list prices; check the GCP pricing page
and update them before the final report.
"""
import argparse
import csv
import json
import os
from datetime import datetime

PRICE_PER_HOUR = {"n2-standard-2": 0.0971, "n2-standard-4": 0.1942}  # USD, approximate
DATAPROC_FEE_PER_VCPU_HOUR = 0.010


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def job_seconds(job: dict) -> float | None:
    """Seconds the job spent RUNNING (excludes queueing and cluster creation)."""
    running = [h["stateStartTime"] for h in job.get("statusHistory", []) if h.get("state") == "RUNNING"]
    if not running or job["status"]["state"] != "DONE":
        return None
    return (ts(job["status"]["stateStartTime"]) - ts(running[0])).total_seconds()


def main():
    ap = argparse.ArgumentParser()
    for a in ("run-id", "config", "master-type", "years", "services", "jobs-json", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--vcpus", type=int, required=True)
    ap.add_argument("--workers", type=int, required=True)
    ap.add_argument("--wall-seconds", type=int, required=True)
    a = ap.parse_args()

    jobs = json.load(open(a.jobs_json))
    by_step = {}
    for j in jobs:
        step = j.get("labels", {}).get("goog-dataproc-workflow-step-id") or j["reference"]["jobId"].split("-")[0]
        by_step[step] = job_seconds(j)

    hourly = (PRICE_PER_HOUR[a.master_type] + a.workers * PRICE_PER_HOUR["n2-standard-2"]
              + a.vcpus * DATAPROC_FEE_PER_VCPU_HOUR)
    row = {
        "run_id": a.run_id, "config": a.config, "vcpus": a.vcpus, "workers": a.workers,
        "years": a.years, "services": a.services,
        "clean_s": by_step.get("clean"), "aggregate_s": by_step.get("aggregate"),
        "wall_s_incl_cluster": a.wall_seconds,
        "est_cost_usd": round(hourly * a.wall_seconds / 3600, 3),
        "all_jobs_done": all(j["status"]["state"] == "DONE" for j in jobs) and len(jobs) >= 2,
    }
    new = not os.path.exists(a.out)
    with open(a.out, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
    print("recorded:", row)


if __name__ == "__main__":
    main()
