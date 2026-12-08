# NYC Taxi at Scale: big-data analytics on AWS

**Cloud Computing (SET 472), team project report**

| | |
|---|---|
| Team | [Member 1 name, student ID] (team leader) · [Member 2 name, student ID] · [Member 3 name, student ID] |
| Course / instructor | SET 472 Cloud Computing · Dr. Cherry Aly |
| Live app | **https://nyc-taxi-app.vercel.app** (also https://2erexmbpld.execute-api.eu-north-1.amazonaws.com) |
| Source code | https://github.com/Brazily13/nyc-taxi-at-scale |
| Date | 9 December 2026 |

> **How the project reached this shape.** We designed it for Google Cloud, but Google denied our free-trial sign-up, so on 25 Nov we moved to **AWS** (section 11). Our AWS design used **AWS Glue** for Spark and **Amazon CloudFront** as the CDN. On cloud day (6 Dec) the new account was not yet allowed to use either (AWS Support case open). Both stay in our Terraform code behind two switches. Since then the system has run as **plan B**: Spark on a short-lived EC2 instance, the site served by **Vercel's CDN** with `/api/*` forwarded to AWS. Everything in this report describes the system that is live, and says where plan A differs.

---

## 1. Problem statement and target users

New York City publishes a record of every taxi and ride-hailing trip: about **two billion trips since 2019**, released as monthly Parquet files. The data answers real questions, for example "How hard did COVID hit taxis compared with Uber?" or "Did congestion pricing speed up Manhattan?". In practice it is hard to use:

- **Size:** 278 monthly files and 44 GB compressed, too big for a spreadsheet or a single pandas process.
- **Messy schemas:** column names and types change between years, some files store timestamps in nanoseconds, and Uber/Lyft files use a different layout from taxi files.
- **Bad rows:** about 4% of trips have impossible values (negative fares, zero distance, six-hour trips, unknown zones). Analyses that don't remove them quietly give wrong answers.

**Our solution** is a cloud pipeline on AWS. Apache Spark cleans and validates all 2,023,634,064 rows and aggregates them into 10 small result tables, a second engine (Amazon Athena) checks the results, and a login-protected web dashboard presents them.

**Target users**

| User | What they get from the dashboard |
|---|---|
| City transport planners and policy analysts | Effect of congestion pricing, traffic speeds, demand by zone and hour |
| Taxi and rideshare drivers | Busiest zones and hours, fares and tips by payment type |
| Journalists, researchers, students | Trustworthy numbers with a documented data-quality report |

---

## 2. Architecture

![Architecture diagram](architecture.svg)

*Figure 1: Architecture as deployed (plan B). Everything inside the AWS boundary is created by Terraform (only the Terraform state bucket and the CI access key are made by hand, section 8). Solid arrows carry requests or data; dashed arrows are control (deployments, monitoring, alerts) or encryption.*

**Data flow**

1. **Ingest:** the `ingest.yml` workflow copies the monthly Parquet files from the city's site straight into the bucket's `raw/` folder, so the 44 GB never pass through a laptop. Files already there are skipped; truncated ones are downloaded again (QA report, issue 13). On 6 Dec, 4 parallel runs loaded all 278 files (47.6 GB on S3); the raw row counts matched the laptop's for every month.
2. **Process (big data):** the `pipeline.yml` workflow starts **one EC2 instance** from a launch template. The instance installs Spark 3.5, downloads the months it needs from `raw/`, runs our two PySpark jobs in Spark local mode, uploads the results and a status file, then shuts down, which **terminates it** (no SSH, no open ports).
   - `clean.py` reads all 278 files, maps each to one unified schema, tags every row with the first quality rule it fails, and writes partitioned Parquet to `curated/`.
   - `aggregate.py` computes 10 result tables from the valid rows and writes them to `results/`.
3. **Publish:** `tools/load_athena.py` copies the result tables to `tables/` and registers them, and the curated Parquet, as **Athena** tables (Glue Data Catalog database `tlc`). The validation checks then run again.
4. **Serve:** the browser loads the site from **Vercel's CDN** (`nyc-taxi-app.vercel.app`) and signs in with **Amazon Cognito** directly. Vercel forwards every `/api/*` call to **API Gateway**, which checks the login token, then to **Lambda** (FastAPI), which checks it again and reads the result tables from S3 `tables/`, caching them for an hour (section 6 explains why not Athena).
5. **Operate:** CloudWatch shows a dashboard and raises 5 alarms; SNS emails the team; the Spark instance emails the same topic if a run fails; AWS Budgets watches the cost.

