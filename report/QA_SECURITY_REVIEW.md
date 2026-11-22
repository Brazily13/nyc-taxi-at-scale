# QA and security review

**Date:** 2026-11-22 · **Scope:** the whole repository (Spark jobs, API, web app, Terraform, CI/CD) running locally · **Result:** all QA checks pass; 11 security findings: 10 fixed, 1 accepted (S11, a developer-only tool), plus 5 accepted design decisions with reasons (§2.3). The full timeline of every issue (43, with found/fixed times) is in [REPORT.md §9](REPORT.md#9-testing-and-quality-assurance).

This document is evidence for the report's *Security* and *Testing* sections and for rubric item 3 ("authentication, encryption and least-privilege access in place **and shown**").

---

## 1. QA results

| Check | How | Result |
|---|---|---|
| Fresh clone works | `git clone` from GitHub → README §1 setup → `pytest` | ✅ 28/28 then; **38/38** now (security, summary and coverage tests added) |
| Login: sign out, wrong password, unknown email, short password, duplicate sign-up, invalid email | Browser automation on the login form | ✅ friendly messages, no crashes (see finding S1) |
| Every tab × every year × every service combination | Browser automation + API fuzz test | ✅ no errors; no chart overflows its card; page never scrolls sideways |
| No service selected | Untick all chips | ✅ "Select at least one service to see data." |
| Phone layout (375 px) and medium widths (~1000 px) | Viewport emulation | ✅ after fixes Q2–Q3 |
| Filters visibly change the numbers | Compare KPIs for 2019 / 2020 / 2024 / Green only | ✅ after fix Q4 (see table below) |
| Load test | `scripts/loadtest.sh` (50 users, 1 min) | ✅ 2,436 requests, 0 failures, p95 13 ms |
| Full data pipeline | **2,023,634,064 rows, 278 files** (all of 2019-01 → 2026-09) in 13 min on a laptop | ✅ 7 validation checks pass, 0 fail (row counts match the source files for every month) |

KPI check after fixes Q4 + Q9 (Overview, values from the live page, all data):

| Filter | Trips | Valid | Rejected | Avg fare | Revenue |
|---|---|---|---|---|---|
| 2019, all services | 325.5M | 314.2M | 3.47% | $15.13 | $6.09B |
| 2020, all services | 169.7M | 164.1M | 3.30% | $16.04 | $3.30B |
| 2024, all services | 281.3M | 269.2M | 4.31% | $23.59 | $8.07B |
| 2020, Uber / Lyft only | 143.3M | 138.6M | 3.27% | $16.65 | $2.84B |
| 2024, Green taxi only | 660,218 | 610,724 | 7.50% | $17.75 | $14.5M |

### QA bugs found and fixed

| # | Bug | Fix |
|---|---|---|
| Q1 | "Fare per mile" spiked past $400 for some boroughs: it averaged fare ÷ distance per trip, so very short trips exploded it | Use total fares ÷ total miles (`jobs/tlc_common.py`); results regenerated (now $2–14 per mile) |
| Q2 | Charts drawn in hidden tabs overflowed their cards (Plotly's default 700 px width) | Resize charts whenever a tab is shown |
| Q3 | At ~1000 px the header squeezed the tabs and cut off "Data quality"; the 5th KPI card sat alone on a row | Tabs move to their own row below 1180 px; balanced KPI grid (5 / 3+2 / 2+2+1) |
| Q4 | **"All years show the same data":** the Overview KPIs were all-time totals and the timelines span all years, so changing filters seemed to do nothing | New `/api/summary` endpoint: KPIs follow the year + service filters; the selected year is shaded on timelines; every chart title states its scope and total |
| Q5 | Market share showed taxis at 100% before 2024 (no Uber/Lyft data downloaded before 2024) | Share chart starts at the first month with data for every selected service |
| Q6 | Uber line nearly invisible in dark mode | New palette checked on light and dark backgrounds |
| Q7 | Browsers kept old JavaScript after an update | `Cache-Control: no-cache` on HTML/JS/CSS (local server + Firebase Hosting) |
| Q9 | **Uber/Lyft showed nothing for 2019–2023 (e.g. during COVID):** only 2024+ had been downloaded to save time on day 1 | ✅ Downloaded Uber/Lyft Feb 2019 → Dec 2023 (NYC publishes these from Feb 2019; 92 months, 39 GB) and rebuilt: 2020 now shows 143M Uber/Lyft trips and the April 2020 drop (−80%). The app also says "No data for …" when a service has no data in a year, and "Partial year: … Feb–Dec 2019 only" when it has only part of it |
| Q8 | One downloaded file was truncated by a dropped connection | Download script retries until the Parquet footer (`PAR1`) is present |
| Q10 | **Full rebuild ran out of memory** after adding 2019–2022 Uber/Lyft: those files are a single 20M-row block (one Spark task each), and Spark sorted each task's rows before writing. Worse, `run_local_pipeline.sh` printed "done" with exit 0, so the stale results looked current | Spark now streams each file straight to its month folder (each file is exactly one service + month, so no sort is needed; same results, verified on 2024 KPIs); the script now stops with an error when a step fails |
| Q11 | At ~670 px the last tab was half hidden with no hint the row scrolls; partial years (Uber/Lyft 2019, everything in 2026) looked complete | Compact tabs below 760 px (all 7 fit), fade on the right edge on phones; partial-year notice |
| Q12 | Cloud-day settings would have repeated Q9: `config.env.example` loaded Uber/Lyft for 2024+ only, and `infra/run_pipeline.sh` defaulted to 2019–2025 (no 2026) | Both now cover 2019–2026, same as the local run; README §1b updated |

---

## 2. Security review

### 2.1 Authentication: tested against a server in **production mode** (real signature checks, no emulator)

| Attack | Expected | Result |
|---|---|---|
| No token | 401 | ✅ 401 |
| Garbage token | 401 | ✅ 401 |
| Hand-forged unsigned token (`alg: none`) claiming to be another user | 401 | ✅ 401 |
| Token signed with an unknown key | 401 | ✅ 401 |
| Genuine token from the local emulator (wrong issuer for production) | 401 | ✅ 401 |
| Wrong scheme (`Basic …`) | 401 | ✅ 401 |
| `/api/health` without a token (uptime check) | 200 | ✅ 200 |

These are now automated in `tests/test_api_security.py`.

### 2.2 Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| S1 | Medium | **Account enumeration:** the login form said "No account with that email", so anyone could test which emails are registered | ✅ Fixed: one generic "Incorrect email or password." for every sign-in failure; sign-up conflicts don't confirm the account either |
| S2 | Medium | **Vulnerable dependency in the production image:** FastAPI 0.115.6 pulled Starlette 0.41.3 with 7 known advisories (PYSEC-2026-1941/1942/161/2280/2281/248/249) | ✅ Fixed: pinned to the versions the tests run on (FastAPI 0.165.0, Starlette 1.10.0, …); `pip-audit -r api/requirements.txt` reports **no known vulnerabilities** |
| S3 | Medium | **Emulator misconfiguration risk:** if `FIREBASE_AUTH_EMULATOR_HOST` were ever set in production, firebase-admin would stop verifying token signatures | ✅ Fixed: the API refuses to start when that variable is set with the production backend (regression test) |
| S4 | Medium | **Over-broad CI/CD permissions:** the deployer could deploy *any* Cloud Run service in the project, and *any* branch of the repo could obtain cloud credentials | ✅ Fixed: `run.developer` granted on the API service only; Workload Identity accepts only `refs/heads/main` of this repository |
| S5 | Low | Unknown `services=` values (e.g. `<script>`, `" OR 1=1`) caused HTTP 500 (no data leaked) | ✅ Fixed: allow-list validation → 422; fuzz test covers all endpoints × filters |
| S6 | Low | `/openapi.json` published the full API schema | ✅ Fixed: disabled (`/docs`, `/redoc`, `/openapi.json` → 404) |
| S7 | Low | `server: uvicorn` header advertised the stack | ✅ Fixed: `--no-server-header` (Docker + local) |
| S8 | Low | Third-party script (Plotly CDN) loaded without integrity check | ✅ Fixed: Plotly is now **self-hosted** (`web/public/vendor/`, from the npm registry with checksum verification) and `cdn.plot.ly` was removed from the CSP, so no third-party script host is trusted except Firebase's SDK. (A first attempt with an SRI hash correctly *blocked* a mismatching file, which confirmed the browser enforcement.) |
| S9 | Low | Values inserted into the page with `innerHTML` were not escaped (data comes from our own pipeline, but defence in depth) | ✅ Fixed: all such values HTML-escaped |
| S10 | Low | Local PySpark 3.5.3 had a known advisory (PYSEC-2026-3966); dev only, Dataproc uses its own Spark | ✅ Fixed: 3.5.8; full dev environment audit clean |
| S11 | Info | firebase-tools (deploy/emulator tool, **never served to users**) has 14 moderate advisories in transitive packages (`uuid`, `glob`, `minimatch`, `@opentelemetry/core`) | ⚠️ Accepted: upgraded 13.29 → 15.37 (latest; removed the critical + high ones); the remaining ones need upstream fixes and only affect the CI/developer machine |

### 2.3 Accepted design decisions (with reasons)

| Item | Why it's acceptable |
|---|---|
| Open sign-up (anyone can create an account) | The data is public; login exists to meter and protect the API, not to hide data. Could be limited to an email allow-list in `google_identity_platform_config` if needed. |
| Cloud Run allows unauthenticated *invocation* (`allUsers` → `run.invoker`) | Required for Firebase Hosting rewrites; **every data endpoint enforces the user's ID token in the app**. Cost/DoS exposure is capped by `max-instances = 10`. |
| No per-user rate limiting | Cloud Armor needs a load balancer (extra cost). Mitigated by max-instances, the "traffic spike" alert and the budget alert. |
| `style-src 'unsafe-inline'` in the CSP | Plotly injects inline styles; scripts remain strictly allow-listed (no `unsafe-inline` / `unsafe-eval` for scripts). |
| Bucket `force_destroy = true` | Student project: allows a clean `terraform destroy`. Would be `false` in production. |

### 2.4 Controls verified in place

- **Secrets:** full git history scanned for API keys, private keys, GitHub/Slack/OpenAI tokens and service-account JSON: **0 matches**. `config.env`, `*.tfvars` and `*.tfstate` are git-ignored; commits use the GitHub no-reply address.
- **Encryption in transit:** HTTPS only on Firebase Hosting and Cloud Run; HSTS (1 year); internal Google API calls are TLS.
- **Encryption at rest:** customer-managed Cloud KMS key (90-day rotation) on the bucket and the BigQuery dataset; only the GCS and BigQuery service agents may use it.
- **Least privilege:** three service accounts with resource-scoped roles (`sa-api` can read only the results dataset, with no bucket access at all); keyless CI (Workload Identity Federation, main branch only); no service-account keys exist anywhere.
- **Network:** bucket public access prevention enforced; Dataproc VMs have no public IPs (Private Google Access); SSH only through IAP; container runs as a non-root user.
- **Browser hardening:** CSP, `X-Frame-Options: DENY` + `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, strict referrer policy.
- **Errors:** unhandled exceptions return a generic `{"detail": "Internal error"}`; stack traces only go to the server log.

### 2.5 To verify on cloud day

1. `gcloud run deploy` and `firebase deploy` succeed with the **service-level** `run.developer` grant. If `gcloud` needs a project-level read permission, add `roles/run.viewer` at project level (read-only).
2. Run `tests/test_api_security.py`-style checks against the live URL: `curl -i https://<site>.web.app/api/meta` → 401.
3. Screenshot the IAM page, the KMS key on the bucket and dataset, and the 401 for the report.
