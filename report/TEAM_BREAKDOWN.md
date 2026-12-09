# NYC Taxi at Scale: full breakdown and 3-person split

Study guide for the **demo on Wednesday 9 Dec 2026**. Every member shows part of the live demo, explains their own part, and answers the examiner's questions on it. Anyone absent loses 2 marks. The demo is at most 10 minutes.

- **Live app:** https://nyc-taxi-app.vercel.app (the AWS address https://2erexmbpld.execute-api.eu-north-1.amazonaws.com also works)
- **Code:** https://github.com/Brazily13/nyc-taxi-at-scale (public)
- **Cloud:** AWS, Region eu-north-1 (Stockholm), AWS free plan ($100 credits)

---

## 1. The project in one minute

New York City publishes every taxi and Uber/Lyft trip as monthly files: **278 files, 44 GB, 2,023,634,064 trips (2019 to Sep 2026)**. That is too big for Excel or pandas, the column layout changes between years, and about 4% of rows are impossible (negative fares, zero distance, six-hour trips).

We built a cloud pipeline that:

1. **Ingests** every file straight from the city's site into Amazon S3.
2. **Cleans and aggregates** all 2.02 billion rows with Apache Spark on an EC2 machine (1 h 51 min, about $0.19).
3. **Checks** the results with a second engine (Amazon Athena SQL) and against the source row counts.
4. **Serves** a login-protected dashboard (7 tabs: COVID drop, Uber/Lyft taking over, congestion pricing, busiest zones, tips...).

Headline findings to quote: in April 2020 yellow-taxi trips were **96.9% below** April 2019. Yellow taxis fell from **24.4%** of trips (2019) to **15.8%** (2025). Credit-card tips average **25.3%** of the fare.

## 2. How it fits together (what is actually running)

```
City TLC website ──ingest.yml──► S3 raw/ ──► Spark on EC2 (clean.py → aggregate.py) ──► S3 curated/, results/
                                                                                          │
                                                         tools/load_athena.py ──► S3 tables/ + Athena tables
                                                                                          │
Browser ──► Vercel CDN (nyc-taxi-app.vercel.app) ── /api/* ──► API Gateway (JWT check) ──► Lambda (FastAPI) ──► reads S3 tables/
   └── sign-in ──► Amazon Cognito (email + password, 1-hour ID token)

CloudWatch dashboard + 5 alarms ──► SNS ──► team email          AWS Budgets ($20) ──► email
Terraform creates all AWS resources · GitHub Actions tests, deploys, ingests and runs the pipeline
```

**Why the design changed (good Q&A material).** The original plan used **Google Cloud**, but Google refused the free trial, so on 25 Nov we moved to AWS. The plan for AWS was **Glue** (serverless Spark) and **CloudFront** (CDN), but the new account is not yet allowed to use either (AWS Support case open). Both are still in the Terraform code behind two switches (`spark_engine`, `enable_cdn`). We switched to **plan B**: Spark on a self-terminating EC2 machine, with Lambda serving the site. Then we added **Vercel** for a readable address and a CDN, and Vercel forwards `/api/*` to AWS. Login, API and data never leave AWS.

## 3. Everything we used, and how

### AWS services (12 in use)