**Network.** The Spark instance runs in the default VPC with **no inbound rules** (outbound HTTPS only; Session Manager for debugging). Everything else is a managed service reached over HTTPS and controlled by IAM. Only Vercel and the API Gateway endpoint are public (HTTPS only; data routes need a token). The data bucket blocks public access and refuses plain HTTP.

**Plan A (ready, waiting for AWS).** When AWS verifies the account, removing two lines from `prod.tfvars` switches Spark to **AWS Glue** (serverless, 2/5/10 workers) and the site to **CloudFront** in front of a private S3 bucket. The jobs and the API do not change.

**Services used**

| Service | Role | Category |
|---|---|---|
| Amazon S3 | Data lake (`raw/` → `curated/` → `results/` → `tables/`), job code, Lambda package | Storage |
| Amazon EC2 | Short-lived Spark machine (m7i-flex.large) for the big-data jobs | Compute (batch) |
| Amazon Athena + Glue Data Catalog | SQL over the data lake: second-engine validation, ad-hoc queries | Managed query service |
| AWS Lambda | FastAPI back end, auto-scaling | Serverless compute |
| Amazon API Gateway | HTTPS front door of the API: token check, throttling | Serverless API |
| Amazon Cognito | Sign-up, sign-in, signed ID tokens | Security |
| AWS KMS | Customer-managed encryption key | Security |
| AWS IAM | Least-privilege roles and the CI user | Security |
| Amazon CloudWatch | Dashboard, alarms, logs | Monitoring |
| Amazon SNS (+ EventBridge) | Alert emails; job-failure events | Monitoring |
| AWS Budgets | Monthly budget alerts | Cost |
| Vercel (outside AWS) | CDN for the static site; forwards `/api/*` to API Gateway | CDN / hosting |
| GitHub Actions (outside AWS) | CI/CD and one-click data workflows | Automation |

---

## 3. Service model and deployment model

### 3.1 Service model

| Component | Model | Why |
|---|---|---|
| Amazon EC2 (Spark) | **IaaS** | We choose the machine, install Spark and run the jobs. The machine exists only during a run and deletes itself, so we pay per second of work (about $0.19 for the full dataset). Plan A uses **AWS Glue**, a serverless PaaS for Spark, which removes the installation step; it is blocked on our new account. EMR is not on the free plan. |
| AWS Lambda | **FaaS** | Traffic is spiky and often zero: Lambda runs only per request, scales out automatically and costs nothing when idle. The same FastAPI app runs locally and on Lambda. |
| API Gateway | **Serverless PaaS** | Managed HTTPS front door: token check and throttling without a server. |
| Athena + Data Catalog | **Serverless query service (DBaaS)** | No database server; we pay per data scanned; an independent SQL engine to re-check Spark. |
| Amazon S3 | **Storage (IaaS-style)** | The cheapest durable storage; we manage its layout, encryption and lifecycle. |
| Vercel | **PaaS (static hosting + CDN)** | We hand it a folder of files and a config; it serves them from its global edge network over HTTPS. |
| Cognito, CloudWatch, SNS, Budgets | **Managed, SaaS-style** | Configured, not built: login and monitoring are hard to build securely, and these are nearly free at our scale. |

**Why not IaaS for everything** (always-on EC2 machines with self-hosted Spark, a web server and PostgreSQL)? It would mean more operational work, machines that cost money while idle, and manual scaling. We use IaaS only where the free plan forced it (Spark), and even there the machine lives only for the length of a run.

### 3.2 Deployment model: public cloud

We use the **public cloud** (AWS), single Region **eu-north-1 (Stockholm)**, with the static front end on Vercel's public CDN.

