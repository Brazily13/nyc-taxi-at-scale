# NYC Taxi at Scale: Big-Data Analytics on AWS

**Cloud Computing, end-of-year project plan (v4: moved from Google Cloud to AWS on 25 Nov; built around the official requirements and 15-mark rubric)**

> 📍 Live progress and the exact stopping point are in **[STATUS.md](STATUS.md)**.

> **Platform change (25 Nov 2026).** The project was built for Google Cloud first. Google denied the free-trial sign-up on 23 Nov (a fraud check on the payment card), so on 25 Nov the project moved to an AWS account on the **free plan** ($100 credits, home Region **eu-north-1**). Nothing had been deployed on Google Cloud. The free plan's rules shaped the AWS design: Amazon EMR is paid-plan only (so Spark runs on **AWS Glue**), and IAM OIDC providers are blocked (so CI uses one least-privilege IAM user key). The mapping is in §2; the problems met during the move are issues 44–56 in the [QA report](report/QA_REPORT.md).

> **One-line pitch:** PySpark on serverless **AWS Glue** processes two billion NYC taxi and Uber/Lyft trips (2019 to today). Validated results are published to **S3** as tables (also queryable with **Athena**) and served through a **login-protected web dashboard** (**Amazon Cognito**). The API runs on **AWS Lambda** behind **API Gateway** (serverless, auto-scaling), and the site on **CloudFront** (CDN). Everything is deployed by **Terraform + GitHub Actions** and watched by **CloudWatch** dashboards and alarms.

---

## 0. How we get all 15 marks

This is how the grade is calculated. For each criterion: what full marks needs, what we build, the evidence we show, and the owner (roles in §11).

| # | Criterion | Marks | Full marks when… | What we build / show | Evidence (report + demo) | Owner |
|---|---|---|---|---|---|---|
| 1 | **Working live deployment** | **3** | App runs on a public URL during the demo; all main features work | `https://<id>.cloudfront.net`: login → 7 dashboard pages, all served live from the published result tables through the Lambda API | Live URL in demo; smoke test in the deploy pipeline; open the site a few minutes before the demo so Lambda is warm | C |
| 2 | **Use of cloud services** | **2** | 3+ services, well chosen, correctly integrated | **11 services:** AWS Glue, S3, Athena + Glue Data Catalog, Lambda, API Gateway, CloudFront, Cognito, CloudWatch, SNS, EventBridge, KMS (+ AWS Budgets, IAM) | Architecture diagram; console walkthrough showing data flowing S3 `raw/` → Glue → S3 `results/` + `tables/` → Lambda → browser, plus an Athena query over the curated data | A + B |
| 3 | **Security** | **2** | Authentication, encryption and least privilege in place **and shown** | Login (Cognito); the token is checked twice: API Gateway's JWT authorizer, then the API itself (RS256 signature, issuer, audience, expiry, token type) · HTTPS only · encryption at rest with our own **AWS KMS key** on the data bucket, Athena results, Glue output and logs, log groups and the alert topic · 3 dedicated identities with minimal permissions (Glue role, API role, CI user) · one CI access key, because the free plan blocks keyless login: least privilege, kept in encrypted GitHub secrets, deleted after the demo | Demo: an API call without a token → 401 · IAM page · KMS key on the bucket · a "denied" test (IAM policy simulator: the API role can't read `raw/`) | B |
| 4 | **Scalability and monitoring** | **2** | Load test proves scaling; dashboard and a working alert shown | **Locust load test** ramps to 200 virtual users → Lambda scales from 0 to N concurrent executions (account quota 400) · CloudWatch dashboard (requests, p95 latency, concurrent executions, errors, Glue job time) · 5 alarms emailed to the team through SNS | Graph of concurrent executions and latency vs load; screenshot of the alarm email; **live in demo**. Bonus: Glue 2 → 5 → 10 worker speedup chart | C + D |
| 5 | **Automation** | **1** | CI/CD or IaC deploys the project **without manual steps** | **Both:** Terraform creates all infrastructure (applied by the project lead); GitHub Actions tests, builds and deploys (Lambda → S3 → CloudFront → smoke test), loads the data and runs the pipeline | Demo: push a commit → CI and Deploy go green → change visible on the live site | D |
| 6 | **Report quality** | **3** | Clear architecture diagram, justified models, realistic cost estimate, well written | 8–12 pages following §12; diagram drawn in draw.io; cost from the **AWS Pricing Calculator** (exported link + screenshot) | The report | All (editor: A) |
| 7 | **Demo and Q&A** | **2** | Clear, on time; every member explains their part confidently | Rehearsed 10-minute script (§13); each member owns one area and presents it; backup recording | Rehearse twice with a timer | All |
| | **Total** | **15** | | | | |

### Mandatory requirements checklist (from "Requirements for every project")

