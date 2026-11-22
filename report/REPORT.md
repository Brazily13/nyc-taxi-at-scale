# NYC Taxi at Scale: big-data analytics on Google Cloud

**Cloud Computing, end-of-year project report**

| | |
|---|---|
| Team | [Member 1 name, student ID] (project lead) · [Member 2 name, student ID] · [Member 3 name, student ID] |
| Course / instructor | [course code] · [instructor] |
| Live app | [TODO cloud day: `https://<project>.web.app`] |
| Source code | https://github.com/Brazily13/nyc-taxi-at-scale |
| Date | [submission date] |

> **Draft status (22 Nov 2026).** Everything that runs locally is final, including all numbers in sections 4 and 9. Items marked **[TODO cloud day]** are filled in after deploying to Google Cloud: screenshots, the live URL, cloud load-test graphs and the Pricing Calculator export.

---

## 1. Problem statement and target users

New York City publishes a record of every taxi and ride-hailing trip: about **two billion trips since 2019**, released as monthly Parquet files. The data answers real questions, for example "How hard did COVID hit taxis compared with Uber?" or "Did congestion pricing speed up Manhattan?". In practice it is hard to use:

- **Size:** 278 monthly files and 45 GB compressed, too big for a spreadsheet or a single pandas process.
- **Messy schemas:** column names and types change between years, some files store timestamps in nanoseconds, and Uber/Lyft files use a different layout from taxi files.
- **Bad rows:** about 4% of trips have impossible values (negative fares, zero distance, six-hour trips, unknown zones). Analyses that don't remove them quietly give wrong answers.

**Our solution** is a cloud pipeline. Apache Spark on a managed cluster cleans and validates every row, aggregates the results into small tables, and a login-protected web dashboard presents them.

**Target users**

| User | What they get from the dashboard |
|---|---|
| City transport planners and policy analysts | Effect of congestion pricing, traffic speeds, demand by zone and hour |
| Taxi and rideshare drivers | Busiest zones and hours, fares and tips by payment type |
| Journalists, researchers, students | Trustworthy numbers with a documented data-quality report |

---

## 2. Architecture

![Architecture diagram](architecture.svg)

*Figure 1: Architecture. Everything inside the blue boundary is created by Terraform. Solid arrows carry requests or data; dashed arrows are control (deployments, monitoring) or encryption.*

**Data flow**

1. **Ingest:** `ingest/download_tlc.sh` copies the monthly Parquet files from the city's public site into the bucket's `raw/` folder. It runs in Cloud Shell, so the 45 GB never pass through a laptop. Every file is checked for a complete Parquet footer and re-downloaded if truncated (issue 13 in section 9).
2. **Process (big data):** a GitHub Actions workflow creates an **ephemeral Dataproc cluster** (1 main + 3 workers, 8 vCPU) inside a private subnet. It runs two PySpark jobs, then deletes the cluster:
   - `clean.py` reads all 278 files, maps each to one unified schema, tags every row with the first quality rule it fails, and writes partitioned Parquet to `curated/`.
   - `aggregate.py` computes 10 result tables from the valid rows and writes them to `results/`.
3. **Load:** the result tables are loaded into the BigQuery dataset `tlc`, and the validation checks run again.
4. **Serve:** the browser loads the static site from **Firebase Hosting** (a global CDN). The user signs in with **Firebase Auth** and receives a signed ID token. Calls to `/api/**` are forwarded to the **Cloud Run** FastAPI service, which verifies the token on every call and reads BigQuery through a read-only service account.
5. **Operate:** Cloud Monitoring collects metrics and logs from Cloud Run, Dataproc and BigQuery, shows them on a dashboard, and emails the team when an alert fires.

**Network.** Only two things are public, and both are HTTPS only: Firebase Hosting and the Cloud Run URL. The bucket has *public access prevention* enforced and the BigQuery dataset has no public access; both are reached only by service accounts. Dataproc VMs have **no public IP addresses** and reach Google APIs through *Private Google Access*; SSH is possible only through Identity-Aware Proxy.

**Cloud services used (9)**

| Service | Role | Category |
|---|---|---|
| Dataproc | Managed Spark cluster for the big-data processing | Compute (batch) |
| Cloud Storage | Data lake: `raw/` → `curated/` → `results/`, plus job code | Storage |
| BigQuery | Managed analytical database the API reads from | Managed database |
| Cloud Run | FastAPI back end, serverless and auto-scaling | Serverless compute |
| Firebase Hosting | Static front end on a global CDN with managed TLS | CDN |
| Firebase Auth / Identity Platform | Sign-up and sign-in, signed ID tokens | Security |
| Cloud Monitoring + Logging | Dashboard, alert policies, uptime check, logs | Monitoring |
| Artifact Registry | Container images for Cloud Run | DevOps |
| Cloud KMS | Customer-managed encryption key for the bucket and BigQuery | Security |

---

## 3. Service model and deployment model

### 3.1 Service model

| Component | Model | Why |
|---|---|---|
| Dataproc | **PaaS** | Google runs Hadoop and Spark; we only choose the cluster size. Running Spark on raw VMs (IaaS) would mean installing, configuring and patching Hadoop ourselves. A cluster starts in about 90 seconds, is billed per second and is deleted after each run. |
| Cloud Run | **Serverless container platform (FaaS-style)** | Dashboard traffic is spiky and often zero. Cloud Run scales to zero (no cost when idle) and adds instances automatically under load, which is exactly the scalability requirement. Unlike pure FaaS (Cloud Functions), it runs our own container, so the same image runs locally, in CI and in production. |
| BigQuery | **Serverless PaaS (database as a service)** | No database server to size or patch. Our result tables are small, so queries cost almost nothing, and SQL gives an independent way to re-check the Spark results. |
| Cloud Storage | **IaaS (storage)** | The cheapest durable storage for raw Parquet. Dataproc and BigQuery read it directly. |
| Firebase Auth, Firebase Hosting, Cloud Monitoring | **SaaS** | Authentication and monitoring are hard to build securely. Managed products are safer and free at our scale. |

**Why not IaaS for everything** (VMs with self-hosted Spark and PostgreSQL)? It would mean more operational work, machines that cost money while idle, and manual scaling. For a small team with a short deadline and a fixed budget, managed and serverless services give much more reliability per hour of effort.

### 3.2 Deployment model: public cloud

We use the **public cloud** (Google Cloud), single region `us-central1`.

- **No regulatory reason for anything else.** The data is public and contains no personal information, so a private or hybrid cloud would add cost without benefit.
- **The workload is bursty.** It needs a lot of compute for under an hour per data refresh, then almost nothing. Public cloud elasticity and per-second billing fit this; owned hardware would sit idle.
- **Cost.** The free-trial credit covers the whole project (section 10).
- **Region.** `us-central1` is one of the cheapest regions, and the data is about a US city.
- **Rejected options:** private cloud (no hardware and no need), hybrid (nothing on-premises to connect), multi-cloud (extra complexity with no benefit at this scale).

---

## 4. Big-data pipeline and results

### 4.1 Dataset

| Source | Months | Files |
|---|---|---|
| Yellow taxi | Jan 2019 → Sep 2026 | 93 |
| Green taxi | Jan 2019 → Sep 2026 | 93 |
| High-volume for-hire vehicles (Uber, Lyft, Via, Juno) | Feb 2019 → Sep 2026 (the city publishes these from Feb 2019) | 92 |
| **Total** | | **278 files, 45 GB, 2,023,634,064 trips** |

