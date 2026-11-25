# NYC Taxi at Scale: big-data analytics on AWS

**Cloud Computing, end-of-year project report**

| | |
|---|---|
| Team | [Member 1 name, student ID] (project lead) · [Member 2 name, student ID] · [Member 3 name, student ID] |
| Course / instructor | [course code] · [instructor] |
| Live app | [TODO cloud day: `https://<id>.cloudfront.net`] |
| Source code | https://github.com/Brazily13/nyc-taxi-at-scale |
| Date | [submission date] |

> **Draft status (25 Nov 2026).** Built first for Google Cloud, the project moved to AWS on 25 Nov after Google denied our free-trial sign-up (section 11); nothing was ever deployed on Google Cloud. Everything that runs locally is final, including all numbers in sections 4 and 9. Items marked **[TODO cloud day]** are filled in after deploying to AWS: screenshots, the live URL, measured cloud numbers and the AWS Pricing Calculator export.

---

## 1. Problem statement and target users

New York City publishes a record of every taxi and ride-hailing trip: about **two billion trips since 2019**, released as monthly Parquet files. The data answers real questions, for example "How hard did COVID hit taxis compared with Uber?" or "Did congestion pricing speed up Manhattan?". In practice it is hard to use:

- **Size:** 278 monthly files and 45 GB compressed, too big for a spreadsheet or a single pandas process.
- **Messy schemas:** column names and types change between years, some files store timestamps in nanoseconds, and Uber/Lyft files use a different layout from taxi files.
- **Bad rows:** about 4% of trips have impossible values (negative fares, zero distance, six-hour trips, unknown zones). Analyses that don't remove them quietly give wrong answers.

**Our solution** is a cloud pipeline on AWS. Apache Spark, running as serverless AWS Glue jobs, cleans and validates every row and aggregates the results into small tables. A login-protected web dashboard presents them.

**Target users**

| User | What they get from the dashboard |
|---|---|
| City transport planners and policy analysts | Effect of congestion pricing, traffic speeds, demand by zone and hour |
| Taxi and rideshare drivers | Busiest zones and hours, fares and tips by payment type |
| Journalists, researchers, students | Trustworthy numbers with a documented data-quality report |

---

## 2. Architecture

![Architecture diagram](architecture.svg)

*Figure 1: Architecture. Everything inside the dark boundary is created by Terraform (only the Terraform state bucket and the CI access key are made by hand, section 8). Solid arrows carry requests or data; dashed arrows are control (deployments, monitoring, alerts) or encryption.*

**Data flow**

1. **Ingest:** the `ingest.yml` workflow copies the monthly Parquet files from the city's site straight into the bucket's `raw/` folder, so the 45 GB never pass through a laptop. Files already there are skipped; truncated ones are downloaded again (QA report, issue 13).
2. **Process (big data):** the `pipeline.yml` workflow runs two **AWS Glue** jobs on 2, 5 or 10 workers. There is no cluster to create or delete: Glue bills only while a job runs.
   - `clean.py` reads all 278 files, maps each to one unified schema, tags every row with the first quality rule it fails, and writes partitioned Parquet to `curated/`.
   - `aggregate.py` computes 10 result tables from the valid rows and writes them to `results/`.
3. **Publish:** `tools/load_athena.py` copies the result tables to `tables/` and registers them, and the curated Parquet, as **Athena** tables (Glue Data Catalog database `tlc`). The validation checks then run again.
4. **Serve:** the browser loads the site from **CloudFront** (a CDN in front of a private S3 bucket) and signs in with **Amazon Cognito**. `/api/*` calls go through CloudFront to **API Gateway**, which checks the login token, then to **Lambda** (FastAPI), which checks it again and reads the result tables from S3 `tables/`, caching them for an hour (section 6 explains why not Athena).
5. **Operate:** CloudWatch shows a dashboard and raises 5 alarms, EventBridge reports failed Glue jobs, and SNS emails the team; AWS Budgets watches the cost.

**Network.** No servers and no VPC: every part is a managed service reached over HTTPS and controlled by IAM. Only CloudFront and the API Gateway endpoint are public (HTTPS only; data routes need a token). Both buckets block public access and refuse plain HTTP; only our CloudFront distribution can read the site bucket.

**AWS services used (13)**

