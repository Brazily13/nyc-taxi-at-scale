# NYC Taxi at Scale

**Big-data analytics on AWS: Spark on AWS Glue → S3 + Athena → a secure, auto-scaling web dashboard.**

PySpark processes NYC Taxi & Limousine Commission trip records (Yellow and Green taxis, Uber/Lyft; about two billion rows, 2019 to today) as serverless AWS Glue jobs. The pipeline validates every row and publishes the results as tables in S3, queryable with Athena. A login-protected dashboard serves them through a FastAPI backend on AWS Lambda behind API Gateway (serverless, auto-scaling) and a static front end on CloudFront (CDN). Amazon Cognito handles login. Terraform defines all the infrastructure; GitHub Actions tests and deploys it; CloudWatch watches it.

> The project was first built for Google Cloud. Google denied the free-trial sign-up, so on 25 Nov 2026 it moved to an AWS account on the **free plan** ($100 credits, home Region **eu-north-1**). That plan blocks Amazon EMR (so Spark runs on Glue) and IAM OIDC providers (so CI uses one least-privilege IAM user key). Details in [STATUS.md](STATUS.md).

> **Live now (Dec 2026): https://nyc-taxi-app.vercel.app.** Until AWS verifies the new account it refuses Glue and CloudFront, so the project runs as **plan B + plan C** (see "Fallbacks" in section 2): Spark on a short-lived EC2 instance, and the site on Vercel's CDN with `/api/*` forwarded to API Gateway. Login, API, data and monitoring stay on AWS. Course deliverables (report PDF, live-demo run sheet) are in **[deliverables/](deliverables/)**.

See [PROJECT_PLAN.md](PROJECT_PLAN.md) for the requirements and rubric mapping, the report outline and the demo script, and **[STATUS.md](STATUS.md) for current progress and exactly where we stopped**.

```
TLC open data ─(ingest workflow)─► S3 raw/ (KMS) ─► AWS Glue / PySpark ─► S3 curated/, results/
                                                                              │ tools/load_athena.py
Browser ─HTTPS─► CloudFront ─► S3 site (private, OAC)               S3 tables/ ◄── Athena + Glue Data Catalog
   │                 └─/api/*─► API Gateway (Cognito JWT check) ─► Lambda (FastAPI) ─┘   (SQL validation, analysis)
   └─ login ─► Amazon Cognito ── ID token checked again on every API call
CloudWatch dashboard + alarms ─► SNS ─► email      GitHub Actions + Terraform: CI/CD + IaC      AWS Budgets $20
```

## Repository layout

| Path | What |
|---|---|
| `jobs/` | PySpark jobs: `clean.py` (schema normalization + data-quality tagging), `aggregate.py` (10 result tables), Spark-vs-MapReduce (`mr_compare.py`, `mapreduce/`) |
| `api/` | FastAPI backend; `lambda_handler.py` runs it on AWS Lambda (Mangum) |
| `web/public/` | Static front end; `auth.js` signs in with Amazon Cognito (no SDK) |
| `infra/terraform/` | All AWS infrastructure: KMS, S3, Glue jobs, Athena, Cognito, Lambda, API Gateway, CloudFront, IAM, CloudWatch, SNS, EventBridge, Budgets |
| `infra/*.sh` | AWS bootstrap, Glue pipeline, scaling experiment, MapReduce comparison (local) |
| `.github/workflows/` | `ci.yml` (tests, Terraform validate, Lambda package), `deploy.yml` (Lambda + S3/CloudFront + smoke test), `pipeline.yml` (Glue → Athena → validation), `ingest.yml` (TLC → S3) |
| `validation/` | Independent raw counts, result checks, Athena cross-check SQL |
| `loadtest/` | Locust load test |
| `tests/` | 51 pytest tests (Spark pipeline, API, Cognito token checks, Athena backend, Lambda handler) |
| `scripts/` | Local app (`dev.sh`), local pipeline, load test, Lambda package build |
| `data/results/` | Result CSVs from the latest run (small; committed) |

---

## 1. Run everything locally

