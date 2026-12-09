"""Make deliverables/A_Report_fillable.pdf: the report with typeable form fields on its blank lines.

    python scripts/make_fillable_report.py      (after scripts/build_report_pdf.py; needs pypdf + pdfplumber)

Fields: team number, project number, and each member's name and student ID on the cover. The three
name lines in section 12 share their values with the cover's name fields, so each name is typed once.
Open the file in Preview, Acrobat or a browser, type, then save (or Print -> Save as PDF to flatten).
"""
from __future__ import annotations

from pathlib import Path

import pdfplumber
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, BooleanObject, DictionaryObject, FloatObject, NameObject,
                           NumberObject, TextStringObject)

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "deliverables" / "A_Report.pdf"
OUT = ROOT / "deliverables" / "A_Report_fillable.pdf"
BLANK_RGB = (0.549, 0.5843, 0.6235)          # colour of the .blank underline in build_report_pdf.py


def blank_lines(pdf) -> dict[int, list[tuple[float, float, float]]]:
    """Per page: (x0, x1, line_top) of every blank line, top to bottom, left to right."""
    found = {}
    for i, page in enumerate(pdf.pages):
        lines = [(r["x0"], r["x1"], r["top"]) for r in page.rects
                 if r["height"] < 2 and tuple(round(c, 3) for c in r.get("non_stroking_color") or ()) == tuple(round(c, 3) for c in BLANK_RGB)]
        if lines:
            found[i] = sorted(lines, key=lambda t: (round(t[2]), t[0]))
    return found


with pdfplumber.open(SRC) as pdf:
    height = float(pdf.pages[0].height)
    lines = blank_lines(pdf)

cover = lines.get(0, [])
names_p12 = [(i, ls) for i, ls in lines.items() if i != 0]
if len(cover) != 8 or len(names_p12) != 1 or len(names_p12[0][1]) != 3:
    raise SystemExit(f"Unexpected blank lines (cover {len(cover)}, others {[(i + 1, len(l)) for i, l in names_p12]}): "
                     "names already filled in report/team.json? Then the normal A_Report.pdf already has them.")

cover_fields = ["team_number", "project_number",
                "member1_name", "member1_id", "member2_name", "member2_id", "member3_name", "member3_id"]
labels = {"team_number": "Team number", "project_number": "Project number",
          **{f"member{i}_name": f"Member {i} name" for i in (1, 2, 3)},
          **{f"member{i}_id": f"Member {i} student ID" for i in (1, 2, 3)}}

writer = PdfWriter(clone_from=PdfReader(SRC))
fields: dict[str, DictionaryObject] = {}


def add_widget(page_index: int, name: str, x0: float, x1: float, line_top: float, font: str, h: float) -> None:
    page = writer.pages[page_index]
    y = height - line_top                     # PDF y of the underline
    widget = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/Rect"): ArrayObject([FloatObject(x0), FloatObject(y + 0.8), FloatObject(x1), FloatObject(y + h)]),
        NameObject("/F"): NumberObject(4), NameObject("/P"): page.indirect_reference,
        NameObject("/DA"): TextStringObject(font),
        NameObject("/MK"): DictionaryObject(),  # no border, no background: the printed line shows through
    })
    if name not in fields:
        parent = DictionaryObject({
            NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject(name),
            NameObject("/TU"): TextStringObject(labels[name]), NameObject("/V"): TextStringObject(""),
            NameObject("/DA"): TextStringObject(font), NameObject("/Kids"): ArrayObject(),
        })
        fields[name] = parent
        parent_ref = writer._add_object(parent)
        fields[name + "#ref"] = parent_ref
    widget[NameObject("/Parent")] = fields[name + "#ref"]
    ref = writer._add_object(widget)
    fields[name][NameObject("/Kids")].append(ref)
    page.setdefault(NameObject("/Annots"), ArrayObject()).append(ref)


for name, (x0, x1, top) in zip(cover_fields, cover):
    add_widget(0, name, x0, x1 + 40, top, "/Helv 10 Tf 0 g", 12.5)
p12, p12_lines = names_p12[0]
for i, (x0, x1, top) in enumerate(p12_lines, 1):
    # The section-12 column is narrow: widen the field to the column and use a smaller font.
    add_widget(p12, f"member{i}_name", x0, x0 + 72, top, "/Helv 7 Tf 0 g", 9)

writer._root_object[NameObject("/AcroForm")] = DictionaryObject({
    NameObject("/Fields"): ArrayObject([fields[n + "#ref"] for n in cover_fields]),
    NameObject("/NeedAppearances"): BooleanObject(True),
    NameObject("/DA"): TextStringObject("/Helv 10 Tf 0 g"),
    NameObject("/DR"): DictionaryObject({NameObject("/Font"): DictionaryObject({
        NameObject("/Helv"): writer._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))})}),
})
writer.write(OUT)
print(f"wrote {OUT.relative_to(ROOT)} ({len(cover_fields)} fields; section-12 names linked to the cover)")