Oct–Dec 2026 were not yet published when we built the project. The dashboard labels partial years, for example "Uber / Lyft has data for Feb–Dec 2019 only".

### 4.2 Processing

**`clean.py` (job 1)** reads each monthly file on its own, because column types differ between years and reading them together fails. It maps every file to one unified schema:

- renames columns, ignoring case differences;
- converts nanosecond timestamps;
- derives the company (Uber, Lyft, Via, Juno) from the licence number;
- for Uber/Lyft, computes the passenger total as the sum of its parts.

It then adds derived columns (duration, speed, hour, weekday). Every row is kept, and each failing row is **tagged** with the first quality rule it breaks:

| Rule | Rejected rows | Share of all rows |
|---|---|---|
| Pickup or drop-off zone missing or not one of the 263 NYC zones | 69,662,081 | 3.44% |
| Duration under 1 minute or over 6 hours | 5,946,797 | 0.29% |
| Fare missing or negative | 5,503,600 | 0.27% |
| Distance missing, zero, or over 200 miles | 4,709,781 | 0.23% |
| Speed over 80 mph | 40,638 | <0.01% |
| Pickup date outside the file's month | 13,080 | <0.01% |
| Missing timestamp | 0 | 0% |
| **Total rejected** | **85,875,977** | **4.24%** |

Rejected rows by service: Uber/Lyft 4.10%, yellow taxi 4.91%, green taxi 5.37%. Because rejected rows are tagged rather than deleted, the pipeline can prove that no row was lost (section 4.3). The output is Parquet partitioned by service, year and month, so later jobs read only the months they need.

**`aggregate.py` (job 2)** computes 10 result tables from the valid rows:

| Table | Content |
|---|---|
| `monthly_trips` | Trips, revenue, average fare per service, company and month |
| `hour_dow` | Hour × weekday demand |
| `zone_pickups` | Pickups per zone |
| `zone_month_counts` | Pickups per zone and month |
| `borough_stats` | Borough statistics |
| `tip_by_payment` | Tips by payment type |
| `speed_by_hour` | Speed by borough and hour |
| `airport_trips` | Airport trips |
| `manhattan_trips` | Manhattan trips |
| `dq_summary` | The data-quality report |

**Spark vs MapReduce.** The same count is also implemented as a Hadoop Streaming MapReduce job (`jobs/mapreduce/`) and run on the same Dataproc cluster. The outputs must be identical, and we compare run times. [TODO cloud day: result table.]

**Local run (the full dataset on a laptop).** Spark ran in local mode on a 10-core laptop with 24 GB of RAM:

| Step | Time |
|---|---|
| `clean.py` | 558 s |
| `aggregate.py` | 216 s |
| **Total for 2,023,634,064 rows** | **13 minutes** |

[TODO cloud day: the same run on Dataproc with 4, 6 and 8 vCPU (`infra/scaling_experiment.sh`), with a speed-up and cost-per-run chart.]

### 4.3 Validation

`validation/check_results.py` runs after every pipeline run (locally and in `pipeline.yml`). The latest full run gives **7 passed, 0 failed, 1 warning**:

| Check | What it proves | Result |
|---|---|---|
| Row accounting | For each of the 278 months, total = valid + every rejection reason | ✅ 278 months |
| Independent raw counts | Spark's row count per month equals the row count stored in each Parquet file's metadata (read without Spark) | ✅ 2,023,634,064 = 2,023,634,064 |
| Consistency | Valid rows in the quality table = trips in the result tables | ✅ 1,937,758,087 |
| COVID drop | April 2020 yellow trips far below April 2019 | ✅ −96.9% |
| Rush hours | Weekday peak hour is in the evening rush | ✅ 18:00 |
| Airports | JFK (132) and LaGuardia (138) are in the top-15 yellow pickup zones | ✅ |
| Manhattan | Manhattan is the top pickup borough | ✅ |
| Reject rate (warning) | Months with more than 5% rejects, to explain in the report | ⚠️ mostly green taxi and yellow 2025. These are real data problems (unknown zones), not pipeline errors. |

A second engine re-checks the counts after loading (`validation/bigquery_checks.sql`). [TODO cloud day: output.] Re-running the pipeline produces byte-identical result files; this is tested in CI (`test_rerun_gives_identical_files`).

### 4.4 Findings (shown on the dashboard)

- **COVID:** in April 2020, yellow-taxi trips were **96.9% below** April 2019, and Uber/Lyft trips **80.0% below** (21.0M → 4.2M). Yellow trips fell 71% over the year (82.2M → 23.8M) and were still 47% below 2019 in 2025. Uber/Lyft recovered much faster.
- **Taxis lost the market:** yellow taxis had **24.4%** of all trips in Feb–Dec 2019 and **15.8%** in 2025. In 2025 Uber had 60.6% and Lyft 23.4%. Smaller apps disappeared: Juno's last month in the data is Nov 2019, Via's is Oct 2021.
- **Tips:** credit-card passengers tip about **25%** of the fare on yellow taxis. Cash tips are not recorded, so cash trips show about 0%.
- **Congestion pricing (from 5 Jan 2025):** average speed of trips inside Manhattan, Jan–Jun 2024 → Jan–Jun 2025:

  | Service | 2024 | 2025 | Change |
  |---|---|---|---|
  | Yellow | 9.43 mph | 9.50 mph | +0.8% |
  | Uber/Lyft | 10.04 mph | 10.08 mph | +0.4% |

  This is only a small change *at borough level*. The charge zone is Manhattan below 60th Street, so a zone-level analysis would be the next step.
- **Busiest yellow pickup zones:** Upper East Side South, Midtown Center, Upper East Side North and JFK Airport.

---

## 5. Security

| Requirement | Implementation | Evidence |
|---|---|---|
| **Authentication** | Firebase Auth (email and password). The browser gets a signed ID token. FastAPI verifies the signature, issuer and expiry on **every** `/api/*` call; only `/api/health` (used by the uptime check) is public. | Automated tests: no token, garbage token, forged unsigned token (`alg: none`), token signed with an unknown key, emulator token, `Basic` auth → all **401**. [TODO cloud day: `curl -i https://<site>/api/meta` → 401 screenshot] |
| **Encryption in transit** | HTTPS only on Firebase Hosting and Cloud Run (managed certificates), HSTS for one year, and TLS on all internal Google API calls. | [TODO cloud day: certificate details; `curl -I http://…` redirect] |
| **Encryption at rest** | Google encrypts everything at rest by default (AES-256). We add our own **customer-managed key (CMEK)** in Cloud KMS for the bucket and the BigQuery dataset, rotated every 90 days. Only the Storage and BigQuery service agents may use the key. | [TODO cloud day: bucket and dataset pages showing the key] |
| **Least privilege** | Three service accounts with resource-scoped roles: `sa-dataproc` (our bucket and dataset only), `sa-api` (read the results dataset only, no bucket access at all), `sa-deployer` (deploy *this* Cloud Run service only). No service-account keys exist: GitHub Actions authenticates through Workload Identity Federation, and only from the `main` branch of our repository. | Terraform `iam.tf`; [TODO cloud day: IAM page screenshot; "denied" test: `sa-api` reading the bucket → 403] |
| **Hardening** | Content Security Policy (scripts only from our site and Firebase), `X-Frame-Options: DENY`, `nosniff`, strict referrer policy, no API schema published, no server banner, generic error messages, container runs as a non-root user. Login errors never reveal whether an email is registered. | Automated tests (section 9.2) |

