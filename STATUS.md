# Project status

**Last updated:** 2026-12-08 01:13 · **Updated by:** Claude (with project lead)

> **Where we stopped exactly:** ☁️ **Cloud day on AWS, plan B: the full pipeline ran in the cloud and the live dashboard shows its results.** CloudFront and Glue are still refused (AWS Support case sent 6 Dec). **Live:** https://2erexmbpld.execute-api.eu-north-1.amazonaws.com (Lambda serves the site and API; signed-in API calls all return 200). **Full cloud Spark run** on one m7i-flex.large (2 vCPU, 8 GB; the free plan allows only Free Tier types): all 2,023,634,064 rows in 1 h 51 min (download 6 min, clean 66 min, aggregate 30 min, upload 8 min), about $0.19 of EC2 time; the instance terminated itself. **Results match the laptop run** (8 of 10 tables identical, 3 values differ in the 4th decimal from summing in a different order); cloud validation 7 pass / 0 fail (`report/validation_cloud.txt`). **Cloud load test done:** 200 users × 4 min, 39,646 requests, 0 failures, p95 290 ms; Lambda scaled to 67 instances with 0 throttles; the traffic alarm fired and emailed. **Next:** screenshots (dashboard, CloudWatch, alarm email), AWS Pricing Calculator, fill the report's `[TODO cloud day]` markers. **Plan C chosen for a nicer address** (`https://nyc-taxi-at-scale.vercel.app`, name free on 8 Dec), switched on later: the project lead creates a Vercel account + token and stores it with `gh secret set VERCEL_TOKEN --env production`, then `scripts/enable_vercel.sh` does the rest (README §2). The project lead's live login is created by a command they run (password never handled by Claude); local logins are in `.dev-users`.

## Done ✅

