# Project status

**Last updated:** 2026-11-22 01:10 · **Updated by:** Claude (with project lead)

> **Where we stopped exactly:** all data downloaded (21 GB). The **full local Spark run is in progress** (`scripts/run_local_pipeline.sh 2019-2026 yellow,green,fhvhv`, restarted 2026-11-22 ~01:45 after re-downloading one truncated file; logs in `report/logs/local_clean.log` and `local_aggregate.log`). If it was interrupted, re-run that command. Next: check the dashboard with the full data, then commit `data/results/` + `report/validation_local.txt`.

## Done ✅

| Area | What | Evidence |
|---|---|---|
| Plan | Requirements + 15-mark rubric mapping, architecture, report outline, demo script | [PROJECT_PLAN.md](PROJECT_PLAN.md) |
| Spark pipeline | `jobs/clean.py` (schema drift, nanosecond timestamps, per-row quality tags), `jobs/aggregate.py` (10 result tables), MapReduce comparison | `jobs/` |
| Tests | 28 passing (Spark pipeline + API: auth, numbers, security headers, input validation) | `.venv/bin/pytest -q` |
| Real-data check | Jan 2024 (3.02M rows): Spark counts = Parquet metadata counts exactly; sanity checks pass | `report/raw_counts_local.csv` |
| API | FastAPI, CSV locally / BigQuery on GCP, Firebase token required (401 without) | `api/` |
| Web app | Login + 7 dashboard tabs, works locally with the Firebase Auth emulator | `web/public/`, `scripts/dev.sh` |
| Load test | Local, 50 users × 1 min: 2,436 requests, 0 failures, p95 13 ms | `report/loadtest/` |
| IaC | Terraform for all GCP resources (KMS, GCS, BigQuery, VPC, IAM, WIF, Cloud Run, Firebase, monitoring, alerts, budget); `terraform validate` passes | `infra/terraform/` |
| CI/CD | `ci.yml` green on GitHub; `deploy.yml` + `pipeline.yml` ready (skip until GCP vars exist) | GitHub Actions |
| GitHub | Repo [Brazily13/nyc-taxi-at-scale](https://github.com/Brazily13/nyc-taxi-at-scale) (**private**); `gh` CLI installed and logged in | `gh repo view` |
| Data | Yellow + Green 2019-01 → 2026-09 (93 months each) + Uber/Lyft 2024-01 → 2026-09 (33 months), 21 GB; Oct–Dec 2026 not published yet | `data/raw/` (not in git) |

## In progress ⏳

- Full local Spark pipeline on all years (started ~01:20)

## Not committed yet 📝

- Nothing: everything is pushed (latest commit `f12a8f9`: STATUS.md + plan checklists + GitHub Actions version bump).

## Next steps (in order)

1. **Full local pipeline:** `scripts/run_local_pipeline.sh` → `data/results/*.csv` + `report/validation_local.txt`
2. Check the dashboard with the full data (all 7 tabs; COVID drop and congestion-pricing charts)
3. Commit + push; confirm CI green
4. **QA (teammates):** run the app locally, try every tab and filter, try logging in with wrong passwords, report bugs
5. Report draft: sections 1–5 (problem, architecture diagram, service/deployment model, pipeline + validation, security)
6. **Cloud day:** create GCP account → bootstrap → `terraform apply` → upload data → run pipeline workflow → deploy workflow → live URL → cloud load test + alert email → screenshots → Pricing Calculator
7. Report final + 2 timed demo rehearsals

## Before submission checklist

- [ ] Make the repo public (`gh repo edit --visibility public --accept-visibility-change-consequences`)
- [ ] Live URL works on demo day (`api_min_instances = 1`)
- [ ] Report has cover page with team names and IDs
- [ ] Each member rehearsed their part (see PROJECT_PLAN §11)

## Log

| When | What happened |
|---|---|
| 2026-11-21 | Plan v1 (AWS) → switched to GCP free trial → plan v3 built around the course rubric |
| 2026-11-21 | Spark jobs + tests written; real Jan 2024 data validated |
| 2026-11-21 | API, web app, Terraform, GitHub Actions, load test written; app verified locally in browser |
| 2026-11-22 | GitHub repo created and pushed; first CI run green; `gh` installed |
| 2026-11-22 | Yellow + Green data downloaded; Uber/Lyft download in progress |
| 2026-11-22 01:38 | All 219 monthly files downloaded (21 GB); first full Spark run failed in 3 s: `fhvhv_tripdata_2026-07.parquet` was truncated by a dropped connection |
| 2026-11-22 01:45 | Fixed `ingest/download_tlc.sh` (retries until the Parquet `PAR1` footer is present); checked all 219 files (only that one bad); re-downloaded it; full Spark run restarted |