| Service | What it is | How we used it | Model | Owner |
|---|---|---|---|---|
| **Amazon S3** | Object storage | Data lake with folders `raw/` (44 GB as downloaded) → `curated/` (cleaned Parquet) → `results/` (10 result tables) → `tables/` (what the API reads). Blocks public access, refuses plain HTTP, encrypted with our KMS key; `raw/` moves to cheaper Standard-IA after 30 days | Storage (IaaS-style) | 1 |
| **Amazon EC2** | Virtual machines | One `m7i-flex.large` (2 vCPU, 8 GB) started from a launch template. It installs Spark, runs `clean.py` then `aggregate.py` on all 278 files, uploads the results and **terminates itself** | IaaS | 1 |
| **Amazon Athena + Glue Data Catalog** | Serverless SQL over S3 | Result tables and curated trips registered as tables (database `tlc`). A second engine re-checks Spark's numbers (`validation/athena_checks.sql`); a 25 GB scan limit caps cost | Serverless query (DBaaS) | 1 |
| **AWS Lambda** | Serverless functions | Runs the FastAPI back end (via Mangum). No servers; one copy per concurrent request; costs nothing when idle. Scaled from 0 to **67 copies** in the load test | FaaS | 2 |
| **Amazon API Gateway** (HTTP API) | Managed HTTPS front door | Public API endpoint. Its **JWT authorizer** rejects requests without a valid Cognito token (401) before Lambda runs; throttling; access logs | Serverless PaaS | 2 |
| **Amazon Cognito** | User sign-up and sign-in | User pool: email + password (8+ characters), emailed code for new accounts, 1-hour signed ID tokens. The browser talks to Cognito directly, so passwords never reach our code | Managed (SaaS-style) | 2 |
| **AWS KMS** | Encryption keys | Our own customer-managed key (rotated yearly) encrypts S3, Athena results, logs and the SNS topic | Managed security | 2 |
| **AWS IAM** | Permissions | Least privilege: the API role can read **only** `tables/*` (not `raw/` or `curated/`); the Spark role can read `raw/` and write `curated/` and `results/`; the CI user can deploy but cannot change IAM or KMS | Managed security | 2 |
| **Amazon CloudWatch** | Metrics, logs, alarms | Dashboard `nyc-taxi-operations` (requests, 4xx/5xx, latency p50/p95/p99, Lambda concurrency and throttles, duration); 5 alarms; JSON request logs | Managed monitoring | 3 |
| **Amazon SNS** | Notifications | Topic (encrypted) that emails the team when an alarm fires | Managed | 3 |
| **AWS Budgets** | Cost alerts | $20/month budget; emails at 50%, 90%, 100% and forecast 100% | Managed | 3 |
| **Amazon EventBridge** | Event routing | Plan A only: a rule that emails the team if a Glue job fails (in plan B the EC2 instance publishes its own failure to SNS) | Managed | 3 |

Built and ready, but blocked on the account until AWS Support answers: **AWS Glue jobs** (serverless Spark, 2/5/10 workers) and **Amazon CloudFront** (CDN).

### Other tools and platforms

| Tool | How we used it | Owner |
|---|---|---|
| **Apache Spark (PySpark)** | `jobs/clean.py`: maps 3 different file layouts and years onto one schema, fixes nanosecond timestamps, tags each bad row with the first quality rule it fails. `jobs/aggregate.py`: builds the 10 result tables from valid rows | 1 |
| **Hadoop-style MapReduce** | `jobs/mapreduce/`: the same aggregation written as MapReduce to compare: same 3,017 output keys, MapReduce 35 s vs Spark 9 s | 1 |
| **Python + FastAPI** | `api/main.py`: the data API (`/api/meta`, chart endpoints); checks the token a second time; caches the 2 MB of tables for an hour | 2 |
| **HTML/CSS/JavaScript + Plotly** | `web/public/`: login page (sign-in / create account, NYC skyline) and the 7-tab dashboard with year and service filters | 2 |
| **Vercel** | Hosts the static site on its CDN at `nyc-taxi-app.vercel.app`; `vercel.json` forwards `/api/*` to API Gateway and sets security headers (CSP, HSTS, X-Frame-Options DENY) | 2 |
| **Terraform** | Infrastructure as Code: every AWS resource above (53 resources) in `infra/terraform/`; state kept in S3 with a lock table | 3 |
| **GitHub Actions** | 4 pipelines: `ci.yml` (55 tests, Terraform checks, Lambda build on every push), `deploy.yml` (deploy API + site, then smoke-test the live URLs), `ingest.yml` (download to S3), `pipeline.yml` (run Spark + Athena + validation) | 3 |
| **Locust** | Load test (`loadtest/locustfile.py`): 200 simulated users for 4 minutes against the live URL | 3 |
| **pytest** | 55 automated tests: Spark pipeline, API, security (forged, expired, wrong-key tokens) | 3 |
| **Git + GitHub** | Version control; secrets (AWS key, Vercel token) stored encrypted in a `production` environment usable only from `main` | 3 |

### Service and deployment model (report section 3)

- **Service models:** a mix, chosen for least operational work: **FaaS** (Lambda), **serverless PaaS** (API Gateway, Athena), **IaaS** (EC2 for Spark, S3), **SaaS-style managed** (Cognito, CloudWatch, SNS).
- **Deployment model: public cloud.** The data is public with no personal information (no reason for private or hybrid), the workload is bursty (heavy compute for under 2 hours, then almost nothing), and the free-plan credits cover it.

### Key numbers to know