**Prerequisites:** Python 3.11 (via [uv](https://docs.astral.sh/uv/)), Java 17. For AWS: the [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html).

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
```

Java 17: if `java -version` fails, unpack a [Temurin 17](https://adoptium.net/) JDK into `.tools/`. The scripts and tests find it there automatically.

**1a. Tests:**

```bash
.venv/bin/pytest -q
```

**1b. Data + Spark pipeline** (about 45 GB and ~2 billion rows in total; downloads are idempotent and verified, so re-running only fetches missing months. Shrink the years for a quick run, or use `scripts/finish_data_and_rebuild.sh` to download everything and rebuild in one go):

```bash
ingest/download_tlc.sh data/raw yellow "2019 2020 2021 2022 2023 2024 2025 2026"
ingest/download_tlc.sh data/raw green  "2019 2020 2021 2022 2023 2024 2025 2026"
ingest/download_tlc.sh data/raw fhvhv  "2019 2020 2021 2022 2023 2024 2025 2026"   # Uber/Lyft start Feb 2019; ~39 GB
scripts/run_local_pipeline.sh            # → data/results/*.csv + validation report
```

**1c. The app:**

```bash
scripts/dev.sh                           # http://localhost:8000  (click "Create account")
```

Locally, accounts live in a **Cognito stand-in** ([moto](https://github.com/getmoto/moto)) on port 9229: no AWS account needed. New accounts ask for the emailed 6-digit code; the stand-in sends no email and accepts any code. To keep your own login across restarts, put `email password` lines in `.dev-users` (git-ignored); `dev.sh` adds them on every start. Stop the app with Ctrl-C.

**1d. Load test** (with `scripts/dev.sh` running in another terminal):

```bash
scripts/loadtest.sh http://127.0.0.1:8000 100 2   # → report/loadtest/*.html
```

---

## 2. Deploy to AWS

### One-time setup (about 20 min, the only manual steps)

1. Sign in to the AWS account and give the CLI credentials for it (for example `aws login`). Check the project's home Region in AWS Settings → Project → Additional info (here: `eu-north-1`). Terraform 1.9 and boto3 can't read an `aws login` session directly, so in each new terminal export its temporary keys first (nothing is written to disk):
   ```bash
   eval "$(aws configure export-credentials --format env)"
   ```
2. Create the Terraform state bucket and lock table:
   ```bash
   infra/bootstrap_aws.sh                 # writes infra/terraform/backend.hcl (git-ignored)
   ```
3. Run Terraform:
   ```bash
   cd infra/terraform
   cp prod.tfvars.example prod.tfvars       # fill in the alert email and GitHub repo
   ../../.tools/bin/terraform init -backend-config=backend.hcl     # or plain `terraform`
   ../../.tools/bin/terraform apply -var-file=prod.tfvars
   ../../.tools/bin/terraform output github_variables
   ```
4. Confirm the subscription email AWS sends to the alert address (alarms reach you only after that).
5. Create the CI user's access key (the free plan blocks GitHub's keyless OIDC login, so CI uses this one least-privilege key; creating it with the CLI keeps it out of the Terraform state):
   ```bash
   aws iam create-access-key --user-name nyc-taxi-ci
   ```
   In GitHub, **Settings → Environments → New environment `production`**: under *Deployment branches* allow only `main`, then add `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` as **environment secrets** (so a workflow on any other branch can't use the key). Under **Settings → Secrets and variables → Actions → Variables**, add every key printed by `terraform output github_variables`. Delete the key after the demo (`aws iam delete-access-key`).
6. Create `config.env` from `config.env.example` using the same values (for running the scripts from your laptop).

### Load data and deploy (automated)

- **Actions → "Ingest TLC data to S3" → Run workflow** downloads the TLC files straight into `s3://<data bucket>/raw/` (about 44 GB; months already there are skipped) and counts the raw rows.
- **Actions → "Data pipeline (AWS Glue)" → Run workflow** runs the Spark jobs on Glue (clean, then aggregate), publishes the results as Athena tables and validates them.
- **Push to `main`** (or Actions → Deploy → Run workflow) builds the Lambda package, deploys it, publishes the front end to S3 + CloudFront, then smoke-tests the live URL.

The app is live at the `APP_URL` variable (`https://<id>.cloudfront.net`).

### Fallbacks while AWS verifies a new account

A brand-new AWS account can be refused CloudFront ("Your account must be verified…") and AWS Glue ("Account … is denied access") until AWS Support verifies it. The project has two fallbacks:

- **Plan B (Terraform switches):** add `spark_engine = "ec2"` and `enable_cdn = false` to `prod.tfvars`, then `terraform apply` and re-set the GitHub variables from `terraform output github_variables`. Spark then runs on one short-lived EC2 instance (the free plan allows only Free Tier types; the largest is m7i-flex.large, 2 vCPU / 8 GB), and the Lambda serves the site through API Gateway (HTTPS, same security headers, no CDN). Remove the two lines to go back to plan A.
- **Plan C (optional): a nicer address, `https://nyc-taxi-app.vercel.app`.** Vercel serves only the static pages from its CDN; `/api/*` is forwarded to API Gateway, so sign-in (Cognito), the API (Lambda) and all data stay on AWS. Passwords go from the browser straight to Cognito; the login token on each API call passes through Vercel's proxy (HTTPS on both legs). The AWS address keeps working. To turn it on:
  1. Create a free Vercel account (Hobby plan) at vercel.com/signup. Don't import or connect a Git repository: the Deploy workflow uploads the pages itself.
  2. Create a token: Vercel → Account Settings → Tokens → Create. Scope: your personal account; expiry: after the demo. Vercel shows it once.
  3. Store it in GitHub's `production` environment (main branch only), pasting it when asked: `gh secret set VERCEL_TOKEN --env production`
  4. Run `scripts/enable_vercel.sh`. It sets the `VERCEL_PROJECT` variable, runs Deploy (which creates the Vercel project on the first run) and waits for the smoke test of the new address. If Vercel gives the project another address because the name is taken, set it with `gh variable set VERCEL_URL --body https://<address>.vercel.app` and run Deploy again.

  To turn it off: `gh variable delete VERCEL_PROJECT`, then delete the project in Vercel. Delete the token after the demo, like the AWS CI key.

### Experiments (for the report)

```bash
infra/scaling_experiment.sh 2023-2024 2              # Glue 2/5/10 workers → report/benchmarks.csv
infra/run_mapreduce.sh yellow 2023                   # Spark vs MapReduce (local) → report/mr_benchmarks.csv
scripts/loadtest.sh https://<id>.cloudfront.net 200 4  # Lambda auto-scaling under load
```

---

## Security summary

- **Authentication:** Amazon Cognito (email + password, email-code verification, 8-character minimum). API Gateway checks the Cognito ID token before Lambda runs, and the API checks it again (signature, issuer, audience, expiry, token type). Every `/api/*` route except `/api/health` returns **401** without a valid token.
- **In transit:** HTTPS only (CloudFront redirects HTTP; API Gateway and Cognito are HTTPS-only; S3 bucket policies deny non-HTTPS requests), HSTS, CSP, `X-Frame-Options: DENY`.
- **At rest:** customer-managed AWS KMS key (yearly rotation) on the data bucket, Athena query results, Glue job output and logs, CloudWatch log groups and the SNS topic.
- **Least privilege:** the Glue role reads raw data and writes curated/results only; the API's Lambda role can read only the published result tables in S3 (not `raw/` or `curated/`; it reads them directly because the account allows only 20 concurrent Athena queries); the CI user can deploy code and run the pipeline but can't change IAM, KMS or Terraform-managed settings. Both buckets block public access; the site bucket is readable only by this CloudFront distribution. API Gateway throttles the API at 300 requests/s (burst 600).

## Validation summary

| Check | Where |
|---|---|
| Unit + end-to-end tests (schema drift, nanosecond timestamps, each quality rule, API auth with real signed tokens) | `tests/` |
| Row accounting: total = valid + Σ rejected, every month | `validation/check_results.py` |
| Raw counts from Parquet metadata (no Spark) = Spark totals | `validation/raw_counts.py` |
| Second engine (Athena SQL), MapReduce = Spark | `validation/athena_checks.sql`, `infra/run_mapreduce.sh` |
| Sanity: COVID drop, rush hours, airports, Manhattan | `validation/check_results.py` |

## Cost safety

The free plan can't be charged: usage comes out of the $100 credits. On top of that, Glue only bills while a job runs (180-minute timeout per job), Lambda and API Gateway cost nothing when idle, Athena refuses any query that would scan more than 25 GB, and AWS Budgets emails at 50%, 90% and 100% of $20 (credits excluded, so real usage shows). Tear everything down with `terraform destroy -var-file=prod.tfvars`.
