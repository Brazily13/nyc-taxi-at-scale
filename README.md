# NYC Taxi at Scale

**Big-data analytics on Google Cloud: Spark on Dataproc → BigQuery → a secure, auto-scaling web dashboard.**

PySpark processes NYC Taxi & Limousine Commission trip records (Yellow and Green taxis, Uber/Lyft; about two billion rows, 2019 to today) on an ephemeral Dataproc cluster. The pipeline validates every row and loads the results into BigQuery. A login-protected dashboard serves them through a FastAPI backend on Cloud Run (serverless, auto-scaling) and a static front end on Firebase Hosting (CDN). Terraform defines all the infrastructure; GitHub Actions tests and deploys it; Cloud Monitoring watches it.

See [PROJECT_PLAN.md](PROJECT_PLAN.md) for the requirements and rubric mapping, the report outline and the demo script, and **[STATUS.md](STATUS.md) for current progress and exactly where we stopped**.

```
TLC open data ─► Cloud Storage (raw, CMEK) ─► Dataproc / PySpark ─► Cloud Storage (curated, results)
                                                                         │ bq load
Browser ─HTTPS─► Firebase Hosting (CDN) ─/api/**─► Cloud Run (FastAPI) ─► BigQuery (CMEK)
   └─ login ─► Firebase Auth ── ID token verified on every API call
Cloud Monitoring: dashboard + alerts      GitHub Actions + Terraform: CI/CD + IaC
```

## Repository layout

| Path | What |
|---|---|
| `jobs/` | PySpark jobs: `clean.py` (schema normalization + data-quality tagging), `aggregate.py` (10 result tables), Spark-vs-MapReduce (`mr_compare.py`, `mapreduce/`) |
| `api/` | FastAPI backend + `Dockerfile` (Cloud Run) |
| `web/` | Static front end (`public/`), Firebase Hosting config, Auth emulator |
| `infra/terraform/` | All GCP infrastructure: KMS, bucket, BigQuery, VPC, IAM, Workload Identity Federation, Cloud Run, Firebase, monitoring, alerts, budget |
| `infra/*.sh` | Dataproc pipeline, scaling experiment, MapReduce comparison |
| `.github/workflows/` | `ci.yml` (tests, Terraform validate, image build), `deploy.yml` (Cloud Run + Hosting + smoke test), `pipeline.yml` (Dataproc → BigQuery) |
| `validation/` | Independent raw counts, result checks, BigQuery cross-check SQL |
| `loadtest/` | Locust load test |
| `tests/` | 28 pytest tests (Spark pipeline + API) |
| `data/results/` | Result CSVs from the latest run (small; committed) |

---

## 1. Run everything locally

**Prerequisites:** Python 3.11 (via [uv](https://docs.astral.sh/uv/)), Java 17, Node 20+.

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
(cd web && npm install)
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

Locally, accounts live in the Firebase Auth **emulator**: no Google account needed. Emulator UI: http://localhost:4000.

**1d. Load test** (with `scripts/dev.sh` running in another terminal):

```bash
scripts/loadtest.sh http://127.0.0.1:8000 100 2   # → report/loadtest/*.html
```

---

## 2. Deploy to Google Cloud

### One-time bootstrap (about 15 min, the only manual steps)

1. Create a GCP project (free trial) and link billing.
2. Install the [gcloud CLI](https://cloud.google.com/sdk/docs/install), then run:
   ```bash
   gcloud auth login && gcloud auth application-default login
   gcloud config set project PROJECT_ID
   gcloud storage buckets create gs://PROJECT_ID-tfstate --location=us-central1
   ```
3. Run Terraform:
   ```bash
   cd infra/terraform
   cp prod.tfvars.example prod.tfvars       # fill in project, bucket, email, GitHub repo
   ../../.tools/bin/terraform init -backend-config="bucket=PROJECT_ID-tfstate"   # or plain `terraform`
   ../../.tools/bin/terraform apply -var-file=prod.tfvars
   ../../.tools/bin/terraform output github_variables
   ```
4. In GitHub: **Settings → Secrets and variables → Actions → Variables**, add every key printed by the last command. No secrets are needed: GitHub authenticates to GCP through Workload Identity Federation.
5. Create `config.env` from `config.env.example` using the same values.

### Load data and deploy (automated)

```bash
# raw data → Cloud Storage (best run in Cloud Shell: fast network, nothing passes through your laptop)
source config.env
for s in yellow green; do ingest/download_tlc.sh gs://$BUCKET/raw $s "$YELLOW_GREEN_YEARS"; done
ingest/download_tlc.sh gs://$BUCKET/raw fhvhv "$FHVHV_YEARS"
```

- **GitHub → Actions → "Data pipeline (Dataproc)" → Run workflow** creates the cluster, runs Spark, deletes the cluster, loads BigQuery and validates the results.
- **Push to `main`** (or Actions → Deploy → Run workflow) builds the image, deploys to Cloud Run and Firebase Hosting, then smoke-tests the live URL.

The app is live at `https://PROJECT_ID-taxi.web.app`.

### Experiments (for the report)

```bash
infra/scaling_experiment.sh 2023-2024 2   # Dataproc 4/6/8 vCPU → report/benchmarks.csv
infra/run_mapreduce.sh yellow 2023        # Spark vs Hadoop MapReduce → report/mr_benchmarks.csv
FIREBASE_API_KEY=<web api key> scripts/loadtest.sh https://PROJECT_ID-taxi.web.app 200 4
```

---

## Security summary

- **Authentication:** Firebase Auth / Identity Platform. Every `/api/*` route except `/api/health` verifies the user's ID token and returns **401** without one.
- **In transit:** HTTPS only (managed TLS on Firebase Hosting and Cloud Run), HSTS, CSP, `X-Frame-Options: DENY`.
- **At rest:** customer-managed Cloud KMS key (90-day rotation) on the bucket and the BigQuery dataset.
- **Least privilege:** `sa-dataproc` (its bucket only), `sa-api` (read-only results dataset), `sa-deployer` (deploy + pipeline only); keyless CI via Workload Identity Federation limited to this repository; bucket public access prevention; Dataproc VMs without public IPs; SSH only through IAP. The container runs as a non-root user.

## Validation summary

| Check | Where |
|---|---|
| Unit + end-to-end tests (schema drift, nanosecond timestamps, each quality rule, API auth) | `tests/` |
| Row accounting: total = valid + Σ rejected, every month | `validation/check_results.py` |
| Raw counts from Parquet metadata (no Spark) = Spark totals | `validation/raw_counts.py` |
| Second engine (BigQuery SQL), MapReduce = Spark | `validation/bigquery_checks.sql`, `infra/run_mapreduce.sh` |
| Sanity: COVID drop, rush hours, airports, Manhattan | `validation/check_results.py` |

## Cost safety

Dataproc clusters are ephemeral (deleted after each run, `--max-idle` as a backstop), Cloud Run scales to zero, and a budget alert fires at $10/$18/$20. Tear everything down with `terraform destroy -var-file=prod.tfvars`.
