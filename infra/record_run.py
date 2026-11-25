"""Append one Glue pipeline run (timings + estimated cost) to report/benchmarks.csv.

Glue bills per second (1-minute minimum per job run) for each DPU: a G.1X worker is 1 DPU,
a G.2X worker is 2. The price is the approximate eu-north-1 list price; check the AWS Pricing
Calculator and update it before the final report.
"""
import argparse
import csv
import json
import os

PRICE_PER_DPU_HOUR = 0.44          # USD, AWS Glue Spark jobs (standard execution class), approximate
DPU_PER_WORKER = {"G.1X": 1, "G.2X": 2, "G.4X": 4, "G.8X": 8}


def main():
    ap = argparse.ArgumentParser()
    for a in ("run-id", "config", "worker-type", "years", "services", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--vcpus", type=int, required=True)
    ap.add_argument("--workers", type=int, required=True)
    ap.add_argument("--wall-seconds", type=int, required=True)
    ap.add_argument("--runs", nargs="+", required=True, help="get-job-run JSON files of this pipeline run")
    a = ap.parse_args()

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
    new = not os.path.exists(a.out)
    with open(a.out, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
    print("recorded:", row)


if __name__ == "__main__":
    main()