| Req | What it asks | How we meet it | Status (local · cloud) |
|---|---|---|---|
| 1 Live deployment | Public cloud + public URL during demo | CloudFront URL → API Gateway → Lambda on AWS | ✅ runs locally · ☐ cloud |
| 2 ≥ 3 cloud services | Compute + storage/managed DB + one more (serverless, CDN, queue, AI, monitoring) | Compute: Glue, Lambda · Storage: S3 · Managed query layer: Athena + Glue Data Catalog · Serverless: Lambda, API Gateway · CDN: CloudFront · Monitoring: CloudWatch + SNS | ✅ all coded in Terraform (`terraform validate` passes) · ☐ applied |
| 3 Security | Login, encryption in transit + at rest, least-privilege IAM | Cognito · HTTPS/TLS · customer-managed KMS key · one IAM role per component + a least-privilege CI user | ✅ login, 401, real token checks and headers tested · ☐ KMS/IAM applied |
| 4 Scalability | Auto-scaling or serverless, proven with a short load test (screenshots/graph) | Lambda auto-scaling + Locust load test graph | ✅ local load test · ☐ Lambda scaling graph |
| 5 Monitoring | Dashboard of key metrics + ≥ 1 working alert | CloudWatch dashboard + 5 alarms + Glue failure rule + budget alert (the traffic-spike alarm fires during the load test) | ✅ dashboard + alarms in Terraform · ☐ alarm fired |
| 6 Automation | CI/CD **or** IaC | Terraform **and** GitHub Actions | ✅ Terraform valid, CI green · ☐ deploy run |
| 7 Report | Architecture diagram, service model (IaaS/PaaS/SaaS/FaaS), deployment model with justification, monthly cost from the provider's pricing calculator | §3, §4, §10, §12 | ✅ draft written ([report/REPORT.md](report/REPORT.md)) · ☐ AWS screenshots + AWS Pricing Calculator |

### Deliverables checklist

- **A. Report (8–12 pages)**, draft in [report/REPORT.md](report/REPORT.md): ◐ cover (names + IDs missing) ✅ problem + target users ✅ architecture diagram ([report/architecture.svg](report/architecture.svg), redrawn for AWS) ✅ service + deployment model with justification ◐ security, scaling and monitoring design (written; cloud evidence on cloud day) ◐ monthly cost + how to reduce it (estimate; AWS Pricing Calculator on cloud day) ✅ challenges and lessons learned ◐ each member's contribution (to confirm) ✅ short QA summary in the report; full **testing and QA report** separately in [report/QA_REPORT.md](report/QA_REPORT.md) (all 56 issues and when each was fixed)
- **B. Live demo (10 min + 5 min Q&A):** ☐ app from public URL ☐ architecture + cloud console ☐ load test, monitoring dashboard and an alert ☐ pipeline/IaC in action ☐ every member answers at least one question
- **C. Source code:** ✅ Git repository link (private for now) ✅ README explaining how to deploy (AWS)

---

## 1. Problem statement and target users

**Problem.** New York's taxi and rideshare trip records are public but huge: about two billion rows since 2019, with schemas that change from year to year. Non-engineers can't explore them, and ad-hoc analyses often contain errors nobody checks. People who need answers ("Did congestion pricing speed up Manhattan traffic?" "When and where do drivers earn the most?") have no trustworthy, easy-to-use source.

**Solution.** A cloud pipeline turns the raw records into validated, aggregated insights, and a secure web dashboard presents them.

**Target users**
- **City transport planners and policy analysts:** congestion pricing impact, traffic speeds, demand by zone and hour.
- **Taxi and rideshare drivers:** busiest zones and hours, fares and tips.
- **Journalists, researchers and students:** trusted numbers with documented data quality.

---

## 2. Architecture

```
                     ┌──────────────────────── BATCH (big data) ─────────────────────────┐
 TLC public site ─(ingest.yml)─► S3 raw/ ──► AWS Glue (PySpark) ──► S3 curated/, results/
   (monthly Parquet)          KMS-encrypted  clean → aggregate           │ tools/load_athena.py
                                             serverless Spark 3.5        ▼
                                                        S3 tables/ (10 result tables, ~2 MB)
                                                        + Glue Data Catalog `tlc` ◄── Athena (SQL validation, ad-hoc analysis)
                     └───────────────────────────────────────────┬───────────────────────┘
                                                                 │ read directly, cached 1 h
 User's browser ──HTTPS──► CloudFront (CDN) ──► S3 site bucket   ▼
      │                        │                (private, OAC)  Lambda: FastAPI (Mangum)
      │                        └── /api/* ──► API Gateway ─────► auto-scales 0 → N
      │                                       JWT authorizer    checks the ID token again
      └── login ──► Amazon Cognito (ID token)                    │ metrics + logs
   CloudWatch dashboard + 5 alarms ◄─────────────────────────────┘ (also Glue, Athena)
   alarms + EventBridge (Glue job failed) ──► SNS topic (KMS) ──► team inbox      AWS Budgets $20 ──► email

 Automation: GitHub Actions (one least-privilege IAM user key; the free plan blocks keyless OIDC login)
            ├─ ci.yml       : pytest, terraform fmt + validate, build the Lambda zip and call it with an API Gateway event
            ├─ deploy.yml   : zip → S3 → Lambda → config.json + site → S3 → CloudFront invalidation → smoke test
            ├─ ingest.yml   : (manual) TLC → S3 raw/ + independent raw row counts
            └─ pipeline.yml : (manual) Glue clean → Glue aggregate → publish tables (S3 + Athena) → validation checks
 Terraform (applied by the project lead): every resource above; state in S3 with a DynamoDB lock table
```