| Service | Role | Category |
|---|---|---|
| AWS Glue | Serverless Spark jobs for the big-data processing | Compute (batch) |
| Amazon S3 | Data lake (`raw/` → `curated/` → `results/` → `tables/`) and the private website bucket | Storage |
| Amazon Athena + Glue Data Catalog | SQL over the data lake: second-engine validation, ad-hoc queries | Managed query service |
| AWS Lambda | FastAPI back end, auto-scaling | Serverless compute |
| Amazon API Gateway | HTTPS front door of the API: token check, throttling | Serverless API |
| Amazon CloudFront | Global CDN for the site; routes `/api/*` to the API | CDN |
| Amazon Cognito | Sign-up, sign-in, signed ID tokens | Security |
| Amazon CloudWatch | Dashboard, alarms, logs | Monitoring |
| Amazon SNS + EventBridge | Alert emails; Glue failure events | Monitoring |
| AWS KMS | Customer-managed encryption key | Security |
| AWS IAM | Least-privilege roles and the CI user | Security |
| AWS Budgets | Monthly budget alerts | Cost |

---

## 3. Service model and deployment model

### 3.1 Service model

| Component | Model | Why |
|---|---|---|
| AWS Glue | **Serverless PaaS for Spark** | AWS runs Spark; we give the script and the worker count, billed per second. Spark on EC2 (IaaS) would mean installing and patching Hadoop ourselves. EMR, closest to our first design, is not on the free plan; Glue runs the same PySpark code. |
| AWS Lambda | **FaaS** | Traffic is spiky and often zero: Lambda runs only per request, scales out automatically and costs nothing when idle. The same FastAPI app runs locally and on Lambda. |
| API Gateway | **Serverless PaaS** | Managed HTTPS front door: token check and throttling without a server. |
| Athena + Data Catalog | **Serverless query service (DBaaS)** | No database server; we pay per data scanned; an independent SQL engine to re-check Spark. |
| Amazon S3 | **Storage (IaaS-style)** | The cheapest durable storage; we manage its layout, encryption and lifecycle. |
| Cognito, CloudFront, CloudWatch (+ SNS, Budgets) | **Managed, SaaS-style** | Configured, not built: login and monitoring are hard to build securely, and these are nearly free at our scale. |

**Why not IaaS for everything** (EC2 virtual machines with self-hosted Spark and PostgreSQL)? It would mean more operational work, machines that cost money while idle, and manual scaling. For a small team with a short deadline and a fixed budget, managed and serverless services give much more reliability per hour of effort. The free plan (no EMR) pushed us further this way.

### 3.2 Deployment model: public cloud

We use the **public cloud** (AWS), single Region **eu-north-1 (Stockholm)**.

- **No regulatory reason for anything else.** The data is public and contains no personal information, so a private or hybrid cloud would add cost without benefit.
- **The workload is bursty.** It needs a lot of compute for under an hour per data refresh, then almost nothing. Public cloud elasticity and per-second billing fit this; owned hardware would sit idle.
- **Cost.** The free plan's $100 credits cover the whole project (section 10).
- **Region: eu-north-1, forced by the free plan,** which allows regional resources only in the account's home Region. Our first design used `us-central1`, near New York, but nothing needs to be there: the data is public, Glue, S3 and Athena share one Region (no transfer between Regions), and CloudFront serves users from nearby edges. Section 10 uses Stockholm prices.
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

Rejected rows by service: Uber/Lyft 4.10%, yellow taxi 4.91%, green taxi 5.37%. Because rejected rows are tagged rather than deleted, the pipeline can prove that no row was lost (section 4.3). The output is Parquet partitioned by service, year and month, so later jobs and Athena read only the months they need.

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

**On AWS Glue** both scripts run unchanged (Glue 5.0 has the same Spark 3.5 and Python 3.11 as our tests), except that they read arguments with `parse_known_args`, because Glue adds its own. Each run uses 2, 5 or 10 G.1X workers (4 vCPU, 16 GB each), with a 180-minute timeout.

**Spark vs MapReduce.** The same count (trips per month per pickup zone, one service-year) also exists as a Hadoop Streaming job (`jobs/mapreduce/`). Hadoop on AWS needs EMR, which the free plan blocks, so this comparison runs locally (`infra/run_mapreduce.sh`) as `map | sort | reduce`, exactly Hadoop Streaming's contract. The output must equal Spark's; we compare run times. Result for yellow taxis, 2023 (36,495,388 valid trips, 10-core laptop, 25 Nov):

