# NYC Taxi at Scale: testing and QA report

**Cloud Computing, end-of-year project: companion to the main report ([REPORT.md](REPORT.md))**

| | |
|---|---|
| Team | [Member 1 name, student ID] (project lead) · [Member 2 name, student ID] · [Member 3 name, student ID] |
| System under test | NYC Taxi at Scale: PySpark pipeline (2,023,634,064 trips), FastAPI API, login-protected web dashboard, Terraform and GitHub Actions. Built for Google Cloud first; since 25 Nov built for AWS (Glue, S3, Athena, Lambda + API Gateway, CloudFront, Cognito). Architecture: main report, section 2 |
| Scope | Everything that runs locally: Spark jobs, data validation, API, web app, infrastructure code, CI/CD. Nothing has been deployed to a cloud yet (Google Cloud: sign-up denied; AWS: cloud day still to come). Cloud checks are listed in section 8 for cloud day |
| Period covered | the build (evening of 21 Nov 2026 → 22 Nov 2026 12:20) and the move from Google Cloud to AWS (23–25 Nov 2026); local time, UTC+2 |
| Source code | https://github.com/Brazily13/nyc-taxi-at-scale |
| Detailed security evidence | [QA_SECURITY_REVIEW.md](QA_SECURITY_REVIEW.md) |

## Summary