| | |
|---|---|
| Data | 278 files, 44 GB, 2,023,634,064 rows; 4.24% rejected as invalid |
| Cloud Spark run | 1 h 51 min on one m7i-flex.large (clean 66 min, aggregate 30 min), about $0.19 |
| Laptop run | 774 s (the laptop has more cores than the free-plan machine) |
| Validation | 7 pass / 0 fail; cloud results match the laptop run; Athena and Spark agree for all 278 months |
| Load test | 200 users × 4 min, 39,646 requests, **0 failures**, p95 290 ms, Lambda 0 → 67 copies, 0 throttles; traffic alarm fired and emailed |
| Cost | **$0.50 actually spent** so far (Cost Explorer, 25 Nov – 8 Dec); ≈ $4.50/month to keep running with a monthly refresh (mostly S3 and the KMS key); AWS Pricing Calculator: $4.53 |
| Tests | 55 automated tests, all passing |

---

## 4. The split: three equal parts

Each member owns one layer from top to bottom: what it does, the code, the AWS services, the rubric marks it earns, and their part of the report and demo.

| | **Member 1: Data and big-data pipeline** | **Member 2: Application and security** | **Member 3: Infrastructure, automation and operations** |
|---|---|---|---|
| **Question it answers** | How do 2 billion messy rows become trustworthy tables? | How does a user safely see the results? | How is it all built, deployed, scaled and watched? |
| **AWS services** | S3 data lake, EC2, Athena + Glue Data Catalog | Lambda, API Gateway, Cognito, KMS, IAM | CloudWatch, SNS, Budgets, EventBridge (+ Terraform for all) |
| **Other tools** | Spark, MapReduce comparison | FastAPI, web dashboard, Vercel | Terraform, GitHub Actions, Locust, pytest |
| **Files** | `ingest/`, `jobs/`, `validation/`, `tools/load_athena.py`, `infra/terraform/data.tf`, `spark_ec2.tf`, `pipeline.tf`, `.github/workflows/ingest.yml`, `pipeline.yml` | `api/`, `web/`, `vercel.json` / `scripts/vercel_config.py`, `infra/terraform/app.tf`, `iam.tf`, `tests/test_api*.py`, `report/QA_SECURITY_REVIEW.md` | `infra/terraform/main.tf`, `monitoring.tf`, `variables.tf`, `.github/workflows/ci.yml`, `deploy.yml`, `loadtest/`, `scripts/loadtest.sh`, `report/QA_REPORT.md` |
| **Rubric criteria it carries** | 2. Use of cloud services (1.5) | 1. Working live deployment (2) + 3. Security (1.5) | 4. Scalability and monitoring (1.5) + 5. Automation (1) |
| **Report sections** | 1 Problem, 2 Architecture, 3 Service + deployment model, 4 Pipeline and results | 5 Security, 10 Cost, 12 Member contributions | 6 Scalability, 7 Monitoring, 8 Automation, 9 Testing, 11 Challenges and lessons |
| **Also** | Team leader; opens and closes the demo | Runs the live app in the demo | Runs the load test live in the demo |

Shared by all three: 6. Report quality (1.5) and 7. Demo and Q&A (1).

### Member 1: Data and big-data pipeline (team leader)

**What you explain:** the problem, the architecture, and the pipeline from raw files to result tables.

1. **Ingest** (`ingest.yml` → `ingest/download_tlc.sh`): GitHub Actions downloads each monthly Parquet file from the city's site straight into `s3://…/raw/` (the 44 GB never pass through a laptop). It skips months that are already there and re-downloads truncated files, then counts rows per month (`validation/raw_counts.py`).
2. **Clean** (`jobs/clean.py`, Spark): reads all 278 files, maps yellow, green and Uber/Lyft layouts onto one schema, fixes timestamps stored in nanoseconds, and tags every row with the first quality rule it fails (negative fare, zero distance, trip over 6 hours, unknown zone...). Output: partitioned Parquet in `curated/`.
3. **Aggregate** (`jobs/aggregate.py`): 10 result tables from valid rows only (monthly trips by service, market share, tips by payment type, speeds inside Manhattan, top zones, hour × weekday...).
4. **Where Spark runs:** `pipeline.yml` starts an EC2 machine from a launch template (`spark_ec2.tf`); the machine runs both jobs, uploads results and terminates itself, so it costs only while it works.
5. **Validate:** `tools/load_athena.py` registers tables in Athena; `validation/athena_checks.sql` recomputes the totals with SQL; `validation/check_results.py` checks row counts match the source files for every month. Result: 7 pass, 0 fail, cloud = laptop.

**Demo (≈3 min):** problem and users → architecture diagram → S3 bucket folders in the console → an Athena query on the results → the pipeline run in GitHub Actions / EC2 history → one finding on the dashboard.

