# NYC Taxi at Scale: Big-Data Analytics on Google Cloud

**Cloud Computing, end-of-year project plan (v3: built around the official requirements and 15-mark rubric)**

> 📍 Live progress and the exact stopping point are in **[STATUS.md](STATUS.md)**.

> **One-line pitch:** PySpark on a managed **Dataproc** cluster processes two billion NYC taxi and Uber/Lyft trips (2019 to today). Validated results are loaded into **BigQuery** and served through a **login-protected web dashboard**. The dashboard runs on **Cloud Run** (serverless, auto-scaling) behind **Firebase Hosting** (CDN). Everything is deployed by **Terraform + GitHub Actions** and watched by **Cloud Monitoring** dashboards and alerts.

---

## 0. How we get all 15 marks

This is how the grade is calculated. For each criterion: what full marks needs, what we build, the evidence we show, and the owner (roles in §11).

| # | Criterion | Marks | Full marks when… | What we build / show | Evidence (report + demo) | Owner |
|---|---|---|---|---|---|---|
| 1 | **Working live deployment** | **3** | App runs on a public URL during the demo; all main features work | `https://<project>.web.app`: login → 7 dashboard pages, all served live from BigQuery through the Cloud Run API | Live URL in demo; smoke test in the deploy pipeline; `min-instances=1` on demo day (no cold start) | C |
| 2 | **Use of cloud services** | **2** | 3+ services, well chosen, correctly integrated | **8 services:** Dataproc, Cloud Storage, BigQuery, Cloud Run, Firebase Hosting (CDN), Identity Platform/Firebase Auth, Cloud Monitoring/Logging, Artifact Registry (+ Cloud KMS) | Architecture diagram; console walkthrough showing data flowing GCS → Dataproc → BigQuery → Cloud Run → browser | A + B |
| 3 | **Security** | **2** | Authentication, encryption and least privilege in place **and shown** | Login (Firebase Auth), every API call verifies the ID token · HTTPS only · encryption at rest with our own **Cloud KMS key (CMEK)** on bucket + BigQuery · 3 dedicated service accounts with minimal roles · no service-account keys (GitHub → GCP via Workload Identity Federation) | Demo: an API call without a token → 401 · IAM page · KMS key on bucket · a "denied" test (API service account can't read the bucket → 403) | B |
| 4 | **Scalability and monitoring** | **2** | Load test proves scaling; dashboard and a working alert shown | **Locust load test** ramps to 200 virtual users → Cloud Run scales 0 → N instances · Cloud Monitoring dashboard (requests, p95 latency, instance count, errors, Dataproc jobs) · alerts emailed to the team | Graph of instances and latency vs load; screenshot of the alert email; **live in demo**. Bonus: Dataproc 4 → 6 → 8 vCPU speedup chart | C + D |
| 5 | **Automation** | **1** | CI/CD or IaC deploys the project **without manual steps** | **Both:** Terraform creates all infrastructure; GitHub Actions tests, builds, deploys (Terraform apply → Cloud Run → Hosting) and runs the data pipeline | Demo: push a commit → pipeline goes green → change visible on the live site | D |
| 6 | **Report quality** | **3** | Clear architecture diagram, justified models, realistic cost estimate, well written | 8–12 pages following §12; diagram drawn in draw.io; cost from the **Google Cloud Pricing Calculator** (exported link + screenshot) | The report | All (editor: A) |
| 7 | **Demo and Q&A** | **2** | Clear, on time; every member explains their part confidently | Rehearsed 10-minute script (§13); each member owns one area and presents it; backup recording | Rehearse twice with a timer | All |
| | **Total** | **15** | | | | |

### Mandatory requirements checklist (from "Requirements for every project")

| Req | What it asks | How we meet it | Status (local · cloud) |
|---|---|---|---|
| 1 Live deployment | Public cloud + public URL during demo | Firebase Hosting URL → Cloud Run API on GCP | ✅ runs locally · ☐ cloud |
| 2 ≥ 3 cloud services | Compute + storage/managed DB + one more (serverless, CDN, queue, AI, monitoring) | Compute: Dataproc, Cloud Run · Storage: GCS · Managed DB: BigQuery · Serverless: Cloud Run · CDN: Firebase Hosting · Monitoring: Cloud Monitoring | ✅ all coded in Terraform · ☐ applied |
| 3 Security | Login, encryption in transit + at rest, least-privilege IAM | Firebase Auth · HTTPS/TLS · CMEK (Cloud KMS) · per-component service accounts | ✅ login + 401 + headers tested · ☐ KMS/IAM applied |
| 4 Scalability | Auto-scaling or serverless, proven with a short load test (screenshots/graph) | Cloud Run autoscaling + Locust load test graph | ✅ local load test · ☐ Cloud Run scaling graph |
| 5 Monitoring | Dashboard of key metrics + ≥ 1 working alert | Cloud Monitoring dashboard + 5 alert policies + budget alert (one fires during the load test) | ✅ dashboard + alerts in Terraform · ☐ alert fired |
| 6 Automation | CI/CD **or** IaC | Terraform **and** GitHub Actions | ✅ Terraform valid, CI green · ☐ deploy run |
| 7 Report | Architecture diagram, service model (IaaS/PaaS/SaaS/FaaS), deployment model with justification, monthly cost from the provider's pricing calculator | §3, §4, §10, §12 | ✅ draft written ([report/REPORT.md](report/REPORT.md)) · ☐ cloud screenshots + calculator |

### Deliverables checklist

- **A. Report (8–12 pages)**, draft in [report/REPORT.md](report/REPORT.md): ◐ cover (names + IDs missing) ✅ problem + target users ✅ architecture diagram ([report/architecture.svg](report/architecture.svg)) ✅ service + deployment model with justification ◐ security, scaling and monitoring design (written; cloud evidence on cloud day) ◐ monthly cost + how to reduce it (estimate; Pricing Calculator on cloud day) ✅ challenges and lessons learned ◐ each member's contribution (to confirm) ✅ short QA summary in the report; full **testing and QA report** separately in [report/QA_REPORT.md](report/QA_REPORT.md) (all 43 issues and when each was fixed)
- **B. Live demo (10 min + 5 min Q&A):** ☐ app from public URL ☐ architecture + cloud console ☐ load test, monitoring dashboard and an alert ☐ pipeline/IaC in action ☐ every member answers at least one question
- **C. Source code:** ✅ Git repository link (private for now) ✅ README explaining how to deploy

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
                         ┌──────────────── BATCH (big data) ────────────────┐
 TLC public site ──► Cloud Storage (raw/) ──► Dataproc (PySpark)  ──► Cloud Storage (curated/, results/)
   (monthly Parquet)      CMEK-encrypted        ephemeral cluster        │
                                                 clean → aggregate        ▼  bq load
                                                                   BigQuery dataset `tlc` (CMEK)
                         └───────────────────────────────────────────────────┘        │ SQL (read-only SA)
                                                                                      ▼
 User's browser ──HTTPS──► Firebase Hosting (global CDN, static site)          Cloud Run: FastAPI
      │                         │  /api/** rewrite ─────────────────────────►  auto-scales 0 → 10
      └── login ──► Firebase Auth / Identity Platform ── ID token ───────────►  verifies token on every call
                                                                                      │ metrics + logs
                       Cloud Monitoring dashboard + alert policies ◄──────────────────┘ (also Dataproc, BigQuery)
                                       │ email
                                   Team inbox

 Automation: GitHub ──(Workload Identity Federation, no keys)──► GitHub Actions
            ├─ ci.yml        : pytest (Spark), terraform validate, docker build
            ├─ deploy.yml    : terraform apply → build image → Artifact Registry → Cloud Run → Firebase Hosting → smoke test
            └─ pipeline.yml  : (manual) Dataproc workflow → load results into BigQuery → validation checks
```

**Network:** everything public-facing is HTTPS only. Cloud Run accepts requests only over TLS, and every endpoint except `/api/health` requires a valid login token. The data services (GCS, BigQuery) are never exposed publicly: the bucket has *public access prevention* enforced and is reached only by service accounts. Dataproc VMs run without public IPs on the default VPC with Private Google Access.

### Cloud services used

| Service | Role | Category |
|---|---|---|
| **Dataproc** | Managed Spark/Hadoop cluster for the big-data processing | Compute (batch) |
| **Cloud Storage** | Data lake: raw → curated → results, job code | Storage |
| **BigQuery** | Managed analytical database serving results to the app; cross-check engine | Managed database |
| **Cloud Run** | FastAPI backend, serverless and auto-scaling | Serverless compute |
| **Firebase Hosting** | Static front end on a global CDN with free TLS | CDN |
| **Identity Platform / Firebase Auth** | User sign-up and login | Security (SaaS) |
| **Cloud Monitoring + Logging** | Dashboard, alert policies, logs-based metrics | Monitoring |
| **Artifact Registry** | Container images for Cloud Run | DevOps |
| **Cloud KMS** | Customer-managed encryption key for GCS + BigQuery | Security |

---

## 3. Service model (IaaS / PaaS / SaaS / FaaS) with justification

| Component | Model | Why this model |
|---|---|---|
| Dataproc | **PaaS** (managed cluster; Google runs Hadoop/Spark, we choose the size) | Running Spark on raw VMs (IaaS) would mean installing and tuning Hadoop ourselves. Dataproc gives a cluster in about 90 s, billed per second, deleted after the job. |
| Cloud Run | **Serverless / FaaS-style** (container as a service) | Traffic to a dashboard is spiky and often zero. Cloud Run scales to zero (no cost when idle) and adds instances automatically under load, which is exactly what requirement 4 asks for. |
| BigQuery | **Serverless PaaS (DBaaS)** | No database server to size or patch. Small result tables cost almost nothing, and SQL makes independent validation easy. |
| Cloud Storage | **IaaS** (storage infrastructure) | Cheapest durable storage for raw Parquet; Dataproc and BigQuery read it directly. |
| Firebase Auth, Hosting, Cloud Monitoring | **SaaS** | Security and monitoring are hard to build correctly. Using managed products is safer and free at our scale. |

**Why not IaaS for everything (VMs + self-hosted Spark/Postgres)?** More operational work, always-on cost, and manual scaling. For a student team with limited time and budget, managed and serverless services give better reliability per hour of effort.

## 4. Deployment model with justification

**Public cloud (Google Cloud), single region `us-central1`.**
- The data is public and contains no personal data, so there is no regulatory need for a private or hybrid cloud.
- The workload is **bursty**: big compute for an hour, then nothing. Public cloud elasticity and per-second billing fit this; owning hardware would sit idle.
- The free trial credit pays for it.
- `us-central1` is one of the cheapest regions, and the data is about a US city.
- Considered and rejected: **private cloud** (no hardware, no need), **hybrid** (nothing on-premises to connect), **multi-cloud** (complexity without benefit at this scale).

---

## 5. Data pipeline (big-data core, already built)

- `jobs/clean.py` reads each monthly file separately (types change across years), maps it to one unified schema, and tags every row with the first quality rule it fails (`dq_reason`). Output: partitioned Parquet in `curated/`.
- `jobs/aggregate.py` computes 10 result tables (monthly trips, hour × weekday, zones, boroughs, tips, speeds, airports, Manhattan, data quality, zone-month counts), each written as a single CSV.
- `pipeline.yml` / `infra/run_pipeline.sh` runs the **ephemeral cluster workflow**: create → clean → aggregate → delete. Results are then **loaded into BigQuery** for the app.
- **Spark vs MapReduce:** the same count runs in Hadoop Streaming; the outputs must be identical.
- **Dataproc scaling experiment:** 4 / 6 / 8 vCPU clusters. Speedup and cost per run go into the report as extra scaling evidence.

### Data validation (part of "all main features work" and report quality)

| Layer | Pass condition |
|---|---|
| Unit + end-to-end tests on hand-built data (schema drift, nanosecond timestamps, every rule) | 14 tests pass (✅ passing now) |
| Row accounting per month | total = valid + Σ rejected |
| Independent raw counts from Parquet metadata | exactly equal to Spark totals |
| Second engine: BigQuery SQL + MapReduce | counts identical |
| Sanity rules (COVID drop, rush hours, JFK/LGA top zones, Manhattan top borough) | all hold |
| Reproducibility | identical output files on rerun |

---

## 6. Security design

| Requirement | Implementation | How we show it |
|---|---|---|
| **Authentication** | Firebase Auth (email/password; Google sign-in optional). The front end gets an ID token, and FastAPI verifies it on every `/api/*` call with `firebase-admin`. Without a valid token the API returns 401. | Demo: logged out → login page; `curl` the API without a token → **401** |
| **Encryption in transit** | HTTPS only: Firebase Hosting and Cloud Run serve TLS with managed certificates, HTTP redirects to HTTPS, HSTS header set. Internal Google API calls are TLS. | Browser padlock + certificate details; `curl -I http://…` → redirect |
| **Encryption at rest** | Google encrypts everything at rest by default (AES-256). We add a **customer-managed key (CMEK)** in Cloud KMS for the bucket and the BigQuery dataset, with a 90-day rotation period. | Bucket and dataset details page showing the KMS key |
| **Least privilege (IAM)** | One service account per component (below); roles granted on the **specific bucket or dataset**, not the project, where possible; no owner/editor roles for service accounts; **no downloadable keys** (GitHub uses Workload Identity Federation). | IAM page screenshot + Terraform code + a "denied" test |
| Extras | Bucket *public access prevention* + uniform access; secrets never in Git; Dependabot; Cloud Audit Logs on. | |

**Service accounts:**

| Service account | Used by | Roles (scope) |
|---|---|---|
| `sa-dataproc` | Dataproc VMs | `dataproc.worker` (project) · `storage.objectAdmin` (**our bucket only**) · `bigquery.dataEditor` (**`tlc` dataset only**) · KMS encrypt/decrypt (our key only) |
| `sa-api` | Cloud Run | `bigquery.dataViewer` (**`tlc` dataset only**) · `bigquery.jobUser` (project). No storage access at all. |
| `sa-deployer` | GitHub Actions (via Workload Identity Federation) | Cloud Run developer · Artifact Registry writer (one repo) · `iam.serviceAccountUser` on `sa-api` only · Firebase Hosting admin · roles Terraform needs |

## 7. Scalability design and load test

- **Cloud Run** API: `min-instances=0` (scale to zero; 1 on demo day), `max-instances=10`, `concurrency=20`, 1 vCPU / 512 MiB. When concurrent requests exceed 20 per instance, Cloud Run adds instances automatically.
- **Load test** (`loadtest/locustfile.py`, run with `scripts/loadtest.sh` from a laptop or Cloud Shell): signs in a test user, then ramps **0 → 50 → 200 virtual users over about 4 minutes** against the main API endpoints, holds, then ramps down.
- **Evidence:** a Cloud Monitoring chart of **instance count rising with load** while p95 latency stays under target, plus the Locust HTML report (requests/s, p95, error rate < 1%).
- **Batch scalability (extra):** Dataproc 4 → 6 → 8 vCPU speedup chart, and Spot secondary workers as a cost option.
- Cloud Run instances do **not** count against the trial's 8-vCPU Compute Engine limit, so the load test and Dataproc limits don't conflict.

## 8. Monitoring and alerts (all defined in Terraform)

**Dashboard "NYC Taxi: Operations"** with these widgets:
- Cloud Run: request count, latency p50/p95, **instance count**, 4xx/5xx, CPU and memory
- Dataproc: job success/failure, YARN memory
- BigQuery: bytes scanned by the API
- Uptime check status

**Alert policies** (email notification channel to the team):
1. **Traffic spike:** Cloud Run requests > 10/s for 1 min. **Fires reliably during the load test** (the demo alert).
2. **High latency:** p95 > 1.5 s for 2 min.
3. **Errors:** 5xx rate > 2%.
4. **Uptime check:** `/api/health` failing from 3 regions.
5. **Pipeline failure:** a logs-based metric on failed Dataproc jobs.
6. **Budget:** 50 / 90 / 100% of $20 (billing budget).

## 9. Automation

- **Infrastructure as Code: Terraform** (`infra/terraform/`) creates the APIs, KMS key, bucket, BigQuery dataset, service accounts and IAM bindings, Artifact Registry, Cloud Run service, Identity Platform config, Firebase project and hosting site, Workload Identity Federation, the Dataproc workflow template, the monitoring dashboard, alerts and uptime check. State is stored in a GCS bucket.
- **CI/CD: GitHub Actions**
  - `ci.yml` (every PR): pytest (Spark tests), API tests, `terraform fmt -check` + `validate`, Docker build.
  - `deploy.yml` (push to `main`): authenticate with Workload Identity Federation → `terraform apply` → build and push image → deploy Cloud Run → `firebase deploy --only hosting` → smoke test (`/api/health` 200, unauthenticated `/api/summary` 401).
  - `pipeline.yml` (manual button): upload job code → run the Dataproc workflow → `bq load` results → run `check_results.py`.
- **The only manual step:** a one-time bootstrap (create the project, link billing, create the Terraform state bucket), documented in the README.

---

## 10. Cost

### (a) What the project will actually spend (free-trial credit)

| Item | Estimate |
|---|---|
| Dataproc: 10–15 pipeline runs + scaling + MapReduce | ≈ $10–12 |
| Cloud Storage (~105 GB: 45 GB raw + 59 GB curated, ~3 months) | ≈ $6–7 |
| Cloud Run (load tests + demo day with min 1 instance) | ≈ $1–3 |
| BigQuery, Firebase, Monitoring, Artifact Registry | ≈ $0 (free tiers) |
| Cloud KMS (1 key) | ≈ $0.20 |
| **Total** | **≈ $18–25 of the $300 trial credit** |

### (b) Monthly running cost for the report (must come from the Pricing Calculator)

Steady-state scenario: data refreshed once a month (full Dataproc run, about 2 h on 4 nodes), about 1,000 dashboard users per month, app scales to zero.

| Service | Assumption | ≈ $/month |
|---|---|---|
| Dataproc | 4 × n2-standard-2 × 2 h + Dataproc fee | ~1 |
| Cloud Storage | 105 GB Standard (raw + curated) | ~2.10 |
| BigQuery | < 1 GB storage, queries under the free 1 TB | ~0 |
| Cloud Run | ~50k requests, scale to zero (free tier) | ~0 (≈ 15–20 if min 1 instance) |
| Firebase Hosting + Auth | free tier | 0 |
| Monitoring, Logging | free allotment | 0 |
| KMS + Artifact Registry | 1 key; < 1 GB images | ~0.20 |
| **Total** | | **≈ $4–6 / month** (≈ $20 with an always-warm API) |

*These are approximations for planning. The report must use the official calculator export at cloud.google.com/products/calculator, with a link and screenshot.*

**How to reduce cost (report section):** Spot (preemptible) secondary workers (60–90% cheaper), ephemeral clusters, scale-to-zero, a lifecycle rule moving `raw/` to Nearline/Coldline after 30 days, partitioned Parquet so only needed data is read, API caching to cut BigQuery scans, deleting curated data that can be regenerated.

---

## 11. Team roles (every member presents and answers on their area)

**Team of 3.** The project lead builds and runs the system; the other two members are busy with other projects. Each person still **presents and defends one area** (the rubric requires every member to answer at least one question), so each needs a 30-minute walkthrough of their area before the demo.

| Member | Builds | Owns for the report + demo (must be able to explain) |
|---|---|---|
| **1: Project lead** | Everything (pipeline, app, Terraform, CI/CD) | Architecture, data pipeline + validation, live deployment, automation (Terraform + GitHub Actions) |
| **2** | Reviews and runs QA | **Security** (login + 401, HTTPS, KMS key, IAM service accounts) + **cost estimate** (runs the Pricing Calculator, writes the cost section) |
| **3** | Reviews and runs QA | **Scalability + monitoring** (runs the load test in the demo, shows the dashboard and alert email) + challenges and lessons learned |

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
| 6. Scalability: load-test graph + Dataproc speedup | 1 | Scalability |
| 7. Monitoring: dashboard + alert screenshots | 0.75 | Monitoring |
| 8. Automation: Terraform + pipelines | 0.5 | Automation |
| 9. Monthly cost (calculator) + how to reduce it | 1 | Req 7 |
| 10. Challenges and lessons learned | 0.5 | Deliverable A |
| 11. Member contributions | 0.25 | Deliverable A |
| Appendix: repo link, dashboard URL | — | Deliverable C |
| *Separate:* testing and QA report ([report/QA_REPORT.md](report/QA_REPORT.md)) | not counted | Supports security, features, report quality |

## 13. Demo script (10:00)

| Time | Who | What |
|---|---|---|
| 0:00–1:00 | A | Problem and users; open the **public URL**, sign up / log in |
| 1:00–3:00 | C | Walk through the dashboard: COVID drop, rideshare takeover, congestion pricing, best zones and hours |
| 3:00–5:00 | B | Architecture diagram → console: GCS buckets, Dataproc job history, BigQuery tables, Cloud Run, IAM service accounts, KMS key; `curl` without token → 401 |
| 5:00–7:30 | C + D | **Start Locust load test** → monitoring dashboard: instances 1 → N, latency → **alert email arrives** |
| 7:30–9:00 | D | Push a small commit → GitHub Actions: tests → Terraform → deploy → site updates; show Terraform code |
| 9:00–10:00 | A | Validation evidence, Dataproc speedup, monthly cost, wrap-up |

Backups: a recorded video of each live step; `min-instances=1` on the day; a second logged-in browser tab; start the load test at 5:00 sharp so the alert has time to fire.

---

## 14. Repository layout (target)

```
jobs/            Spark jobs (done) + mapreduce/
tests/           pytest (done, 14 passing)
ingest/          download_tlc.sh (done)
validation/      raw_counts.py, check_results.py, bigquery_checks.sql (done)
api/             FastAPI app, Dockerfile, tests
web/             static front end (HTML + Plotly.js + Firebase Auth JS), firebase.json
loadtest/        locustfile.py (Locust)
infra/terraform/ all infrastructure, monitoring, alerts, IAM
infra/*.sh       pipeline helper scripts (done; called by pipeline.yml)
.github/workflows/ ci.yml, deploy.yml, pipeline.yml
report/          benchmarks, screenshots, diagram, final report
```

## 15. Timeline (deadline next week: build in 2 days, then QA; cloud at the end)

| When | Milestone | Done when… |
|---|---|---|
| **Day 1** | ✅ Spark pipeline + tests · ✅ API + login web app · ✅ Terraform + GitHub Actions written · multi-year data processed locally | App runs on localhost with login and real multi-year results; 28 tests pass |
| **Day 2** | Code on GitHub with CI green · local load test · report draft (diagram, models, security, validation) · teammates' walkthroughs | CI badge green; report sections 1–5 drafted |
| **Day 3–4: QA** | Teammates test the app and scripts; fix bugs; add any extras | QA checklist passed |
| **Day 5: Cloud** | Create GCP account → bootstrap → `terraform apply` → data to GCS → pipeline workflow → deploy workflow → live URL · cloud load test + alert · screenshots · Pricing Calculator | Public URL works; alert email received; all evidence captured |
| **Day 6** | Report final · 2 timed demo rehearsals · backup recordings | Submitted |

**Why cloud last works:** all infrastructure is code (Terraform + workflows), so the GCP account is needed for about one day. That gives roughly 4–6 hours of setup plus deploy, and the trial clock and costs start as late as possible. **Risk:** problems found only on GCP. Mitigation: Terraform is already validated and CI builds and starts the exact container image; keep Day 5 free.

## 16. Risks

| Risk | Mitigation |
|---|---|
| Trial vCPU quota (≈ 8) | Dataproc sized to 8 vCPUs; Cloud Run uses separate quota |
| Demo network failure | Backup recordings; hotspot |
| Alert doesn't fire in time | Low "traffic spike" threshold, 1-minute window; tested in rehearsal |
| Cold start during demo | `min-instances=1` on demo day |
| Forgotten Dataproc cluster | Ephemeral workflow + `--max-idle` + budget alert |
| Trial ends early | Sign up after the local work; keep everything in Terraform so it can be recreated |