| | |
|---|---|
| Automated tests | **51**, all passing, on every push (all 27 CI runs so far green, to 25 Nov) |
| Data validation | **7 pass, 0 fail, 1 warning** over 2,023,634,064 rows; Spark's row count matches the source files for all 278 months |
| Security findings | **11** (22 Nov): 10 fixed, each carried over to AWS or replaced by an AWS equivalent (S4's branch limit is now an accepted decision); S11 closed on 25 Nov (its tool was removed with Firebase). Plus 9 accepted design decisions, 4 of them new with AWS |
| Problems found | **56**, all fixed or explained. 4 were reported by the user, 15 caught by automated checks, 33 by our own QA passes, reviews and audits, and 4 came from the cloud providers' checks and account rules. Issues 44–56 come from the move to AWS |
| Load test (local) | 21 Nov, 50 users × 1 min: 2,436 requests, 0 failures, p95 13 ms. 25 Nov, AWS version with the Cognito stand-in, 10 users × 15 s: 143 requests, 0 failures (smoke test only) |

---


This report documents how we tested the system and **every problem we found, when we found it, and when and how it was fixed**. All dates are in 2026 and times are local (UTC+2). The build ran from the evening of 21 November to the morning of 22 November. On 23 November Google denied the Google Cloud sign-up, and on 25 November the project moved to AWS (issues 44–56).

## 1. Approach

We tested in six layers. Every bug that could be reproduced in code also became an automated regression test.

| Layer | What it covers | Where | When it runs |
|---|---|---|---|
| 1. Automated tests (51) | Spark logic on small hand-built files; every API endpoint; authentication with real signed tokens and attack cases; the S3 and Athena data backends; the Lambda entry point | `tests/` | Every push (GitHub Actions `ci.yml`), and locally |
| 2. Data validation (7 checks + 1 warning) | The real output of every full pipeline run, against an independent count | `validation/` | After every pipeline run (local, and AWS Glue on cloud day) |
| 3. Manual QA passes | Every tab × year × service filter, login flows, phone and desktop layouts, done with browser automation | this section | After each feature batch, and after the move to AWS |
| 4. Security review | Forged and wrong tokens, dependency audit, IAM review, browser hardening, secret scan | `report/QA_SECURITY_REVIEW.md` | 22 Nov, updated for AWS on 25 Nov, plus regression tests |
| 5. Load test | Throughput, latency, error rate under concurrent users | `scripts/loadtest.sh` | Locally now; on Lambda on cloud day |
| 6. CI gate | Tests, Terraform `fmt`/`validate`, the Lambda package build and a test call with an API Gateway event (until 25 Nov: container build and start-up) | `.github/workflows/ci.yml` | Every push; all 27 CI runs so far passed (to 25 Nov). The 7 Deploy runs were skipped by design until the cloud settings exist |

## 2. Automated tests

**51 tests, all passing** (about 11 s locally, about 1 minute in CI):

| File | Tests | What they check |
|---|---|---|
| `test_pipeline.py` | 14 | File-name parsing; year ranges; derived columns (including zero fare and zero duration); **every rejection reason is counted exactly once**; row accounting for every month; two months with different schemas load together; nanosecond timestamps, company names and Uber/Lyft totals; airports, tips, Manhattan and zone tables; zone-month counts add up to valid rows; **a re-run produces byte-identical files** |
| `test_api.py` | 17 | Health endpoint is public; every data endpoint needs a login (7 endpoints, one case each); KPIs follow the year and service filters; monthly, zones, heatmap and quality endpoints; security headers present; bad input rejected; per-service coverage reported. The token check is replaced by a stub here; the real one is tested in the next file |
| `test_api_security.py` | 20 | **The real Cognito token check, nothing mocked:** a signing key made for each run is served as a JWKS over local HTTP, exactly as Cognito publishes its keys (issue 49). A valid ID token is accepted; a forged unsigned token (`alg: none`) is rejected; a token signed with the wrong key (with the pool's key ID, and with an unknown one) is rejected; expired, issued to another app client (audience), from another user pool (issuer), an access token instead of an ID token, and a missing subject all get 401 (5 cases). No API schema or docs published; unknown service names give 422, not 500; **every endpoint × every service combination × every year never errors** (fuzz test); the API refuses to start when any of the 3 local-only settings is set with a cloud backend (3 cases) and for both cloud backends, `s3` and `athena` (2 cases); error responses don't leak internals. The S3 backend reads a published table with numbers kept numeric, and a never-published table gives an empty result, not a 500; the Athena backend retries when throttled and reads Athena's quoted CSV results with numbers kept numeric, and a missing table gives an empty result; the Lambda handler answers API Gateway (HTTP API, v2) events: `/api/health` 200, `/api/meta` 401 |

Until 25 Nov the security file had 7 tests against the Firebase token check. The move to Cognito rewrote it so that no part of the token check is mocked.

## 3. Data validation results

See the main report, section 4.3. In short:

- the latest full run passes all 7 checks over **2,023,634,064 rows**;
- Spark's count matches the count stored in every source file, month by month;
- re-running the 2024 data after the memory fix (issue 39) gave **identical** results (281,300,386 trips in 2024; 660,218 green-taxi trips in 2024).

On AWS, `pipeline.yml` runs the same checks after every Glue run, and `validation/athena_checks.sql` recomputes the monthly counts with Athena over the same curated files (cloud day).

## 4. Manual QA passes

Done with browser automation on the running app: the local server with the Firebase Auth emulator until 22 Nov, and the AWS version with the local Cognito stand-in on 25 Nov.

| Check | Result |
|---|---|
| Fresh clone from GitHub → README setup → tests | ✅ passes (28/28 at the time; 51/51 now, in CI on every push) |
| Sign-in flows: sign out, wrong password, unknown email, short password, duplicate sign-up, invalid email | ✅ clear messages, no crashes; the same message for wrong password and unknown email (issue 18); re-tested 22 Nov 12:12 (Firebase version) |
| AWS version, locally (25 Nov): sign-up with the emailed 6-digit code, sign-in, reload, Cloud performance tab, sign-out | ✅ (issue 51) |
| Every tab × every year × every service combination | ✅ no errors, no chart wider than its card, page never scrolls sideways |
| No service selected | ✅ "Select at least one service to see data." |
| Widths: 375 px (phone), ~670 px, ~1000 px, desktop | ✅ after issues 21 and 40 |
| Filters visibly change the numbers | ✅ after issue 30 (table below) |
| Years with no or partial data | ✅ "No data for …" and "Partial year: … Feb–Dec 2019 only" notices (issues 34 and 40) |
| Load test (21 Nov, 50 users × 1 min) | ✅ 2,436 requests, 0 failures, p95 13 ms |
| Load test, AWS version (25 Nov, 10 users × 15 s, signing in through the Cognito stand-in) | ✅ 143 requests, 0 failures (smoke test only) |

KPIs read from the live page with the full dataset, showing that the filters work:

| Filter | Trips | Valid | Rejected | Average fare | Revenue |
|---|---|---|---|---|---|
| 2019, all services | 325.5M | 314.2M | 3.47% | $15.13 | $6.09B |
| 2020, all services | 169.7M | 164.1M | 3.30% | $16.04 | $3.30B |
| 2020, Uber / Lyft only | 143.3M | 138.6M | 3.27% | $16.65 | $2.84B |
| 2024, all services | 281.3M | 269.2M | 4.31% | $23.59 | $8.07B |
| 2024, green taxi only | 660,218 | 610,724 | 7.50% | $17.75 | $14.5M |

## 5. Security review summary

| # | Severity | Finding (22 Nov) | Status (25 Nov, AWS version) |
|---|---|---|---|
| S1 | Medium | Account enumeration: the login form said when an email wasn't registered | ✅ Fixed (one generic message). On AWS, Cognito is set to give the same answer for an unknown email and a wrong password; its sign-up call can still reveal a registered email (accepted, below) |
| S2 | Medium | The production image used Starlette 0.41.3, which has 7 published advisories | ✅ Fixed (FastAPI 0.165.0 / Starlette 1.10.0). Re-audited on 25 Nov for the Lambda package's pinned requirements: `pip-audit` clean |
| S3 | Medium | If the auth-emulator variable were ever set in production, token signatures would not be checked | ✅ Fixed (the API refuses to start; regression tests). Since 25 Nov the guard covers the 3 local-only settings with either cloud backend |
| S4 | Medium | The deploy account could deploy *any* Cloud Run service, and *any* branch could get cloud credentials | ✅ Fixed on GCP. Replaced on 25 Nov by the CI user's policy, which names this one Lambda function, web bucket, distribution, the two Glue jobs and one Athena workgroup. A branch limit can't be expressed for an access key (accepted, below) |
| S5 | Low | Unknown `services=` values caused HTTP 500 | ✅ Fixed (allow-list → 422; fuzz test) |
| S6 | Low | `/openapi.json` published the whole API schema | ✅ Fixed (disabled) |
| S7 | Low | `server: uvicorn` header revealed the stack | ✅ Fixed (locally; on Lambda there is no uvicorn server) |
| S8 | Low | Third-party script (Plotly from a CDN) loaded without an integrity check | ✅ Fixed (self-hosted; CDN removed from the CSP). Since 25 Nov the login code is our own `auth.js`, so the CSP trusts no third-party script host at all |
| S9 | Low | Values inserted into the page were not HTML-escaped | ✅ Fixed |
| S10 | Low | Local PySpark 3.5.3 had a published advisory (development only) | ✅ Fixed (3.5.8; AWS Glue brings its own Spark 3.5) |
| S11 | Info | firebase-tools (a developer tool, never served to users) has moderate advisories in its dependencies | ✅ Closed on 25 Nov: firebase-tools was removed with Firebase (no Node.js tooling left) |

Accepted design decisions, with reasons, are in `report/QA_SECURITY_REVIEW.md` §2.3. The main ones:

- open sign-up (the data is public);
- `/api/health` is public at API Gateway (for the deploy smoke test); every other route needs a token. This replaces "Cloud Run allows unauthenticated *invocation*";
- no per-user rate limit (WAF with CloudFront isn't available on the free plan; API Gateway throttles the whole API at 300 requests/s, and alarms watch traffic);
- *new with AWS:* one long-lived IAM user access key for CI, because the free plan blocks the keyless OIDC login. Mitigated by least privilege, encrypted GitHub secrets, creating the key outside Terraform, and deleting it after the demo;
- *new with AWS:* password sign-in (`USER_PASSWORD_AUTH`) over TLS instead of SRP, so the login code needs no third-party script;
- *new with AWS:* login tokens kept in `sessionStorage` (gone when the tab closes; protected by the strict CSP);
- *new with AWS:* Cognito's sign-up call can reveal that an email is registered; the page shows one generic message.

## 6. Issue log: everything that broke, and when it was fixed

We kept a timestamped log while building (`STATUS.md`, the git history and the build session's transcript). From it, this table lists **all 56 problems** we hit, in the order they were found, including the small ones. "Fixed" is the time the fix was verified, not when it was written.

| # | Found | Fixed | Area | What was broken | Found by |
|---|---|---|---|---|---|
| 1 | 21 Nov 23:21 | 21 Nov 23:21 | Data and Spark | Quality rules were built when the module loaded, before Spark had started | Our code review |
| 2 | 21 Nov 23:30 | 21 Nov 23:31 | Data and Spark | Test failure: pickup hour came out as 6 instead of 8 | Automated test |
| 3 | 21 Nov 23:31 | 21 Nov 23:33 | Data and Spark | Independent row counter crashed on the space in the folder name | Validation script |
| 4 | 21 Nov 23:33 | 21 Nov 23:33 | Data and Spark | Validation "failed" because green taxis reject 7.23% of rows | Validation script |
| 5 | 21 Nov 23:43 | 21 Nov 23:55 | Tooling | Python package install hung; the API could not start | Tool timeout |
| 6 | 21 Nov 23:47 | 22 Nov 00:01 | Tooling | Downloads and installs fought over the connection; pausing one download stopped its task | Our review |
| 7 | 21 Nov 23:49 | 21 Nov 23:51 | CI/CD and infra | Unfinished placeholder in the monitoring Terraform file | Our code review |
| 8 | 22 Nov 00:01 | 22 Nov 00:01 | Security | A command that looked for saved GitHub credentials was blocked | Safety system |
| 9 | 22 Nov 00:01 | 22 Nov 00:21 | CI/CD and infra | First push to GitHub failed (no sign-in, then missing permission) | Git error |
| 10 | 22 Nov 00:21 | 22 Nov 12:20 | CI/CD and infra | CI warned that three GitHub actions run on a retiring Node.js version | CI warnings |
| 11 | 22 Nov 01:07 | 22 Nov 01:07 | Documentation | Plan named the wrong load-test tool and the wrong number of alerts | Our review |
| 12 | 22 Nov 01:38 | 22 Nov 12:15 | Documentation | Progress log had wrong times (estimates and future times) | Our review, final audit |
| 13 | 22 Nov 01:38 | 22 Nov 01:50 | Data and Spark | First full Spark run failed after 3 s: a downloaded file was cut short | Spark error |
| 14 | 22 Nov 01:50 | 22 Nov 01:52 | Tooling | Spark's hidden checksum files were about to be committed | Our review |
| 15 | 22 Nov 01:50 | 22 Nov 01:51 | API and web UI | Market share showed taxis at 100% before 2024; Uber line invisible in dark mode | Our QA |
| 16 | 22 Nov 01:50 | 22 Nov 01:51 | Tooling | A restart command killed its own shell, so the tests after it never ran | Tool error |
| 17 | 22 Nov 01:51 | 22 Nov 01:51 | API and web UI | Browser kept the old JavaScript after a fix | Our QA |
| 18 | 22 Nov 02:11 | 22 Nov 02:14 | Security | Login revealed whether an email was registered (S1) | Our QA |
| 19 | 22 Nov 02:11 | 22 Nov 02:15 | API and web UI | Charts in hidden tabs overflowed their cards | Our QA |
| 20 | 22 Nov 02:11 | 22 Nov 02:16 | Data and Spark | "Fare per mile" over $400 for Newark airport | Our QA |
| 21 | 22 Nov 02:11 | 22 Nov 02:16 | API and web UI | At ~1000 px the "Data quality" tab was cut off and one KPI card sat alone | Our QA |
| 22 | 22 Nov 02:11 | 22 Nov 02:15 | API and web UI | Login page "looks really bad"; taxi checker pattern requested | **User** |
| 23 | 22 Nov 02:13 | 22 Nov 02:14 | Security | Values inserted into the page were not HTML-escaped (S9) | Security review |
| 24 | 22 Nov 02:14 | 22 Nov 02:14 | API and web UI | Dashboard opened from disk (`file://`) showed no login: "what do i do?" | **User** |
| 25 | 22 Nov 02:16 | 22 Nov 02:18 | Security | Malformed filter values caused HTTP 500 errors (S5) | Security review |
| 26 | 22 Nov 02:16 | 22 Nov 02:18 | Security | API schema was public, and a header revealed the server software (S6, S7) | Security review |
| 27 | 22 Nov 02:17 | 22 Nov 02:18 | Security | A test setting, if ever set in production, would switch off login checks (S3) | Security review |
| 28 | 22 Nov 02:19 | 22 Nov 02:19 | Security | Production image used a web-framework version with 7 published advisories (S2) | Audit tool |
| 29 | 22 Nov 02:19 | 22 Nov 02:25 | Security | Advisories in PySpark and in the deploy tool (S10, S11) | Audit tool |
| 30 | 22 Nov 02:23 | 22 Nov 02:27 | API and web UI | **"All the years show the same data"** | **User** |
| 31 | 22 Nov 02:27 | 22 Nov 02:27 | Security | Deploy account could deploy any service, from any branch (S4) | Security review |
| 32 | 22 Nov 02:27 | 22 Nov 02:27 | Tooling | Restarting the API also stopped the login emulator and erased the test account | Status check |
| 33 | 22 Nov 02:28 | 22 Nov 02:34 | Security | Charts stopped drawing: the browser blocked the chart library (S8) | Browser security check |
| 34 | 22 Nov 02:30 | 22 Nov 05:26 | Data and Spark | **Uber/Lyft showed 0 during COVID** | **User** |
| 35 | 22 Nov 02:43 | 22 Nov 02:45 | CI/CD and infra | CI test job slowed from about 1.5 to 8.5 minutes | Our review of CI timings |
| 36 | 22 Nov 02:45 | 22 Nov 05:10 | Tooling | Back-fill download would take about 5 hours | Our measurement |
| 37 | 22 Nov 02:52 | 22 Nov 02:53 | Tooling | Automatic rebuild would have waited forever | Our audit |
| 38 | 22 Nov 02:52 | 22 Nov 02:52 | Tooling | A combined import check of the load-test tool crashed | Our audit |
| 39 | 22 Nov 05:10 | 22 Nov 05:25 | Data and Spark | **Full rebuild ran out of memory, and the script still said "done"** | Our log review |
| 40 | 22 Nov 05:26 | 22 Nov 05:31 | API and web UI | Last tab clipped at ~670 px; partial years unlabelled; cloud settings would load Uber/Lyft 2024+ only | Our QA + config review |
| 41 | 22 Nov 05:28 | 22 Nov 05:29 | Documentation | Storage cost and "a billion trips" out of date after the dataset doubled | Our review |
| 42 | 22 Nov 12:01 | 22 Nov 12:15 | Documentation | Load-test figures briefly "corrected" to the wrong numbers while writing this report | Final audit |
| 43 | 22 Nov 12:01 | 22 Nov 12:15 | Documentation | The QA review document contradicted itself on finding and test counts | Final audit |
| 44 | 23 Nov 15:00 | 25 Nov 14:28 | Cloud platform | **Google denied the Google Cloud free-trial sign-up** (fraud check on the card): no cloud account | Google's fraud check |
| 45 | 25 Nov | 25 Nov 14:28 | Cloud platform | Amazon EMR (AWS's managed Spark cluster) is paid-plan only on the AWS free plan | AWS free-plan rules |
| 46 | 25 Nov | 25 Nov 14:28 | Security | Keyless CI login impossible: the free plan denies IAM OIDC providers | AWS free-plan rules |
| 47 | 25 Nov | 25 Nov 14:28 | Cloud platform | Regional resources allowed only in `eu-north-1`; the design used `us-central1` | AWS free-plan rules |
| 48 | 25 Nov | 25 Nov 14:28 | Tooling | The local Cognito stand-in sends no CORS headers, so the page couldn't call it | Browser (CORS check) |
| 49 | 25 Nov | 25 Nov 14:28 | Tooling | PyJWT won't fetch signing keys from a `file://` URL, which the new token tests needed | Writing the tests |
| 50 | 25 Nov | 25 Nov 14:28 | CI/CD and infra | Lambda build found no pandas 3 wheels for the older Linux platform tag; package close to the direct-upload cap | Build script |
| 51 | 25 Nov | 25 Nov 14:28 | API and web UI | New Cognito accounts must confirm a 6-digit email code; the login page had no step for it | Our review |
| 52 | 25 Nov | 25 Nov 14:31 | Cloud platform | The API queried Athena for each table, but the account allows only 20 concurrent Athena queries: a burst of new Lambda instances would queue | Our quota check |
| 53 | 25 Nov | 25 Nov 14:50 | Security | The cloud load test would create a confirmed login on the live site with the password written in the repository | Our review |
| 54 | 25 Nov | 25 Nov 14:50 | Security | The CI access key, as a repository secret, could be used by a workflow on any branch | Our review |
| 55 | 25 Nov | 25 Nov 14:50 | CI/CD and infra | API Gateway's 100 requests/s throttle was below the ~165 requests/s the planned 200-user load test sends | Our review |
| 56 | 25 Nov | 25 Nov 14:50 | Security | The Terraform state bucket (made by the bootstrap script) didn't refuse plain-HTTP requests, unlike the other two buckets | Our review |

*Times for issues 44–56:* issue 44's times come from STATUS.md. Issues 45–51 were found and fixed during the one migration session on 25 Nov; their found times were not logged, so only the date is shown. They were verified together at 14:28 (48 tests, `terraform validate`, the Lambda package build and a browser test of the local app) and are in commit `fd1d183`. Issue 52 was found just after, while checking the account's quotas, and fixed in commit `eca4d79` (14:31). Issues 53–56 were found in a review of the AWS code and documents on 25 Nov and fixed together at 14:50.

**By area:**

| Area | Issues |
|---|---|
| Data and Spark | 8 |
| API and web UI | 9 |
| Security | 14 |
| CI/CD and infrastructure | 6 |
| Tooling and local environment | 10 |
| Documentation | 5 |
| Cloud platform (the move to AWS) | 4 |

**By who found it:**

| Found by | Issues |
|---|---|
| The user | 4 (issues 22, 24, 30, 34) |
| Automated checks: tests, validation, CI, audit tools, Spark, Git and build errors, browser and safety checks | 15 |
| Our own QA passes, reviews and audits | 33 |
| The cloud providers' checks and account rules | 4 (issues 44–47) |

**Fix time:** 30 of the first 43 issues were fixed within 5 minutes of being found (issues 45–51 have no found time). The exceptions:

| Issue | What it needed | Took |
|---|---|---|
| 44 (cloud sign-up denied) | Moving the project to another cloud provider | About 2 days (23 Nov 15:00 → 25 Nov 14:28) |
| 34 (Uber/Lyft back-fill) | Downloading 24 GB | About 3 hours |
| 36 (slow download) | Waiting on the internet connection | About 2.5 hours |
| 10 (CI warnings) | Partly fixed at 01:07; the last action was only noticed during the final audit | About 12 hours |
| 12 (wrong log times) | Recurred several times | About 10.5 hours |

## 7. Issue details

Each entry gives the symptom, the cause, the fix, how the fix was verified, and the commit that contains it. Exact error messages are quoted. Where a component was later replaced in the move to AWS (25 Nov), a short *Since 25 Nov* note says what replaced it.

**Data and Spark**

- **1. Quality rules built too early.**
  - *Symptom:* noticed in a code review before the first test run. `jobs/tlc_common.py` built its Spark expressions for the quality rules when the module was imported. Spark expressions need a running Spark session, so any import before Spark started would crash.
  - *Fix:* the rules moved into a function, `quality_rules()`, which is called only when needed.
  - *Verified:* the first test run passed 14/14 (23:31). Commit `0542e94`.
- **2. Timestamp test failed by exactly two hours.**
  - *Symptom:* the first `pytest` run gave "1 failed, 13 passed". `test_derived_columns` expected pickup hour 8 and got 6 (`assert 6 == 8`).
  - *Cause:* the test built Python `datetime` objects. Spark converted them using the laptop's local time zone (UTC+2), although the pipeline itself runs in UTC.
  - *Real data affected?* No. Parquet timestamps are read without conversion; only the test fixture was wrong.
  - *Fix:* the test now builds timestamps from text inside Spark.
  - *Verified:* "14 passed in 8.33 s" at 23:31. Commit `0542e94`.
- **3. Independent row counter crashed.**
  - *Symptom:* `validation/raw_counts.py` reads row counts straight from each Parquet file's metadata, as a check that doesn't depend on Spark. It crashed with `ArrowInvalid: Cannot parse URI … syntax error at character ' '`.
  - *Cause:* the project folder is called "cloud project", and a space is not allowed in a `file://` URI.
  - *Fix:* local paths are opened through a local-file-system object instead of a URI.
  - *Verified:* for January 2024, the counter's 3,021,175 rows (56,551 green + 2,964,624 yellow) matched Spark exactly. Commit `0542e94`.
- **4. Reject-rate check "failed" on real data.**
  - *Symptom:* the first real-data validation reported `[FAIL] reject_rate`. Green taxis in January 2024 rejected 7.23% of rows, over our 5% limit.
  - *Cause:* not a pipeline bug. The rows really are bad: 1,909 with zero or impossible distance and 1,818 with impossible durations, out of 56,551.
  - *Fix:* this check became a **warning** that we explain in the main report (section 4.3), because the pipeline is right to reject these rows.
  - *Verified:* 6 pass, 0 fail, 1 warning. Commit `0542e94`.
- **13. First full Spark run failed after 3 seconds.**
  - *Symptom:* all 219 files had downloaded, but Spark stopped with `[CANNOT_READ_FILE_FOOTER] … fhvhv_tripdata_2026-07.parquet`.
  - *Cause:* the internet connection had dropped mid-download. The download script accepted any HTTP 200 response, so it kept a file that was cut short.
  - *Fix:* `ingest/download_tlc.sh` now checks that each file ends with the Parquet "PAR1" footer and retries up to 4 times. Only HTTP 403/404 count as "not published yet".
  - *Verified:*
    - a scan of all 219 files found only that one bad file, which was re-downloaded (496 MB);
    - the full run then processed 1,026,191,174 rows in 474 s, and every check passed (01:50);
    - the retry logic later caught 3 more cut-short downloads by itself.
  - Commit `d8a9598`.
- **20. "Fare per mile" over $400.**
  - *Symptom:* the Money tab showed more than $400 per mile for Newark airport.
  - *Cause:* we averaged fare ÷ distance trip by trip, so a few very short trips with normal fares blew up the average.
  - *Fix:* total fares ÷ total miles. Results regenerated in 118 s.
  - *Verified:* 2025 values are now $2.19 (green taxi, Staten Island) to $13.50 (Uber/Lyft, Newark). Commit `0a82750`.
- **34. Uber/Lyft showed zero during COVID (user report).**
  - *Report:* the user wrote: "check the data for uber during covid because it shows 0 everywhere and uber was working normally at that time", then "should we not have data for uber starting from our time range?".
  - *Cause:* to save time on day 1, only 2024–2026 Uber/Lyft data had been downloaded. The dashboard then showed a silent zero for earlier years.
  - *Fix, two parts:*
    1. 02:33: the dashboard now says "No data for Uber / Lyft in 2020 (available …)" instead of showing zero.
    2. We downloaded the missing 59 months (Feb 2019 → Dec 2023, 24 GB) and rebuilt everything (05:26). Jan 2019 does not exist: the city publishes these records only from Feb 2019.
  - *Verified:*
    - 2020 now shows 143.3M Uber/Lyft trips;
    - April 2020 is 80.0% below April 2019 (20,974,856 → 4,192,203);
    - two companies that later shut down, Juno and Via, now appear.
  - Commits `0a82750`, `f594bf4`.
- **39. Full rebuild ran out of memory, and the script still said "done".**
  - *Symptom:* the first rebuild with all 278 files crashed 30 seconds into writing with `[UNABLE_TO_ACQUIRE_MEMORY] Unable to acquire 65536 bytes of memory, got 0`. The rebuild script **still printed "done" and exited with success**, so the old results looked current.
  - *Cause, two problems:*
    1. The 2019–2022 Uber/Lyft files are stored as a single block of 15–20 million rows each; the 2024 files use blocks of about 1 million rows. Spark gives one task to each block, and before writing, Spark 3.5 sorted every task's rows by service, year and month, which ran out of memory on a 20-million-row task.
    2. The script piped Spark's output through `grep … || true`, which turned any failure into success.
  - *Fix:*
    - Every input file belongs to exactly one service and month, so the sort is unnecessary. We turned it off (`spark.sql.optimizer.plannedWrite.enabled=false`, up to 4 concurrent writers), so each file streams straight to its folder. This also lowers memory use on Dataproc.
    - `scripts/run_local_pipeline.sh` now stops with an error if any step fails.
  - *Verified:*
    - 2,023,634,064 rows in 774 s, 7 checks pass, 0 fail;
    - the 2024 numbers are **identical** to the earlier run, so the change affected memory only, not results.
  - Commits `22589ca`, `f594bf4`.
  - *Since 25 Nov:* Dataproc was replaced by AWS Glue, which runs the same code with the same setting.

**API and web UI**

- **15. Market share misleading; Uber line invisible.**
  - *Symptom:* before 2024 the share chart showed taxis at 100%, because no Uber/Lyft data had been loaded for those years. The Uber line (dark grey) almost disappeared in dark mode.
  - *Fix:* share is shown only for months that have data for every selected service, and Uber is now blue.
  - *Verified:* screenshot at 01:51. Commit `eefbd28`.
- **17. Browser kept old JavaScript.** After a fix, the browser still ran the cached `app.js`.
  - *Fix:* `Cache-Control: no-cache` for HTML, JavaScript and CSS, both locally and in `firebase.json`.
  - *Verified:* the header was present at 02:16. Commit `eefbd28`.
  - *Since 25 Nov:* Firebase Hosting was replaced by S3 + CloudFront; `deploy.yml` uploads the site files with `Cache-Control: no-cache`.
- **19. Charts overflowed their cards.** Charts drawn while their tab was hidden fell back to Plotly's default 700 px width.
  - *Fix:* each chart is resized whenever its tab is shown.
  - *Verified:* a script measured 0 overflow on all 7 tabs × 8 years, with no sideways scroll. Commit `0a82750`.
- **21. Cramped header at ~1000 px.** The tabs were squeezed and "Data quality" was cut off, and the fifth KPI card sat alone on its row.
  - *Fix:* below 1180 px the tabs move to their own row, and the KPI grid is balanced (5 / 3 + 2 / 2 + 2 + 1).
  - *Verified:* screenshots at 993 px and 375 px. Commit `0a82750`.
- **22. Login page redesign (user request).** The user wrote: "create a better looking page when logging in and fix the margins it looks really bad as is add styling and life into it", then "add the checkered pattern of the yellow taxi to the login page as well".
  - *Fix:* a split-screen login with an animated night skyline and a moving taxi, yellow-cab checker bands, a sign-in / create-account switch, a show-password button and loading spinners.
  - *Verified:* screenshots on desktop and phone. Commit `0a82750`.
- **24. Dashboard opened from disk.** The user's screenshot showed the page opened as `file:///…/web/public/index.html`, with the question "what do i do?".
  - *Cause:* a page opened from disk can't reach the API or the login service.
  - *Fix:* the page was opened at http://localhost:8000 instead, which is what README §1 says.
  - *Verified:* the page loaded and login worked (02:14).
- **30. "All the years show the same data" (user report).** The user wrote: "there's something wrong all the years show the same data and the same issue with uber/lyft green taxi and the yellow taxis".
  - *Cause:* the API already returned different data per filter, but the Overview's KPI cards were all-time totals (1.03B trips, 4.61% rejected, $27.69B), and the timeline charts always span 2019–2026. Changing the year therefore seemed to do nothing.
  - *Fix:*
    - a new `/api/summary` endpoint, so the KPIs follow the selected year and services;
    - the selected year is shaded on every timeline;
    - every chart title states its scope.
  - *Verified:*
    - new regression test `test_summary_follows_filters`;
    - in the browser, 2019 showed 90.9M trips, 2020 26.4M, 2024 281.3M, and green taxis in 2024 660,218. That was before issue 34 added the 2019–2023 Uber/Lyft data; current values are in section 4.
  - Commit `0a82750`.
- **40. Narrow screens, partial years and cloud settings.**
  - *Narrow screens:* at about 670 px the last tab was cut off by 16 px, with no sign that the row scrolls.
  - *Partial years:* years with only partial data looked complete (Uber/Lyft in 2019; everything in 2026).
  - *Cloud settings:* the cloud-day configuration example still downloaded Uber/Lyft for 2024+ only, which would have brought back issue 34 on the live site. `run_pipeline.sh` and `clean.py` also defaulted to 2019–2025, leaving out 2026.
  - *Fix:*
    - compact tabs below 760 px, and a fade at the right edge on phones;
    - a "Partial year: Uber / Lyft has data for Feb–Dec 2019 only" notice;
    - every default now covers 2019–2026.
  - *Verified:* all 7 tabs fit (632 px of tabs in 632 px of space); phone layout checked; CI green at 05:31. Commit `f594bf4`.
  - *Since 25 Nov:* `config.env.example` and `run_pipeline.sh` were rewritten for AWS Glue; they still cover 2019–2026, and so does the Glue clean job's default.
- **51. Email-code step for new accounts.**
  - *Symptom:* with Firebase, a new account was signed in at once. Cognito, set to verify email addresses, answers a sign-up with "not confirmed yet" and emails a 6-digit code; until the code is entered, sign-in fails with `UserNotConfirmedException`. The login page had nowhere to enter it.
  - *Fix:* a "Check your email" step with a code field, a "Confirm email" button and a "resend" link. After confirming, the page signs in automatically (the password is kept in memory only for that step). Signing in to an unconfirmed account also opens this step. Cognito's error codes map to friendly messages (wrong code, expired code, too many attempts).
  - *Verified:* in the browser with the local Cognito stand-in (which sends no email and accepts any code) on 25 Nov: sign-up with the code step, sign-in, reload, sign-out. Real email delivery is on the cloud-day list. Commit `fd1d183`.

**Security** (cross-referenced to the S-numbers in section 5)

- **8. Credential lookup blocked.** While setting up GitHub, the assistant tried a command that would look for saved GitHub credentials in the laptop's keychain, and the safety system correctly blocked it.
  - *Outcome:* GitHub sign-in was left to the user, using a one-time code entered in their own browser. No credentials were ever read or stored by the project.
- **18. Account enumeration (S1).**
  - *Symptom:* the login form said "No account with that email. Use Create account.", and sign-up said "That email already has an account". Anyone could test which emails are registered.
  - *Fix:* every sign-in failure now says "Incorrect email or password.", and sign-up says "Could not create that account. Try signing in instead."
  - *Verified:* re-tested on 22 Nov at 12:12. An unknown email and a wrong password show the same message. An invalid email, empty fields and a short password each show a clear message, and none of them signs in. Commit `0a82750`.
  - *Since 25 Nov:* login is Amazon Cognito. The same messages are mapped from Cognito's error codes, and the user pool is set to give the same error for an unknown email and a wrong password. Cognito's sign-up call still reports an existing email to anyone calling it directly (accepted; security review §2.3).
- **23. Unescaped page content (S9).** Values were inserted into the page with `innerHTML` without escaping. The values come from our own pipeline, but escaping is basic defence in depth.
  - *Fix:* all inserted values pass through an `esc()` helper.
  - *Verified:* all tabs render. Commit `0a82750`.
- **25. Malformed filters gave HTTP 500 (S5).**
  - *Symptom:* while probing a production-mode server, `services=<script>` and `services=" OR 1=1` returned HTTP 500. No data leaked; the body was a generic "Internal error".
  - *Fix:* an allow-list (`yellow`, `green`, `fhvhv`) and a length limit; anything else gets HTTP 422.
  - *Verified:* a new fuzz test calls every endpoint × every service combination × every year. Commit `0a82750`.
- **26. API schema public; server software revealed (S6, S7).** `/openapi.json` returned the full API description to anyone, and every response carried `server: uvicorn`.
  - *Fix:* the schema and docs pages are switched off, and the server banner is removed (`--no-server-header`).
  - *Verified:* automated test, and re-tested on 22 Nov at 12:12: `/openapi.json` and `/docs` return 404, and there is no `server` header. Commit `0a82750`.
  - *Since 25 Nov:* the API runs on Lambda, where there is no uvicorn server; locally, `scripts/dev.sh` still starts uvicorn with `--no-server-header`.
- **27. Test setting could disable login checks (S3).**
  - *Risk:* if the variable that points the API at the local login emulator were ever set in production, the login library would stop checking token signatures.
  - *Fix:* the API now refuses to start when that variable is set together with the production database.
  - *Verified:* regression test. Commit `0a82750`.
  - *Since 25 Nov:* the Firebase emulator was replaced by a local Cognito stand-in. The guard now covers the three local-only settings (`COGNITO_JWKS_URL`, `COGNITO_LOCAL_ENDPOINT`, `SERVE_WEB`) and applies to both cloud backends (`s3`, `athena`); 5 regression tests (issue 52 added the second backend).
- **28. Vulnerable web framework in the production image (S2).**
  - *Symptom:* `pip-audit` showed that the production requirements pinned FastAPI 0.115.6, which pulls in Starlette 0.41.3, a version with 7 published advisories. The tests were already running on newer versions, so production and tests didn't match.
  - *Fix:* production is pinned to exactly the versions the tests use (FastAPI 0.165.0, Starlette 1.10.0).
  - *Verified:* `pip-audit` reports "No known vulnerabilities found". Commit `0a82750`.
  - *Since 25 Nov:* the container image was replaced by a Lambda package built from the same pinned `api/requirements.txt`, now with Mangum, PyJWT, boto3 and pandas 3.1.1. Re-audited on 25 Nov: `pip-audit` reports no known vulnerabilities for those pins and for the full local development environment.
- **29. Advisories in PySpark and the deploy tool (S10, S11).**
  - *Symptom:* the local PySpark 3.5.3 had a published advisory. `npm audit` of firebase-tools (used to deploy, never served to users) reported "20 vulnerabilities (14 moderate, 5 high, 1 critical)".
  - *Fix:* PySpark 3.5.8, and firebase-tools 13.29.1 → 15.37.0, which removed the critical and high ones. The 14 moderate ones need fixes from upstream and are **accepted**, because the tool only runs on developer and CI machines.
  - Commit `0a82750`.
  - *Since 25 Nov:* firebase-tools was removed with Firebase (the site is published with the AWS CLI), so S11 is closed.
- **31. Deploy permissions too broad (S4).** Our IAM review found two problems:
  - the GitHub deploy account could deploy *any* Cloud Run service in the project;
  - *any* branch of the repository could obtain cloud credentials.
  - *Fix:* the deploy role is granted on the API service only, and Workload Identity accepts only the `main` branch.
  - *Verified:* `terraform validate`. Testing against real Google Cloud is on the cloud-day checklist. Commit `0a82750`.
  - *Since 25 Nov:* Cloud Run and Workload Identity Federation were replaced (issue 46). The CI user's policy names this one Lambda function, web bucket, CloudFront distribution, the two Glue jobs and Athena workgroup `tlc`. An access key can't be limited to the `main` branch, so that part is now an accepted decision (security review §2.3).
- **33. Chart library blocked by the browser (S8).**
  1. To pin the chart library to an exact copy, we added an integrity hash (Subresource Integrity), but computed it from a download our own tool had cut off at 3,025,460 of 4,558,696 bytes.
  2. The browser correctly refused the real file, and the charts stopped drawing. This proved the protection works.
  3. *Fix:* the library is now **self-hosted**, from the npm registry, which verifies checksums. The external CDN was removed from the Content Security Policy entirely.
  - *Verified:* the file is served complete (4,558,696 bytes), and all 7 tabs render. Commit `0a82750`.
  - *Since 25 Nov:* the login code is our own `auth.js` (plain `fetch`, no SDK), so the Firebase SDK's script host is gone from the CSP too: `script-src 'self'` only.
- **46. Keyless CI login not possible on the AWS free plan.**
  - *Symptom:* the GCP design let GitHub Actions log in without any stored key (Workload Identity Federation, `main` branch only; issue 31). The AWS equivalent needs an IAM OIDC identity provider for GitHub, and the free plan's service control policy denies `iam:*Provider*`.
  - *Fix:* one IAM user, `nyc-taxi-ci`, with a least-privilege inline policy (`infra/terraform/iam.tf`). It may update this Lambda function's code, publish the site to the web bucket, invalidate this CloudFront distribution, upload to `raw/` and `code/`, read `results/` and `curated/`, write `tables/` and `athena-results/`, start and read the two Glue jobs, manage tables in catalog database `tlc` and run Athena in workgroup `tlc`. It can't delete `raw/` or `curated/`, and can't change IAM, KMS or any Terraform-managed setting (Terraform is applied by the project lead). Its access key is created with the AWS CLI, so it never appears in Terraform state; it is stored as two encrypted GitHub secrets and will be deleted after the demo.
  - *Verified:* `terraform validate`; the workflows read the key only from GitHub secrets. Whether each workflow works with exactly these permissions, and the policy-simulator check, are on the cloud-day list. Commit `fd1d183`.
  - Follow-up (25 Nov): the secrets go in the `production` GitHub environment, limited to `main`, and all three AWS workflows run in it, so other branches can't use the key. The remaining risk (a long-lived key until it is deleted after the demo) is an accepted decision, security review §2.3.

**CI/CD and infrastructure**

- **7. Placeholder in monitoring code.** An unfinished placeholder was left in the dashboard definition in `monitoring.tf`.
  - *Fix:* replaced with the real dashboard before anything ran.
  - *Verified:* `terraform validate` passed at 23:51. Fixed before the first commit (`0542e94`).
  - *Since 25 Nov:* this Google Cloud monitoring file was replaced by the CloudWatch version (dashboard, 5 alarms, SNS topic, budget).
- **9. First push to GitHub failed.**
  1. `git push` failed because there was no sign-in ("could not read Username … terminal prompts disabled").
  2. The terminal panel inside the coding app didn't accept typing, so the interactive login couldn't be completed there. The user said: "it not letting me write anything in the terminal opened in here".
  3. A second attempt through a pseudo-terminal hung.
  4. *Fix:* a non-interactive device-code login. The user entered the one-time code in Chrome ("open the github page on chrome and ill use the code over there").
  5. The next push was refused: the token lacked the `workflow` permission needed to upload GitHub Actions files. Fixed with a second code.
  - *Verified:* pushed at 00:19, first CI run green at 00:21.
- **10. Deprecated Node.js in GitHub Actions.**
  - *Symptom:* the first CI run warned that three actions run on Node.js 20, which GitHub is retiring.
  - *Fix:* at 01:07 we upgraded `checkout` (v5), `setup-python` (v6) and `setup-java` (v5). `setup-terraform` was missed and kept warning; the final audit for this report caught it, and it was upgraded to v4 at 12:20.
  - Commits `f12a8f9` and the commit containing this report.
- **35. CI slowed from 1.5 to 8.5 minutes.** The test job took 8 min 33 s, 456 s of it in `pip install`, while the tests themselves took 29 s.
  - *Cause:* pip's dependency resolver. It was slow after a commit that changed the requirements.
  - *Fix:* install with `uv` instead.
  - *Verified:* the next run's test job took 66 s, and all three jobs were green. Commit `6a02ea5`.
- **50. Lambda package: pandas 3 wheels and package size.**
  - *Symptom:* `scripts/build_lambda.sh` downloads Linux wheels for Lambda on any machine. pandas 3 publishes Linux wheels only with the newer `manylinux_2_28` platform tag, so a build that asked only for the older `manylinux2014` tag found no pandas to install.
  - *Fix:* the build accepts `manylinux_2_28_x86_64` too. Lambda's Python 3.12 runtime runs on Amazon Linux 2023 (glibc 2.34), and these wheels need glibc 2.28 or newer, so they work. The package is 47 MB zipped and 126 MB unzipped (Lambda allows 250 MB unzipped). Direct uploads are capped at 50 MB, so `deploy.yml` uploads the zip to S3 and points Lambda at it.
  - *Verified:* the CI job `lambda-package` builds the same zip on Linux and calls it with an API Gateway event (`/api/health` → 200); green on 25 Nov. Commit `fd1d183`.

**Tooling and local environment**

- **5. Package install hung.** Installing the API's Python packages with `uv` hit the 300 s tool limit, and `fastapi` was still missing at 23:45, 23:46 and 23:49.
  - *Cause:* unclear. The process used no CPU, which points to a network stall while three data downloads shared the connection.
  - *Fix:* stopped and reinstalled with an explicit package list.
  - *Verified:* 28 tests passed at 23:55.
- **6. Downloads and installs competed for bandwidth.** The connection gave about 3 MB/s in total, so we paused the large Uber/Lyft download. The pause also ended the task that wrapped it (exit code 144).
  - *Fix:* the download was restarted at 00:01.
  - *Verified:* all 33 Uber/Lyft months for 2024–2026 had arrived by 01:38.
- **14. Spark checksum files.** Spark writes hidden `.crc` files next to its output, and they were about to be committed to Git.
  - *Fix:* deleted, and added to `.gitignore`. Commit `eefbd28`.
- **16. A restart command killed itself.** `pkill -f "scripts/dev.sh"` matched its own command line, so it killed the shell running it (exit 144), and the tests in the same command never ran.
  - *Fix:* re-ran the tests (28 passed). From 02:14 we used the `[s]cripts/dev.sh` pattern, which can't match itself.
- **32. Restarting the API wiped the test account.** `scripts/dev.sh` stops the login emulator together with the API, and the emulator keeps accounts in memory only.
  - *Fix:* always restart `dev.sh` as a whole, then recreate the test account with one REST call.
  - *Verified:* account recreated at 02:27.
  - *Since 25 Nov:* the emulator was replaced by the local Cognito stand-in, and `dev.sh` re-creates the accounts listed in a git-ignored `.dev-users` file on every start, so a restart no longer loses them.
- **36. Slow back-fill download.** The 59 missing Uber/Lyft months downloaded at 1.5 MB/s, so about 5 hours.
  - *Fix:* 3 and then 5 parallel downloads raised the speed to 2.3 and then 3.4 MB/s. Adding streams beyond that didn't help: 3.4 MB/s (27 Mbit/s) was the limit of the internet connection.
  - *Verified:* all 278 files were downloaded and checked by 05:10.
- **37. Automatic rebuild would never start.** Its wait loop used `pgrep -f "download_tlc.sh …"`, which matched its own command line, so it would have waited forever. This is the same mistake as issue 16. It was found when the user asked us to "make sure to rerun every failed background task".
  - *Fix:* replaced by `scripts/finish_data_and_rebuild.sh`, which waits correctly, retries missing months, checks every file and rebuilds. It is safe to re-run.
  - *Verified:* it ran unattended at 05:10. Commit `3c4e5bd`.
- **38. Load-test import check crashed.** A quick check that imported Locust after other network libraries crashed with `RecursionError`. Locust's networking layer must be loaded first.
  - *Fix:* none needed. The problem was in the check, not in our load test.
  - *Verified:* `locust --version` and the real load test both work.
- **48. The local Cognito stand-in has no CORS.**
  - *Symptom:* locally, Cognito is replaced by moto's stand-in on port 9229. It sends no CORS headers, so the browser blocks the page on `localhost:8000` from calling it.
  - *Fix:* the page sends its Cognito calls to `/__cognito` on the local API (same origin), which forwards them to the stand-in. That route exists only when `SERVE_WEB=1` and `COGNITO_LOCAL_ENDPOINT` are set, and the API refuses to start with either of them in production (the guard from issue 27).
  - *Verified:* sign-up and sign-in in the browser on 25 Nov; guard tests. Commit `fd1d183`.
- **49. PyJWT won't read signing keys from a file.**
  - *Symptom:* the new token tests sign real RS256 tokens with a key made for each run, and the API has to fetch the matching public key the way it fetches Cognito's: from a JWKS URL. PyJWT refuses `file://` JWKS URLs, so the keys couldn't simply be written to a file.
  - *Fix:* the tests serve the JWKS from a tiny HTTP server on 127.0.0.1, so the API's real key-fetching code runs unchanged.
  - *Verified:* all token tests pass (section 2). Commit `fd1d183`.

**Documentation**

- **11. Plan out of date.** The plan named "k6" as the load-test tool (it is Locust) and listed 4 alert policies (Terraform defines 5, plus a budget alert).
  - *Fix:* corrected. Commit `f12a8f9`.
- **12. Wrong times in the progress log.** STATUS.md had three kinds of wrong times:
  - an estimated time recorded as fact ("run started 01:20", really 01:38);
  - times in the future (entries for 03:00–03:45 written at 02:34);
  - small slips (05:20 for 05:12).
  - *Fix:* corrected at 01:42, 02:47, 02:53 and 05:12. The final audit for this report found five more wrong rows and corrected them at 12:15.
- **41. Out-of-date figures after the dataset doubled.** The cost plan assumed 50 GB of storage (really 45 GB raw + 59 GB curated), and the login page said "a billion" trips.
  - *Fix:* 105 GB in the cost tables, and "2B+ trips". Commit `f594bf4`.
- **42. Load-test figures changed the wrong way.**
  - *Symptom:* while writing this report, we "corrected" the load-test results from 2,436 requests / 13 ms p95 to 2,406 / 12 ms, based on Locust's CSV file.
  - *Cause:* the timeline audit showed the CSV was written about a second before the end of the run. The final HTML report and the console output both say 2,436 / 13 ms.
  - *Fix:* reverted. The report now names the HTML file as the source.
- **43. QA review document contradicted itself.** It said "11 findings, all fixed except 3 accepted" and "36/36 tests"; STATUS.md said "8 new security tests". The truth: 10 fixed and 1 accepted, plus 5 accepted design decisions; 38 tests; 7 new security tests.
  - *Fix:* corrected at 12:15.

**Cloud platform (the move to AWS)**

- **44. Google denied the free-trial sign-up.**
  - *Symptom:* on cloud day (23 Nov, 14:55) the new Google Cloud billing account showed as a free-trial account but had no $300 credit and stayed "Needs attention". At 15:00 an email from Google Payments said the sign-up had been denied by its fraud check.
  - *Cause:* Google's automatic payment check rejected the sign-up. Adding the card again didn't change the decision: Google removed it once, and after a second try the account still had no credit.
  - *What we did:* sent Google's account-suspension inquiry form (15:40). Rather than wait for a reply, the project moved to an AWS account on the free plan ($100 credits) on 25 Nov. Nothing had been deployed on Google Cloud, so nothing had to be migrated or deleted there. Each Google Cloud service was replaced by an AWS one (plan §2), which led to issues 45–51.
  - *Verified:* at 14:28 on 25 Nov the AWS version passed 48 tests and `terraform validate`, the Lambda package built, and the local app worked in the browser. Deploying on AWS is on the cloud-day list (section 8). Commit `fd1d183`.
  - *Lesson:* create the cloud account early, even if nothing is deployed until the end.
- **45. Amazon EMR not available on the AWS free plan.**
  - *Symptom:* Amazon EMR, AWS's managed Hadoop/Spark cluster and the closest match to Dataproc, is available only on AWS's paid plan. App Runner, the closest match to Cloud Run, isn't offered either.
  - *Fix:* Spark runs as two **AWS Glue 5.0** jobs (`nyc-taxi-clean`, `nyc-taxi-aggregate`; Spark 3.5 and Python 3.11, the versions the local tests use), and the API runs on Lambda. The PySpark code is unchanged except for argument parsing: Glue adds its own arguments (`--JOB_ID`, `--TempDir`, …), which `argparse` would reject, so the jobs use `parse_known_args()` with prefix matching turned off (`allow_abbrev=False`), so a Glue argument can never be mistaken for one of ours (checked with a Glue-style argument list). The Spark-vs-MapReduce comparison needs Hadoop, so it now runs locally as `map | sort | reduce` (Hadoop Streaming's contract).
  - *Verified:* the 14 Spark tests pass (the only change was an example path, `gs://` → `s3://`); `terraform validate`. The first Glue run is on the cloud-day list. Commit `fd1d183`.
- **47. Regional resources only in eu-north-1.**
  - *Symptom:* the free plan's service control policies allow regional resources only in the project's home Region, which AWS sets to `eu-north-1` (Stockholm) for Egypt. The Google Cloud design used `us-central1`.
  - *Fix:* Terraform's `region` defaults to `eu-north-1`; global services (CloudFront, IAM, Budgets) are used through `us-east-1`, as AWS requires. The same rules deny the Glacier storage classes, so the lifecycle rule moves `raw/` to STANDARD_IA instead. Costs are re-estimated for Stockholm (AWS Pricing Calculator on cloud day).
  - *Verified:* `terraform validate`; the tests use an `eu-north-1` Cognito issuer. Commit `fd1d183`.
- **52. Athena's concurrent-query limit and new Lambda instances.**
  - *Symptom:* found on 25 Nov while checking the account's Service Quotas before cloud day: Athena allows **20** active DML queries at once. The API read each result table with `SELECT *` through Athena, and every new Lambda instance would start 1–3 such queries on its first requests. Under the 200-user load test, a burst of new instances would queue on that limit: slow first responses and possible errors.
  - *Fix:* the API reads the published table files straight from S3 (`tables/<table>/<table>.csv`, the same files the Athena tables point at; about 2 MB in all, kept in memory for an hour per instance). `DATA_BACKEND=s3` is the production default (Terraform variable `api_data_backend`). The Athena backend stays as an option, and the Lambda role gets Athena and Glue permissions only when it is selected. A table that was never published gives an empty result, not a 500. Athena and the Glue Data Catalog remain the SQL layer for the second-engine validation and ad-hoc analysis.
  - *Also checked:* Lambda's concurrent-executions quota on the account is 400 (AWS's default is 1,000), enough for the 200-user test.
  - *Verified:* 3 new tests (the S3 backend reads a published table with numbers kept numeric and returns an empty table for one that was never published; the start-up guard applies to both cloud backends); 51 tests pass and CI is green. Commit `eca4d79`.
- **53. Load-test login with a known password.**
  - *Symptom:* found on 25 Nov in a review of the AWS code: against the cloud, `scripts/loadtest.sh` created a confirmed account in the live user pool with the default password from `loadtest/locustfile.py`, which is in the (soon public) repository. Anyone could have used it to sign in.
  - *Fix:* against a cloud URL the script now generates a random password for that run only (`openssl rand`), and deletes the account when the test ends (also if it fails). The default password is used only with the local stand-in.
  - *Verified:* `bash -n`; the script logic reviewed line by line. The cloud run itself is on the cloud-day list (check the account is gone afterwards).
- **54. CI key usable from any branch.**
  - *Symptom:* the README told us to store the CI user's key as repository secrets, so a workflow on any branch could use it. The Google Cloud design limited deploys to `main` (issue 31).
  - *Fix:* the key goes into the `production` GitHub environment, whose deployment rule allows only `main`, and all three AWS workflows (`deploy.yml`, `pipeline.yml`, `ingest.yml`) run in that environment. README §2 explains the setup.
  - *Verified:* the three workflow files; the environment's branch rule is set in GitHub on cloud day.
- **55. Throttle below the load test.**
  - *Symptom:* the 21 Nov local test sent about 41 requests/s from 50 users, so the planned 200-user cloud test sends about 165/s. API Gateway was set to 100 requests/s (burst 200) and would have answered the rest with 429, so the test would have measured the throttle, not Lambda's scaling.
  - *Fix:* the limit is now 300 requests/s (burst 600), Terraform variables `api_throttle_rps` and `api_throttle_burst`. It still caps what abuse can cost; Lambda's quota (400 concurrent executions) is far above what 300 requests/s needs.
  - *Verified:* `terraform validate`; documents updated.
- **56. Terraform state bucket allowed plain HTTP.**
  - *Symptom:* the data and site buckets refuse non-HTTPS requests (bucket policy), but the state bucket made by `infra/bootstrap_aws.sh` had no such policy. The state holds resource IDs (no secrets: the CI key is made outside Terraform).
  - *Fix:* the bootstrap script now applies the same `DenyInsecureTransport` policy.
  - *Verified:* `bash -n`; the policy JSON checked with a JSON parser.

## 8. Still open

| Item | Status |
|---|---|
| Reject-rate warning (months with more than 5% bad rows) | By design: real data quality, explained in the main report, section 4.3 |
| One deprecation warning in every `pytest` run (`StarletteDeprecationWarning`, from the test client library) | Harmless; tests are unaffected |
| Deploying on AWS: `infra/bootstrap_aws.sh`, `terraform apply`, the CI access key and GitHub secrets/variables, SNS email confirmed, then the Ingest, Pipeline and Deploy workflows and the live URL | Cloud day |
| Live security checks: 401 without a token and with a forged one, HTTPS redirect and security headers, KMS key on the bucket, Athena results, Glue output, logs and SNS topic, Block Public Access, Cognito settings, IAM policy simulator (the API role is denied on `raw/` and `curated/`), the CI user's permissions enough for every workflow (issue 46) | Cloud day (security review §2.5) |
| Live login: a real sign-up receives the email code (issue 51); wrong password and unknown email show the same message | Cloud day |
| Load test against Lambda (concurrent-executions graph) and the alarm email (the API Gateway throttle was raised to 300 requests/s for it; plan §7) | Cloud day |
| Glue runs, Glue scaling-experiment numbers, Athena cross-check (`validation/athena_checks.sql`). (The local Spark-vs-MapReduce comparison ran on 25 Nov: identical outputs, 3,017 keys; MapReduce 35 s, Spark 9 s; `report/mr_benchmarks.csv`.) | Cloud day |
| Athena and Lake Formation settings on the new account | Check on cloud day, before the pipeline |
| Lambda concurrency quota | ✅ Checked 25 Nov: 400 concurrent executions |
| AWS Pricing Calculator export | Cloud day |
| Cloud load-test account and the CI access key | Load-test account: fixed 25 Nov (random password per cloud run, deleted when the test ends); check it is gone afterwards. Delete the CI key after the demo |