| Area | What | Evidence |
|---|---|---|
| Plan | Requirements + 15-mark rubric mapping, architecture, report outline, demo script | [PROJECT_PLAN.md](PROJECT_PLAN.md) |
| Spark pipeline | `jobs/clean.py` (schema drift, nanosecond timestamps, per-row quality tags), `jobs/aggregate.py` (10 result tables), MapReduce comparison (ran 25 Nov, yellow 2023: identical outputs, 3,017 keys; MapReduce 35 s vs Spark 9 s) | `jobs/`, `report/mr_benchmarks.csv` |
| Tests | **55 passing**: Spark pipeline, API, and security regression tests (real RS256 Cognito tokens: forged, wrong key, expired, wrong audience/pool, access token; fuzzing every endpoint × filter; no schema exposure; production guard for local overrides; S3 and Athena backends; Lambda handler) | `.venv/bin/pytest -q` |
| CI speed | Test job back to ~1 min (switched `pip` → `uv`; pip's resolver took 7.5 min) | GitHub Actions |
| QA + security review | 12 QA bugs + 10 security findings fixed (account enumeration, vulnerable Starlette, over-broad deploy IAM, …); auth verified against a production-mode server | [report/QA_SECURITY_REVIEW.md](report/QA_SECURITY_REVIEW.md) |
| UI redesign | Split-screen login (animated NYC skyline, moving taxi, checker-cab band), sign-in/create toggle, show-password, spinners; dashboard: sticky header, filter chips, KPI count-up, balanced grids, no overflow at any width | `web/public/` |
| Real-data check | Jan 2024 (3.02M rows): Spark counts = Parquet metadata counts exactly; sanity checks pass | `report/raw_counts_local.csv` |
| API | FastAPI, CSV locally / result tables read from S3 on AWS (Athena optional), runs on Lambda via Mangum; Cognito ID token required (401 without), checked by API Gateway and again by the API | `api/` |
| Web app | Login (Amazon Cognito, email-code step for new accounts) + 7 dashboard tabs; KPIs and chart titles follow the year + service filters; works locally with a Cognito stand-in (moto) | `web/public/`, `scripts/dev.sh` |
| Report draft | All 12 sections rewritten for AWS (~11–12 pages); architecture diagram redrawn for AWS; 17 `[TODO cloud day]` markers for cloud evidence | [report/REPORT.md](report/REPORT.md) |
| Testing and QA report | Separate report: approach, 55 tests, validation (laptop and AWS), QA passes (local and live), cloud load test, security review, all 68 issues (13 from the move to AWS, 12 from cloud day; 2 open: CloudFront and Glue wait for AWS) with found/fixed times, cause, fix, verification and commit | [report/QA_REPORT.md](report/QA_REPORT.md) |
| Load test | **Cloud**, 200 users × 4 min: 39,646 requests, 0 failures, 165 req/s, median 130 ms, p95 290 ms; Lambda scaled 0 → 67 instances (59 cold starts, 0 throttles, 0 errors); traffic-spike alarm fired + emailed. Local, 50 users × 1 min: 2,436 requests, 0 failures, p95 13 ms | `report/loadtest/` (`cloud-20261207-cloudwatch.txt`) |
| IaC | Terraform for all AWS resources (KMS, S3, Glue jobs, Athena, Glue Data Catalog, Cognito, Lambda, API Gateway, CloudFront, IAM, CloudWatch dashboard + 5 alarms, SNS, EventBridge, Budgets); `terraform validate` passes. GCP version replaced on 25 Nov | `infra/terraform/` |
| CI/CD | `ci.yml` (tests, Terraform, Lambda package); `deploy.yml`, `pipeline.yml`, `ingest.yml` ready for AWS (they skip until the AWS variables exist) | GitHub Actions |
| GitHub | Repo [Brazily13/nyc-taxi-at-scale](https://github.com/Brazily13/nyc-taxi-at-scale) (**private**); `gh` CLI installed and logged in | `gh repo view` |
| Full local run | **2,023,634,064 rows from 278 monthly files** processed in **774 s** on a laptop (clean 558 s, aggregate 216 s); 1,937,758,087 valid (4.24% rejected); validation 7 pass / 0 fail / 1 warning (months with >5% rejects, mostly green taxi, to explain in the report); row counts match the source files for every month | `report/validation_local.txt`, `data/results/` |
| Full cloud run | **All 2,023,634,064 rows on AWS** (plan B: one m7i-flex.large, Spark local mode) in 6,665 s wall time incl. start-up (clean 3,953 s, aggregate 1,775 s), est. $0.188; same row counts as the source files for all 278 months; result tables match the laptop run; published as Athena tables and served by the live dashboard | `report/validation_cloud.txt`, `report/benchmarks.csv`, `report/raw_counts_cloud.csv` |
| Data | **All of it:** Yellow + Green 2019-01 → 2026-09 (93 months each) + Uber/Lyft 2019-02 → 2026-09 (92 months; NYC publishes them from Feb 2019) = 278 files, 44 GB, every file checked complete; Oct–Dec 2026 not published yet | `data/raw/` (not in git) |

## In progress ⏳

- Nothing running.

## Not committed yet 📝

- Nothing: everything is pushed to `main` (see `git log`).

## Headline findings (for the report and demo)

- **COVID:** in April 2020 yellow-taxi trips were **96.9% below** April 2019, Uber/Lyft trips **80.0% below** (21.0M → 4.2M). Over the year, yellow trips fell 71% (82.2M → 23.8M) and had only recovered to 43.7M by 2025 (−47% vs 2019); Uber/Lyft bounced back much faster.
- **Taxis lost the market:** yellow taxis had **24.4%** of all trips in Feb–Dec 2019 and **15.8%** in 2025. Smaller apps disappeared: Juno's last month was Nov 2019, Via's Oct 2021.
- **Market share 2025:** Uber 60.6%, Lyft 23.4%, Yellow taxi 15.8%, Green taxi 0.2% (Feb–Dec 2019: Uber 52.0%, Yellow 24.4%, Lyft 16.5%, Via 3.3%, Juno 2.0%, Green 1.8%).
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
3. ✅ Report draft + separate QA report written. Still to do: team names + IDs, export both to PDF/Word
4. **Cloud day (AWS, README §2):** ✅ `aws login` → ✅ bootstrap → ✅ `terraform apply` (plan B) → ✅ CI key + GitHub secrets/variables → ✅ SNS email → ✅ Ingest → ✅ Pipeline → ✅ Deploy → ✅ live URL → ✅ cloud load test + alarm email → screenshots → AWS Pricing Calculator → fill the report's `[TODO cloud day]` markers. Switch to plan A when AWS verifies the account. Quotas already checked: Lambda 400 concurrent executions, Athena 20 concurrent queries
5. Report final + 2 timed demo rehearsals

## Before submission checklist

- [ ] Make the repo public (`gh repo edit --visibility public --accept-visibility-change-consequences`)
- [ ] Live URL works on demo day (open it a few minutes before to warm up Lambda)
- [ ] Delete the CI user's access key after the demo (`aws iam delete-access-key`)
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
| 2026-11-22 01:42 | Fixed `ingest/download_tlc.sh` (retries until the Parquet `PAR1` footer is present); checked all 219 files (only that one bad); re-downloaded it; full Spark run restarted |
| 2026-11-22 01:50 | Full run done: 1.03B rows in 474 s; all validation checks pass; findings recorded |
| 2026-11-22 01:51 | Dashboard fixes: Uber colour readable in dark mode; market share starts at first month with all services; front-end files always revalidated (no stale JS after deploys) |
| 2026-11-22 02:11 | QA pass: fresh clone, login flows, all tabs/years/filters, phone layout; found fare-per-mile outliers (fixed: ratio of sums), chart overflow, cramped header |
| 2026-11-22 02:15 | UI redesign: new login page (NYC night theme, checker-cab band, animated taxi) and dashboard layout |
| 2026-11-22 02:20 | User report "all years show the same data": KPIs were all-time totals. Fixed with `/api/summary`; year shaded on timelines; titles show scope |
| 2026-11-22 02:30 | Security review: 10 findings fixed (account enumeration, Starlette CVEs, deploy IAM, WIF main-only, SRI, …); 7 new security tests |
| 2026-11-22 02:35 | User spotted Uber/Lyft empty during COVID: data scope was 2024+ only. Started download of 2019-02 → 2023-12; app now says "no data for … (available …)"; Plotly self-hosted (SRI attempt blocked a truncated hash, which confirmed enforcement) |
| 2026-11-22 02:45 | CI install switched to uv (8.5 min → ~1 min); Uber/Lyft download parallelised (1.5 → 2.3 MB/s); data limitation noted: NYC publishes Uber/Lyft (HVFHV) records only from Feb 2019 |
| 2026-11-22 02:53 | Audit of all background tasks: every failed one was already re-run or replaced, except the auto-rebuild waiter, which would have waited forever (its own command line matched its process search). Replaced by `scripts/finish_data_and_rebuild.sh` (retries failed downloads, verifies files, rebuilds) |
| 2026-11-22 03:00 | Connection improved: 2.3 → 3.4 MB/s. Added 2 more streams (2020, 2022), but the total stayed at 3.4 MB/s (the connection is the limit). ETA about 05:00 |
| 2026-11-22 05:10 | All 278 files downloaded and verified (44 GB). First rebuild crashed out of memory after 30 s: older Uber/Lyft files are a single 20M-row block and Spark sorted each one before writing. The pipeline script hid the failure (printed "done", exit 0) |
| 2026-11-22 05:12 | Fixed: Spark streams each file straight to its month folder (no sort; also applies on Dataproc); pipeline script now stops with an error on a failed step. Rebuild re-run |
| 2026-11-22 05:25 | Rebuild done: 2,023,634,064 rows from 278 files in 774 s; validation 7 pass / 0 fail (raw row counts match for all 278 months). 2024 KPIs identical to the earlier run, so the write change didn't alter results |
| 2026-11-22 05:30 | Dashboard checked with all data: Uber/Lyft through COVID, share chart from Feb 2019; added "Partial year" notice (Uber/Lyft 2019, everything in 2026); tabs fit down to ~640 px and fade on phones; 38 tests pass. Login page now says 2B+ trips; plan's storage cost updated (105 GB: raw + curated) |
| 2026-11-22 05:29 | Cloud-day config fixed before it bit: `config.env.example` still loaded Uber/Lyft 2024+ only and `run_pipeline.sh` defaulted to 2019–2025; both now 2019–2026. Results, validation and docs committed |
| 2026-11-22 12:00 | Report draft started: architecture diagram (SVG) and sections 1–12; full issue timeline rebuilt from the build history |
| 2026-11-22 12:15 | Final audit while writing the QA section: load-test figures reverted to 2,436 requests / p95 13 ms (the CSV used at 12:03 was written ~1 s before the run ended; the HTML report is final); five wrong log times corrected; QA review counts fixed (10 fixed + 1 accepted; 38 tests); re-tested login messages, `/openapi.json` (404) and server header (gone); `hashicorp/setup-terraform` v3 → v4 (last Node 20 warning) |
| 2026-11-22 13:12 | QA moved out of the main report into its own [QA report](report/QA_REPORT.md); main report §9 is now a one-table summary, bringing it to ~9–10 pages |
| 2026-11-23 14:55 | Cloud day started. Checked the console after the free-trial sign-up: the new billing account is a *Free trial account* but has no payment method and no $300 credit, so the sign-up didn't finish. Next: add a card via the **Fix** button, then confirm the credit. (The local dev server left running since 05:25 on 22 Nov was stopped.) |
| 2026-11-23 14:57 | Card added on the billing account (shows as primary). Rechecked: status still *Needs attention*, payment-issue banner still shown, no welcome credit yet. Waiting for Google to update before deciding on support or another account |
| 2026-11-23 15:00 | Cause found: Google Payments emailed that the Google Cloud sign-up was **denied** by its fraud check. Adding a card doesn't undo that. Options written at the top: a teammate's trial, an existing billing account (pay as you go), or a support review |
| 2026-11-23 15:15 | Rechecked: Google removed the re-added card ("Set a primary payment method" again), status still *Needs attention*, no credit. Support request drafted for the project lead to send |
| 2026-11-23 15:20 | Card re-added a second time: it shows as primary again, but the account is still *Needs attention* with no credit (same as the first try, before Google removed it). The fraud denial still stands |
| 2026-11-23 15:40 | Sent Google's *GCP Account Suspension Inquiry* form (Google has no support email for this): explained the sign-up was ours and paid with a friend's card with his permission, plus the course and project details. Google: reply to valid inquiries within 48 h; confirmation email with a tracking number to follow |
| 2026-11-25 12:58 | Local app started for the project lead to look at the dashboard. Added a login for them in the Auth emulator (local only, not in the repo) and checked it: sign-in works, API answers 200 with the token and 401 without |
| 2026-11-25 14:00 | Local app stopped after the project lead's look (ports 8000, 9099 and 4000 free, no server processes left). The emulator login went with it |
| 2026-11-25 14:20 | **Moved the project to AWS** instead of waiting for Google. The AWS account is on the free plan ($100 credits; home Region eu-north-1; EMR and IAM OIDC providers blocked by AWS's rules), so: Spark → AWS Glue, GCS → S3, BigQuery → Athena, Cloud Run → Lambda + API Gateway, Firebase Hosting → S3 + CloudFront, Firebase Auth → Cognito, Cloud Monitoring → CloudWatch + SNS + EventBridge, keyless CI → one least-privilege IAM user key |
| 2026-11-25 14:28 | AWS code and Terraform committed (fd1d183): 48 tests pass, `terraform validate` passes, Lambda package builds (47 MB zip, 126 MB unzipped). Local app re-tested in the browser with a Cognito stand-in: sign-up with email code, sign-in, reload, Cloud tab, sign-out; local load test 143 requests, 0 failures. Local server stopped. README rewritten for AWS; report, QA report, security review, plan and diagram being rewritten |
| 2026-11-25 14:55 | GitHub CI green on the AWS code (tests, Terraform, Lambda package built on Linux and answering an API Gateway event). Checked the account's Service Quotas in eu-north-1: **Lambda 400 concurrent executions** (fits the 200-user load test), **Athena only 20 concurrent queries**. Because every new Lambda instance would start Athena queries under load, the API now reads the published result files straight from S3 (Athena stays for SQL validation). 51 tests pass |
| 2026-11-25 14:51 | Documents rewritten for AWS (report, QA report, security review, plan, diagram). A review of the AWS code found 4 more issues, all fixed (QA issues 53–56): API Gateway throttle raised 100 → 300 requests/s (a 200-user test sends ~165/s); the cloud load-test login now gets a random password per run and is deleted afterwards; the CI key goes in the `production` GitHub environment (main only) used by all three AWS workflows; the state bucket refuses plain HTTP. Local Spark-vs-MapReduce comparison run: identical outputs. Card-owner details removed from the reports. 51 tests pass |
| 2026-12-06 17:16 | **Cloud day started.** `aws login` to the project account (CLI default profile switched from an expired session of another account). `infra/bootstrap_aws.sh`: state bucket + lock table. Terraform 1.9 can't read `aws login` sessions, so credentials are passed with `aws configure export-credentials`. Plan: 53 to add. Apply: 51 created; **CloudFront refused (account must be verified via AWS Support)** and **Glue jobs refused ("Account … is denied access")**. Probes: EC2 launches allowed (dry run), EC2 quota 8 vCPU; ECS, Amplify, SageMaker, Lambda, API Gateway, Cognito, Athena reachable |
| 2026-12-06 17:29 | Built **plan B** behind two Terraform switches (`spark_engine`, `enable_cdn`): EC2 Spark runner + launch template, Lambda serving the site, CI policy as a managed policy (inline user policies max 2,048 chars). Retried plan A twice after the user confirmed the account: CloudFront and Glue still refused. **Plan B applied** (all resources created; plan clean). GitHub `production` environment (main only) + repository variables set. Real prices from the AWS Price List API: m7i.large $0.1071/h, xlarge $0.2142/h, 2xlarge $0.4284/h; Glue Flex $0.29/DPU-h. 52 tests pass |
| 2026-12-06 17:58 | GitHub CI key created by the project lead and stored in the `production` environment. **Deploy**: Lambda + site live (first run failed only on the smoke test's HEAD request, fixed; later runs green); latency alarm email received during the first cold starts, back to OK 2 min later; Plotly deferred + gzip (4.5 MB → 1.3 MB). **Ingest**: 4 parallel runs, all 278 files (47.6 GB) in S3; cloud raw counts = local counts for all 278 months. Free plan refuses non-Free-Tier EC2 types → Spark instance m7i-flex.large (2 vCPU, 8 GB, $0.10175/h). EC2 test run (yellow 2024) succeeded and the instance terminated itself. Full pipeline started via the workflow (the CI user launched the instance: its permissions work). Plan C (Vercel front end, `vercel@66.5.0`) prepared |
| 2026-12-06 18:00 | Project lead saw *Could not load data (HTTP 503)* on the live dashboard: no result tables were published yet, and the API remembered a missing table for an hour. Fixed (eb10530): a missing table is remembered for 60 s only (new test, 54 pass; deploy green). Published the laptop run's results as the tables meanwhile, so the dashboard showed data straight away |
| 2026-12-06 19:53 | **Full cloud pipeline done** (GitHub run 47669832365, all steps green): one m7i-flex.large processed all 2,023,634,064 rows in 1 h 51 min (download 357 s, clean 3,953 s, aggregate 1,775 s, upload 462 s), est. $0.188, then terminated itself. Cloud results replaced the laptop ones in the live tables. Compared with the laptop run: 8 of 10 tables identical; `borough_stats` (1 value) and `zone_pickups` (2 values) differ by 0.0001 (summing in a different order). Validation on the cloud results: 7 pass / 0 fail / 1 warning (same >5% reject months as locally). Live API log since 16:00 UTC: every signed-in request 200, no 503s. The 2-vCPU Free Tier instance is ~8.6× slower than the laptop (774 s): the free plan's instance limit, not Spark, sets the speed (report point for scaling) |
| 2026-12-07 00:37 | **Cloud load test** (approved by the project lead): `scripts/loadtest.sh <live URL> 200 4` from the laptop. 39,646 requests, **0 failures**, 165 req/s, median 130 ms, p95 290 ms, max 9.4 s (first requests on new instances). CloudWatch: Lambda scaled to **67 concurrent instances** (limit 400), 59 cold starts (init avg 2.5 s), 0 throttles, 0 errors, 0 API 5xx; peak 10,800 requests/min. **`nyc-taxi-traffic-spike` alarm fired** (> 600 requests/min) and emailed through SNS; the p95 latency alarm (1.5 s) stayed OK. The temporary Cognito account was deleted (checked) |
| 2026-12-08 00:47 | Project lead's open dashboard showed *Refresh Token has expired* with empty charts. Cause: Cognito refresh tokens last 1 day (our setting) and the page showed Cognito's raw error instead of ending the session. Fixed (b1efc2a): a refused refresh (or a 401 from the API) signs out and the sign-in page says *Your session expired. Please sign in again.*; parallel table requests share one refresh; API error answers are sent `Cache-Control: no-store` (a 401/503 was cacheable for 60 s). Tested locally: expired refresh token, working refresh (one call to Cognito, dashboard loads), rejected token; 55 tests pass. Deployed; checked on the live site with a fake expired session: sign-in page with the message, against real Cognito |
| 2026-12-08 01:00 | While updating the QA report, found the Cloud tab charting the one-year test run as the full pipeline ("2 vCPU: 95 s, $0.007"; it took the median per vCPU count, and both plan B runs are 2 vCPU) and still saying "AWS Glue". Fixed (d469897): charts use only runs over every year and service, labelled by machine; table lists all runs; texts say "Spark on AWS"; tested locally, deployed 00:55. **QA report updated for cloud day:** issues 57–68 (CloudFront/Glue refused, `aws login` vs Terraform, Terraform types, IAM policy size, smoke test HEAD, slow first load, Free Tier types, live 503, expired session, cached errors, Cloud tab), cloud validation and load test, still-open list. README: the `export-credentials` step. Three log times above corrected to their commit times (they had been written a few minutes ahead) |
| 2026-12-08 01:13 | **Plan C (Vercel address) made ready** for when the project lead switches it on: Deploy step hardened (Node 22; creates the project only if missing via `project create`, the CLI's current name; deploys from a folder outside the Git checkout so Vercel never connects the repo; fails clearly without the token), smoke test now always runs on `https://<project>.vercel.app` (or `VERCEL_URL`) and checks config.json, 401 with and without a forged token, CSP/HSTS/frame headers. `vercel.json`: Cache-Control rules no longer overlap and `/api/*` keeps the API's own caching; valid against Vercel's schema. New `scripts/enable_vercel.sh` (checks the token is stored, sets the variable, runs Deploy, waits; tested: stops safely without the token, changes nothing). CLI flags checked against `vercel@66.5.0` help; projects made with `project create` are not temporary. README steps and security review (accepted decision) updated |
