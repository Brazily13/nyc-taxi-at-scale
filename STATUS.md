# Project status

**Last updated:** 2026-11-22 02:00 · **Updated by:** Claude (with project lead)

> **Where we stopped exactly:** ✅ the full local run is done and validated (1,026,191,174 rows, 219 months, all checks pass). The dashboard shows the full data and everything is pushed. **Next: QA by teammates** (see the QA checklist below) and the report draft. Then cloud day.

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
| Full local run | 1,026,191,174 rows from 219 monthly files processed in **474 s** on a laptop (clean 338 s, aggregate 136 s); 978,888,410 valid (4.61% rejected); validation 7 pass / 0 fail / 1 warning (green-taxi months with >5% rejects, to explain in the report) | `report/validation_local.txt`, `data/results/` |
| Data | Yellow + Green 2019-01 → 2026-09 (93 months each) + Uber/Lyft 2024-01 → 2026-09 (33 months), 21 GB; Oct–Dec 2026 not published yet | `data/raw/` (not in git) |

## In progress ⏳

- Nothing running.

## Not committed yet 📝

- Nothing: everything is pushed to `main` (see `git log`).

## Headline findings (for the report and demo)

- **COVID:** yellow-taxi trips in April 2020 were **96.9% below** April 2019; yearly yellow trips fell from 82.2M (2019) to 23.8M (2020) and had only recovered to 43.7M by 2025.
- **Market share 2025:** Uber 60.6%, Lyft 23.4%, Yellow taxi 15.8%, Green taxi 0.2%.
- **Tips:** yellow credit-card tips average **25.3%** of the fare; cash tips are not recorded (≈0%).
- **Congestion pricing (from 5 Jan 2025):** average speed of trips inside Manhattan, Jan–Jun 2024 → 2025: yellow 9.43 → 9.50 mph (+0.8%), Uber/Lyft 10.04 → 10.08 mph (+0.4%). Only a small change *at borough level*. Honest caveat for the report: the charge zone is Manhattan below 60th St, and our metric covers all of Manhattan.
- **Busiest yellow pickup zones:** Upper East Side South (237), Midtown Center (161), Upper East Side North (236), JFK (132).

## QA checklist (teammates)

- [ ] Fresh clone → follow README §1 → tests pass, `scripts/dev.sh` works
- [ ] Create account, sign in, sign out; wrong password and short password show friendly errors
- [ ] Every tab, every year in the dropdown, every service checkbox combination (including none)
- [ ] Phone-width layout (browser dev tools)
- [ ] `curl -i localhost:8000/api/meta` returns 401
- [ ] `scripts/loadtest.sh` runs and produces the HTML report

## Next steps (in order)

1. Commit + push; confirm CI green ✅
2. **QA (teammates):** run the app locally, try every tab and filter, try logging in with wrong passwords, report bugs
3. Report draft: sections 1–5 (problem, architecture diagram, service/deployment model, pipeline + validation, security)
4. **Cloud day:** create GCP account → bootstrap → `terraform apply` → upload data → run pipeline workflow → deploy workflow → live URL → cloud load test + alert email → screenshots → Pricing Calculator
5. Report final + 2 timed demo rehearsals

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
| 2026-11-22 01:50 | Full run done: 1.03B rows in 474 s; all validation checks pass; findings recorded |
| 2026-11-22 02:00 | Dashboard fixes: Uber colour readable in dark mode; market share starts at first month with all services; front-end files always revalidated (no stale JS after deploys) |