A full **security review** found 11 issues. All were fixed except 3 accepted low-risk items, each with a stated reason (section 9.5 and `report/QA_SECURITY_REVIEW.md`).

---

## 6. Scalability

**Web tier.** The Cloud Run API scales automatically: 0 instances when idle (no cost), up to 10 under load, with up to 20 concurrent requests per instance (1 vCPU, 512 MiB each). On demo day we keep one warm instance so there is no cold start.

**Load test.** `scripts/loadtest.sh` runs Locust: it signs in test users and calls the main API endpoints. The local baseline (50 users for 1 minute, 21 Nov 23:59) gave:

| Measure | Result |
|---|---|
| Requests | 2,436 |
| Failures | 0 |
| Throughput | 41.5 requests/s |
| 95th percentile response time | 13 ms |
| 99th percentile response time | 20 ms |

*Source: the Locust HTML report `report/loadtest/loadtest-20261121-235952.html`. The `_stats.csv` next to it was written about a second before the end of the run and shows slightly lower totals (issue 42).*

[TODO cloud day: ramp to 200 users against the live URL; Cloud Monitoring chart of instance count rising with load while p95 latency stays low; Locust report.]

**Batch tier.** Dataproc clusters are sized per run. The scaling experiment runs the same job on 4, 6 and 8 vCPU (the free-trial maximum) and reports speed-up and cost per run. [TODO cloud day: chart.] Spark scales with the number of input splits; Issue 39 in section 9 describes how the file layout of the 2019–2022 Uber/Lyft files limited parallelism and memory.

---

## 7. Monitoring and alerting

All monitoring is defined in Terraform (`infra/terraform/monitoring.tf`):

- **Dashboard "NYC Taxi: Operations":** Cloud Run requests per second split by response class (2xx/4xx/5xx), p95 latency, container instance count (auto-scaling), CPU and memory use; failed Dataproc jobs; open alerts.
- **Uptime check:** "Dashboard API health" calls `/api/health` from several regions.
- **Alert policies**, all emailed to the team:

| Alert | Condition |
|---|---|
| Traffic spike on dashboard API | Request rate above the threshold. This one fires during the load test, which is how we demonstrate a working alert. |
| High API latency | p95 above 1.5 s for 2 minutes |
| API server errors | 5xx above 0.1/s for 2 minutes |
| Dashboard is down | Uptime check failing |
| Spark pipeline job failed | Any failed Dataproc job |
| Budget | 50%, 90% and 100% of $20 |

- **Logs:** the API writes one structured JSON log line per request (path, status code, latency) to Cloud Logging. Stack traces go only to the logs, never to the user.

[TODO cloud day: dashboard screenshot during the load test; alert email screenshot.]

---

## 8. Automation

Nothing is deployed by hand except a one-time bootstrap: create the project, link billing, create the Terraform state bucket (README).

- **Infrastructure as code:** Terraform (44 resources) creates the APIs, KMS key, bucket, BigQuery dataset, network, service accounts and IAM, Workload Identity Federation, Artifact Registry, Cloud Run, Firebase and Identity Platform, the monitoring dashboard, alerts, uptime check and budget.
- **CI/CD with GitHub Actions:**

| Workflow | Trigger | Steps |
|---|---|---|
| `ci.yml` | Every push | 38 automated tests (Spark + API + security); `terraform fmt` and `validate`; builds the container image and checks it starts and answers `/api/health`. About 1 minute. |
| `deploy.yml` | Push to `main` | Keyless sign-in → `terraform apply` → build and push the image → deploy Cloud Run → deploy Firebase Hosting → smoke test (`/api/health` 200, unauthenticated API call 401) |
| `pipeline.yml` | Manual button | Upload job code → Dataproc workflow (create cluster → clean → aggregate → delete) → load BigQuery → validation checks |

[TODO cloud day: screenshot of a green deploy run.]

---

## 9. Testing and quality assurance

This section documents how we tested the system and **every problem we found, when we found it, and when and how it was fixed**. All dates are in 2026 and times are local (UTC+2). The build ran from the evening of 21 November to the morning of 22 November.

### 9.1 Approach

We tested in six layers. Every bug that could be reproduced in code also became an automated regression test.

| Layer | What it covers | Where | When it runs |
|---|---|---|---|
| 1. Automated tests (38) | Spark logic on small hand-built files; every API endpoint; authentication and attack cases | `tests/` | Every push (GitHub Actions `ci.yml`), and locally |
| 2. Data validation (7 checks + 1 warning) | The real output of every full pipeline run, against an independent count | `validation/` | After every pipeline run (local and Dataproc) |
| 3. Manual QA passes | Every tab × year × service filter, login flows, phone and desktop layouts, done with browser automation | this section | After each feature batch |
| 4. Security review | Forged tokens, dependency audit, IAM review, browser hardening, secret scan | `report/QA_SECURITY_REVIEW.md` | Once, plus regression tests |
| 5. Load test | Throughput, latency, error rate under concurrent users | `scripts/loadtest.sh` | Locally now; on Cloud Run on cloud day |
| 6. CI gate | Tests, Terraform `fmt`/`validate`, container build and start-up | `.github/workflows/ci.yml` | Every push; all 15 CI runs so far passed (the 5 Deploy runs were skipped by design until the cloud project exists) |

### 9.2 Automated tests

**38 tests, all passing** (about 22 s locally, about 1 minute in CI):

| File | Tests | What they check |
|---|---|---|
| `test_pipeline.py` | 14 | File-name parsing; year ranges; derived columns (including zero fare and zero duration); **every rejection reason is counted exactly once**; row accounting for every month; two months with different schemas load together; nanosecond timestamps, company names and Uber/Lyft totals; airports, tips, Manhattan and zone tables; zone-month counts add up to valid rows; **a re-run produces byte-identical files** |
| `test_api.py` | 11 | Health endpoint is public; every data endpoint needs a login; KPIs follow the year and service filters; monthly, zones, heatmap and quality endpoints; security headers present; bad input rejected; per-service coverage reported |
| `test_api_security.py` | 7 | Forged unsigned token (`alg: none`) rejected; token signed with the wrong key rejected; no API schema or docs published; unknown service names give 422, not 500; **every endpoint × every service combination × every year never errors** (fuzz test); API refuses to start in production with the auth emulator enabled; error responses don't leak internals |

### 9.3 Data validation results

See section 4.3. In short:

- the latest full run passes all 7 checks over **2,023,634,064 rows**;
- Spark's count matches the count stored in every source file, month by month;
- re-running the 2024 data after the memory fix (issue 39) gave **identical** results (281,300,386 trips in 2024; 660,218 green-taxi trips in 2024).

### 9.4 Manual QA passes

All done with browser automation on the running app (local server + Firebase Auth emulator):

| Check | Result |
|---|---|
| Fresh clone from GitHub → README setup → tests | ✅ passes (28/28 at the time; 38/38 now) |
| Sign-in flows: sign out, wrong password, unknown email, short password, duplicate sign-up, invalid email | ✅ clear messages, no crashes; the same message for wrong password and unknown email (issue 18); re-tested 22 Nov 12:12 |
| Every tab × every year × every service combination | ✅ no errors, no chart wider than its card, page never scrolls sideways |
| No service selected | ✅ "Select at least one service to see data." |
| Widths: 375 px (phone), ~670 px, ~1000 px, desktop | ✅ after issues 21 and 40 |
| Filters visibly change the numbers | ✅ after issue 30 (table below) |
| Years with no or partial data | ✅ "No data for …" and "Partial year: … Feb–Dec 2019 only" notices (issues 34 and 40) |
| Load test | ✅ 2,436 requests, 0 failures, p95 13 ms |

