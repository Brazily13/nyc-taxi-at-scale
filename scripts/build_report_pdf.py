"""Build the deliverable PDFs with headless Chrome:
  deliverables/A_Report.pdf     from report/REPORT.md (cover page + report)
  deliverables/A_Report_fillable.pdf  the same, with typeable name/ID fields (while report/team.json is blank)
  deliverables/B_Live_Demo.pdf  from deliverables/B_Live_Demo.md (demo run sheet)
  deliverables/Tech_Stack.pdf   from deliverables/Tech_Stack.md (technology stack)
  report/TEAM_BREAKDOWN.pdf     from report/TEAM_BREAKDOWN.md (team study guide)

    pip install markdown            # once
    python scripts/build_report_pdf.py

Team names and IDs come from report/team.json: fill them in there and rerun.
Empty fields print as blank lines to write on by hand.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
OUT = ROOT / "deliverables" / "A_Report.pdf"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

team = json.loads((REPORT / "team.json").read_text())
md = (REPORT / "REPORT.md").read_text()

# The title block becomes the cover page; the body starts at the first rule after it.
body_md = md.split("\n---\n", 1)[1]
intro = md.split("\n---\n", 1)[0]
note = re.search(r"^> (.*)$", intro, flags=re.M)

blank = '<span class="blank"></span>'
member_rows = "".join(
    f"<tr><td>{html.escape(m['name']) or blank}</td><td>{html.escape(m['id']) or blank}</td>"
    f"<td>{html.escape(m['role'])}</td></tr>" for m in team["members"])
cover = f"""
<section class="cover">
  <div class="kicker">SET 472 Cloud Computing · Team project report</div>
  <h1 class="title">NYC Taxi at Scale</h1>
  <div class="subtitle">Big-data analytics on AWS: two billion NYC taxi and rideshare trips,
  cleaned with Apache Spark, checked with Athena and served on a login-protected live dashboard</div>
  <table class="meta">
    <tr><th>Team number</th><td>{html.escape(team['team_number']) or blank}</td>
        <th>Project number</th><td>{html.escape(team['project_number']) or blank}</td></tr>
    <tr><th>Instructor</th><td>Dr. Cherry Aly</td><th>Date</th><td>9 December 2026</td></tr>
    <tr><th>Cloud provider</th><td colspan="3">Amazon Web Services (eu-north-1, Stockholm) + Vercel CDN</td></tr>
    <tr><th>Live app</th><td colspan="3"><a href="https://nyc-taxi-app.vercel.app">https://nyc-taxi-app.vercel.app</a></td></tr>
    <tr><th>Source code</th><td colspan="3"><a href="https://github.com/Brazily13/nyc-taxi-at-scale">https://github.com/Brazily13/nyc-taxi-at-scale</a></td></tr>
  </table>
  <h2 class="team-h">Team</h2>
  <table class="team"><tr><th>Name</th><th>Student ID</th><th>Role</th></tr>{member_rows}</table>
  {f'<div class="note">{markdown.markdown(note.group(1))}</div>' if note else ''}
