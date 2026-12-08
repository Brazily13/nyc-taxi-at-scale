# NYC Taxi at Scale: technology stack

**SET 472 Cloud Computing · team project · what we used, where it runs, and why**

**In one line:** a vanilla JavaScript + Plotly front end on Vercel's CDN; a FastAPI back end on AWS Lambda behind API Gateway, with Cognito login; Apache Spark on a short-lived EC2 machine over an S3 data lake, checked with Athena. Everything is built by Terraform and GitHub Actions and watched by CloudWatch.

Live app: https://nyc-taxi-app.vercel.app · Source: https://github.com/Brazily13/nyc-taxi-at-scale

@@DIAGRAM@@

## Who is responsible for what

The project is split into three equal parts. Each member owns one part of the stack, presents it in the demo and answers questions on it.

| Member | Part | Owns in the stack | Demo slot | Report sections |
|---|---|---|---|---|
| **Member 1** (team leader) | Data and big-data pipeline | S3 data lake, ingest, Apache Spark on EC2, Athena + Glue Data Catalog, MapReduce comparison, data validation, the ingest and pipeline workflows | 0:00–3:15 and 9:00–10:00 | 1, 2, 3, 4 |
| **Member 2** | Application and security | Front end (HTML/JS/Plotly) on Vercel, FastAPI back end on Lambda + API Gateway, Cognito login, HTTPS, KMS encryption, least-privilege IAM, secrets, cost estimate | 3:15–6:15 | 5, 10, 12 |
| **Member 3** | Infrastructure, automation and operations | Terraform, GitHub Actions CI/CD, CloudWatch dashboard and alarms, SNS alerts, AWS Budgets, load testing (Locust), automated tests (pytest) and QA | 6:15–9:00 | 6, 7, 8, 9, 11 |

## 1. Stack at a glance

| Layer | Technology | Runs on | Cloud model | Owner |
|---|---|---|---|---|
| Front end | HTML, CSS, vanilla JavaScript (ES modules), Plotly.js 2.35 | Vercel CDN (Hobby plan) | SaaS / CDN | Member 2 |
| Back end (API) | Python 3.12, FastAPI, Mangum | AWS Lambda + API Gateway (HTTP API) | FaaS (serverless) | Member 2 |
| Login | Amazon Cognito user pool (email verification, signed JWT tokens) | AWS managed | SaaS | Member 2 |
| Big-data processing | Apache Spark 3.5 (PySpark), pyarrow, Java 17 | Amazon EC2 m7i-flex.large, self-terminating | IaaS | Member 1 |
| Storage | Amazon S3 data lake, Parquet and CSV files | AWS managed | Storage service | Member 1 |
| SQL check and analysis | Amazon Athena + Glue Data Catalog | AWS managed (serverless) | Serverless query | Member 1 |
| Comparison engine | Hadoop Streaming–style MapReduce (Python mapper and reducer) | EC2 / laptop | n/a | Member 1 |
| Encryption and access | AWS KMS (customer-managed key), IAM roles | AWS managed | n/a | Member 2 |
| Infrastructure as code | Terraform 1.9 (AWS provider 6.x); state in S3 with a lock table | Laptop / CI | n/a | Member 3 |
| CI/CD | GitHub Actions (4 workflows) | GitHub-hosted runners | n/a | Member 3 |
| Monitoring | Amazon CloudWatch (dashboard, 5 alarms, logs), SNS email, AWS Budgets | AWS managed | n/a | Member 3 |
| Testing | pytest (55 tests), Locust (load tests), moto (local Cognito) | Laptop / CI | n/a | Member 3 |

**Deployment model:** public cloud, AWS region eu-north-1 (Stockholm), with Vercel as the CDN.

## 2. Front end (`web/public/`) · owner: Member 2

| What | Used | How we used it |
|---|---|---|
| Pages | Plain HTML5 + CSS (no framework, no build step) | One page: a login screen and a 7-tab dashboard (Overview, Demand, Geography, Money, Congestion, Data quality, Cloud) |
| Logic | Vanilla JavaScript (ES modules) | `app.js` calls the API, applies the year and service filters, and draws charts; `auth.js` signs in with Cognito |
| Charts | Plotly.js 2.35.2 | Line, stacked-area, heatmap and bar charts; the library file is served from our own site, not a third-party CDN |
| Font | Inter (Google Fonts) | Typography |
| Hosting | Vercel (Hobby, free) | Serves the static files from its global CDN; a rewrite forwards `/api/*` to API Gateway; sends security headers (CSP, HSTS, frame protection) |

## 3. Back end (`api/`) · owner: Member 2

| What | Used | How we used it |
|---|---|---|
| Language | Python 3.12 | Lambda runtime |
| Web framework | FastAPI 0.165 (on Starlette) | 12 JSON endpoints under `/api/`: `health`, `me`, `meta`, `summary`, `monthly`, `heatmap`, `zones`, `airports`, `money`, `congestion`, `quality`, `performance` |
| Lambda adapter | Mangum 0.22 | Turns API Gateway events into requests FastAPI understands |
| Data access | pandas 3.1 + boto3 | Reads the small result tables from S3 `tables/` and filters them by year and service |
| Token check | PyJWT (with crypto) | Verifies the Cognito token's signature, issuer, audience and expiry on every call; this is the second check after API Gateway's |
| Hosting | AWS Lambda behind API Gateway (HTTP API) | Scales from 0 to many copies automatically; the gateway's JWT authorizer rejects calls without a valid token (401) |
| Local run | uvicorn | `scripts/dev.sh` serves the API and the site at http://localhost:8000 |

