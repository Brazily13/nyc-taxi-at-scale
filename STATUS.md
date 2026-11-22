# Project status

**Last updated:** 2026-11-22 05:12 · **Updated by:** Claude (with project lead)

> **Where we stopped exactly:** ⏳ **Full Spark rebuild running on all 278 monthly files (~2.02 billion rows)**, log `report/logs/finish_and_rebuild.log`. All downloads finished at 05:10 and every file passed the `PAR1` check (Yellow 93 + Green 93 + Uber/Lyft 92 months = 44 GB). The first rebuild crashed out of memory (older Uber/Lyft files are one 20M-row block, and Spark sorted each block before writing); fixed in `jobs/tlc_common.py` (stream rows to their month's folder, no sort) and `scripts/run_local_pipeline.sh` now stops with an error instead of reporting "done" on a failed step. **If anything stopped, run `scripts/finish_data_and_rebuild.sh` again** (safe to re-run). When it finishes: check `report/validation_local.txt` (expect raw_counts PASS for 278 months), restart `scripts/dev.sh`, check Uber/Lyft through COVID on the dashboard, commit `data/results/`. Meanwhile done: QA + security review ([report](report/QA_SECURITY_REVIEW.md)), UI redesign, filter-aware KPIs, "no data" notices, self-hosted Plotly; 38 tests pass.

## Done ✅

| Area | What | Evidence |
|---|---|---|
| Plan | Requirements + 15-mark rubric mapping, architecture, report outline, demo script | [PROJECT_PLAN.md](PROJECT_PLAN.md) |
| Spark pipeline | `jobs/clean.py` (schema drift, nanosecond timestamps, per-row quality tags), `jobs/aggregate.py` (10 result tables), MapReduce comparison | `jobs/` |
| Tests | **38 passing**: Spark pipeline, API, and security regression tests (forged tokens, fuzzing every endpoint × filter, no schema exposure, prod emulator guard) | `.venv/bin/pytest -q` |
| CI speed | Test job back to ~1 min (switched `pip` → `uv`; pip's resolver took 7.5 min) | GitHub Actions |
| QA + security review | 8 QA bugs + 10 security findings fixed (account enumeration, vulnerable Starlette, over-broad deploy IAM, …); auth verified against a production-mode server | [report/QA_SECURITY_REVIEW.md](report/QA_SECURITY_REVIEW.md) |
| UI redesign | Split-screen login (animated NYC skyline, moving taxi, checker-cab band), sign-in/create toggle, show-password, spinners; dashboard: sticky header, filter chips, KPI count-up, balanced grids, no overflow at any width | `web/public/` |
| Real-data check | Jan 2024 (3.02M rows): Spark counts = Parquet metadata counts exactly; sanity checks pass | `report/raw_counts_local.csv` |
| API | FastAPI, CSV locally / BigQuery on GCP, Firebase token required (401 without) | `api/` |
| Web app | Login + 7 dashboard tabs; KPIs and chart titles follow the year + service filters; works locally with the Firebase Auth emulator | `web/public/`, `scripts/dev.sh` |
| Load test | Local, 50 users × 1 min: 2,436 requests, 0 failures, p95 13 ms | `report/loadtest/` |
| IaC | Terraform for all GCP resources (KMS, GCS, BigQuery, VPC, IAM, WIF, Cloud Run, Firebase, monitoring, alerts, budget); `terraform validate` passes | `infra/terraform/` |
| CI/CD | `ci.yml` green on GitHub; `deploy.yml` + `pipeline.yml` ready (skip until GCP vars exist) | GitHub Actions |
| GitHub | Repo [Brazily13/nyc-taxi-at-scale](https://github.com/Brazily13/nyc-taxi-at-scale) (**private**); `gh` CLI installed and logged in | `gh repo view` |
| Full local run | 1,026,191,174 rows from 219 monthly files processed in **474 s** on a laptop (clean 338 s, aggregate 136 s); 978,888,410 valid (4.61% rejected); validation 7 pass / 0 fail / 1 warning (green-taxi months with >5% rejects, to explain in the report) | `report/validation_local.txt`, `data/results/` |
| Data | **All of it:** Yellow + Green 2019-01 → 2026-09 (93 months each) + Uber/Lyft 2019-02 → 2026-09 (92 months; NYC publishes them from Feb 2019) = 278 files, 44 GB, every file checked complete; Oct–Dec 2026 not published yet | `data/raw/` (not in git) |

## In progress ⏳

- Full Spark rebuild on all 278 files (`scripts/finish_data_and_rebuild.sh`, log `report/logs/finish_and_rebuild.log`)

## Not committed yet 📝

- Nothing: everything is pushed to `main` (see `git log`).

## Headline findings (for the report and demo)

- **COVID:** yellow-taxi trips in April 2020 were **96.9% below** April 2019; yearly yellow trips fell from 82.2M (2019) to 23.8M (2020) and had only recovered to 43.7M by 2025.
- **Market share 2025:** Uber 60.6%, Lyft 23.4%, Yellow taxi 15.8%, Green taxi 0.2%.
- **Tips:** yellow credit-card tips average **25.3%** of the fare; cash tips are not recorded (≈0%).
- **Congestion pricing (from 5 Jan 2025):** average speed of trips inside Manhattan, Jan–Jun 2024 → 2025: yellow 9.43 → 9.50 mph (+0.8%), Uber/Lyft 10.04 → 10.08 mph (+0.4%). Only a small change *at borough level*. Honest caveat for the report: the charge zone is Manhattan below 60th St, and our metric covers all of Manhattan.
- **Busiest yellow pickup zones:** Upper East Side South (237), Midtown Center (161), Upper East Side North (236), JFK (132).

## QA checklist

Done by Claude on 2026-11-22 (details in [report/QA_SECURITY_REVIEW.md](report/QA_SECURITY_REVIEW.md)). Teammates should still do a quick pass on their own machine:

- [x] Fresh clone → README §1 → tests pass
- [x] Login errors, sign-up, sign-out
- [x] Every tab × year × service combination
- [x] Phone and medium widths
- [x] `curl -i localhost:8000/api/meta` → 401
- [x] Load test runs
- [ ] Teammate 2 (security owner): read the QA/security report and re-run the 401 checks yourself
- [ ] Teammate 3 (scaling owner): run `scripts/loadtest.sh` yourself and look at the HTML report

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
| 2026-11-22 02:05 | QA pass: fresh clone, login flows, all tabs/years/filters, phone layout; found fare-per-mile outliers (fixed: ratio of sums), chart overflow, cramped header |
| 2026-11-22 02:15 | UI redesign: new login page (NYC night theme, checker-cab band, animated taxi) and dashboard layout |
| 2026-11-22 02:20 | User report "all years show the same data": KPIs were all-time totals. Fixed with `/api/summary`; year shaded on timelines; titles show scope |
| 2026-11-22 02:30 | Security review: 10 findings fixed (account enumeration, Starlette CVEs, deploy IAM, WIF main-only, SRI, …); 8 new security tests |
| 2026-11-22 02:35 | User spotted Uber/Lyft empty during COVID: data scope was 2024+ only. Started download of 2019-02 → 2023-12; app now says "no data for … (available …)"; Plotly self-hosted (SRI attempt blocked a truncated hash, which confirmed enforcement) |
| 2026-11-22 02:50 | CI install switched to uv (8.5 min → ~1 min); Uber/Lyft download parallelised (1.5 → 2.3 MB/s); data limitation noted: NYC publishes Uber/Lyft (HVFHV) records only from Feb 2019 |
| 2026-11-22 02:53 | Audit of all background tasks: every failed one was already re-run or replaced, except the auto-rebuild waiter, which would have waited forever (its own command line matched its process search). Replaced by `scripts/finish_data_and_rebuild.sh` (retries failed downloads, verifies files, rebuilds) |
| 2026-11-22 03:00 | Connection improved: 2.3 → 3.4 MB/s. Added 2 more streams (2020, 2022), but the total stayed at 3.4 MB/s (the connection is the limit). ETA about 05:00 |
| 2026-11-22 05:10 | All 278 files downloaded and verified (44 GB). First rebuild crashed out of memory after 30 s: older Uber/Lyft files are a single 20M-row block and Spark sorted each one before writing. The pipeline script hid the failure (printed "done", exit 0) |
| 2026-11-22 05:12 | Fixed: Spark streams each file straight to its month folder (no sort; also applies on Dataproc); pipeline script now stops with an error on a failed step. Rebuild re-run |