| Engine | Time | Output |
|---|---|---|
| MapReduce (streaming mapper → sort → reducer, one process each) | 35 s | 3,017 month × zone counts |
| Spark (local mode, 10 cores; the count itself took 7.9 s, the rest is start-up) | 9 s | identical: all 3,017 lines match |

Spark is about 4× faster on the same input, mainly because it splits the work over all 10 cores and aggregates in memory, while the streaming pipeline runs the map and reduce steps in single processes and sorts every intermediate line. The identical output is a second correctness check on the counting logic (`report/mr_benchmarks.csv`, `report/mr/`).

**Local run (the full dataset on a laptop).** Spark ran in local mode on a 10-core laptop with 24 GB of RAM:

| Step | Time |
|---|---|
| `clean.py` | 558 s |
| `aggregate.py` | 216 s |
| **Total for 2,023,634,064 rows** | **13 minutes** |

[TODO cloud day: the full run on Glue with 10 workers, and the scaling experiment with 2, 5 and 10 workers (`infra/scaling_experiment.sh`), with a speed-up and cost-per-run chart.]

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

A second engine, **Athena**, re-computes the monthly totals and valid rows straight from the curated Parquet (`validation/athena_checks.sql`, over `curated_trips`); they must equal `dq_summary` exactly. [TODO cloud day: output.] Re-running the pipeline produces byte-identical result files; this is tested in CI (`test_rerun_gives_identical_files`).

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
| **Authentication** | Amazon Cognito: email and password (8+ characters), emailed code for new accounts, 1-hour ID tokens. **Checked twice**: API Gateway's JWT authorizer (issuer, audience, expiry) before Lambda runs, then FastAPI (RS256 signature, issuer, audience, expiry, ID-token type). Only `/api/health` is public. | Tests with real signed tokens: forged, wrong key, expired, wrong client or pool, access token → **401** (section 9). [TODO cloud day: `curl -i https://<id>.cloudfront.net/api/meta` → 401; Cognito settings screenshot] |
| **Encryption in transit** | HTTPS only: CloudFront redirects HTTP; TLS to API Gateway, Cognito and S3 (bucket policies refuse plain HTTP); HSTS for one year. | [TODO cloud day: certificate details; `curl -I http://…` redirect] |
| **Encryption at rest** | Our own **customer-managed KMS key** (yearly rotation) on top of S3's default encryption: data bucket, Athena results, Glue output and logs, CloudWatch logs, SNS topic. | [TODO cloud day: KMS key page; bucket encryption settings] |
| **Least privilege** | **Glue role:** read `raw/`, write `curated/` and `results/`. **API role:** read `tables/*` only, so it **cannot read `raw/` or `curated/`**. **CI user:** deploy this app, run the two Glue jobs, update tables; cannot delete raw or curated data or change IAM or KMS. Both buckets block public access. | `iam.tf`; [TODO cloud day: IAM screenshot; IAM policy simulator "denied" test (API role reading `raw/`); S3 Block Public Access screenshot] |
| **CI key (trade-off)** | The free plan denies IAM identity providers, so GitHub's keyless login (our Google Cloud design) is impossible; CI uses one access key. Mitigations: least privilege; created with the CLI (never in Terraform state); stored as encrypted GitHub secrets; Terraform run by the project lead, not CI; deleted after the demo. | `iam.tf`; README §2 |
| **Hardening** | CSP, `X-Frame-Options: DENY`, `nosniff`, strict referrer policy; no API schema; generic errors; login errors don't reveal registered emails; throttling at 300 requests/s (burst 600); API responses never cached by CloudFront; the API refuses to start in production with local-development settings. | Automated tests (QA report, section 2) |

A full **security review** (22 Nov, Google Cloud version) found 11 issues: 10 fixed, and 1 (a developer-only Firebase tool) closed on 25 Nov when the tool was removed. Nine design decisions are accepted with reasons, four of them new with AWS (QA report, section 5; `report/QA_SECURITY_REVIEW.md`). The application fixes carried over; the cloud controls were rebuilt in Terraform.

