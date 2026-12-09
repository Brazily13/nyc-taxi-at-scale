"""Stamp member names and IDs (report/team.json) onto the evaluation form. Run once on the form without names: python scripts/fill_eval_form_names.py report/forms/SET472_Evaluation_Form_filled.pdf"""
import io, json, sys
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth
src = sys.argv[1]
team = json.load(open('report/team.json'))['members']
r = PdfReader(src); W, H = float(r.pages[0].mediabox.width), float(r.pages[0].mediabox.height)
buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=(W, H))
rows = [(472, 498), (498, 524), (524, 551)]
F, S = 'Helvetica', 7.5
def wrap(t, w):
    lines, cur = [], ''
    for word in t.split():
        nxt = (cur + ' ' + word).strip()
        if stringWidth(nxt, F, S) <= w: cur = nxt
        else: lines.append(cur); cur = word
    return lines + [cur]
for m, (top, bot) in zip(team, rows):
    for x0, x1, text in ((83, 148, m['name']), (148, 220, m['id'])):
        lines = wrap(text, x1 - x0 - 6)
        lh = S + 1.5; mid = (top + bot) / 2
        y = mid - (len(lines) * lh) / 2 + S - 1  # top-down baseline of first line
        c.setFont(F, S); c.setFillColorRGB(0.101961, 0.227451, 0.560784)
        for ln in lines:
            c.drawString(x0 + 4, H - y, ln); y += lh
c.save(); buf.seek(0)
ov = PdfReader(buf).pages[0]
w = PdfWriter(clone_from=r); w.pages[0].merge_page(ov)
w.write(src)