- **No regulatory reason for anything else.** The data is public and contains no personal information, so a private or hybrid cloud would add cost without benefit.
- **The workload is bursty.** It needs a lot of compute for about two hours per data refresh, then almost nothing. Public cloud elasticity and per-second billing fit this; owned hardware would sit idle.
- **Cost.** The free plan's $100 credits cover the whole project (section 10).
- **Region: eu-north-1, forced by the free plan,** which allows regional resources only in the account's home Region. Nothing needs to be near New York: the data is public, EC2, S3 and Athena share one Region (no transfer between Regions), and Vercel serves the pages from edges near the user.
- **Two providers, by necessity, not multi-cloud by design.** Vercel only hosts static files and forwards `/api/*`; login, API and all data stay on AWS. With CloudFront (plan A) the site would move back to AWS.
- **Rejected options:** private cloud (no hardware and no need), hybrid (nothing on-premises to connect), full multi-cloud (extra complexity with no benefit at this scale).

---

## 4. Big-data pipeline and results

### 4.1 Dataset

| Source | Months | Files |
|---|---|---|
| Yellow taxi | Jan 2019 → Sep 2026 | 93 |
| Green taxi | Jan 2019 → Sep 2026 | 93 |
| High-volume for-hire vehicles (Uber, Lyft, Via, Juno) | Feb 2019 → Sep 2026 (the city publishes these from Feb 2019) | 92 |
| **Total** | | **278 files, 44 GB, 2,023,634,064 trips** |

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

**Where the jobs run.** The same two scripts run unchanged on a laptop, on EC2 (plan B, Spark local mode on the instance) and on AWS Glue (plan A; they read arguments with `parse_known_args`, because Glue adds its own).

**Spark vs MapReduce.** The same count (trips per month per pickup zone, one service-year) also exists as a Hadoop Streaming job (`jobs/mapreduce/`). Hadoop on AWS needs EMR, which the free plan blocks, so this comparison runs locally (`infra/run_mapreduce.sh`) as `map | sort | reduce`, exactly Hadoop Streaming's contract. The output must equal Spark's; we compare run times. Result for yellow taxis, 2023 (36,495,388 valid trips, 10-core laptop, 25 Nov):

| Engine | Time | Output |
|---|---|---|
| MapReduce (streaming mapper → sort → reducer, one process each) | 35 s | 3,017 month × zone counts |
| Spark (local mode, 10 cores; the count itself took 7.9 s, the rest is start-up) | 9 s | identical: all 3,017 lines match |

Spark is about 4× faster on the same input, mainly because it splits the work over all 10 cores and aggregates in memory, while the streaming pipeline runs the map and reduce steps in single processes and sorts every intermediate line. The identical output is a second correctness check on the counting logic (`report/mr_benchmarks.csv`, `report/mr/`).

**Runs on the full dataset (2,023,634,064 rows)**

| Where | Machine | Clean | Aggregate | Total | Cost |
|---|---|---|---|---|---|
| Laptop (21 Nov) | 10 cores, 24 GB RAM | 558 s | 216 s | 13 min | — |
| **AWS, EC2 (6 Dec)** | m7i-flex.large: 2 vCPU, 8 GB | 3,953 s | 1,775 s | **1 h 51 min** wall time (incl. 6 min download, 8 min upload, start-up) | **≈ $0.19** |

*Sources: `report/benchmarks.csv`, `report/runs/ec2-l-1206155529.json` and `.log`.* The cloud run was slower than the laptop because the free plan allows only Free Tier instance types (QA report, issue 64): the 2-vCPU machine has a fifth of the laptop's cores. It finished in one run, terminated itself, and **its results match the laptop run** (8 of the 10 tables identical; in the other 2, 3 values differ in the 4th decimal place because floating-point sums were added in a different order).

**Scaling the batch tier.** On this account we could not compare machine sizes: EC2 refused every non-Free-Tier type (issue 64) and Glue is blocked (issue 59). The pipeline is built to scale out: `pipeline.yml` takes a size (Glue: S/M/L = 2/5/10 workers, 8/20/40 vCPU), and `infra/scaling_experiment.sh` runs the same years at each size and records time and cost per run in `report/benchmarks.csv`. Running it is the first step once AWS verifies the account.

### 4.3 Validation

`validation/check_results.py` runs after every pipeline run (locally and in `pipeline.yml`). The full runs give **7 passed, 0 failed, 1 warning**, both on the laptop and on AWS (`report/validation_local.txt`, `report/validation_cloud.txt`):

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