KPIs read from the live page with the full dataset, showing that the filters work:

| Filter | Trips | Valid | Rejected | Average fare | Revenue |
|---|---|---|---|---|---|
| 2019, all services | 325.5M | 314.2M | 3.47% | $15.13 | $6.09B |
| 2020, all services | 169.7M | 164.1M | 3.30% | $16.04 | $3.30B |
| 2020, Uber / Lyft only | 143.3M | 138.6M | 3.27% | $16.65 | $2.84B |
| 2024, all services | 281.3M | 269.2M | 4.31% | $23.59 | $8.07B |
| 2024, green taxi only | 660,218 | 610,724 | 7.50% | $17.75 | $14.5M |

### 9.5 Security review summary

| # | Severity | Finding | Status |
|---|---|---|---|
| S1 | Medium | Account enumeration: the login form said when an email wasn't registered | ✅ Fixed (one generic message) |
| S2 | Medium | The production image used Starlette 0.41.3, which has 7 published advisories | ✅ Fixed (FastAPI 0.165.0 / Starlette 1.10.0; `pip-audit` clean) |
| S3 | Medium | If the auth-emulator variable were ever set in production, token signatures would not be checked | ✅ Fixed (the API refuses to start; regression test) |
| S4 | Medium | The deploy account could deploy *any* Cloud Run service, and *any* branch could get cloud credentials | ✅ Fixed (role scoped to one service; `main` branch only) |
| S5 | Low | Unknown `services=` values caused HTTP 500 | ✅ Fixed (allow-list → 422; fuzz test) |
| S6 | Low | `/openapi.json` published the whole API schema | ✅ Fixed (disabled) |
| S7 | Low | `server: uvicorn` header revealed the stack | ✅ Fixed |
| S8 | Low | Third-party script (Plotly from a CDN) loaded without an integrity check | ✅ Fixed (self-hosted; CDN removed from the CSP) |
| S9 | Low | Values inserted into the page were not HTML-escaped | ✅ Fixed |
| S10 | Low | Local PySpark 3.5.3 had a published advisory (development only) | ✅ Fixed (3.5.8) |
| S11 | Info | firebase-tools (a developer tool, never served to users) has moderate advisories in its dependencies | ⚠️ Accepted (upgraded to the latest version; the rest need upstream fixes) |

Other accepted design decisions, with reasons, are in `report/QA_SECURITY_REVIEW.md` §2.3:

- open sign-up (the data is public);
- Cloud Run allows unauthenticated *invocation* (needed for the Hosting rewrite; the app checks the token);
- no per-user rate limit (Cloud Armor needs a paid load balancer; mitigated by the instance cap and alerts).

### 9.6 Issue log: everything that broke, and when it was fixed