## 4. Login and security · owner: Member 2

| What | Used | How we used it |
|---|---|---|
| Sign-up and sign-in | Amazon Cognito | Email verification code; tokens valid for 1 hour; the browser talks to Cognito directly, so our code never sees passwords |
| Encryption in transit | HTTPS everywhere | Vercel, API Gateway and Cognito; the buckets refuse plain HTTP; HSTS header |
| Encryption at rest | AWS KMS, our own key `alias/nyc-taxi-data` (rotation on) | Encrypts S3 data, Athena results, logs and SNS |
| Least privilege | AWS IAM | **API role:** may read only `tables/*`. **Spark role:** may use only its own S3 folders. **CI user:** can deploy, but cannot change IAM or KMS |
| Secrets | GitHub encrypted secrets (`production` environment, `main` branch only) | The AWS key and the Vercel token; none are in the code |

## 5. Data and big-data pipeline (`ingest/`, `jobs/`, `validation/`) · owner: Member 1

| Step | Used | How we used it |
|---|---|---|
| Source | NYC TLC trip records (Parquet) | 278 monthly files, 44 GB, about 2.02 billion rows (yellow and green taxis, Uber/Lyft) since 2019 |
| Ingest | Bash + AWS CLI in GitHub Actions | Downloads every file straight into S3 `raw/`, skips months already there, checks every file |
| Clean | PySpark 3.5 (`clean.py`) | Maps the three layouts onto one schema, fixes nanosecond timestamps, and tags each row with the first of 7 quality rules it fails |
| Aggregate | PySpark 3.5 (`aggregate.py`) | Builds 10 small result tables from the valid rows |
| Compute | Amazon EC2 m7i-flex.large (2 vCPU, 8 GB) from a launch template | Starts, runs both jobs (full run: 1 h 51 min, about $0.19), uploads the results, then terminates itself |
| Storage | Amazon S3 (`raw/` → `curated/` → `results/` → `tables/`) | Partitioned Parquet; `raw/` moves to Standard-IA after 30 days |
| Validation | Amazon Athena + Glue Data Catalog, Python checks | SQL recomputes the totals: 1,937,758,087 valid trips, equal to Spark's for all 278 months |
| Comparison | MapReduce mapper and reducer (Python) | The same count done by both engines and timed, with a check that the outputs match |
| Plan A (ready, blocked) | AWS Glue + Amazon CloudFront | In Terraform behind two switches; AWS has not yet allowed them on the new account |

## 6. Infrastructure, automation and operations · owner: Member 3, except rows marked otherwise

| What | Used | How we used it | Owner |
|---|---|---|---|
| Infrastructure as code | Terraform 1.9, AWS provider 6.x | Creates every AWS resource: buckets, KMS, Cognito, Lambda, API Gateway, IAM, the EC2 launch template, Athena, the dashboard, alarms, SNS and the budget. State is in S3 with a lock table | Member 3 |
| CI | GitHub Actions `ci.yml` | On every push: 55 tests, `terraform fmt` + `validate`, and a build of the Lambda package that must answer `/api/health` | Member 3 |
| CD | GitHub Actions `deploy.yml` | On a push to `main`: update Lambda, publish the site to Vercel, then smoke-test the live URLs | Member 3 |
| Data workflows | GitHub Actions `ingest.yml`, `pipeline.yml` | One-click download, and one-click Spark run + Athena tables + validation | Member 1 |
| Monitoring | CloudWatch dashboard `nyc-taxi-operations` | Requests, latency p50/p95/p99, Lambda concurrency and throttles, Spark runs, Athena data scanned | Member 3 |
| Alerting | 5 CloudWatch alarms → SNS → email | Traffic spike, high latency, 5xx errors, throttles and Lambda errors. The traffic alarm fired in the load test | Member 3 |
| Cost control | AWS Budgets ($20 a month), Cost Explorer | Emails at 50/90/100% of spend. Spent so far: $0.50 | Member 3 |
| Cost estimate | AWS Pricing Calculator | $4.53 a month for the running system ($54.36 a year); ways to reduce it in report section 10 | Member 2 |
| Load testing | Locust (`scripts/loadtest.sh`) | 200 users × 4 min: 39,646 requests, 0 failures, p95 290 ms, Lambda scaled 0 → 67 | Member 3 |

## 7. Why we chose them

- **Lambda + API Gateway (serverless):** traffic is spiky and often zero. It scales automatically and costs nothing when idle.
- **Spark on EC2:** 2 billion rows don't fit in one machine's memory with pandas. Spark works through the data in parallel partitions. The EC2 machine runs only during the job; Glue and EMR were blocked or unavailable on our free-plan account.
- **S3 + Parquet:** cheap, durable storage with columnar compression. Spark and Athena read only the columns they need.
- **Athena:** an independent SQL engine to prove Spark's numbers right, with nothing to run or manage.
- **Cognito:** managed login with email verification, so we never store passwords.
- **Vanilla JS + Plotly:** a small static site with no build step, and interactive charts.
- **Vercel:** a CDN and a readable address while CloudFront is blocked. Login, the API and all data stay on AWS.
- **Terraform + GitHub Actions:** the whole system is rebuilt and deployed from code, with no manual console steps.
