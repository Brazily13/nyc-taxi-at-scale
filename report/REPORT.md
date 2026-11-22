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

1. **Ingest:** `ingest/download_tlc.sh` copies the monthly Parquet files from the city's public site into the bucket's `raw/` folder. It runs in Cloud Shell, so the 45 GB never pass through a laptop. Every file is checked for a complete Parquet footer and re-downloaded if truncated (QA report, issue 13).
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
| **Hardening** | Content Security Policy (scripts only from our site and Firebase), `X-Frame-Options: DENY`, `nosniff`, strict referrer policy, no API schema published, no server banner, generic error messages, container runs as a non-root user. Login errors never reveal whether an email is registered. | Automated tests (QA report, section 2) |

A full **security review** found 11 issues: 10 fixed and 1 accepted (a developer-only tool). Five design decisions were also accepted, each with a stated reason. Details are in the QA report (section 5) and `report/QA_SECURITY_REVIEW.md`.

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

*Source: the Locust HTML report `report/loadtest/loadtest-20261121-235952.html`. The `_stats.csv` next to it was written about a second before the end of the run and shows slightly lower totals (QA report, issue 42).*

[TODO cloud day: ramp to 200 users against the live URL; Cloud Monitoring chart of instance count rising with load while p95 latency stays low; Locust report.]

**Batch tier.** Dataproc clusters are sized per run. The scaling experiment runs the same job on 4, 6 and 8 vCPU (the free-trial maximum) and reports speed-up and cost per run. [TODO cloud day: chart.] Spark scales with the number of input splits; Issue 39 in the QA report describes how the file layout of the 2019–2022 Uber/Lyft files limited parallelism and memory.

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

Testing and QA are documented in full in a separate report, **[QA_REPORT.md](QA_REPORT.md)**. It covers the test approach, every automated test, the manual QA passes, the security review, and **all 43 problems found during the build**, each with when it was found, when it was fixed, the cause, the fix and how the fix was verified. In summary:

| | |
|---|---|
| Test layers | Automated tests, data validation, manual QA passes (every tab × year × service filter, phone to desktop), security review, load test, CI gate |
| Automated tests | **38**, all passing, on every push (15 of 15 CI runs green) |
| Data validation | **7 pass, 0 fail, 1 warning** (section 4.3) |
| Security findings | **11**: 10 fixed, 1 accepted (section 5) |
| Problems found and fixed | **43**: Data and Spark 8 · API and web UI 8 · Security 10 · CI/CD and infrastructure 4 · Tooling 8 · Documentation 5 |
| Found by | the user 4 · automated checks 13 · our own QA passes, reviews and audits 26 |
| Still open | cloud-day checks only (live 401, KMS, IAM, load test on Cloud Run) |

The three problems that taught us the most were the Spark out-of-memory crash hidden by a script that still said "done" (QA report, issue 39), "all the years show the same data" (issue 30), and Uber/Lyft showing zero during COVID (issue 34). Section 11 discusses them.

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
   - Schemas drifted between years, timestamps were in nanoseconds, and the 2019–2022 Uber/Lyft files were stored as a single 20-million-row block. That last one crashed Spark until we changed how it writes (QA report, issue 39).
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