---

## 6. Scalability

**Web tier.** Lambda runs one environment per concurrent request: none when idle (no cost), more under load, with nothing to configure. Each (1024 MB) keeps the result tables in memory for an hour. API Gateway throttles at 300 requests/s (bursts of 600; 200 load-test users send about 165/s), and CloudFront serves the static site from its caches. Cold starts (a 47 MB package, mostly pandas) are the trade-off; provisioned concurrency would remove them but costs money while idle. [TODO cloud day: measured cold-start and warm response times.]

**Quotas.** The account's Service Quotas (eu-north-1) allow **400 concurrent Lambda executions** (AWS default 1,000), enough for a 200-user load test; an alarm fires on any throttling (section 7).

**Why the API reads S3, not Athena.** The account allows only **20 active Athena queries at once**. Our first AWS version queried Athena from every new Lambda environment, so in a 200-user test a burst of cold starts would queue on that limit (slow first responses, possible errors), each query adding about 1–2 s. The tables are tiny (about 2 MB) and cached anyway, so the API now reads them as files from S3: faster, no such limit, and a narrower permission. Athena stays for validation and analysis; one Terraform variable (`api_data_backend`) switches the API back.

**Load test.** `scripts/loadtest.sh` runs Locust: it signs in test users and calls the main API endpoints. The local baseline (50 users for 1 minute, 21 Nov 23:59) gave:

| Measure | Result |
|---|---|
| Requests | 2,436 |
| Failures | 0 |
| Throughput | 41.5 requests/s |
| 95th percentile response time | 13 ms |
| 99th percentile response time | 20 ms |

*Source: the Locust HTML report `report/loadtest/loadtest-20261121-235952.html`. The `_stats.csv` next to it was written about a second before the end of the run and shows slightly lower totals (QA report, issue 42).*

After the move, the load test signs in through Cognito; a local 10-user, 15-second smoke run gave 143 requests and 0 failures (a login check, not a performance figure).

[TODO cloud day: 200 users against the live URL; CloudWatch chart of Lambda concurrency rising while p95 latency stays low; Locust report.]

**Batch tier.** Each Glue run uses 2, 5 or 10 workers (8, 20 or 40 vCPU); the scaling experiment compares speed-up and cost per run. [TODO cloud day: chart.] Spark scales with the number of input splits; Issue 39 in the QA report describes how the file layout of the 2019–2022 Uber/Lyft files limited parallelism and memory.

---

## 7. Monitoring and alerting

All monitoring is defined in Terraform (`infra/terraform/monitoring.tf`, plus the Glue failure rule in `pipeline.tf`):

- **Dashboard `nyc-taxi-operations`:** API requests (all/4xx/5xx), API latency p50/p95/p99, Lambda concurrency and throttles (auto-scaling), Lambda duration, Glue run time, Athena data scanned, and alarm states.
- **Alarms**, sent to an SNS topic (encrypted with our key) that emails the team:

| Alarm | Condition |
|---|---|
| Traffic spike | More than 600 API requests in a minute; fires during the load test, which demonstrates a working alert |
| High API latency | p95 above 1.5 s for 2 minutes |
| API server errors | More than 5 responses with a 5xx status per minute, 2 minutes in a row |
| Lambda throttled | Any request rejected because the concurrency limit was reached |
| Lambda errors | Any crash or timeout of the API function within 5 minutes |

- **Spark job failed:** an EventBridge rule sends any Glue job that ends FAILED, TIMEOUT or ERROR to the same topic.
- **Budget:** $20 a month, credits excluded (so real usage shows); emails at 50/90/100% of actual spend and at 100% forecast.
- **No uptime check:** CloudWatch Synthetics is not in the free plan. The 5xx and Lambda-error alarms catch a broken API and every deploy tests the live URL, but a total outage with no traffic would go unnoticed.
- **Logs:** one JSON line per API request (path, status, latency), API Gateway access logs and Glue job logs, all in CloudWatch Logs and encrypted with our key. Stack traces go only to the logs, never to the user.

[TODO cloud day: dashboard screenshot during the load test; alarm email screenshot.]

---

## 8. Automation

Nothing is deployed by hand except a one-time set-up by the project lead (README §2): `infra/bootstrap_aws.sh` (Terraform state bucket and lock table), `terraform apply`, confirming the alert email, and creating the CI key.