**Network:** everything public-facing is HTTPS only. CloudFront redirects HTTP to HTTPS for the site, accepts only HTTPS on `/api/*`, and reaches API Gateway over HTTPS (TLS 1.2). Every API route except `/api/health` needs a valid Cognito token, checked by API Gateway and again by the API. The data lake is never public: Block Public Access, no ACLs, a bucket policy that refuses non-HTTPS requests, and access only through our IAM identities. The site bucket is private too; only this CloudFront distribution can read it (Origin Access Control). There are no VMs or VPCs to manage: Glue, Lambda, Athena and API Gateway are serverless, so there are no public IPs or SSH ports to protect.

### What changed in the move from Google Cloud (25 Nov)

| Role | Before (GCP) | Now (AWS) | Why this choice |
|---|---|---|---|
| Spark processing | Dataproc ephemeral cluster | AWS Glue 5.0 jobs (Spark 3.5, Python 3.11) | EMR is paid-plan only; Glue runs the same PySpark code |
| Data lake | Cloud Storage | S3 (`raw/`, `curated/`, `results/`, `tables/`, `code/`, `athena-results/`, `tmp/`) | |
| Query layer | BigQuery | Athena + Glue Data Catalog; the API reads the published tables straight from S3 | Athena allows 20 concurrent queries in this account (QA issue 52) |
| API | Cloud Run | Lambda (FastAPI via Mangum) behind API Gateway HTTP API | App Runner isn't offered on the free plan |
| Front end + CDN | Firebase Hosting | private S3 bucket + CloudFront | |
| Login | Firebase Auth | Amazon Cognito | |
| Monitoring | Cloud Monitoring | CloudWatch + SNS + EventBridge + AWS Budgets | CloudWatch Synthetics isn't on the free plan, so there is no uptime check |
| Encryption keys | Cloud KMS | AWS KMS | |
| CI login | Workload Identity Federation (keyless) | one least-privilege IAM user key | the free plan denies `iam:*Provider*` |
| Region | `us-central1` | `eu-north-1` (Stockholm) | the free plan allows regional resources only in the home Region |

### Cloud services used

| Service | Role | Category |
|---|---|---|
| **AWS Glue (Spark jobs)** | Serverless Spark for the big-data processing: `nyc-taxi-clean`, `nyc-taxi-aggregate` | Compute (batch) |
| **Amazon S3** | Data lake: raw → curated → results → tables, job code; private bucket for the site | Storage |
| **Amazon Athena + Glue Data Catalog** | SQL over the curated trips and the result tables: second-engine validation, ad-hoc analysis | Managed query service |
| **AWS Lambda** | FastAPI backend, serverless and auto-scaling | Serverless compute (FaaS) |
| **Amazon API Gateway (HTTP API)** | Public API endpoint: JWT check, throttling, access logs | Serverless |
| **Amazon CloudFront** | Static front end on a global CDN with TLS; routes `/api/*` to API Gateway; security headers | CDN |
| **Amazon Cognito** | User sign-up (email code) and login | Security (SaaS) |
| **Amazon CloudWatch** | Dashboard, alarms, logs | Monitoring |
| **Amazon SNS + EventBridge** | Alert emails; Glue job-failure events | Messaging |
| **AWS KMS** | Customer-managed encryption key | Security |
| **AWS Budgets** | Monthly budget with email warnings | Cost management |

---

## 3. Service model (IaaS / PaaS / SaaS / FaaS) with justification