**Likely questions**
- *Why Spark and not pandas?* 2 billion rows / 44 GB don't fit in one machine's memory with pandas; Spark processes files in parallel partitions and spills to disk.
- *Why Parquet?* Columnar and compressed: Spark and Athena read only the columns they need.
- *Why EC2 and not Glue or EMR?* EMR isn't on the free plan and Glue is still blocked on our new account; the same PySpark code runs on EC2, and the machine deletes itself.
- *How do you know the numbers are right?* Two engines (Spark and Athena SQL) agree, row counts equal the source file metadata for all 278 months, and the cloud run matches the laptop run.
- *Why public cloud?* Public data, bursty workload, no hardware to buy.

### Member 2: Application and security

**What you explain:** how a user signs in and sees data, and why it's secure.

1. **Front end** (`web/public/`): login page and 7-tab dashboard (Plotly charts), hosted on **Vercel's CDN** at `nyc-taxi-app.vercel.app`. Vercel forwards `/api/*` to API Gateway.
2. **Login** (Cognito): sign-up sends an email code; sign-in returns a signed ID token valid 1 hour. The browser talks to Cognito directly, so our code never sees passwords.
3. **API** (`api/main.py`, FastAPI on **Lambda** behind **API Gateway**): every data call carries the token. API Gateway's JWT authorizer checks it; the API checks it **again** (defence in depth). No token or a forged token → **401**.
4. **Encryption in transit:** HTTPS everywhere (Vercel, API Gateway, Cognito); buckets refuse plain HTTP; HSTS header for a year.
5. **Encryption at rest:** our own **KMS key** on top of S3's default encryption, for data, Athena results, logs and SNS.
6. **Least privilege (IAM):** the API role can read only `tables/*`; the CI user can deploy code but cannot change IAM or KMS. Secrets live in GitHub's encrypted `production` environment, never in the code.
7. **Security review** (`report/QA_SECURITY_REVIEW.md`): 10 security findings fixed (account enumeration, a vulnerable library, an over-broad deploy policy...).
8. **Cost** (report section 10): $0.50 spent so far; ≈ $4.50/month to keep running (S3 ≈ $2.40, KMS $1, CloudWatch ≈ $0.50, one Spark run ≈ $0.20); ways to cut it (one copy of the data, zstd, Spot instances for Spark).

**Demo (≈3 min):** open the live URL → sign in → walk through 2–3 tabs and the filters → in a terminal `curl https://nyc-taxi-app.vercel.app/api/meta` → **401** → show the Cognito user pool, the KMS key and the API role's policy in the console.

**Likely questions**
- *What happens if someone calls the API without logging in?* API Gateway returns 401 before Lambda even runs.
- *Why check the token twice?* If the gateway were ever misconfigured, the API still refuses.
- *Where are passwords stored?* Only in Cognito (hashed by AWS); we never see them.
- *What does least privilege mean here?* Each role has only the permissions its job needs: e.g. the API can't read raw data.
- *Why Lambda and not a VM?* Traffic is spiky and often zero: Lambda scales automatically and costs nothing when idle.
- *Why Vercel if everything else is AWS?* CloudFront is blocked on the new account; Vercel gives a CDN and a readable address while login, API and data stay on AWS.

### Member 3: Infrastructure, automation and operations

**What you explain:** how everything is created and deployed without manual steps, how it scales, and how we know when something breaks.

1. **Infrastructure as Code** (`infra/terraform/`): Terraform creates every AWS resource (buckets, KMS key, Cognito, Lambda, API Gateway, IAM roles, EC2 launch template, Athena, dashboard, alarms, SNS, budget). State is stored in S3 with a lock table. Rebuilding = `terraform apply`.
2. **CI/CD** (GitHub Actions):
   - `ci.yml` on every push: 55 tests, `terraform fmt` + `validate`, builds the Lambda package and checks it answers `/api/health`.
   - `deploy.yml` on push to `main`: builds and uploads the API to Lambda, publishes the site to Vercel, then **smoke-tests the live URLs** (pages 200, `/api/meta` 401 with and without a forged token, security headers present).
   - `ingest.yml` and `pipeline.yml`: one-click data download and Spark run.