- **Infrastructure as code:** Terraform (53 resources) creates everything in Figure 1: KMS key, buckets, Glue jobs, Athena, Cognito, Lambda, API Gateway, CloudFront, IAM, monitoring and the budget. The project lead applies it, since the CI user cannot change IAM or KMS.
- **CI/CD with GitHub Actions:**

| Workflow | Trigger | Steps |
|---|---|---|
| `ci.yml` | Every push | 51 automated tests (Spark + API + security); `terraform fmt` and `validate`; builds the Lambda package and checks it answers `/api/health` |
| `deploy.yml` | Push to `main` (`api/`, `web/`) | Build → upload to S3 → update Lambda → publish the site to S3 → refresh CloudFront → smoke test (pages 200; `/api/meta` 401 without and with a forged token; HSTS and CSP present) |
| `pipeline.yml` | Manual button (S/M/L workers, years) | Upload job code → Glue `clean` → Glue `aggregate` → Athena tables → validation checks |
| `ingest.yml` | Manual button | TLC site → S3 `raw/` (skips months already there, checks every file) → raw row counts |

[TODO cloud day: screenshot of a green deploy run.]

---

## 9. Testing and quality assurance

Testing and QA are documented in full in a separate report, **[QA_REPORT.md](QA_REPORT.md)**. It covers the test approach, every automated test, the manual QA passes, the security review, and **all 56 problems found** (43 during the build, 13 during the move to AWS), each with when it was found, when it was fixed, the cause, the fix and how the fix was verified. In summary:

| | |
|---|---|
| Test layers | Automated tests, data validation, manual QA passes (every tab × year × service filter, phone to desktop), security review, load test, CI gate |
| Automated tests | **51**, all passing, on every push |
| Data validation | **7 pass, 0 fail, 1 warning** (section 4.3) |
| Security findings | **11**: 10 fixed; 1 (a developer tool) closed when Firebase was removed (section 5) |
| Problems found and fixed | **56**: Data and Spark 8 · API and web UI 9 · Security 14 · CI/CD and infrastructure 6 · Tooling 10 · Documentation 5 · Cloud platform 4 (issues 44–56 come from the move to AWS) |
| Found by | the user 4 · automated checks 15 · our own QA passes, reviews and audits 29 · cloud providers' checks and account rules 4 |
| Still open | cloud-day checks only (live 401, KMS, IAM, load test on Lambda) |

**New tests for AWS.** Login tests sign real RS256 tokens with a per-run key, served the way Cognito serves its keys. A valid ID token passes; unsigned (`alg: none`), wrong-key, unknown-key, expired, wrong-client, wrong-pool, access and no-subject tokens get 401. Further tests cover the production start-up guard, the S3 and Athena backends, and the Lambda handler with real API Gateway events.

The three problems that taught us the most were the Spark out-of-memory crash hidden by a script that still said "done" (QA report, issue 39), "all the years show the same data" (issue 30), and Uber/Lyft showing zero during COVID (issue 34). Section 11 discusses them and the move to AWS.

---

## 10. Cost

The account is on the AWS **free plan**: $100 in credits, no charges possible, free access until the credits or the free-plan period run out. All figures are **planning estimates at eu-north-1 prices**, not measured spend.

### 10.1 What the project spends (free-plan credits)

| Item | Estimate |
|---|---|
| Glue: 2 full runs (10 × G.1X, about 30–45 min each, ~$0.44 per DPU-hour, per-second billing) | ≈ $4.4–6.6 |
| Glue: scaling experiment (2, 5, 10 workers × 2 runs on 2 years) | ≈ $2–4 |
| S3: ≈ 100 GB (45 GB raw + 58 GB curated) for about a month | ≈ $2.5 |
| Athena: validation queries scanning a few GB ($5 per TB) | < $0.50 |
| Lambda, API Gateway, CloudFront, Cognito, SNS, EventBridge | ≈ $0 (free tiers at demo traffic) |
| KMS key ($1/month), 5 alarms, dashboard, Terraform lock table | ≈ $1.5 |
| **Total** | **≈ $10–15 of the $100 credits** |

[TODO cloud day: replace with the real spend from AWS Billing after the runs.]