A second engine, **Athena**, re-computes the monthly totals and valid rows straight from the curated Parquet (`validation/athena_checks.sql`, over `curated_trips`); they must equal `dq_summary` exactly. On AWS (8 Dec) the two engines agree for **all 278 months: 2,023,634,064 rows and 1,937,758,087 valid rows** (177.8 MB scanned, 17 s, `report/athena_check_cloud.txt`). The first attempt found yellow 2024 counted exactly twice: a test run's cleaned files were still in S3 when the full run uploaded its own. The result tables were never affected, but this is exactly what a second engine is for; each run now replaces the partitions it writes (QA report, issue 69). Re-running the pipeline produces byte-identical result files; this is tested in CI (`test_rerun_gives_identical_files`).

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
| **Authentication** | Amazon Cognito: email and password (8+ characters), emailed code for new accounts, 1-hour ID tokens. The browser talks to Cognito directly, so passwords never pass through our code or Vercel. **Checked twice**: API Gateway's JWT authorizer (issuer, audience, expiry) before Lambda runs, then FastAPI (RS256 signature, issuer, audience, expiry, ID-token type). Only `/api/health` is public. | Live, 8 Dec: `GET /api/meta` → **401** without a token and **401** with a forged one, on both the Vercel and the AWS address. Tests with real signed tokens: forged, wrong key, expired, wrong client or pool, access token → 401 (section 9). A real sign-up on the live site received the email code (6 Dec). |
| **Encryption in transit** | HTTPS only. Vercel redirects `http://` to `https://` (308) and its certificate is issued by Google Trust Services; API Gateway serves only HTTPS (TLS 1.3; nothing listens on port 80); TLS to Cognito and S3 (bucket policies refuse plain HTTP); `Strict-Transport-Security` for one year. | Live, 8 Dec: `curl -I http://nyc-taxi-app.vercel.app` → 308 to HTTPS; `openssl s_client` → TLSv1.3. Every deploy's smoke test checks the HSTS header. |
| **Encryption at rest** | Our own **customer-managed KMS key** (yearly rotation) on top of S3's default encryption: data bucket, Athena results, CloudWatch logs, SNS topic; the Spark instance's disk is encrypted. | `data.tf`, `monitoring.tf`, `spark_ec2.tf`. Live, 8 Dec: key is customer-managed, enabled, rotation on; the bucket, Athena workgroup, SNS topic and both log groups use it (`report/security_checks_cloud.txt`). |
| **Least privilege** | **Spark instance role:** read `raw/`, write `curated/` and `results/`. **API role:** read `tables/*` only, so it **cannot read `raw/` or `curated/`**. **CI user:** deploy this app, start the Spark instance from our launch template, update tables; cannot delete raw or curated data or change IAM or KMS. The bucket blocks public access. | `iam.tf`, `spark_ec2.tf`; every workflow ran with exactly these permissions on 6–8 Dec. IAM policy simulator, 8 Dec: API role **allowed** on `tables/*`, **denied** on `raw/` and `curated/` and on any write; CI user denied on deleting data and on IAM and KMS changes; S3 Block Public Access all on (`report/security_checks_cloud.txt`). |
| **CI secrets** | The free plan denies IAM identity providers, so GitHub's keyless login is impossible; CI uses one access key. Mitigations: least privilege; created with the CLI (never in Terraform state); stored, with the Vercel token, as encrypted secrets in a GitHub `production` environment that only `main` can use; Terraform run by the team leader, not CI; both deleted after the demo. No key or password is in the code or Git history. | `iam.tf`; README §2 |
| **Hardening** | Content-Security-Policy (scripts only from our own origin; network calls only to our API and Cognito), `X-Frame-Options: DENY`, `nosniff`, strict referrer policy, set identically by Vercel and by the API; no API schema; generic errors; login errors don't reveal registered emails; throttling at 300 requests/s (burst 600); API error answers never cached; the API refuses to start in production with local-development settings. | Live headers checked by every deploy; automated tests (QA report, section 2) |

**Vercel and the token.** With Vercel in front, the 1-hour ID token on each API call passes through Vercel's proxy (HTTPS on both legs); API Gateway and the API check it exactly as before. We accepted this to get a CDN and a readable address while CloudFront is refused (QA security review, accepted decision).

