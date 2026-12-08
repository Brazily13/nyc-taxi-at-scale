# Live demo run sheet: NYC Taxi at Scale

**SET 472 · Wednesday 9 December 2026 · 10 minutes + 5 minutes Q&A**

Every rubric item has a moment in the demo:

| Rubric item | Marks | Shown at | Evidence on screen |
|---|---|---|---|
| Working live deployment | 3 | 0:30, 3:15 | https://nyc-taxi-app.vercel.app: sign in, all 7 tabs load |
| Use of cloud services | 2 | 0:45–3:15 | Diagram, then S3, Athena, EC2 run history, Lambda, Cognito, KMS in the console |
| Security | 2 | 4:45–6:15 | `curl` gives 401 without and with a forged token; Cognito; KMS key; API role allowed only `tables/*` |
| Scalability and monitoring | 2 | 6:15–9:00 | Live load test; dashboard: Lambda concurrency rising, latency flat; alarm goes to ALARM; email arrives |
| Automation | 1 | 7:00–8:00 | Green Deploy run in GitHub Actions; `terraform plan` gives "No changes" |
| Demo and Q&A | 2 | all | Each member speaks for their own 3 minutes and answers questions on their part |

**Use one laptop** (the team leader's: it has the AWS console sign-in and `aws login`). Members take turns at the keyboard.

---

## 1. Before the demo

**The evening before**

- [ ] Fill names and IDs in `report/team.json`, run `python scripts/build_report_pdf.py` (rebuilds `deliverables/A_Report.pdf`), and print the evaluation form (`report/forms/SET472_Evaluation_Form_filled.pdf`).
- [ ] Each member: sign in on https://nyc-taxi-app.vercel.app once and click through your tabs.
- [ ] Rehearse once with a timer. Each slot is 3 minutes; stop talking at the time mark.

**30 minutes before** (in the project folder, presenting laptop)

```bash
aws login
```

```bash
scripts/demo_preflight.sh
```

It must end with "**11 passed, 0 failed**". It checks:

- **App:** the site answers 200, and the API answers 401 without a token and with a forged one.
- **AWS:** the session is valid.
- **Monitoring:** the dashboard exists, no alarm is firing, and the alert email is subscribed.
- **Data and deploys:** `results/` holds the full run, and the last Deploy run is green.
- **Terraform:** `terraform plan` shows no changes.

It changes nothing.

**Open these tabs, in this order** (signed in, region **Europe (Stockholm) eu-north-1**):

1. The live app: https://nyc-taxi-app.vercel.app, signed in.
2. The architecture diagram: `report/architecture.svg`, opened in the browser.
3. S3 bucket `nyc-taxi-data-097346687231`: https://eu-north-1.console.aws.amazon.com/s3/buckets/nyc-taxi-data-097346687231?region=eu-north-1
4. Athena query editor, **workgroup `tlc`**: https://eu-north-1.console.aws.amazon.com/athena/home?region=eu-north-1#/query-editor. Paste the query from section 3 in advance.
5. EC2 instances, all states: https://eu-north-1.console.aws.amazon.com/ec2/home?region=eu-north-1#Instances:instanceState=terminated. These are the terminated Spark machines.
6. Cognito user pool `eu-north-1_vx3AKIxqJ`: https://eu-north-1.console.aws.amazon.com/cognito/v2/idp/user-pools/eu-north-1_vx3AKIxqJ/users?region=eu-north-1
7. KMS key `alias/nyc-taxi-data`: https://eu-north-1.console.aws.amazon.com/kms/home?region=eu-north-1#/kms/keys
8. IAM role `nyc-taxi-api`: https://console.aws.amazon.com/iam/home#/roles/details/nyc-taxi-api?section=permissions
9. CloudWatch dashboard: https://eu-north-1.console.aws.amazon.com/cloudwatch/home?region=eu-north-1#dashboards/dashboard/nyc-taxi-operations. Set the time range to **15 minutes** and auto-refresh to **10 s**.
10. CloudWatch alarms: https://eu-north-1.console.aws.amazon.com/cloudwatch/home?region=eu-north-1#alarmsV2:
11. GitHub Actions: https://github.com/Brazily13/nyc-taxi-at-scale/actions/workflows/deploy.yml
12. The alert email inbox, on a phone or in a tab.

**Two terminal windows**, both in the project folder:

- **Terminal 1:** ready to type the `curl` and load-test commands.
- **Terminal 2:** `cd infra/terraform` and `eval "$(aws configure export-credentials --format env)"` already run.

**Do not**, during the demo:

- **Run the Data pipeline workflow:** a run on a subset (for example one year) replaces the live `results/` with that subset, and the dashboard would show only it. Show the last run instead.
- **Run `terraform apply`.**
- **Open GitHub Settings → Secrets, `config.env` or `.dev-users`.**

---

## 2. The 10 minutes

| Time | Who | Show | Say (short) |
|---|---|---|---|
| 0:00–0:30 | 1 | The live app's login page | "NYC publishes every taxi and Uber/Lyft trip: two billion since 2019. Too big and too messy for a spreadsheet. We built a cloud pipeline that cleans it and a secure dashboard on top." |
| 0:30–1:15 | 1 | Architecture diagram | One sentence per layer. **Data:** S3 raw → curated → results. **Processing:** Spark on a short-lived EC2 machine, checked with Athena. **App:** Vercel CDN → API Gateway → Lambda, with Cognito login. **Ops:** Terraform, GitHub Actions, CloudWatch and SNS. "Public cloud; serverless (FaaS) for the app, IaaS for Spark." |
| 1:15–2:00 | 1 | S3 bucket | The folders `raw/` (278 files, 44 GB), `curated/` (cleaned Parquet), `results/` and `tables/`. Point at the KMS encryption on the Properties tab. |
| 2:00–2:40 | 1 | Athena: **Run** the prepared query | "A second engine re-checks Spark: 1,937,758,087 valid trips. The same total as Spark, for every one of the 278 months." |
| 2:40–3:15 | 1 | EC2 terminated instances, then the Overview tab | "One full Spark run: 2.02 billion rows in 1 h 51 min for about $0.19; the machine terminates itself." Then one finding: Uber/Lyft vs taxis since COVID. |
| 3:15–4:45 | 2 | The live app | Signed-in user in the corner. Change the **Year** filter, toggle a **service**, open **Money** (tips by payment type) and **Congestion** (dashed line: congestion pricing). "Every chart has a description; the data shown is all real." |
| 4:45–5:15 | 2 | Terminal 1 | Run the two `curl` lines (section 3): both give **401**. "No token, or a forged one: refused before our code runs, and checked again in the API." |
| 5:00 | 3 | Terminal 1 | **Start the load test** (section 3). It runs 4 minutes in the background. |
| 5:15–6:15 | 2 | Cognito → KMS key → IAM role `nyc-taxi-api` | **Cognito:** "Passwords live only in Cognito, with email verification." **KMS:** "Our own key, with rotation, encrypts the data, logs and alerts." **IAM:** "Least privilege: the API may read only `tables/*`, not the raw data." |
| 6:15–7:00 | 3 | CloudWatch dashboard | Requests per minute climbing; **Lambda concurrency rising** (it reached 67 in our test) with 0 throttles; latency flat after the first minute's cold starts. "Lambda scales out on its own." |
| 7:00–7:30 | 3 | GitHub Actions: latest green Deploy run | "Every push runs tests, deploys Lambda and Vercel, then smoke-tests the live site. No manual steps." |
| 7:30–8:00 | 3 | Terminal 2: `terraform plan -var-file=prod.tfvars` | "Everything you saw is defined in Terraform. **No changes** means the live setup matches the code exactly." Takes about 30 s; talk while it runs. |
| 8:00–9:00 | 3 | Alarms page → email | `nyc-taxi-traffic-spike` is **In alarm** (more than 600 requests a minute). Show the email from AWS Notifications. "Alarm → SNS → email. Budgets alert at $20." |
| 9:00–10:00 | 1 | Back to the app | "**Cost:** $0.50 spent in total; about $4.50 a month to keep running (AWS Pricing Calculator: $4.53). **Lesson:** Google denied our trial, so we moved to AWS. Glue and CloudFront were blocked on the new account, so we kept them in Terraform behind a switch and ran plan B. Thank you." |

**Timing notes**

- **Alarm timing:** the alarm needs about 2 minutes of traffic above 600 requests a minute, so it fires around **7:00–7:30**. If it hasn't fired by 8:00, show the Alarms page anyway and then Figure 3 in the report.
- **Late email:** if the email is late, show it at the end of Q&A.
- **Load test end:** it stops by itself at about 9:00 and deletes its temporary Cognito account.

---

## 3. Commands (copy from here)

Athena (workgroup `tlc`):

```sql
SELECT service, SUM(trips) AS trips
FROM tlc.monthly_trips
GROUP BY service
ORDER BY trips DESC;
```

The expected result totals **1,937,758,087** valid trips: fhvhv 1,601,250,058, yellow 324,805,352 and green 11,702,677. It runs in under a second and scans 27 KB.

API without a token, then with a forged token (both must print `401`):

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://nyc-taxi-app.vercel.app/api/meta
```

```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer forged.token.value" https://nyc-taxi-app.vercel.app/api/meta
```

Load test: 200 users for 4 minutes, through the public URL (needs `aws login`):

```bash
scripts/loadtest.sh https://nyc-taxi-app.vercel.app 200 4
```

Terraform (Terminal 2, inside `infra/terraform`):

```bash
../../.tools/bin/terraform plan -var-file=prod.tfvars
```

---

## 4. If something goes wrong

| Problem | Do this |
|---|---|
| Venue Wi-Fi is down | Phone hotspot. If still down: run the app locally with `scripts/dev.sh` (http://localhost:8000; any email code works), and use the report's figures for the cloud parts (Fig. 2 load test, Fig. 3 alarm, Fig. 4 deploy, Fig. 5 cost). |
| `aws login` expired mid-demo | Run `aws login` again (takes 20 s); meanwhile show the next item. |
| Load test fails to start | Show Figure 2 and Figure 3 (the same test on 6 Dec: 39,646 requests, 0 failures, 0 → 67 Lambdas, alarm fired). |
| Alarm doesn't fire in time | Show the alarm history (Alarms → `nyc-taxi-traffic-spike` → History: ALARM at 22:33 UTC on 6 Dec) and Figure 3. |
| A dashboard tab shows an error | Sign out and in again (the login token lasts 1 hour). |
| `terraform plan` is slow | Talk through `infra/terraform/` file names while it runs; skip if it passes 8:00. |

---

## 5. Q&A: who answers what

Every member must answer at least one question. Take questions on your own part. Full answers are in `report/TEAM_BREAKDOWN.pdf`, section 4.

- **Member 1 (data):**
  - Why Spark and not pandas?
  - Why Parquet?
  - Why EC2 and not Glue or EMR?
  - How do you know the numbers are right? Two engines agree, and the row counts match the source files for all 278 months.
- **Member 2 (app and security):**
  - What happens without a login?
  - Why check the token twice?
  - Where are passwords stored?
  - What does least privilege mean here?
  - Why Lambda?
  - Why Vercel?
  - How much does it cost?
- **Member 3 (infra and ops):**
  - What is IaC?
  - How does it scale, and what proves it?
  - What happens when an alarm fires?
  - What if a deploy breaks the site?
  - How are secrets kept out of Git?