### 10.2 Monthly running cost (AWS Pricing Calculator)

Scenario: data refreshed once a month (one full Glue run on 10 workers), about 1,000 dashboard users a month, and an API that scales to zero.

| Service | Assumption | ≈ $/month (planning estimate) |
|---|---|---|
| Glue | 1 full run, 10 × G.1X, 30–45 min | 2.2–3.3 |
| S3 | ≈ 100 GB; `raw/` moves to Standard-IA after 30 days | ~2.5 |
| Athena | a few validation queries | < 0.50 |
| Lambda, API Gateway, CloudFront | ~50,000 requests | ~0 (free tier) |
| Cognito | under 10,000 monthly users | 0 |
| CloudWatch | 5 alarms, 1 dashboard, logs | ~0.50 |
| KMS | 1 key | 1.00 |
| SNS, EventBridge, Budgets | | ~0 |
| **Total** | | **≈ $5 per month at rest (mostly S3), ≈ $7–8 with a monthly refresh** |

[TODO cloud day: replace with the official AWS Pricing Calculator estimate (export link + screenshot).]

**How to reduce the cost further**

- **Glue:** the Flex execution class (about $0.29 per DPU-hour) for non-urgent runs; fewer workers if the scaling experiment shows little gain.
- **Storage:** keep one copy of the trip data (`raw/` can be downloaded again, `curated/` regenerated); zstd compression for `curated/`, currently larger than the raw data. `raw/` already moves to Standard-IA (Glacier is blocked on the free plan).
- **API and queries:** already near zero (2 MB of cached tables; Athena refuses queries over 25 GB).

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
6. **Open the cloud account first.** We opened it last. On 23 Nov Google's fraud check denied our free-trial sign-up; rather than wait for a review this close to the deadline, we moved to AWS (23–25 Nov).
7. **The free plan shaped the design.** Its policies block EMR (so Glue; only argument parsing changed), IAM identity providers (so a CI key), Regions other than eu-north-1, and CloudWatch Synthetics (so no uptime check); the 20-query Athena quota moved the API to S3. Lesson: read the account's policies and quotas before designing.
8. **Small porting problems.** The local Cognito stand-in has no CORS, so locally the API forwards login calls (refused in production); PyJWT won't read `file://` keys, so tests serve them over HTTP; pandas 3 needs `manylinux_2_28` wheels (fine on Lambda's Amazon Linux 2023), and the 47 MB package goes through S3, close to the 50 MB direct-upload limit; Cognito's emailed confirmation code needed a new "Check your email" step.
9. **Local first, cloud last, works when everything is code.** Building and testing locally (a Cognito stand-in, CSV files for the cloud data) kept cloud costs near zero and made the provider change a two-day job: only Terraform, the workflows and the login code changed. [TODO cloud day: what still differed on AWS.]

---

## 12. Member contributions

| Member | Contribution |
|---|---|
| [Member 1] (project lead) | Architecture; Spark pipeline and validation; API and web app; Terraform and GitHub Actions; move from Google Cloud to AWS; local QA and security review; report editor |
| [Member 2] | Security review and evidence (login/401 checks, KMS, IAM); cost estimate with the AWS Pricing Calculator; report sections 5 and 10 [confirm] |
| [Member 3] | Load test and scaling evidence; monitoring dashboard and alarms; challenges and lessons learned; report sections 6, 7 and 11 [confirm] |

---

## Appendix A: how to run it

- **Repository:** https://github.com/Brazily13/nyc-taxi-at-scale (README §1 for running locally, README §2 for deploying to AWS).
- **Local:** `scripts/dev.sh` (API + Cognito stand-in at http://localhost:8000; any email code works); tests `.venv/bin/pytest -q` (51); full data and rebuild `scripts/finish_data_and_rebuild.sh`.
- **AWS, once (project lead):** `infra/bootstrap_aws.sh` → `terraform apply -var-file=prod.tfvars` → confirm the SNS email → `aws iam create-access-key --user-name nyc-taxi-ci` → GitHub secrets (the key) and variables (`terraform output github_variables`).
- **AWS, then:** Actions → "Ingest TLC data to S3" → "Data pipeline (AWS Glue)" → push to `main` (Deploy). Remove everything with `terraform destroy`.
- **Live dashboard:** [TODO cloud day: URL].