3. **Scalability:** Lambda scales out per request. **Load test** (`scripts/loadtest.sh`, Locust): 200 users × 4 min, 39,646 requests, 0 failures, p95 290 ms; CloudWatch shows Lambda going from 0 to 67 concurrent copies with 0 throttles.
4. **Monitoring:** dashboard `nyc-taxi-operations` + 5 alarms (traffic spike > 600 requests/min, p95 latency > 1.5 s, 5xx errors, Lambda throttles, Lambda errors) → SNS → email. The traffic-spike alarm **fired during the load test** and the email arrived. Budget alerts at $20/month.
5. **Testing and QA** (`report/QA_REPORT.md`): 55 tests and 69 issues tracked with cause, fix and verification.

**Demo (≈3 min):** start the load test → while it runs, show a green GitHub Actions deploy run and the Terraform files → open the CloudWatch dashboard (concurrency rising, latency flat) → show the alarm in ALARM state and the alarm email.

**Likely questions**
- *What is Infrastructure as Code and why use it?* Infrastructure described in files, versioned in Git and recreated identically with one command; no clicking in the console.
- *How does the app scale?* Lambda starts more copies as requests arrive (up to the account limit of 400 concurrent); API Gateway and S3 scale automatically.
- *What proves it?* The load test: 200 users, 0 failures, concurrency 0 → 67 on the dashboard.
- *What happens when the alarm fires?* CloudWatch → SNS → email to the team.
- *What happens if a deploy breaks the site?* The smoke test at the end of `deploy.yml` fails, the run turns red and we see it immediately.
- *How do you keep secrets out of Git?* The AWS key and Vercel token are encrypted GitHub secrets in a `production` environment that only `main` can use.

---

## 5. Demo running order (10 minutes)

| Time | Who | What |
|---|---|---|
| 0:00–0:45 | 1 | Problem, users, the live URL; architecture diagram in one sentence per layer |
| 0:45–3:15 | 1 | Pipeline: S3 folders → Spark on EC2 (run history) → Athena query → validation result |
| 3:15–6:15 | 2 | Sign in on the live URL, 2–3 dashboard tabs; `curl` → 401; Cognito, KMS key, IAM role |
| 6:15–9:15 | 3 | Load test running → CloudWatch dashboard scaling → alarm email; green deploy run + Terraform |
| 9:15–10:00 | 1 | Wrap-up: cost per month, one lesson learned (GCP → AWS move, plan B) |

Start the load test at 5:00 (about 1 minute before Member 3's slot) so the dashboard has data and the alarm fires during Member 3's part. **The full run sheet** (tabs to open, exact commands, what to say, fallbacks, who answers what) is `deliverables/B_Live_Demo.pdf`; run `scripts/demo_preflight.sh` 30 minutes before (must end "11 passed, 0 failed").

---

## 6. Before the demo (open items)

- [ ] **Evaluation form:** names and IDs are filled in; team number and project number are blank on `report/forms/SET472_Evaluation_Form_filled.pdf`, to write by hand.
- [x] **Report updated to the live setup** (8 Dec): plan B and Vercel throughout, new architecture diagram, measured cloud numbers, live security checks (`report/security_checks_cloud.txt`), Athena cross-check passed for all 278 months (`report/athena_check_cloud.txt`), real spend $0.50.
- [x] **Report figures** (8 Dec): CloudWatch during the load test (Figure 2), the traffic-spike alarm firing (Figure 3) and a green Deploy run (Figure 4), in `report/figures/`.
- [x] **AWS Pricing Calculator (Member 2):** section 10.2 scenario built at calculator.aws: $4.53/month, $54.36 for 12 months; screenshot is Figure 5 in `report/REPORT.md`.
- [x] **Repository made public** (8 Dec), after checking its whole history for secrets: none found; a committed Terraform plan file holding the alert email was removed from the history first.
- [x] **Deliverables folder** (8 Dec): `deliverables/A_Report.pdf` (cover + 11 pages), `deliverables/B_Live_Demo.pdf` (run sheet), and source code = the repo README. Dry run on 8 Dec: preflight 11/11, small live load test 0 failures, Athena demo query OK, `terraform plan` no changes.
- [x] **Names and IDs on the report** (9 Dec): Mohamed Hani Mohamed 192200288 (Member 1, team leader), Hazem Mohamed 192200106 (Member 2), Mahmoud Ayman 192200089 (Member 3), in `report/team.json`; the report, tech stack and this guide are rebuilt. Team and project number are still blank on the cover.
- [ ] Team number and project number: add them to `report/team.json` and run `python scripts/build_report_pdf.py`; also on the printed evaluation form.
- [ ] Each member: sign in on the live URL once on your own laptop, and rehearse your 3 minutes with a timer.
