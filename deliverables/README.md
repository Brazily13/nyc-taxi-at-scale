# Deliverables: NYC Taxi at Scale (SET 472, team project)

| | Deliverable | File |
|---|---|---|
| **A** | Written report (cover + 11 pages) | [A_Report.pdf](A_Report.pdf), built from [report/REPORT.md](../report/REPORT.md). **To add names:** open [A_Report_fillable.pdf](A_Report_fillable.pdf), type the team number, project number, names and IDs on the cover (names also appear in section 12), then save; that saved file is the final version |
| **B** | Live demo (10 min + 5 min Q&A): run sheet with timings, clicks, commands, fallbacks and who answers what | [B_Live_Demo.pdf](B_Live_Demo.pdf) / [B_Live_Demo.md](B_Live_Demo.md) |
| **C** | Source code: Git repository with a README explaining how to deploy | https://github.com/Brazily13/nyc-taxi-at-scale ([README](../README.md), section 2 "Deploy to AWS") |

**Live app:** https://nyc-taxi-app.vercel.app

**Supporting documents**

- **Technology stack** (front end, back end, data, security, ops, and why each was chosen): [Tech_Stack.pdf](Tech_Stack.pdf) / [Tech_Stack.md](Tech_Stack.md)
- **Evaluation form:** student parts filled in; names, IDs, team number and project number are left to write by hand. [report/forms/SET472_Evaluation_Form_filled.pdf](../report/forms/SET472_Evaluation_Form_filled.pdf)
- **Team study guide and equal 3-way split:** [report/TEAM_BREAKDOWN.pdf](../report/TEAM_BREAKDOWN.pdf)
- **Testing and QA report (69 issues):** [report/QA_REPORT.md](../report/QA_REPORT.md)
- **Security review:** [report/QA_SECURITY_REVIEW.md](../report/QA_SECURITY_REVIEW.md)

**Rebuild the PDFs** after editing the report or filling in `report/team.json` (names and student IDs):

```bash
python scripts/build_report_pdf.py
```

**Before the demo**, run this read-only check. It must end with "11 passed, 0 failed".

```bash
scripts/demo_preflight.sh
```