</section>
"""

# Section 12: the member's name when known, otherwise a short blank line (same as the cover).
for i, m in enumerate(team["members"], 1):
    body_md = body_md.replace(f"[Member {i}]", html.escape(m["name"]) or '<span class="blank short"></span>')

body = markdown.markdown(body_md, extensions=["tables", "fenced_code", "sane_lists"])
# Figure captions: an image paragraph followed by an italic "Figure n" paragraph.
body = re.sub(r"<p>(<img [^>]+>)</p>\s*<p><em>(Figure.*?)</em></p>",
              r'<figure>\1<figcaption>\2</figcaption></figure>', body, flags=re.S)
body = re.sub(r"<p>(<img [^>]+>)</p>", r"<figure>\1</figure>", body)

css = """
@page { size: A4; margin: 12mm 13mm 12mm 13mm;
  @bottom-center { content: counter(page); font-size: 8pt; color: #57606a; } }
* { box-sizing: border-box; }
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 9pt; line-height: 1.36; color: #1f2328; }
h1 { font-size: 16pt; color: #0b3d91; }
h2 { font-size: 13pt; color: #0b3d91; margin: 14pt 0 5pt; border-bottom: 1px solid #d0d7de; padding-bottom: 2pt; break-after: avoid; }
h3 { font-size: 10.8pt; margin: 10pt 0 3pt; break-after: avoid; }
p, li { margin: 3pt 0; }
ul, ol { padding-left: 16pt; margin: 3pt 0; }
blockquote { margin: 6pt 0; padding: 4pt 8pt; border-left: 3px solid #0b3d91; background: #f4f7fc; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 7pt; font-size: 7.9pt; }
tr { break-inside: avoid; }
th, td { border: 1px solid #d0d7de; padding: 2.4pt 4.5pt; vertical-align: top; text-align: left; }
th { background: #eef3fb; font-weight: 600; }
code { font-family: Menlo, monospace; font-size: 7.9pt; background: #f2f4f7; padding: 0 2pt; border-radius: 3px; }
pre { background: #f6f8fa; padding: 6pt; font-size: 7.6pt; overflow: hidden; white-space: pre-wrap; }
pre code { background: none; }
hr { display: none; }
a { color: #0b5cad; text-decoration: none; }
figure { margin: 6pt 0 8pt; break-inside: avoid; text-align: center; }
figure img { max-width: 100%; max-height: 74mm; border: 1px solid #d0d7de; border-radius: 4px; }
figcaption { font-size: 8pt; color: #57606a; margin-top: 3pt; text-align: left; }
h2 + table, h3 + table, h2 + figure { break-before: avoid; }
.cover { break-after: page; padding-top: 30mm; }
.cover .kicker { color: #57606a; font-size: 10.5pt; letter-spacing: .3px; }
.cover .title { font-size: 32pt; margin: 6pt 0 4pt; border-bottom: 4px solid #F5B301; padding-bottom: 6pt; }
.cover .subtitle { font-size: 12pt; color: #24292f; margin-bottom: 18mm; max-width: 150mm; }
.cover table { font-size: 10pt; }
.cover th { width: 28mm; }
.cover .team-h { border: none; margin-top: 12mm; }
.cover .team td { height: 11mm; vertical-align: middle; }
.cover .note { margin-top: 12mm; font-size: 8.6pt; color: #424a53; border-left: 3px solid #0b3d91; padding: 2pt 8pt; background: #f4f7fc; }
.blank { display: inline-block; min-width: 45mm; border-bottom: 1px solid #8c959f; height: 1em; }
.blank.short { min-width: 18mm; }
"""
page = (f"<!doctype html><html><head><meta charset='utf-8'><base href='{REPORT.as_uri()}/'>"
        f"<title>NYC Taxi at Scale: team project report</title><style>{css}</style></head>"
        f"<body>{cover}{body}</body></html>")

def print_pdf(page_html: str, out: Path) -> None:
    out.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
        f.write(page_html)
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--allow-file-access-from-files", f"--print-to-pdf={out}", Path(f.name).as_uri()],
                   check=True, capture_output=True)
    try:
        from pypdf import PdfReader
        print(f"wrote {out.relative_to(ROOT)} ({len(PdfReader(out).pages)} pages)")
    except ImportError:
        print(f"wrote {out.relative_to(ROOT)}")


print_pdf(page, OUT)
# While names are blank, also make the fillable copy (deliverables/A_Report_fillable.pdf).
if not any(m["name"] for m in team["members"]):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_fillable_report.py")], check=False)

# Demo run sheet: same style, no cover, checkboxes shown as boxes.
demo_md = (ROOT / "deliverables" / "B_Live_Demo.md").read_text()
demo = markdown.markdown(demo_md, extensions=["tables", "fenced_code", "sane_lists"])
demo = demo.replace("[ ]", "&#9744;")
print_pdf(f"<!doctype html><html><head><meta charset='utf-8'><base href='{REPORT.as_uri()}/'>"
          f"<title>NYC Taxi at Scale: live demo run sheet</title><style>{css}</style></head>"
          f"<body>{demo}</body></html>", ROOT / "deliverables" / "B_Live_Demo.pdf")
# Technology stack: same style, with the architecture diagram.
stack_md = (ROOT / "deliverables" / "Tech_Stack.md").read_text()
for i, m in enumerate(team["members"], 1):   # show names once report/team.json has them
    if m["name"]:
        stack_md = stack_md.replace(f"Member {i}", f"{m['name']} (Member {i})")
stack = markdown.markdown(stack_md, extensions=["tables", "fenced_code", "sane_lists"])
stack = re.sub(r"<td>([^<]*Member \d\)?)</td>", r'<td class="own">\1</td>', stack)   # keep owner on one line
stack = stack.replace("<th>Owner</th>", '<th class="own">Owner</th>')
stack = stack.replace("<p>@@DIAGRAM@@</p>", '<figure><img src="architecture.svg" style="max-height:120mm">'
                      "<figcaption>Architecture as deployed (plan B + Vercel)</figcaption></figure>")
print_pdf(f"<!doctype html><html><head><meta charset='utf-8'><base href='{REPORT.as_uri()}/'>"
          f"<title>NYC Taxi at Scale: technology stack</title><style>{css}"
          ".own { white-space: nowrap; }</style></head>"
          f"<body>{stack}</body></html>", ROOT / "deliverables" / "Tech_Stack.pdf")
# Team breakdown (study guide): the ASCII sketch is replaced by the real diagram before section 3.
tb_md = (REPORT / "TEAM_BREAKDOWN.md").read_text()
tb_md = re.sub(r"```\nCity TLC website.*?```", "", tb_md, flags=re.S)
tb_md = tb_md.replace("\n## 3. ", "\n@@DIAGRAM@@\n\n## 3. ", 1)
tb = markdown.markdown(tb_md, extensions=["tables", "fenced_code", "sane_lists"])
tb = tb.replace("<p>@@DIAGRAM@@</p>", '<figure><img src="architecture.svg" style="max-height:150mm">'
                "<figcaption>Architecture as deployed (plan B)</figcaption></figure>")
tb = tb.replace("[ ]", "&#9744;").replace("[x]", "&#9745;")
print_pdf(f"<!doctype html><html><head><meta charset='utf-8'><base href='{REPORT.as_uri()}/'>"
          f"<title>NYC Taxi at Scale: team breakdown</title><style>{css}</style></head>"
          f"<body>{tb}</body></html>", REPORT / "TEAM_BREAKDOWN.pdf")
sys.exit(0)
