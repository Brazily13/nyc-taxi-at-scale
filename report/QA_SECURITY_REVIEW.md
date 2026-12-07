# QA and security review

**Date:** 2026-11-22, updated 2026-11-25 for AWS · **Scope:** the whole repository (Spark jobs, API, web app, Terraform, CI/CD) running locally; since 25 Nov the AWS version (nothing is deployed yet) · **Result:** all QA checks pass; 11 security findings from 22 Nov: 10 fixed, each carried over to AWS or replaced by an AWS equivalent (S4's branch limit is now an accepted decision), and S11 closed (its tool was removed with Firebase); 9 accepted design decisions with reasons (§2.3), 4 of them new with AWS. The full timeline of every issue (56, with found/fixed times) is in the separate [QA report](QA_REPORT.md).

This document is evidence for the report's *Security* and *Testing* sections and for rubric item 3 ("authentication, encryption and least-privilege access in place **and shown**").

> **Platform change.** The review was first done on the Google Cloud version (22 Nov). Google denied the free-trial sign-up, and on 25 Nov the project moved to AWS: Cognito replaced Firebase Auth, Lambda + API Gateway replaced Cloud Run, S3 + CloudFront replaced Firebase Hosting, and an IAM user key replaced Workload Identity Federation for CI. Each finding below keeps its original text and says what it means on AWS.

---

## 1. QA results

| Check | How | Result |
|---|---|---|
| Fresh clone works | `git clone` from GitHub → README §1 setup → `pytest` | ✅ 28/28 then; 38/38 on 22 Nov; **51/51** now (CI runs the same suite on every push) |
| Login: sign out, wrong password, unknown email, short password, duplicate sign-up, invalid email | Browser automation on the login form (22 Nov, Firebase version) | ✅ friendly messages, no crashes (see finding S1) |
| Login on the AWS version: sign-up with the emailed 6-digit code, sign-in, reload, sign-out | Browser, with the local Cognito stand-in (25 Nov) | ✅ |
| Every tab × every year × every service combination | Browser automation + API fuzz test | ✅ no errors; no chart overflows its card; page never scrolls sideways |
| No service selected | Untick all chips | ✅ "Select at least one service to see data." |
| Phone layout (375 px) and medium widths (~1000 px) | Viewport emulation | ✅ after fixes Q2–Q3 |
| Filters visibly change the numbers | Compare KPIs for 2019 / 2020 / 2024 / Green only | ✅ after fix Q4 (see table below) |
| Load test | `scripts/loadtest.sh` (50 users, 1 min, 21 Nov) | ✅ 2,436 requests, 0 failures, p95 13 ms. AWS version (25 Nov, 10 users × 15 s, signing in through the Cognito stand-in): 143 requests, 0 failures |
| Full data pipeline | **2,023,634,064 rows, 278 files** (all of 2019-01 → 2026-09) in 13 min on a laptop | ✅ 7 validation checks pass, 0 fail (row counts match the source files for every month) |

KPI check after fixes Q4 + Q9 (Overview, values from the live page, all data):

| Filter | Trips | Valid | Rejected | Avg fare | Revenue |
|---|---|---|---|---|---|
| 2019, all services | 325.5M | 314.2M | 3.47% | $15.13 | $6.09B |
| 2020, all services | 169.7M | 164.1M | 3.30% | $16.04 | $3.30B |
| 2024, all services | 281.3M | 269.2M | 4.31% | $23.59 | $8.07B |
| 2020, Uber / Lyft only | 143.3M | 138.6M | 3.27% | $16.65 | $2.84B |
| 2024, Green taxi only | 660,218 | 610,724 | 7.50% | $17.75 | $14.5M |

### QA bugs found and fixed

| # | Bug | Fix |
|---|---|---|
| Q1 | "Fare per mile" spiked past $400 for some boroughs: it averaged fare ÷ distance per trip, so very short trips exploded it | Use total fares ÷ total miles (`jobs/tlc_common.py`); results regenerated (now $2–14 per mile) |
| Q2 | Charts drawn in hidden tabs overflowed their cards (Plotly's default 700 px width) | Resize charts whenever a tab is shown |
| Q3 | At ~1000 px the header squeezed the tabs and cut off "Data quality"; the 5th KPI card sat alone on a row | Tabs move to their own row below 1180 px; balanced KPI grid (5 / 3+2 / 2+2+1) |
| Q4 | **"All years show the same data":** the Overview KPIs were all-time totals and the timelines span all years, so changing filters seemed to do nothing | New `/api/summary` endpoint: KPIs follow the year + service filters; the selected year is shaded on timelines; every chart title states its scope and total |
| Q5 | Market share showed taxis at 100% before 2024 (no Uber/Lyft data downloaded before 2024) | Share chart starts at the first month with data for every selected service |
| Q6 | Uber line nearly invisible in dark mode | New palette checked on light and dark backgrounds |
| Q7 | Browsers kept old JavaScript after an update | `Cache-Control: no-cache` on HTML/JS/CSS (local server + Firebase Hosting; since 25 Nov the deploy workflow sets it on the S3 site files served by CloudFront) |
| Q9 | **Uber/Lyft showed nothing for 2019–2023 (e.g. during COVID):** only 2024+ had been downloaded to save time on day 1 | ✅ Downloaded Uber/Lyft Feb 2019 → Dec 2023 (NYC publishes these from Feb 2019; 59 months, 24 GB, which makes 92 months and 39 GB of Uber/Lyft data in total) and rebuilt: 2020 now shows 143M Uber/Lyft trips and the April 2020 drop (−80%). The app also says "No data for …" when a service has no data in a year, and "Partial year: … Feb–Dec 2019 only" when it has only part of it |
| Q8 | One downloaded file was truncated by a dropped connection | Download script retries until the Parquet footer (`PAR1`) is present |
| Q10 | **Full rebuild ran out of memory** after adding 2019–2022 Uber/Lyft: those files are a single 20M-row block (one Spark task each), and Spark sorted each task's rows before writing. Worse, `run_local_pipeline.sh` printed "done" with exit 0, so the stale results looked current | Spark now streams each file straight to its month folder (each file is exactly one service + month, so no sort is needed; same results, verified on 2024 KPIs); the script now stops with an error when a step fails |
| Q11 | At ~670 px the last tab was half hidden with no hint the row scrolls; partial years (Uber/Lyft 2019, everything in 2026) looked complete | Compact tabs below 760 px (all 7 fit), fade on the right edge on phones; partial-year notice |
| Q12 | Cloud-day settings would have repeated Q9: `config.env.example` loaded Uber/Lyft for 2024+ only, and `infra/run_pipeline.sh` defaulted to 2019–2025 (no 2026) | Both now cover 2019–2026, same as the local run; README §1b updated. (Both files were rewritten for AWS Glue on 25 Nov and still cover 2019–2026) |

The problems met while moving to AWS (23–25 Nov) are issues 44–56 in the [QA report](QA_REPORT.md).

---

## 2. Security review

### 2.1 Authentication: real token checks, nothing mocked

Login is **Amazon Cognito**. Every data request is checked twice:

1. **API Gateway's JWT authorizer** on `GET /api/{proxy+}` (issuer = our user pool, audience = our web client) rejects a bad token before Lambda runs. It exists only in the cloud, so it is checked on cloud day (§2.5).
2. **The API itself** verifies the token again on every call (PyJWT): RS256 signature with the pool's public keys (JWKS), issuer, audience, expiry, required claims (`exp`, `iat`, `iss`, `aud`, `sub`), and `token_use` = `id`. The second check matters: API Gateway's authorizer also accepts the pool's *access* tokens for our client, and the API does not.

The API's check is tested on every push by `tests/test_api_security.py`. A signing key is made for each run, and its public half is served as a JWKS document by a small HTTP server on 127.0.0.1, so the API fetches keys exactly as it does from Cognito, and the tokens are what Cognito would issue.

| Attack / case | Expected | Result |
|---|---|---|
| No token | 401 | ✅ 401 (every data endpoint) |
| Garbage token | 401 | ✅ 401 (`test_api.py`, where the check itself is stubbed; the deploy smoke test repeats it on the live URL) |
| Hand-forged unsigned token (`alg: none`) with valid-looking claims | 401 | ✅ 401 |
| Token signed with an attacker's key, using the pool's key ID | 401 | ✅ 401 |
| Token signed with an unknown key ID | 401 | ✅ 401 |
| Expired token | 401 | ✅ 401 |
| Token issued to another app client (wrong audience) | 401 | ✅ 401 |
| Token from another user pool (wrong issuer) | 401 | ✅ 401 |
| Access token instead of an ID token | 401 | ✅ 401 |
| Token without a subject (`sub`) | 401 | ✅ 401 |
| Valid ID token | 200 | ✅ 200 |
| `/api/health` without a token (smoke test) | 200 | ✅ 200 |
| The Lambda entry point, given API Gateway (HTTP API, v2) events | `/api/health` 200, `/api/meta` 401 | ✅ |

On 22 Nov, the Firebase version was tested the same way by hand, against a server in production mode: no token, garbage token, `alg: none`, unknown key, a genuine emulator token (wrong issuer for production) and the wrong scheme (`Basic …`) all got 401, and `/api/health` got 200.

### 2.2 Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| S1 | Medium | **Account enumeration:** the login form said "No account with that email", so anyone could test which emails are registered | ✅ Fixed: one generic "Incorrect email or password." for every sign-in failure; sign-up conflicts don't confirm the account either. **AWS:** the Cognito web client has `prevent_user_existence_errors` on, so Cognito returns the same error for an unknown email and a wrong password, and the page maps both to the same message. Cognito's sign-up call still reveals a registered email to anyone calling it directly (accepted, §2.3) |
| S2 | Medium | **Vulnerable dependency in the production image:** FastAPI 0.115.6 pulled Starlette 0.41.3 with 7 known advisories (PYSEC-2026-1941/1942/161/2280/2281/248/249) | ✅ Fixed: pinned to the versions the tests run on (FastAPI 0.165.0, Starlette 1.10.0, …); `pip-audit -r api/requirements.txt` reports **no known vulnerabilities**. **AWS (25 Nov):** the Lambda package uses the same pins plus Mangum 0.22.0, PyJWT 2.15.1, boto3 1.44.11 and pandas 3.1.1; `pip-audit` on those pins and on the full local environment (same versions) reports no known vulnerabilities |
| S3 | Medium | **Emulator misconfiguration risk:** if `FIREBASE_AUTH_EMULATOR_HOST` were ever set in production, firebase-admin would stop verifying token signatures | ✅ Fixed: the API refuses to start when that variable is set with the production backend (regression test). **AWS:** the local-only settings are now `COGNITO_JWKS_URL` (signing keys from a local server), `COGNITO_LOCAL_ENDPOINT` (the `/__cognito` forwarder to the local Cognito stand-in) and `SERVE_WEB`. The API refuses to start if any of them is set with a cloud backend (`s3` or `athena`); 5 regression tests |
| S4 | Medium | **Over-broad CI/CD permissions:** the deployer could deploy *any* Cloud Run service in the project, and *any* branch of the repo could obtain cloud credentials | ✅ Fixed: `run.developer` granted on the API service only; Workload Identity accepts only `refs/heads/main` of this repository. **AWS:** replaced by the CI user's inline policy (`infra/terraform/iam.tf`), which names one Lambda function, the web bucket, one CloudFront distribution, prefixes of the data bucket, the two Glue jobs, catalog database `tlc` and workgroup `tlc`, with no IAM or KMS administration. An access key can't be limited to a branch (accepted, §2.3) |
| S5 | Low | Unknown `services=` values (e.g. `<script>`, `" OR 1=1`) caused HTTP 500 (no data leaked) | ✅ Fixed: allow-list validation → 422; fuzz test covers all endpoints × filters |
| S6 | Low | `/openapi.json` published the full API schema | ✅ Fixed: disabled (`/docs`, `/redoc`, `/openapi.json` → 404) |
| S7 | Low | `server: uvicorn` header advertised the stack | ✅ Fixed: `--no-server-header` (Docker + local). **AWS:** there is no uvicorn on Lambda; locally `scripts/dev.sh` still uses the flag |
| S8 | Low | Third-party script (Plotly CDN) loaded without integrity check | ✅ Fixed: Plotly is now **self-hosted** (`web/public/vendor/`, from the npm registry with checksum verification) and `cdn.plot.ly` was removed from the CSP, so no third-party script host was trusted except Firebase's SDK. (A first attempt with an SRI hash correctly *blocked* a mismatching file, which confirmed the browser enforcement.) **AWS:** the login code is our own `auth.js` (plain `fetch`, no SDK), so the CSP is now `script-src 'self'` with no third-party script host at all; `connect-src` allows only our own origin and Cognito's regional endpoint |
| S9 | Low | Values inserted into the page with `innerHTML` were not escaped (data comes from our own pipeline, but defence in depth) | ✅ Fixed: all such values HTML-escaped |
| S10 | Low | Local PySpark 3.5.3 had a known advisory (PYSEC-2026-3966); dev only, the cloud runtime brings its own Spark (Dataproc then, AWS Glue 5.0 now) | ✅ Fixed: 3.5.8; full dev environment audit clean |
| S11 | Info | firebase-tools (deploy/emulator tool, **never served to users**) has 14 moderate advisories in transitive packages (`uuid`, `glob`, `minimatch`, `@opentelemetry/core`) | ✅ Closed on 25 Nov: firebase-tools and `web/package.json` were removed with Firebase. The site is published with the AWS CLI, so no Node.js tooling is left. (Before that: accepted, after upgrading 13.29 → 15.37, which removed the critical and high ones) |

### 2.3 Accepted design decisions (with reasons)

| Item | Why it's acceptable |
|---|---|
| Open sign-up (anyone can create an account) | The data is public; login exists to meter and protect the API, not to hide data. New accounts must confirm their email with a code. Could be limited to admin-created accounts (`admin_create_user_config { allow_admin_create_user_only = true }` on the Cognito user pool) if needed. |
| `GET /api/health` is public at API Gateway; every other route needs a token | Needed by the deploy smoke test; it returns only `{"status": "ok", "backend": …}`. The function's resource policy lets API Gateway invoke it only for this API (permission tied to the API's ARN), and there is no Lambda function URL. This replaces the GCP decision "Cloud Run allows unauthenticated *invocation*". |
| No per-user rate limiting | AWS WAF with CloudFront isn't available on the free plan. Mitigated by API Gateway throttling for the whole API (300 requests/s steady, 600 burst), Cognito's own request limits on sign-in, the "traffic spike" and "Lambda throttled" alarms, and the budget alert. |
| `style-src 'unsafe-inline'` in the CSP | Plotly injects inline styles; scripts remain strictly allow-listed (`script-src 'self'`; no `unsafe-inline` / `unsafe-eval` for scripts). |
| `force_destroy = true` on both buckets and the Athena workgroup; Cognito deletion protection off | Student project: allows a clean `terraform destroy`. Would be `false` / on in production. |
| *New with AWS:* **one IAM user access key for CI** instead of keyless login | The free plan's service control policy denies `iam:*Provider*`, so GitHub's OIDC login can't be set up. Mitigations: least privilege (the CI user can deploy this one function, site and distribution, and run the pipeline; it can't change IAM, KMS or Terraform-managed settings, or delete `raw/` and `curated/`); the key lives only in encrypted GitHub secrets (not passed to workflows from forks); it is created with the AWS CLI, so it never appears in Terraform state; rotate it if exposed, and delete it after the demo. Branch rule (added 25 Nov): the two secrets live in the `production` GitHub environment, which only `main` may use, and all three AWS workflows (`deploy.yml`, `pipeline.yml`, `ingest.yml`) run in it, so a workflow on another branch can't read the key (the equivalent of S4's `main`-only rule). Residual risk: the key is long-lived until it is deleted after the demo. |
| *New with AWS:* **`USER_PASSWORD_AUTH` over TLS instead of SRP** | SRP keeps the password inside the browser, but needs AWS's JavaScript SDK (Amplify) or hand-written SRP maths. Plain password auth lets `auth.js` be about 100 lines of `fetch` with no third-party script, so the CSP stays `script-src 'self'`. The password goes over HTTPS straight from the browser to Cognito's endpoint, never to our API or our logs (locally it passes through `/__cognito` on localhost, which production refuses to start with). |
| *New with AWS:* **login tokens in `sessionStorage`** | The ID and refresh tokens are readable by scripts on our own origin, so an XSS bug could steal them. Mitigations: strict CSP (`script-src 'self'`, no inline or third-party scripts), escaped output (S9), ID token valid for 1 hour, refresh token for 1 day and revoked on sign-out, and the session ends when the tab closes. The alternative (HTTP-only cookies) needs a server-side token handler, which isn't worth it for public data. |
| *New with AWS:* **Cognito's sign-up call can reveal that an email is registered** | `prevent_user_existence_errors` covers sign-in, password reset and code confirmation, but Cognito's SignUp operation still returns `UsernameExistsException` (a Cognito limitation). The page shows one generic message ("Could not create that account. Try signing in instead."), but someone calling Cognito's API directly can see the error. Accepted because the accounts guard public data; the only alternative is turning off self-service sign-up. |
| *Plan C (optional, prepared 8 Dec):* **the front end on Vercel, `/api/*` forwarded through Vercel's proxy** | Gives a readable address (`nyc-taxi-at-scale.vercel.app`) and a CDN while CloudFront is refused (QA report, issue 58). Passwords still go from the browser straight to Cognito; the 1-hour ID token on each API call passes through Vercel (HTTPS on both legs), and API Gateway and the API check it exactly as before. The Vercel site sends the same CSP and security headers, and the API's own caching rules pass through unchanged. The Vercel token is a second long-lived CI secret: kept in the `production` environment (main only), scoped to the personal account, with an expiry date, deleted after the demo. Off until the project lead switches it on (README §2). |