A full **security review** (22 Nov) found 11 issues: 10 fixed, and 1 (a developer-only Firebase tool) closed on 25 Nov when the tool was removed. Nine design decisions are accepted with reasons, four of them new with AWS (QA report, section 5; `report/QA_SECURITY_REVIEW.md`).

---

## 6. Scalability

**Web tier.** Lambda runs one environment per concurrent request: none when idle (no cost), more under load, with nothing to configure. Each (1024 MB) keeps the result tables in memory for an hour. API Gateway throttles at 300 requests/s (bursts of 600), and Vercel serves the static site from its edge caches. Cold starts are the trade-off: a new environment takes about **2.5 s** to start (a 47 MB package, mostly pandas; average Init Duration 2,540 ms in the load test), and a warm request answers in about **0.3 s** from Cairo through Vercel (130 ms median in the load test, straight to API Gateway). Provisioned concurrency would remove cold starts but costs money while idle.

**Quotas.** The account's Service Quotas (eu-north-1) allow **400 concurrent Lambda executions** (AWS default 1,000); the load test used at most 67, and an alarm fires on any throttling (section 7).

**Why the API reads S3, not Athena.** The account allows only **20 active Athena queries at once**. Our first AWS version queried Athena from every new Lambda environment, so in a 200-user test a burst of cold starts would queue on that limit, each query adding about 1–2 s. The tables are tiny (about 2 MB) and cached anyway, so the API now reads them as files from S3: faster, no such limit, and a narrower permission. Athena stays for validation and analysis; one Terraform variable (`api_data_backend`) switches the API back.

**Load test on the live system (7 Dec).** `scripts/loadtest.sh` runs Locust: it creates a temporary Cognito user, signs in, and has every simulated user call the dashboard's API endpoints. We ran **200 users for 4 minutes** against the live API, from a laptop in Cairo:

| Measure | Result |
|---|---|
| Requests | **39,646** |
| Failures | **0** (0.00%) |
| Throughput | 165 requests/s (peak 180/s, 10,800 per minute, in CloudWatch) |
| Response time | median 130 ms · p95 **290 ms** · p99 700 ms · max 9.4 s (the first request on new Lambda environments) |
| Lambda concurrent executions | **0 → 67** at peak, with no configuration (limit 400) |
| Cold starts | 59 (Init Duration average 2,540 ms, max 3,185 ms) |
| Lambda throttles / errors · API 5xx | **0 / 0 · 0** |
| Alarms | traffic spike went to ALARM at 22:33:09 UTC and the email arrived; latency, error and throttle alarms stayed OK |

*Sources: `report/loadtest/loadtest-20261207-003202.html` (Locust) and `report/loadtest/cloud-20261207-cloudwatch.txt` (CloudWatch). The temporary load-test account was deleted when the test ended.*

![CloudWatch during the load test](figures/fig2_loadtest_cloudwatch.png)