| Component | Model | Why this model |
|---|---|---|
| AWS Glue | **PaaS / serverless Spark** (AWS runs Spark; we choose the number of workers per run) | Running Spark on raw EC2 VMs (IaaS) would mean installing and tuning Hadoop ourselves, and the managed cluster service (EMR) needs the paid plan. Glue starts workers for each run, bills per second (1-minute minimum) and stops when the job ends: nothing to create or delete. |
| Lambda + API Gateway | **FaaS / serverless** | Traffic to a dashboard is spiky and often zero. Lambda costs nothing when idle and adds instances (concurrent executions) automatically under load, which is exactly what requirement 4 asks for. API Gateway adds the login check and throttling without a server. |
| Athena + Glue Data Catalog | **Serverless PaaS (query as a service)** | No database server to size or patch; we pay per data scanned. SQL over the same Parquet files makes independent validation easy. |
| S3 | **IaaS** (storage infrastructure) | Cheapest durable storage for raw Parquet; Glue, Athena and Lambda read it directly. |
| Cognito, CloudFront, CloudWatch, SNS | **SaaS** | Security, content delivery and monitoring are hard to build correctly. Using managed products is safer and free or nearly free at our scale. |

**Why not IaaS for everything (EC2 VMs + self-hosted Spark/Postgres)?** More operational work, always-on cost, and manual scaling. For a student team with limited time and budget, managed and serverless services give better reliability per hour of effort.

## 4. Deployment model with justification