### 2.4 Controls verified in place

Checked locally and in the code on 25 Nov; the live checks are in §2.5.

- **Secrets:** full git history scanned again on 25 Nov for AWS access keys (`AKIA…`/`ASIA…`), private keys, GitHub/Slack/OpenAI tokens and service-account JSON: **0 matches**. `config.env`, `*.tfvars`, `*.tfstate`, `infra/terraform/backend.hcl`, the generated `web/public/config.json` and the local logins file `.dev-users` are git-ignored (checked with `git check-ignore`), and none is tracked. The CI key is created with the CLI, not by Terraform. Commits use the GitHub no-reply address.
- **Dependencies:** `pip-audit` on the Lambda package's pinned requirements and on the full local environment: no known vulnerabilities (25 Nov). No Node.js tooling left.
- **Encryption in transit:** CloudFront redirects HTTP to HTTPS for the site and accepts only HTTPS on `/api/*`; CloudFront reaches API Gateway over HTTPS (TLS 1.2); API Gateway and Cognito are HTTPS-only; both bucket policies deny any request that isn't HTTPS; HSTS (1 year), sent by CloudFront's response-headers policy and by the API.
- **Encryption at rest:** customer-managed AWS KMS key `alias/nyc-taxi-data` (yearly automatic rotation) on the data bucket (SSE-KMS with a bucket key), Athena query results, Glue job output and logs (Glue security configuration), the CloudWatch log groups (Lambda, API Gateway access logs) and the SNS alert topic. The key policy lets only this account's IAM policies, CloudWatch Logs for this account's log groups, and CloudWatch/EventBridge (to publish to the encrypted topic) use it. The site bucket uses S3-managed encryption (its files are the public web pages); the Terraform state bucket is versioned, S3-encrypted and blocked from public access.
- **Least privilege:**
  - Glue role `nyc-taxi-glue-jobs`: AWS's base Glue role plus read `raw/`, `code/`, `curated/`, write `curated/`, `results/`, `tmp/`, our KMS key and the `/aws-glue` log groups;
  - API role `nyc-taxi-api`: read **only** `tables/*`, KMS decrypt and its own log group. It **can't read `raw/` or `curated/`**. Athena and Glue Data Catalog rights are added only if the API is switched to its optional Athena backend (`api_data_backend = "athena"`);
  - CI user `nyc-taxi-ci`: see §2.3. Terraform is applied by the project lead.
  - Only our CloudFront distribution can read the site bucket (Origin Access Control + source-ARN condition); API Gateway may invoke the Lambda function only for our API, and there is no function URL.