We kept a timestamped log while building (`STATUS.md`, the git history and the build session's transcript). From it, this table lists **all 43 problems** we hit, in the order they were found, including the small ones. "Fixed" is the time the fix was verified, not when it was written.

| # | Found | Fixed | Area | What was broken | Found by |
|---|---|---|---|---|---|
| 1 | 21 Nov 23:21 | 21 Nov 23:21 | Data and Spark | Quality rules were built when the module loaded, before Spark had started | Our code review |
| 2 | 21 Nov 23:30 | 21 Nov 23:31 | Data and Spark | Test failure: pickup hour came out as 6 instead of 8 | Automated test |
| 3 | 21 Nov 23:31 | 21 Nov 23:33 | Data and Spark | Independent row counter crashed on the space in the folder name | Validation script |
| 4 | 21 Nov 23:33 | 21 Nov 23:33 | Data and Spark | Validation "failed" because green taxis reject 7.23% of rows | Validation script |
| 5 | 21 Nov 23:43 | 21 Nov 23:55 | Tooling | Python package install hung; the API could not start | Tool timeout |
| 6 | 21 Nov 23:47 | 22 Nov 00:01 | Tooling | Downloads and installs fought over the connection; pausing one download stopped its task | Our review |
| 7 | 21 Nov 23:49 | 21 Nov 23:51 | CI/CD and infra | Unfinished placeholder in the monitoring Terraform file | Our code review |
| 8 | 22 Nov 00:01 | 22 Nov 00:01 | Security | A command that looked for saved GitHub credentials was blocked | Safety system |
| 9 | 22 Nov 00:01 | 22 Nov 00:21 | CI/CD and infra | First push to GitHub failed (no sign-in, then missing permission) | Git error |
| 10 | 22 Nov 00:21 | 22 Nov 12:20 | CI/CD and infra | CI warned that three GitHub actions run on a retiring Node.js version | CI warnings |
| 11 | 22 Nov 01:07 | 22 Nov 01:07 | Documentation | Plan named the wrong load-test tool and the wrong number of alerts | Our review |
| 12 | 22 Nov 01:38 | 22 Nov 12:15 | Documentation | Progress log had wrong times (estimates and future times) | Our review, final audit |
| 13 | 22 Nov 01:38 | 22 Nov 01:50 | Data and Spark | First full Spark run failed after 3 s: a downloaded file was cut short | Spark error |
| 14 | 22 Nov 01:50 | 22 Nov 01:52 | Tooling | Spark's hidden checksum files were about to be committed | Our review |
| 15 | 22 Nov 01:50 | 22 Nov 01:51 | API and web UI | Market share showed taxis at 100% before 2024; Uber line invisible in dark mode | Our QA |
| 16 | 22 Nov 01:50 | 22 Nov 01:51 | Tooling | A restart command killed its own shell, so the tests after it never ran | Tool error |
| 17 | 22 Nov 01:51 | 22 Nov 01:51 | API and web UI | Browser kept the old JavaScript after a fix | Our QA |
| 18 | 22 Nov 02:11 | 22 Nov 02:14 | Security | Login revealed whether an email was registered (S1) | Our QA |
| 19 | 22 Nov 02:11 | 22 Nov 02:15 | API and web UI | Charts in hidden tabs overflowed their cards | Our QA |
| 20 | 22 Nov 02:11 | 22 Nov 02:16 | Data and Spark | "Fare per mile" over $400 for Newark airport | Our QA |
| 21 | 22 Nov 02:11 | 22 Nov 02:16 | API and web UI | At ~1000 px the "Data quality" tab was cut off and one KPI card sat alone | Our QA |
| 22 | 22 Nov 02:11 | 22 Nov 02:15 | API and web UI | Login page "looks really bad"; taxi checker pattern requested | **User** |
| 23 | 22 Nov 02:13 | 22 Nov 02:14 | Security | Values inserted into the page were not HTML-escaped (S9) | Security review |
| 24 | 22 Nov 02:14 | 22 Nov 02:14 | API and web UI | Dashboard opened from disk (`file://`) showed no login: "what do i do?" | **User** |
| 25 | 22 Nov 02:16 | 22 Nov 02:18 | Security | Malformed filter values caused HTTP 500 errors (S5) | Security review |
| 26 | 22 Nov 02:16 | 22 Nov 02:18 | Security | API schema was public, and a header revealed the server software (S6, S7) | Security review |
| 27 | 22 Nov 02:17 | 22 Nov 02:18 | Security | A test setting, if ever set in production, would switch off login checks (S3) | Security review |
| 28 | 22 Nov 02:19 | 22 Nov 02:19 | Security | Production image used a web-framework version with 7 published advisories (S2) | Audit tool |
| 29 | 22 Nov 02:19 | 22 Nov 02:25 | Security | Advisories in PySpark and in the deploy tool (S10, S11) | Audit tool |
| 30 | 22 Nov 02:23 | 22 Nov 02:27 | API and web UI | **"All the years show the same data"** | **User** |
| 31 | 22 Nov 02:27 | 22 Nov 02:27 | Security | Deploy account could deploy any service, from any branch (S4) | Security review |
| 32 | 22 Nov 02:27 | 22 Nov 02:27 | Tooling | Restarting the API also stopped the login emulator and erased the test account | Status check |
| 33 | 22 Nov 02:28 | 22 Nov 02:34 | Security | Charts stopped drawing: the browser blocked the chart library (S8) | Browser security check |
| 34 | 22 Nov 02:30 | 22 Nov 05:26 | Data and Spark | **Uber/Lyft showed 0 during COVID** | **User** |
| 35 | 22 Nov 02:43 | 22 Nov 02:45 | CI/CD and infra | CI test job slowed from about 1.5 to 8.5 minutes | Our review of CI timings |
| 36 | 22 Nov 02:45 | 22 Nov 05:10 | Tooling | Back-fill download would take about 5 hours | Our measurement |
| 37 | 22 Nov 02:52 | 22 Nov 02:53 | Tooling | Automatic rebuild would have waited forever | Our audit |
| 38 | 22 Nov 02:52 | 22 Nov 02:52 | Tooling | A combined import check of the load-test tool crashed | Our audit |
| 39 | 22 Nov 05:10 | 22 Nov 05:25 | Data and Spark | **Full rebuild ran out of memory, and the script still said "done"** | Our log review |
| 40 | 22 Nov 05:26 | 22 Nov 05:31 | API and web UI | Last tab clipped at ~670 px; partial years unlabelled; cloud settings would load Uber/Lyft 2024+ only | Our QA + config review |
| 41 | 22 Nov 05:28 | 22 Nov 05:29 | Documentation | Storage cost and "a billion trips" out of date after the dataset doubled | Our review |
| 42 | 22 Nov 12:01 | 22 Nov 12:15 | Documentation | Load-test figures briefly "corrected" to the wrong numbers while writing this report | Final audit |
| 43 | 22 Nov 12:01 | 22 Nov 12:15 | Documentation | The QA review document contradicted itself on finding and test counts | Final audit |

**By area:**

| Area | Issues |
|---|---|
| Data and Spark | 8 |
| API and web UI | 8 |
| Security | 10 |
| CI/CD and infrastructure | 4 |
| Tooling and local environment | 8 |
| Documentation | 5 |

**By who found it:**

| Found by | Issues |
|---|---|
| The user | 4 (issues 22, 24, 30, 34) |
| Automated checks: tests, validation, CI, audit tools, Spark and Git errors, browser and safety checks | 13 |
| Our own QA passes, reviews and audits | 26 |

**Fix time:** 30 of the 43 issues were fixed within 5 minutes of being found. The exceptions:

| Issue | What it needed | Took |
|---|---|---|
| 34 (Uber/Lyft back-fill) | Downloading 24 GB | About 3 hours |
| 36 (slow download) | Waiting on the internet connection | About 2.5 hours |
| 10 (CI warnings) | Partly fixed at 01:07; the last action was only noticed during the final audit | About 12 hours |
| 12 (wrong log times) | Recurred several times | About 10.5 hours |

### 9.7 Issue details

Each entry gives the symptom, the cause, the fix, how the fix was verified, and the commit that contains it. Exact error messages are quoted.

**Data and Spark**

- **1. Quality rules built too early.**
  - *Symptom:* noticed in a code review before the first test run. `jobs/tlc_common.py` built its Spark expressions for the quality rules when the module was imported. Spark expressions need a running Spark session, so any import before Spark started would crash.
  - *Fix:* the rules moved into a function, `quality_rules()`, which is called only when needed.
  - *Verified:* the first test run passed 14/14 (23:31). Commit `0542e94`.
- **2. Timestamp test failed by exactly two hours.**
  - *Symptom:* the first `pytest` run gave "1 failed, 13 passed". `test_derived_columns` expected pickup hour 8 and got 6 (`assert 6 == 8`).
  - *Cause:* the test built Python `datetime` objects. Spark converted them using the laptop's local time zone (UTC+2), although the pipeline itself runs in UTC.
  - *Real data affected?* No. Parquet timestamps are read without conversion; only the test fixture was wrong.
  - *Fix:* the test now builds timestamps from text inside Spark.
  - *Verified:* "14 passed in 8.33 s" at 23:31. Commit `0542e94`.
- **3. Independent row counter crashed.**
  - *Symptom:* `validation/raw_counts.py` reads row counts straight from each Parquet file's metadata, as a check that doesn't depend on Spark. It crashed with `ArrowInvalid: Cannot parse URI … syntax error at character ' '`.
  - *Cause:* the project folder is called "cloud project", and a space is not allowed in a `file://` URI.
  - *Fix:* local paths are opened through a local-file-system object instead of a URI.
  - *Verified:* for January 2024, the counter's 3,021,175 rows (56,551 green + 2,964,624 yellow) matched Spark exactly. Commit `0542e94`.
- **4. Reject-rate check "failed" on real data.**
  - *Symptom:* the first real-data validation reported `[FAIL] reject_rate`. Green taxis in January 2024 rejected 7.23% of rows, over our 5% limit.
  - *Cause:* not a pipeline bug. The rows really are bad: 1,909 with zero or impossible distance and 1,818 with impossible durations, out of 56,551.
  - *Fix:* this check became a **warning** that we explain in the report (section 4.3), because the pipeline is right to reject these rows.
  - *Verified:* 6 pass, 0 fail, 1 warning. Commit `0542e94`.
- **13. First full Spark run failed after 3 seconds.**
  - *Symptom:* all 219 files had downloaded, but Spark stopped with `[CANNOT_READ_FILE_FOOTER] … fhvhv_tripdata_2026-07.parquet`.
  - *Cause:* the internet connection had dropped mid-download. The download script accepted any HTTP 200 response, so it kept a file that was cut short.
  - *Fix:* `ingest/download_tlc.sh` now checks that each file ends with the Parquet "PAR1" footer and retries up to 4 times. Only HTTP 403/404 count as "not published yet".
  - *Verified:*
    - a scan of all 219 files found only that one bad file, which was re-downloaded (496 MB);
    - the full run then processed 1,026,191,174 rows in 474 s, and every check passed (01:50);
    - the retry logic later caught 3 more cut-short downloads by itself.
  - Commit `d8a9598`.
- **20. "Fare per mile" over $400.**
  - *Symptom:* the Money tab showed more than $400 per mile for Newark airport.
  - *Cause:* we averaged fare ÷ distance trip by trip, so a few very short trips with normal fares blew up the average.
  - *Fix:* total fares ÷ total miles. Results regenerated in 118 s.
  - *Verified:* 2025 values are now $2.19 (green taxi, Staten Island) to $13.50 (Uber/Lyft, Newark). Commit `0a82750`.
- **34. Uber/Lyft showed zero during COVID (user report).**
  - *Report:* the user wrote: "check the data for uber during covid because it shows 0 everywhere and uber was working normally at that time", then "should we not have data for uber starting from our time range?".
  - *Cause:* to save time on day 1, only 2024–2026 Uber/Lyft data had been downloaded. The dashboard then showed a silent zero for earlier years.
  - *Fix, two parts:*
    1. 02:33: the dashboard now says "No data for Uber / Lyft in 2020 (available …)" instead of showing zero.
    2. We downloaded the missing 59 months (Feb 2019 → Dec 2023, 24 GB) and rebuilt everything (05:26). Jan 2019 does not exist: the city publishes these records only from Feb 2019.
  - *Verified:*
    - 2020 now shows 143.3M Uber/Lyft trips;
    - April 2020 is 80.0% below April 2019 (20,974,856 → 4,192,203);
    - two companies that later shut down, Juno and Via, now appear.
  - Commits `0a82750`, `f594bf4`.
- **39. Full rebuild ran out of memory, and the script still said "done".**
  - *Symptom:* the first rebuild with all 278 files crashed 30 seconds into writing with `[UNABLE_TO_ACQUIRE_MEMORY] Unable to acquire 65536 bytes of memory, got 0`. The rebuild script **still printed "done" and exited with success**, so the old results looked current.
  - *Cause, two problems:*
    1. The 2019–2022 Uber/Lyft files are stored as a single block of 15–20 million rows each; the 2024 files use blocks of about 1 million rows. Spark gives one task to each block, and before writing, Spark 3.5 sorted every task's rows by service, year and month, which ran out of memory on a 20-million-row task.
    2. The script piped Spark's output through `grep … || true`, which turned any failure into success.
  - *Fix:*
    - Every input file belongs to exactly one service and month, so the sort is unnecessary. We turned it off (`spark.sql.optimizer.plannedWrite.enabled=false`, up to 4 concurrent writers), so each file streams straight to its folder. This also lowers memory use on Dataproc.
    - `scripts/run_local_pipeline.sh` now stops with an error if any step fails.
  - *Verified:*
    - 2,023,634,064 rows in 774 s, 7 checks pass, 0 fail;
    - the 2024 numbers are **identical** to the earlier run, so the change affected memory only, not results.
  - Commits `22589ca`, `f594bf4`.

**API and web UI**

- **15. Market share misleading; Uber line invisible.**
  - *Symptom:* before 2024 the share chart showed taxis at 100%, because no Uber/Lyft data had been loaded for those years. The Uber line (dark grey) almost disappeared in dark mode.
  - *Fix:* share is shown only for months that have data for every selected service, and Uber is now blue.
  - *Verified:* screenshot at 01:51. Commit `eefbd28`.
- **17. Browser kept old JavaScript.** After a fix, the browser still ran the cached `app.js`.
  - *Fix:* `Cache-Control: no-cache` for HTML, JavaScript and CSS, both locally and in `firebase.json`.
  - *Verified:* the header was present at 02:16. Commit `eefbd28`.
- **19. Charts overflowed their cards.** Charts drawn while their tab was hidden fell back to Plotly's default 700 px width.
  - *Fix:* each chart is resized whenever its tab is shown.
  - *Verified:* a script measured 0 overflow on all 7 tabs × 8 years, with no sideways scroll. Commit `0a82750`.
- **21. Cramped header at ~1000 px.** The tabs were squeezed and "Data quality" was cut off, and the fifth KPI card sat alone on its row.
  - *Fix:* below 1180 px the tabs move to their own row, and the KPI grid is balanced (5 / 3 + 2 / 2 + 2 + 1).
  - *Verified:* screenshots at 993 px and 375 px. Commit `0a82750`.
- **22. Login page redesign (user request).** The user wrote: "create a better looking page when logging in and fix the margins it looks really bad as is add styling and life into it", then "add the checkered pattern of the yellow taxi to the login page as well".
  - *Fix:* a split-screen login with an animated night skyline and a moving taxi, yellow-cab checker bands, a sign-in / create-account switch, a show-password button and loading spinners.
  - *Verified:* screenshots on desktop and phone. Commit `0a82750`.
- **24. Dashboard opened from disk.** The user's screenshot showed the page opened as `file:///…/web/public/index.html`, with the question "what do i do?".
  - *Cause:* a page opened from disk can't reach the API or the login service.
  - *Fix:* the page was opened at http://localhost:8000 instead, which is what README §1 says.
  - *Verified:* the page loaded and login worked (02:14).
- **30. "All the years show the same data" (user report).** The user wrote: "there's something wrong all the years show the same data and the same issue with uber/lyft green taxi and the yellow taxis".
  - *Cause:* the API already returned different data per filter, but the Overview's KPI cards were all-time totals (1.03B trips, 4.61% rejected, $27.69B), and the timeline charts always span 2019–2026. Changing the year therefore seemed to do nothing.
  - *Fix:*
    - a new `/api/summary` endpoint, so the KPIs follow the selected year and services;
    - the selected year is shaded on every timeline;
    - every chart title states its scope.
  - *Verified:*
    - new regression test `test_summary_follows_filters`;
    - in the browser, 2019 showed 90.9M trips, 2020 26.4M, 2024 281.3M, and green taxis in 2024 660,218. That was before issue 34 added the 2019–2023 Uber/Lyft data; current values are in section 9.4.
  - Commit `0a82750`.
- **40. Narrow screens, partial years and cloud settings.**
  - *Narrow screens:* at about 670 px the last tab was cut off by 16 px, with no sign that the row scrolls.
  - *Partial years:* years with only partial data looked complete (Uber/Lyft in 2019; everything in 2026).
  - *Cloud settings:* the cloud-day configuration example still downloaded Uber/Lyft for 2024+ only, which would have brought back issue 34 on the live site. `run_pipeline.sh` and `clean.py` also defaulted to 2019–2025, leaving out 2026.
  - *Fix:*
    - compact tabs below 760 px, and a fade at the right edge on phones;
    - a "Partial year: Uber / Lyft has data for Feb–Dec 2019 only" notice;
    - every default now covers 2019–2026.
  - *Verified:* all 7 tabs fit (632 px of tabs in 632 px of space); phone layout checked; CI green at 05:31. Commit `f594bf4`.

**Security** (cross-referenced to the S-numbers in section 9.5)

- **8. Credential lookup blocked.** While setting up GitHub, the assistant tried a command that would look for saved GitHub credentials in the laptop's keychain, and the safety system correctly blocked it.
  - *Outcome:* GitHub sign-in was left to the user, using a one-time code entered in their own browser. No credentials were ever read or stored by the project.
- **18. Account enumeration (S1).**
  - *Symptom:* the login form said "No account with that email. Use Create account.", and sign-up said "That email already has an account". Anyone could test which emails are registered.
  - *Fix:* every sign-in failure now says "Incorrect email or password.", and sign-up says "Could not create that account. Try signing in instead."
  - *Verified:* re-tested on 22 Nov at 12:12. An unknown email and a wrong password show the same message. An invalid email, empty fields and a short password each show a clear message, and none of them signs in. Commit `0a82750`.
- **23. Unescaped page content (S9).** Values were inserted into the page with `innerHTML` without escaping. The values come from our own pipeline, but escaping is basic defence in depth.
  - *Fix:* all inserted values pass through an `esc()` helper.
  - *Verified:* all tabs render. Commit `0a82750`.
- **25. Malformed filters gave HTTP 500 (S5).**
  - *Symptom:* while probing a production-mode server, `services=<script>` and `services=" OR 1=1` returned HTTP 500. No data leaked; the body was a generic "Internal error".
  - *Fix:* an allow-list (`yellow`, `green`, `fhvhv`) and a length limit; anything else gets HTTP 422.
  - *Verified:* a new fuzz test calls every endpoint × every service combination × every year. Commit `0a82750`.
- **26. API schema public; server software revealed (S6, S7).** `/openapi.json` returned the full API description to anyone, and every response carried `server: uvicorn`.
  - *Fix:* the schema and docs pages are switched off, and the server banner is removed (`--no-server-header`).
  - *Verified:* automated test, and re-tested on 22 Nov at 12:12: `/openapi.json` and `/docs` return 404, and there is no `server` header. Commit `0a82750`.
- **27. Test setting could disable login checks (S3).**
  - *Risk:* if the variable that points the API at the local login emulator were ever set in production, the login library would stop checking token signatures.
  - *Fix:* the API now refuses to start when that variable is set together with the production database.
  - *Verified:* regression test. Commit `0a82750`.
- **28. Vulnerable web framework in the production image (S2).**
  - *Symptom:* `pip-audit` showed that the production requirements pinned FastAPI 0.115.6, which pulls in Starlette 0.41.3, a version with 7 published advisories. The tests were already running on newer versions, so production and tests didn't match.
  - *Fix:* production is pinned to exactly the versions the tests use (FastAPI 0.165.0, Starlette 1.10.0).
  - *Verified:* `pip-audit` reports "No known vulnerabilities found". Commit `0a82750`.
- **29. Advisories in PySpark and the deploy tool (S10, S11).**
  - *Symptom:* the local PySpark 3.5.3 had a published advisory. `npm audit` of firebase-tools (used to deploy, never served to users) reported "20 vulnerabilities (14 moderate, 5 high, 1 critical)".
  - *Fix:* PySpark 3.5.8, and firebase-tools 13.29.1 → 15.37.0, which removed the critical and high ones. The 14 moderate ones need fixes from upstream and are **accepted**, because the tool only runs on developer and CI machines.
  - Commit `0a82750`.
- **31. Deploy permissions too broad (S4).** Our IAM review found two problems:
  - the GitHub deploy account could deploy *any* Cloud Run service in the project;
  - *any* branch of the repository could obtain cloud credentials.
  - *Fix:* the deploy role is granted on the API service only, and Workload Identity accepts only the `main` branch.
  - *Verified:* `terraform validate`. Testing against real Google Cloud is on the cloud-day checklist. Commit `0a82750`.
- **33. Chart library blocked by the browser (S8).**
  1. To pin the chart library to an exact copy, we added an integrity hash (Subresource Integrity), but computed it from a download our own tool had cut off at 3,025,460 of 4,558,696 bytes.
  2. The browser correctly refused the real file, and the charts stopped drawing. This proved the protection works.
  3. *Fix:* the library is now **self-hosted**, from the npm registry, which verifies checksums. The external CDN was removed from the Content Security Policy entirely.
  - *Verified:* the file is served complete (4,558,696 bytes), and all 7 tabs render. Commit `0a82750`.

**CI/CD and infrastructure**

- **7. Placeholder in monitoring code.** An unfinished placeholder was left in the dashboard definition in `monitoring.tf`.
  - *Fix:* replaced with the real dashboard before anything ran.
  - *Verified:* `terraform validate` passed at 23:51. Fixed before the first commit (`0542e94`).
- **9. First push to GitHub failed.**
  1. `git push` failed because there was no sign-in ("could not read Username … terminal prompts disabled").
  2. The terminal panel inside the coding app didn't accept typing, so the interactive login couldn't be completed there. The user said: "it not letting me write anything in the terminal opened in here".
  3. A second attempt through a pseudo-terminal hung.
  4. *Fix:* a non-interactive device-code login. The user entered the one-time code in Chrome ("open the github page on chrome and ill use the code over there").
  5. The next push was refused: the token lacked the `workflow` permission needed to upload GitHub Actions files. Fixed with a second code.
  - *Verified:* pushed at 00:19, first CI run green at 00:21.
- **10. Deprecated Node.js in GitHub Actions.**
  - *Symptom:* the first CI run warned that three actions run on Node.js 20, which GitHub is retiring.
  - *Fix:* at 01:07 we upgraded `checkout` (v5), `setup-python` (v6) and `setup-java` (v5). `setup-terraform` was missed and kept warning; the final audit for this report caught it, and it was upgraded to v4 at 12:20.
  - Commits `f12a8f9` and the commit containing this report.
- **35. CI slowed from 1.5 to 8.5 minutes.** The test job took 8 min 33 s, 456 s of it in `pip install`, while the tests themselves took 29 s.
  - *Cause:* pip's dependency resolver. It was slow after a commit that changed the requirements.
  - *Fix:* install with `uv` instead.
  - *Verified:* the next run's test job took 66 s, and all three jobs were green. Commit `6a02ea5`.

**Tooling and local environment**

- **5. Package install hung.** Installing the API's Python packages with `uv` hit the 300 s tool limit, and `fastapi` was still missing at 23:45, 23:46 and 23:49.
  - *Cause:* unclear. The process used no CPU, which points to a network stall while three data downloads shared the connection.
  - *Fix:* stopped and reinstalled with an explicit package list.
  - *Verified:* 28 tests passed at 23:55.
- **6. Downloads and installs competed for bandwidth.** The connection gave about 3 MB/s in total, so we paused the large Uber/Lyft download. The pause also ended the task that wrapped it (exit code 144).
  - *Fix:* the download was restarted at 00:01.
  - *Verified:* all 33 Uber/Lyft months for 2024–2026 had arrived by 01:38.
- **14. Spark checksum files.** Spark writes hidden `.crc` files next to its output, and they were about to be committed to Git.
  - *Fix:* deleted, and added to `.gitignore`. Commit `eefbd28`.
- **16. A restart command killed itself.** `pkill -f "scripts/dev.sh"` matched its own command line, so it killed the shell running it (exit 144), and the tests in the same command never ran.
  - *Fix:* re-ran the tests (28 passed). From 02:14 we used the `[s]cripts/dev.sh` pattern, which can't match itself.
- **32. Restarting the API wiped the test account.** `scripts/dev.sh` stops the login emulator together with the API, and the emulator keeps accounts in memory only.
  - *Fix:* always restart `dev.sh` as a whole, then recreate the test account with one REST call.
  - *Verified:* account recreated at 02:27.
- **36. Slow back-fill download.** The 59 missing Uber/Lyft months downloaded at 1.5 MB/s, so about 5 hours.
  - *Fix:* 3 and then 5 parallel downloads raised the speed to 2.3 and then 3.4 MB/s. Adding streams beyond that didn't help: 3.4 MB/s (27 Mbit/s) was the limit of the internet connection.
  - *Verified:* all 278 files were downloaded and checked by 05:10.
- **37. Automatic rebuild would never start.** Its wait loop used `pgrep -f "download_tlc.sh …"`, which matched its own command line, so it would have waited forever. This is the same mistake as issue 16. It was found when the user asked us to "make sure to rerun every failed background task".
  - *Fix:* replaced by `scripts/finish_data_and_rebuild.sh`, which waits correctly, retries missing months, checks every file and rebuilds. It is safe to re-run.
  - *Verified:* it ran unattended at 05:10. Commit `3c4e5bd`.
- **38. Load-test import check crashed.** A quick check that imported Locust after other network libraries crashed with `RecursionError`. Locust's networking layer must be loaded first.
  - *Fix:* none needed. The problem was in the check, not in our load test.
  - *Verified:* `locust --version` and the real load test both work.

**Documentation**

- **11. Plan out of date.** The plan named "k6" as the load-test tool (it is Locust) and listed 4 alert policies (Terraform defines 5, plus a budget alert).
  - *Fix:* corrected. Commit `f12a8f9`.
- **12. Wrong times in the progress log.** STATUS.md had three kinds of wrong times:
  - an estimated time recorded as fact ("run started 01:20", really 01:38);
  - times in the future (entries for 03:00–03:45 written at 02:34);
  - small slips (05:20 for 05:12).
  - *Fix:* corrected at 01:42, 02:47, 02:53 and 05:12. The final audit for this report found five more wrong rows and corrected them at 12:15.
- **41. Out-of-date figures after the dataset doubled.** The cost plan assumed 50 GB of storage (really 45 GB raw + 59 GB curated), and the login page said "a billion" trips.
  - *Fix:* 105 GB in the cost tables, and "2B+ trips". Commit `f594bf4`.
- **42. Load-test figures changed the wrong way.**
  - *Symptom:* while writing this report, we "corrected" the load-test results from 2,436 requests / 13 ms p95 to 2,406 / 12 ms, based on Locust's CSV file.
  - *Cause:* the timeline audit showed the CSV was written about a second before the end of the run. The final HTML report and the console output both say 2,436 / 13 ms.
  - *Fix:* reverted. The report now names the HTML file as the source.
- **43. QA review document contradicted itself.** It said "11 findings, all fixed except 3 accepted" and "36/36 tests"; STATUS.md said "8 new security tests". The truth: 10 fixed and 1 accepted, plus 5 accepted design decisions; 38 tests; 7 new security tests.
  - *Fix:* corrected at 12:15.

### 9.8 Still open

| Item | Status |
|---|---|
| Reject-rate warning (months with more than 5% bad rows) | By design: real data quality, explained in section 4.3 |
| One deprecation warning in every `pytest` run (`StarletteDeprecationWarning`, from the test client library) | Harmless; tests are unaffected |
| S11: 14 moderate advisories in firebase-tools | Accepted: developer tool, never served to users |
| Deploy permissions (issue 31) and every cloud-only control | To verify on cloud day: live 401, KMS key, IAM page, `sa-api` denied on the bucket |
| Load test against Cloud Run, alert firing, Dataproc runs | Cloud day |

---

## 10. Cost

### 10.1 What the project spends (free-trial credit)

| Item | Estimate |
|---|---|
| Dataproc: 10–15 pipeline runs, scaling experiment, MapReduce comparison | ≈ $10–12 |
| Cloud Storage: ~105 GB (45 GB raw + 59 GB curated) for ~3 months | ≈ $6–7 |
| Cloud Run: load tests, plus demo day with one warm instance | ≈ $1–3 |
| BigQuery, Firebase, Monitoring, Artifact Registry | ≈ $0 (free tiers) |
| Cloud KMS (1 key) | ≈ $0.20 |
| **Total** | **≈ $18–25 of the $300 credit** |

### 10.2 Monthly running cost (Google Cloud Pricing Calculator)

Scenario: data refreshed once a month (one full Dataproc run of about 2 hours on 4 nodes), about 1,000 dashboard users a month, and an API that scales to zero.

| Service | Assumption | ≈ $/month (planning estimate) |
|---|---|---|
| Dataproc | 4 × n2-standard-2 × 2 h + Dataproc fee | ~1 |
| Cloud Storage | 105 GB Standard | ~2.10 |
| BigQuery | under 1 GB stored; queries within the free 1 TB | ~0 |
| Cloud Run | ~50,000 requests, scale to zero | ~0 (≈ 15–20 with one always-warm instance) |
| Firebase Hosting + Auth | free tier | 0 |
| Monitoring, Logging | free allotment | 0 |
| KMS + Artifact Registry | 1 key; under 1 GB of images | ~0.20 |
| **Total** | | **≈ $4–6 per month** (≈ $20 with an always-warm API) |

[TODO cloud day: replace with the official Pricing Calculator estimate (link + screenshot).]

**How to reduce the cost further**

- **Dataproc:** Spot (preemptible) secondary workers (60–90% cheaper); clusters are already deleted after every run.
- **Storage:**
  - a lifecycle rule moving `raw/` to Nearline/Coldline after 30 days;
  - deleting `curated/`, since it can always be regenerated;
  - zstd compression for `curated/`, which is currently larger than the raw data.
- **API:** caching responses to avoid repeated BigQuery scans.

---

## 11. Challenges and lessons learned

1. **"Big data" problems are mostly data problems.**
   - Schemas drifted between years, timestamps were in nanoseconds, and the 2019–2022 Uber/Lyft files were stored as a single 20-million-row block. That last one crashed Spark until we changed how it writes (section 9, issue 39).
   - Lesson: read one file at a time, normalise early, and test with small hand-built files that reproduce each quirk.
2. **Silent failures are worse than crashes.**
   - Two of our worst bugs printed "done". A downloaded file was cut short, and the pipeline script hid a Spark crash.
   - Both now fail loudly: files are verified, and scripts stop on any failed step.
   - Lesson: every step should prove its output, not just exit.
3. **Validation needs an independent source of truth.** Comparing Spark's counts with the row counts stored in the Parquet files themselves caught real problems that unit tests could not.
4. **A dashboard can be "correct" and still mislead.** Users reported that "all years show the same data" and that Uber showed zero during COVID. Every number was technically right: the totals covered all years, and the missing data was simply missing. We fixed this with filter-aware figures and explicit "no data" and "partial year" notices.
5. **Security has to be tested, not assumed.** Forged-token tests, a dependency audit and a review of our own IAM found real issues: account enumeration, a vulnerable web-framework version, and a deploy role that was too broad.
6. **Local first, cloud last, works when everything is code.** Building and testing everything locally, with the Firebase Auth emulator and CSV files in place of BigQuery, kept cloud costs near zero. Terraform and CI made the cloud step repeatable. [TODO cloud day: what still differed on GCP.]

---

## 12. Member contributions

| Member | Contribution |
|---|---|
| [Member 1] (project lead) | Architecture; Spark pipeline and validation; API and web app; Terraform and GitHub Actions; local QA and security review; report editor |
| [Member 2] | Security review and evidence (login/401 checks, KMS, IAM); cost estimate with the Pricing Calculator; report sections 5 and 10 [confirm] |
| [Member 3] | Load test and scaling evidence; monitoring dashboard and alert; challenges and lessons learned; report sections 6, 7 and 11 [confirm] |

---

## Appendix A: how to run it

- **Repository:** https://github.com/Brazily13/nyc-taxi-at-scale (README §1 for running locally, README §2 for deploying to GCP).
- **Local quick start:** `scripts/dev.sh` (API + Auth emulator at http://localhost:8000).
- **Full data and rebuild:** `scripts/finish_data_and_rebuild.sh`.
- **Live dashboard:** [TODO cloud day: URL].