**Public cloud (AWS), single Region `eu-north-1` (Stockholm).**
- The trip data is public and contains no personal data (the only personal data is users' sign-in emails, which Cognito stores), so there is no regulatory need for a private or hybrid cloud.
- The workload is **bursty**: big compute for under an hour, then nothing. Public cloud elasticity and per-second billing fit this; owning hardware would sit idle.
- The free plan's **$100 credits** pay for it, and a free-plan account can't be charged.
- `eu-north-1`: the free plan allows regional resources only in the project's home Region, which AWS sets to `eu-north-1` for Egypt. Global services (CloudFront, IAM, Budgets) are used through `us-east-1`, as AWS requires. Users reach the site through CloudFront's edge locations.
- Considered and rejected: **private cloud** (no hardware, no need), **hybrid** (nothing on-premises to connect), **multi-cloud** (complexity without benefit at this scale), **staying on Google Cloud** (the free trial was denied, and waiting for Google's review would have used up the remaining days).

---

## 5. Data pipeline (big-data core, already built)

- `jobs/clean.py` reads each monthly file separately (types change across years), maps it to one unified schema, and tags every row with the first quality rule it fails (`dq_reason`). Output: partitioned Parquet in `curated/`.
- `jobs/aggregate.py` computes 10 result tables (monthly trips, hour × weekday, zones, boroughs, tips, speeds, airports, Manhattan, data quality, zone-month counts), each written as a single CSV.
- The same code runs locally and on **AWS Glue 5.0**. The only change for Glue: the jobs ignore the extra arguments Glue adds (`--JOB_ID`, `--TempDir`, …) instead of failing on them.
- `pipeline.yml` / `infra/run_pipeline.sh`: upload the job code → Glue **clean** → Glue **aggregate** (S / M / L = 2 / 5 / 10 G.1X workers; a G.1X worker is 4 vCPU, 16 GB, 1 DPU) → `tools/load_athena.py` publishes the results to `tables/` (the files the API reads) and as Athena tables, plus `curated_trips` over the curated Parquet with partition projection → validation checks. Nothing to create or delete: Glue stops billing when a job ends.
- **Spark vs MapReduce:** the same count runs through the Hadoop Streaming mapper and reducer, as `map | sort | reduce` (Hadoop Streaming's contract), and the outputs must be identical. This comparison runs **locally** (`infra/run_mapreduce.sh`), because Hadoop MapReduce on AWS would need EMR (paid plan). ✅ Ran 25 Nov on yellow 2023 (36.5M trips): outputs identical (3,017 keys); MapReduce 35 s vs Spark 9 s (`report/mr_benchmarks.csv`).
- **Glue scaling experiment:** 2 / 5 / 10 workers × 2 repeats on 2 years (`infra/scaling_experiment.sh`). Speedup and cost per run go into the report as extra scaling evidence.

### Data validation (part of "all main features work" and report quality)

| Layer | Pass condition |
|---|---|
| Unit + end-to-end tests on hand-built data (schema drift, nanosecond timestamps, every rule) | 14 Spark tests pass (✅ passing now; 51 tests in total) |
| Row accounting per month | total = valid + Σ rejected |
| Independent raw counts from Parquet metadata | exactly equal to Spark totals |
| Second engine: Athena SQL over the same curated Parquet (`validation/athena_checks.sql`) + MapReduce (local) | counts identical |
| Sanity rules (COVID drop, rush hours, JFK/LGA top zones, Manhattan top borough) | all hold |
| Reproducibility | identical output files on rerun |

---

## 6. Security design

| Requirement | Implementation | How we show it |
|---|---|---|
| **Authentication** | Amazon Cognito user pool (email + password, 8-character minimum, a 6-digit email code confirms new accounts). The front end (`web/public/auth.js`, plain `fetch`, no SDK) gets an ID token. **API Gateway's JWT authorizer** checks it before Lambda runs, and **the API checks it again** on every `/api/*` call (RS256 signature from the pool's public keys, issuer, audience = our web client, expiry, `token_use` = `id`). Without a valid token the API returns 401. | Demo: logged out → login page; `curl` the API without a token → **401** |
| **Encryption in transit** | HTTPS only: CloudFront serves TLS with AWS's certificate and redirects HTTP to HTTPS, with an HSTS header; API Gateway and Cognito are HTTPS-only; both bucket policies deny non-HTTPS requests. | Browser padlock + certificate details; `curl -I http://…` → redirect |
| **Encryption at rest** | S3 encrypts everything at rest by default. We add a **customer-managed AWS KMS key** (`alias/nyc-taxi-data`, yearly automatic rotation) for the data bucket, Athena query results, Glue job output and logs, CloudWatch log groups and the SNS alert topic. | Bucket properties and the KMS key page |
| **Least privilege (IAM)** | One identity per component (below), each limited to specific resources and S3 prefixes; no admin policies; the CI user can't change IAM, KMS or any Terraform-managed setting. | IAM page screenshot + Terraform code + a "denied" test in the IAM policy simulator |
| Extras | Block Public Access + no ACLs on both buckets; the site bucket is readable only by our CloudFront distribution; API Gateway throttling (300 requests/s, burst 600); Athena refuses any query over 25 GB; secrets never in Git; CloudTrail event history (on by default). | |

**IAM identities:**

| Identity | Used by | Permissions (scope) |
|---|---|---|
| `nyc-taxi-glue-jobs` (role) | Glue jobs | AWS's base Glue role (logs, metrics) · read `raw/`, `code/`, `curated/` · write `curated/`, `results/`, `tmp/` (**our bucket only**) · our KMS key · `/aws-glue` log groups |
| `nyc-taxi-api` (role) | Lambda | Read **only** `tables/*` in the data bucket · KMS decrypt · its own log group. **Can't read `raw/` or `curated/`.** (Athena and Glue Data Catalog rights are added only if the API is switched to its optional Athena backend.) |
| `nyc-taxi-ci` (IAM user) | GitHub Actions | Update **this** Lambda function's code · sync the web bucket · invalidate **this** distribution · put `raw/` and `code/` · read `results/` and `curated/` · write `tables/` and `athena-results/` · start and read the two Glue jobs · manage tables in catalog database `tlc` · run Athena in workgroup `tlc`. Can't delete `raw/` or `curated/`, can't touch IAM or KMS. Its access key is created with the CLI (never in Terraform state), stored as encrypted GitHub secrets, and deleted after the demo. |

Terraform itself is applied by the project lead with their own credentials.

## 7. Scalability design and load test

- **Lambda** API: Python 3.12, 1024 MB, 29 s timeout. Each instance handles one request at a time, so Lambda adds instances (concurrent executions) automatically as load grows, and scales to zero when idle. The account's quota is **400 concurrent executions** (checked in Service Quotas on 25 Nov; AWS's default is 1,000), enough for the 200-user test.
- The API reads its result tables (about 2 MB) **straight from S3** and keeps them in memory for an hour per instance. It does not query Athena per request: the account allows only 20 concurrent Athena queries, and a burst of new instances would queue on that limit (QA issue 52).
- **API Gateway** throttles the whole API at 300 requests/s steady and 600 burst, to protect the credits from abuse.
- **Load test** (`loadtest/locustfile.py`, run with `scripts/loadtest.sh https://<id>.cloudfront.net 200 4`): creates and confirms one Cognito test user, signs it in, then starts 7 virtual users per second up to **200** and keeps them running for 4 minutes in total against the main API endpoints (0.5–2 s think time).
- **Throttle sized for the load test:** in the local test, 50 users sent about 41 requests/s, so 200 users send roughly 165/s. The limit was raised from 100/s to 300/s (burst 600) on 25 Nov so the load test measures Lambda scaling instead of API Gateway rejections (429); 300/s still caps what abuse can cost.
- **Evidence:** a CloudWatch chart of **concurrent executions rising with load** while p95 latency stays under target, plus the Locust HTML report (requests/s, p95, error rate < 1%).
- **Batch scalability (extra):** Glue 2 → 5 → 10 worker speedup chart; the Glue Flex execution class as a cost option.

## 8. Monitoring and alerts (all defined in Terraform)

**Dashboard `nyc-taxi-operations`** with these widgets:
- API Gateway: requests per minute (all, 4xx, 5xx), latency p50/p95/p99
- Lambda: **concurrent executions** and throttles, p95 duration and invocations
- Glue: elapsed time of each pipeline job
- Athena: data scanned per query
- Alarm status of all 5 alarms

**Alarms** (SNS topic → team email; the subscription must be confirmed once):
1. **Traffic spike:** more than 600 API requests per minute (10/s). **Fires reliably during the load test** (the demo alert).
2. **High latency:** API p95 > 1.5 s for 2 minutes.
3. **Server errors:** more than 5 API 5xx responses per minute, 2 minutes in a row.
4. **Lambda throttled:** any throttled request in a minute.
5. **Lambda errors:** any crash or timeout in 5 minutes.

Plus: an **EventBridge rule** emails when a Glue job ends FAILED, TIMEOUT or ERROR, and **AWS Budgets** emails at 50 / 90 / 100% of $20 a month (actual) and at 100% forecast, with credits excluded so real usage shows. There is no uptime check: CloudWatch Synthetics isn't on the free plan, so the 5xx and Lambda-error alarms cover failures instead.

## 9. Automation

- **Infrastructure as Code: Terraform** (`infra/terraform/`, AWS provider 6.x) creates the KMS key, both buckets (encryption, public access block, HTTPS-only policy, lifecycle rules), the Glue jobs, role and security configuration, the Glue Data Catalog database and Athena workgroup, the Cognito user pool and web client, the Lambda function, role and log group, API Gateway with the JWT authorizer and throttling, CloudFront with Origin Access Control and the security-headers policy, the CI user and its policy, the SNS topic, alarms, dashboard, EventBridge rule and budget. State is stored in an S3 bucket (versioned, encrypted) with a DynamoDB lock table, both created by `infra/bootstrap_aws.sh`. The project lead applies it.
- **CI/CD: GitHub Actions**
  - `ci.yml` (every push and PR): pytest (51 tests), `terraform fmt -check` + `validate`, build the Lambda package and call it with an API Gateway event (`/api/health` → 200).
  - `deploy.yml` (push to `main` that changes `api/` or `web/`): build the zip → `s3://<data bucket>/code/lambda/` → update the Lambda code → write `config.json` → sync the site to S3 → CloudFront invalidation → smoke test (`/`, `/config.json`, `/api/health` 200; `/api/meta` 401 without a token and with a forged one; HSTS and CSP headers present).
  - `ingest.yml` (manual button): TLC → GitHub runner → `s3://<data bucket>/raw/` (cloud to cloud; skips months already there; checks every Parquet footer) + independent raw row counts.
  - `pipeline.yml` (manual button; S/M/L workers, years): upload job code → Glue clean → Glue aggregate → `tools/load_athena.py` → pull results → `check_results.py`; results and benchmarks uploaded as artifacts.
- **The only manual steps:** a one-time setup of about 20 minutes (README §2): `infra/bootstrap_aws.sh`, `terraform apply`, create the CI user's access key and add the GitHub secrets and variables, confirm the SNS subscription email.

---

## 10. Cost

All figures below are **estimates** for planning. `[TODO cloud day]` The report must use the official **AWS Pricing Calculator** export (calculator.aws, priced for eu-north-1), with a link and screenshot.

### (a) What the project will actually spend (free-plan credits)

| Item | Estimate |
|---|---|
| Glue: full run (2019–2026, 10 × G.1X, about 30–45 min; ~$0.44 per DPU-hour, billed per second, 1-minute minimum) | ≈ $2.2–3.3 per run |
| Glue: scaling experiment (2 / 5 / 10 workers × 2 repeats on 2 years) | ≈ $2–4 |
| S3 (~100 GB: ~44 GB raw + ~58 GB curated) | ≈ $2.5 per month |
| Athena (validation queries scan a few GB; the dashboard tables are 2 MB) | < $0.50 |
| Lambda, API Gateway, CloudFront, Cognito (Essentials, 10,000 monthly active users free), SNS email, EventBridge | ≈ $0 (free tiers at demo traffic) |
| KMS key; 5 CloudWatch alarms; dashboard (first 3 free); DynamoDB lock table | ≈ $1 + $0.50 + $0 + ~$0 per month |
| **Total for the project period** | **roughly $10–15 of the $100 credits** |

### (b) Monthly running cost for the report (must come from the AWS Pricing Calculator)

Steady-state scenario: about 1,000 dashboard users per month, the app idle the rest of the time, data kept in S3. A data refresh (one full Glue run) is extra.

| Service | Assumption | ≈ $/month |
|---|---|---|
| S3 | ~100 GB (raw moves to STANDARD_IA after 30 days) | ~2.5 |
| AWS KMS | 1 customer-managed key | 1 |
| CloudWatch | 5 alarms; 1 dashboard (first 3 free); logs | ~0.5 |
| Athena | occasional validation queries; the app doesn't use it | < 0.5 |
| Lambda, API Gateway, CloudFront, Cognito, SNS, EventBridge | ~1,000 users/month, within free tiers | ~0 |
| DynamoDB (Terraform lock table) | on demand | ~0 |
| **Total** | | **≈ $5 / month**, mostly S3 storage |
| + each full data refresh | Glue, 10 × G.1X, 30–45 min | + ~$2.2–3.3 |

**How to reduce cost (report section):** the Glue Flex execution class (~$0.29 per DPU-hour) for runs that can wait; fewer workers; delete `raw/` after validation, or keep only `curated/`; lifecycle rules (`raw/` → STANDARD_IA after 30 days; `tmp/` and `athena-results/` deleted after 7 days); partitioned Parquet with partition projection, so Athena reads only the needed data; the API reads 2 MB of tables from S3 and caches them for an hour; Lambda and API Gateway cost nothing when idle; Athena's 25 GB per-query limit.

---

## 11. Team roles (every member presents and answers on their area)

**Team of 3.** The project lead builds and runs the system; the other two members are busy with other projects. Each person still **presents and defends one area** (the rubric requires every member to answer at least one question), so each needs a 30-minute walkthrough of their area before the demo.

| Member | Builds | Owns for the report + demo (must be able to explain) |
|---|---|---|
| **1: Project lead** | Everything (pipeline, app, Terraform, CI/CD) | Architecture, data pipeline + validation, live deployment, automation (Terraform + GitHub Actions) |
| **2** | Reviews and runs QA | **Security** (Cognito login + 401, HTTPS, KMS key, IAM roles and CI user, policy-simulator "denied" test) + **cost estimate** (runs the AWS Pricing Calculator, writes the cost section) |
| **3** | Reviews and runs QA | **Scalability + monitoring** (runs the load test in the demo, shows the CloudWatch dashboard and the alarm email) + challenges and lessons learned |

*(Roles A–D used elsewhere in this plan map to: A and D = member 1, B = member 2, C = member 3.)*

## 12. Report outline (8–12 pages)

| Section | Pages | Rubric link |
|---|---|---|
| Cover: title, team names and IDs | 1 | Deliverable A |
| 1. Problem statement and target users | 0.5 | Deliverable A |
| 2. Architecture diagram (front end, back end, services, network) + data flow | 1.5 | Report quality |
| 3. Service model and deployment model, with justification | 1 | Req 7 |
| 4. Big-data pipeline and validation results | 1.5 | Features, report |
| 5. Security design with evidence (screenshots) | 1 | Security |
| 6. Scalability: load-test graph + Glue speedup | 1 | Scalability |
| 7. Monitoring: dashboard + alarm screenshots | 0.75 | Monitoring |
| 8. Automation: Terraform + pipelines | 0.5 | Automation |
| 9. Monthly cost (AWS Pricing Calculator) + how to reduce it | 1 | Req 7 |
| 10. Challenges and lessons learned (incl. the move from Google Cloud to AWS) | 0.5 | Deliverable A |
| 11. Member contributions | 0.25 | Deliverable A |
| Appendix: repo link, dashboard URL | — | Deliverable C |
| *Separate:* testing and QA report ([report/QA_REPORT.md](report/QA_REPORT.md)) | not counted | Supports security, features, report quality |

## 13. Demo script (10:00)

| Time | Who | What |
|---|---|---|
| 0:00–1:00 | A | Problem and users; open the **public CloudFront URL**, sign up (email code) / log in |
| 1:00–3:00 | C | Walk through the dashboard: COVID drop, rideshare takeover, congestion pricing, best zones and hours |
| 3:00–5:00 | B | Architecture diagram → AWS console: S3 bucket (`raw/`, `curated/`, `results/`, `tables/`; Block Public Access; KMS encryption), Glue job runs, an Athena query on `curated_trips`, Lambda + API Gateway (JWT authorizer), CloudFront, Cognito users, KMS key; IAM policy simulator: the API role can't read `raw/` → **denied**; `curl` without a token → **401** |
| 5:00–7:30 | C + D | **Start the Locust load test** → CloudWatch dashboard: Lambda concurrent executions 0 → N, latency → **alarm email arrives** (SNS) |
| 7:30–9:00 | D | Push a small commit → GitHub Actions: CI → Deploy (Lambda, S3, CloudFront, smoke test) → site updates; show the Terraform code |
| 9:00–10:00 | A | Validation evidence (incl. the Athena cross-check), Glue speedup, monthly cost from the AWS Pricing Calculator, wrap-up |

Backups: a recorded video of each live step; open the site a few minutes before (warm Lambda); console tabs opened in advance (Region eu-north-1); a second logged-in browser tab; SNS subscription confirmed beforehand; start the load test at 5:00 sharp so the alarm has time to fire.

---

## 14. Repository layout

```
jobs/              Spark jobs (clean, aggregate) + Spark-vs-MapReduce (mr_compare.py, mapreduce/)
tests/             pytest: 51 tests (Spark pipeline, API, Cognito token checks, S3 + Athena backends, Lambda handler)
ingest/            download_tlc.sh (to a local folder or s3://)
validation/        raw_counts.py, check_results.py, athena_checks.sql
api/               FastAPI app; lambda_handler.py runs it on AWS Lambda (Mangum)
web/public/        static front end (HTML + Plotly.js + auth.js for Cognito, no SDK)
loadtest/          locustfile.py (Locust)
tools/             load_athena.py (publish results as tables), pull_results.sh
infra/terraform/   all AWS infrastructure, monitoring, alarms, IAM
infra/*.sh         bootstrap_aws.sh, run_pipeline.sh (Glue), scaling_experiment.sh, run_mapreduce.sh (local)
scripts/           dev.sh (local app + Cognito stand-in), run_local_pipeline.sh, loadtest.sh, build_lambda.sh
.github/workflows/ ci.yml, deploy.yml, ingest.yml, pipeline.yml
report/            report, QA report, security review, diagram, load-test and benchmark results
```

## 15. Timeline (deadline 28 Nov: build first, then QA; cloud at the end)

| When | Milestone | Done when… |
|---|---|---|
| **Day 1 (21 Nov)** | ✅ Spark pipeline + tests · ✅ API + login web app · ✅ Terraform + GitHub Actions written · multi-year data processed locally | App runs on localhost with login and real multi-year results; 28 tests pass |
| **Day 2 (22 Nov)** | ✅ Code on GitHub with CI green · ✅ local load test · ✅ report draft · ✅ full dataset (2.02B rows) · QA report | CI green; report sections drafted |
| **Day 3 (23 Nov): cloud on GCP** | ✗ Google denied the free-trial sign-up (fraud check on the card); support form sent | — |
| **25 Nov: move to AWS** | ✅ Code and Terraform converted (Glue, S3, Athena, Lambda + API Gateway, CloudFront, Cognito, KMS, CloudWatch, SNS, EventBridge, Budgets) · ✅ API reads tables from S3 (Athena query limit) · ✅ quotas checked (Lambda 400 concurrent executions, Athena 20 concurrent queries) · plan, QA report and security review updated | 51 tests pass; CI green; `terraform validate` passes; local app re-tested |
| **QA (teammates)** | Teammates test the app and scripts; report bugs | QA checklist passed |
| **Cloud day (AWS)** | 1. `infra/bootstrap_aws.sh` → 2. `terraform apply` → 3. CI access key + GitHub secrets/variables → 4. confirm the SNS email → 5. Ingest workflow → 6. Pipeline workflow → 7. Deploy workflow → 8. live URL → 9. cloud load test + alarm email → 10. screenshots → 11. AWS Pricing Calculator | Public URL works; alarm email received; all evidence captured |
| **Final day** | Report final · 2 timed demo rehearsals · backup recordings · delete the CI access key after the demo | Submitted by 28 Nov |

**Why cloud last still works:** all infrastructure is code (Terraform + workflows), so the cloud account is needed for about one day, and the credits are spent as late as possible. The move from Google Cloud showed the other side of this: changing provider meant rewriting the Terraform and the cloud adapters, not the pipeline or the dashboard (the Spark jobs only needed to ignore Glue's extra arguments). **Lesson:** sign up for the cloud account early, even if nothing is deployed until the end; the account itself was the risk that materialised. **Remaining risk:** problems found only on AWS. Mitigation: Terraform is validated, and CI builds the exact Lambda package and calls it with an API Gateway event; keep cloud day free.

## 16. Risks

| Risk | Mitigation |
|---|---|
| Free-plan limits (EMR, OIDC providers, Region, WAF with CloudFront, Synthetics) | The design already avoids them: Glue, one IAM user key, eu-north-1, API Gateway throttling, alarms instead of an uptime check |
| API Gateway throttle during the 200-user load test | Done 25 Nov: limit raised to 300 requests/s (burst 600), about 165/s expected (§7) |
| Lambda concurrency limit | Checked 25 Nov: 400 concurrent executions, enough for 200 users; the throttles alarm watches it |
| Athena concurrent-query limit (20 in this account) | The API reads its tables from S3, not through Athena (QA issue 52) |
| Credits run out or the free-plan period ends | Estimated $10–15 of $100; budget emails (credits excluded) at 50 / 90 / 100% of $20 and on forecast; Glue job timeout 180 min; Athena 25 GB per-query limit |
| Runaway or forgotten Glue job | Nothing to delete (no cluster); 180-minute timeout, one run at a time, no retries; EventBridge emails on failure |
| CI access key leaks | Least-privilege policy (can't touch IAM, KMS or delete data); encrypted GitHub secrets; delete the key after the demo |
| Demo network failure | Backup recordings; hotspot |
| Alarm doesn't fire in time | Low "traffic spike" threshold (600 requests/min), 1-minute period; SNS subscription confirmed beforehand; tested in rehearsal |
| Cold start during demo | Open the site a few minutes before the demo (provisioned concurrency would cost money) |
| Account settings differ from what Terraform expects (e.g. Lake Formation permissions on the catalog) | Check on cloud day before running the pipeline |