- **Public exposure:** Block Public Access on both buckets, and object ownership set so ACLs are disabled. There are no VMs, VPCs, public IPs or SSH: Glue, Lambda, Athena and API Gateway are serverless. Athena refuses any query that would scan more than 25 GB (enforced workgroup settings).
- **Cognito:** email sign-in, email verification with a 6-digit code, 8-character minimum password (length over composition rules, NIST SP 800-63B), `prevent_user_existence_errors`, token revocation, ID token 1 hour, refresh token 1 day, no client secret (a browser app can't keep one).
- **API caching:** CloudFront's `/api/*` behaviour puts the `Authorization` header in the cache key with a TTL of 0 (at most 1 s), and the API marks its responses `private`, so one user's data is never served to another.
- **Browser hardening:** CSP, `X-Frame-Options: DENY` + `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, strict referrer policy; sent by CloudFront for the site and by the API for its own responses.
- **Errors:** unhandled exceptions return a generic `{"detail": "Internal error"}`; details go only to the server log (JSON lines in CloudWatch Logs).
- **Production guard:** the API refuses to start with any local-only setting and a cloud backend (S3 above; 5 tests).

### 2.5 To verify on cloud day

1. **CI permissions:** the Deploy, Ingest and Pipeline workflows succeed with only the CI user's policy. If a step fails with `AccessDenied`, add only the missing action to `iam.tf`.
2. **Two token gates, live:** `curl -i https://<id>.cloudfront.net/api/meta` → 401, and with a forged token → 401 (the deploy smoke test does both); `/api/health` → 200; a real sign-in → 200. Optional: an access token is let through by API Gateway but refused by the API (401).
3. **HTTPS and headers:** `curl -I http://<id>.cloudfront.net/` → redirect to HTTPS; HSTS, CSP and `X-Frame-Options` present on the site and on `/api/*`.
4. **"Denied" test:** IAM policy simulator: role `nyc-taxi-api`, `s3:GetObject` on `raw/…` and `curated/…` → **denied**, on `tables/…` → allowed; user `nyc-taxi-ci`, `s3:DeleteObject` on `raw/…` and any `iam:*` action → denied. Screenshot for the report.
5. **Encryption:** the KMS key on the data bucket's default encryption, the Athena workgroup, the Glue security configuration, the log groups and the SNS topic; automatic rotation on. Screenshot.
6. **Public access:** Block Public Access on both buckets; opening a site file by its direct S3 URL fails (only CloudFront can read it).
7. **Cognito:** user pool settings screenshot (password policy, email verification, user-existence errors hidden); a real sign-up receives the email code; wrong password and unknown email show the same message on the live site.
8. **Data path:** if the live dashboard says "No results loaded yet" after the pipeline ran, check the Lambda log for "table not published": with the S3 backend a missing permission (S3 or KMS) looks the same as a missing table.
9. **Athena and Lake Formation settings** on the new account allow the Glue role and the CI user to use catalog database `tlc` (check before the pipeline).
10. **Load-test account:** fixed 25 Nov: against the cloud, `scripts/loadtest.sh` now gives the confirmed test account a random password for that run only (the repository's default password is used only with the local stand-in) and deletes the account when the test ends. Check that the account is gone after the cloud load test.
11. **After the demo:** delete the CI user's access key (`aws iam delete-access-key`), and remove the GitHub secrets.