*Figure 2: CloudWatch during the live load test (rendered by CloudWatch from the dashboard's own metrics, 6 Dec 22:29–22:39 UTC). Requests climb to about 10,800 per minute with no 4xx or 5xx; Lambda scales from 0 to 67 instances on its own with no throttling; API Gateway latency is high only in the first minute, while new instances start (cold starts), then stays flat.*

For comparison, the local baseline (50 users for 1 minute, 21 Nov) gave 2,436 requests, 0 failures and a p95 of 13 ms: the cloud numbers include the network round trip from Cairo to Stockholm.

**Batch tier.** One full run on the largest machine the free plan allows takes 1 h 51 min (section 4.2). Spark parallelises over input files and partitions, so more cores shorten the run: the laptop (10 cores) took 13 minutes. Plan A's Glue jobs scale out to 10 workers (40 vCPU) with one setting. Issue 39 in the QA report describes how the file layout of the 2019–2022 Uber/Lyft files limited parallelism and memory, and how we fixed it.

---

## 7. Monitoring and alerting

All monitoring is defined in Terraform (`infra/terraform/monitoring.tf`, plus the job-failure rule in `pipeline.tf`):

- **Dashboard `nyc-taxi-operations`:** API requests (all/4xx/5xx), API latency p50/p95/p99, Lambda concurrency and throttles (auto-scaling), Lambda duration, Spark runs, Athena data scanned, and alarm states.
- **Alarms**, sent to an SNS topic (encrypted with our key) that emails the team:

| Alarm | Condition | Seen live |
|---|---|---|
| Traffic spike | More than 600 API requests in a minute | **Fired during the load test (7 Dec, 22:33 UTC); email received** |
| High API latency | p95 above 1.5 s for 2 minutes | Fired on 6 Dec while the first live page loaded a 4.5 MB chart library uncompressed (issue 63); back to OK after the fix |
| API server errors | More than 5 responses with a 5xx status per minute, 2 minutes in a row | Stayed OK |
| Lambda throttled | Any request rejected because the concurrency limit was reached | Stayed OK (0 throttles) |
| Lambda errors | Any crash or timeout of the API function within 5 minutes | Stayed OK |

- **Spark run failed:** the EC2 instance publishes to the same SNS topic if any step fails (plan A: an EventBridge rule does this for Glue jobs). Every run also leaves a status file and its full log in S3.
- **Budget:** $20 a month, credits excluded (so real usage shows); emails at 50/90/100% of actual spend and at 100% forecast.
- **No uptime check:** CloudWatch Synthetics is not in the free plan. The 5xx and Lambda-error alarms catch a broken API and every deploy tests the live URL, but a total outage with no traffic would go unnoticed.
- **Logs:** one JSON line per API request (path, status, latency) and API Gateway access logs in CloudWatch Logs, encrypted with our key; Spark logs in S3. Stack traces go only to the logs, never to the user.

![Traffic-spike alarm](figures/fig3_alarm_traffic_spike.png)

*Figure 3: the traffic-spike alarm during the load test. Requests per minute cross the 600 threshold; the alarm goes to ALARM at 22:33:09 and back to OK at 22:37:09 UTC. The alarm history records "Successfully executed action arn:aws:sns:eu-north-1:…:nyc-taxi-alerts" at both moments, and the team received both emails.*

---

## 8. Automation

Nothing is deployed by hand except a one-time set-up by the team leader (README §2): `infra/bootstrap_aws.sh` (Terraform state bucket and lock table), `terraform apply`, confirming the alert email, creating the CI key, and storing the Vercel token.

- **Infrastructure as code:** Terraform creates every AWS resource in Figure 1: KMS key, buckets, EC2 launch template and its role, Athena, Cognito, Lambda, API Gateway, IAM, monitoring and the budget (plus Glue and CloudFront when plan A is switched on). State is kept in S3 with a lock table. The team leader applies it, since the CI user cannot change IAM or KMS. The Vercel project is created by the deploy workflow itself on its first run.
- **CI/CD with GitHub Actions:**

| Workflow | Trigger | Steps |
|---|---|---|
| `ci.yml` | Every push | 55 automated tests (Spark + API + security); `terraform fmt` and `validate`; builds the Lambda package and checks it answers `/api/health` |
| `deploy.yml` | Push to `main` (`api/`, `web/`) | Build → upload to S3 → update Lambda → publish the site to Vercel → smoke test both addresses (pages 200; `/api/meta` 401 without and with a forged token; HSTS, CSP and frame headers present) |
| `pipeline.yml` | Manual button (size, years, services) | Upload job code → start the Spark instance → wait for its status file → Athena tables → validation checks |
| `ingest.yml` | Manual button | TLC site → S3 `raw/` (skips months already there, checks every file) → raw row counts |

All 43 CI runs to 8 Dec are green; the latest deploy (8 Dec) published to Vercel and passed every smoke-test check.

![Green Deploy run](figures/fig4_deploy_run.png)

*Figure 4: a Deploy run in GitHub Actions (8 Dec): build and deploy the API to Lambda, publish the site to Vercel, then smoke-test both addresses. The CloudFront step is skipped because plan A is off.*

---

## 9. Testing and quality assurance

Testing and QA are documented in full in a separate report, **[QA_REPORT.md](QA_REPORT.md)**. It covers the test approach, every automated test, the manual QA passes, the security review, the cloud validation and load test, and **all 69 problems found**, each with when it was found, when it was fixed, the cause, the fix and how the fix was verified. In summary:

| | |
|---|---|
| Test layers | Automated tests, data validation (laptop and AWS), manual QA passes (every tab × year × service filter, phone to desktop), security review, load test, CI gate |
| Automated tests | **55**, all passing, on every push |
| Data validation | **7 pass, 0 fail, 1 warning**, on the laptop and on AWS (section 4.3) |
| Security findings | **11**: 10 fixed; 1 (a developer tool) closed when Firebase was removed (section 5) |
| Problems found | **69**: 67 fixed or explained; 2 open (CloudFront and Glue, waiting for AWS; plan B works around both). Issues 44–56 come from the move to AWS, 57–69 from cloud day |
| Found by | the user 6 · automated checks 20 · our own QA passes, reviews and audits 36 · cloud providers' checks and account rules 7 |

**Tests for AWS.** Login tests sign real RS256 tokens with a per-run key, served the way Cognito serves its keys. A valid ID token passes; unsigned (`alg: none`), wrong-key, unknown-key, expired, wrong-client, wrong-pool, access and no-subject tokens get 401. Further tests cover the production start-up guard, the S3 and Athena backends, and the Lambda handler with real API Gateway events.

The three problems that taught us the most were the Spark out-of-memory crash hidden by a script that still said "done" (QA report, issue 39), "all the years show the same data" (issue 30), and Uber/Lyft showing zero during COVID (issue 34). Section 11 discusses them and the move to AWS.

---

## 10. Cost

The account is on the AWS **free plan**: $100 in credits, no charges possible, free access until the credits or the free-plan period run out. Vercel's Hobby plan is free for non-commercial projects.

### 10.1 What the project spent

| Item | Amount |
|---|---|
| EC2: full Spark run (1 h 51 min × $0.10175/h, m7i-flex.large) + one test run | ≈ $0.20 |
| S3: ≈ 105 GB (47.6 GB raw + ≈ 58 GB curated) since 6 Dec | ≈ $0.10 per day |
| Athena: table set-up and validation queries scanning a few GB ($5 per TB) | < $0.10 |
| Lambda, API Gateway, Cognito, SNS: load test (≈ 40,000 requests) and demo traffic | ≈ $0 (free tiers) |
| KMS key ($1/month), 5 alarms, dashboard | ≈ $1.5 per month |
| Vercel (Hobby) | $0 |

**Actual spend, from AWS Cost Explorer (25 Nov – 8 Dec, before credits): $0.50**: EC2 $0.24 (Spark runs and their disk), S3 $0.16, KMS $0.05, API Gateway $0.04 (mostly the 40,000-request load test), VPC $0.01; Lambda, Cognito, CloudWatch, SNS and Athena $0.00 within their free tiers (`report/security_checks_cloud.txt`).

### 10.2 Monthly running cost

Scenario: data refreshed once a month (one full Spark run), about 1,000 dashboard users a month, and an API that scales to zero. Prices are AWS's published eu-north-1 prices (EC2 from the AWS Price List API).

| Service | Assumption | ≈ $/month |
|---|---|---|
| EC2 (plan B) | 1 full run, m7i-flex.large, ≈ 2 h, 200 GB disk only during the run | 0.20 |
| S3 | ≈ 105 GB; `raw/` moves to Standard-IA after 30 days | ≈ 2.4 |
| Athena | a few validation queries | < 0.50 |
| Lambda, API Gateway | ≈ 50,000 requests | ≈ 0 (free tier) |
| Cognito | under 10,000 monthly users | 0 |
| CloudWatch | 5 alarms, 1 dashboard, logs | ≈ 0.50 |
| KMS | 1 key | 1.00 |
| SNS, Budgets | | ≈ 0 |
| Vercel | Hobby plan | 0 |
| **Total** | | **≈ $4.50 per month** (≈ $4.30 at rest, mostly S3 and KMS; the AWS Pricing Calculator gives $4.53, Figure 5) |

**Plan A for comparison:** a Glue run on 10 G.1X workers for 30–45 min costs about $2.2–3.3 (Flex class: about $1.5–2.2), but finishes in well under an hour instead of two. CloudFront would replace Vercel at ≈ $0 within its free tier.

![AWS Pricing Calculator estimate](figures/fig5_pricing_calculator.png)

*Figure 5: the same scenario in the AWS Pricing Calculator (Europe (Stockholm), 8 Dec): **$4.53 per month, $54.36 for 12 months**: S3 $2.42, KMS $1.03, CloudWatch $0.54 (1 GB of logs; the dashboard and 5 alarms are inside the always-free 3 dashboards / 10 alarms), Athena $0.29 (300 queries × 0.2 GB), EC2 $0.20 (m7i-flex.large, 2 h), API Gateway $0.05, Lambda $0.00. Cognito, SNS, Budgets and Vercel are free at this scale and are not in the calculator.*

**How to reduce the cost further**

- **Storage (the main cost):** keep one copy of the trip data (`raw/` can be downloaded again, `curated/` regenerated); zstd compression for `curated/`, currently larger than the raw data. `raw/` already moves to Standard-IA (Glacier is blocked on the free plan).
- **Compute:** a Spot instance for the Spark run (about 60–70% cheaper; a run that is interrupted can simply be restarted); with Glue, the Flex execution class.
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
7. **A new account is not a finished account.** On cloud day AWS refused CloudFront and Glue until the account is verified, and EC2 accepted only Free Tier instance types. Because everything was code, we switched to plan B (Spark on a self-terminating EC2 instance, Lambda serving the site) in 15 minutes, and later added Vercel as the CDN. Lesson: keep a second option for every service the design depends on.
8. **The free plan shaped the design.** Its policies block EMR, IAM identity providers (so a CI key), Regions other than eu-north-1, CloudWatch Synthetics (so no uptime check) and larger instance types; the 20-query Athena quota moved the API to S3. Lesson: read the account's policies and quotas before designing.
9. **Small porting problems.** The local Cognito stand-in has no CORS, so locally the API forwards login calls (refused in production); PyJWT won't read `file://` keys, so tests serve them over HTTP; the 47 MB Lambda package goes through S3, close to the 50 MB direct-upload limit; a 4.5 MB chart library sent uncompressed made the first live page take 10 s (issue 63); a pasted Vercel token carried a trailing space that the CLI refused.
10. **Local first, cloud last, works when everything is code.** Building and testing locally (a Cognito stand-in, CSV files for the cloud data) kept cloud costs near zero and made both the provider change and plan B short jobs. On AWS, the same jobs gave the same results as on the laptop; what differed was speed (the machine size the account allowed) and the services the account could use.

---

## 12. Member contributions

| Member | Area | Contribution | Report sections |
|---|---|---|---|
| [Member 1] (team leader) | Data and big-data pipeline | Ingest to S3; Spark jobs `clean.py` and `aggregate.py`; Spark on EC2; Athena tables and validation; MapReduce comparison | 1, 2, 3, 4 |
| [Member 2] | Application and security | FastAPI back end on Lambda and API Gateway; web dashboard; Cognito login; HTTPS, KMS and least-privilege IAM; Vercel front end; security review; cost estimate | 5, 10, 12 |
| [Member 3] | Infrastructure, automation and operations | Terraform; GitHub Actions CI/CD; load test; CloudWatch dashboard, alarms, SNS and Budgets; testing and QA report | 6, 7, 8, 9, 11 |

---

## Appendix A: how to run it

- **Repository:** https://github.com/Brazily13/nyc-taxi-at-scale (README §1 for running locally, README §2 for deploying to AWS).
- **Local:** `scripts/dev.sh` (API + Cognito stand-in at http://localhost:8000; any email code works); tests `.venv/bin/pytest -q` (55); full data and rebuild `scripts/finish_data_and_rebuild.sh`.
- **AWS, once (team leader):** `infra/bootstrap_aws.sh` → `terraform apply -var-file=prod.tfvars` → confirm the SNS email → `aws iam create-access-key --user-name nyc-taxi-ci` → GitHub secrets (the key) and variables (`terraform output github_variables`) → `gh secret set VERCEL_TOKEN --env production` and `scripts/enable_vercel.sh nyc-taxi-app`.
- **AWS, then:** Actions → "Ingest TLC data to S3" → "Data pipeline" → push to `main` (Deploy). Remove everything with `terraform destroy` (and delete the Vercel project).
- **Live dashboard:** https://nyc-taxi-app.vercel.app
