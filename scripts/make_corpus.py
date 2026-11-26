"""Generate the synthetic mixed-format corpus in examples/corpus-demo/ (original EN/FR text).

Usage: .venv/bin/python scripts/make_corpus.py
Every file is written deterministically (fixed document metadata) so the corpus can be committed
and rebuilt. Nothing here describes a real organisation, product or project.
"""
import datetime as dt
import io
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples" / "corpus-demo"
FIXED = dt.datetime(2026, 11, 26, 12, 0, 0)
NOTE = "Synthetic fixture text written for OntologyBuilder AI tests."


def text_pdf(path: Path, pages: list[list[str]]) -> None:
    """A minimal text PDF (Helvetica, WinAnsiEncoding) with real, extractable text on each page."""
    def esc(s: str) -> bytes:
        b = s.encode("cp1252")
        return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in pages:
        content = b"BT /F1 12 Tf 72 740 Td 16 TL\n"
        for ln in lines:
            content += b"(" + esc(ln) + b") Tj T*\n"
        content += b"ET"
        stream = zlib.compress(content)
        objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
        cid = len(objs)
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                    b"/Contents %d 0 R >>" % cid)
        kids.append(len(objs))
    objs[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    for i, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    path.write_bytes(out.getvalue())


def scanned_pdf(path: Path, lines: list[str]) -> None:
    """An image-only PDF (no text layer): text is only recoverable by OCR."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 34)
    img = Image.new("RGB", (1240, 1754), "white")
    d = ImageDraw.Draw(img)
    for i, t in enumerate(lines):
        d.text((90, 140 + 64 * i), t, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=150.0, title="scanned note", creationDate=FIXED.timetuple(), modDate=FIXED.timetuple())
    path.write_bytes(buf.getvalue())


def xlsx(path: Path, rows: list[list]) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Skills"
    for r in rows:
        ws.append(r)
    wb.properties.created = FIXED
    wb.properties.modified = FIXED
    wb.properties.creator = "OntologyBuilder fixture"
    wb.save(path)


def docx(path: Path) -> None:
    import docx as _docx
    d = _docx.Document()
    d.add_heading("Release notes / Notes de version", level=1)
    d.add_paragraph(NOTE)
    d.add_heading("Skill S", level=2)
    d.add_paragraph("Skill S release 2 replaces release 1 and is the release agents should declare.")
    d.add_paragraph("La version 2 de la compétence S remplace la version 1; c'est celle que les agents déclarent.")
    t = d.add_table(rows=2, cols=3)
    for c, v in enumerate(["Release", "Status", "Date"]):
        t.rows[0].cells[c].text = v
    for c, v in enumerate(["S release 2", "current", "2026-11-01"]):
        t.rows[1].cells[c].text = v
    cp = d.core_properties
    cp.created = cp.modified = cp.last_printed = FIXED
    cp.author = cp.last_modified_by = "OntologyBuilder fixture"
    cp.revision = 1
    d.save(path)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    text_pdf(OUT / "01-agent-b-manifest.pdf", [
        ["Agent B manifest / Manifeste de l'agent B", "", NOTE],
        ["Agent B revision 3 declares skill S release 2 as a dependency.", "",
         "L'agent B, révision 3, déclare la version 2 de la compétence S comme dépendance."]])
    scanned_pdf(OUT / "02-scanned-note.pdf", [
        "Scanned note / Note numérisée", "",
        "Agent C revision 1 mentions skill T release 4 for background.",
        "L'agent C, révision 1, mentionne la version 4 de la compétence T."])
    xlsx(OUT / "03-skill-catalogue.xlsx", [["Skill", "Release", "Status"], ["S", 1, "retired"], ["S", 2, "current"],
                                           ["T", 4, "current"]])
    docx(OUT / "04-release-notes.docx")
    (OUT / "05-integration.html").write_text(
        "<!doctype html><html><head><title>Integration</title><script>alert('not content')</script></head><body>"
        "<h1>Integration / Intégration</h1><p>" + NOTE + "</p>"
        "<h2>Dependencies</h2><p>Agents declare skill releases; a mention is not a dependency.</p>"
        "<p>Les agents déclarent des versions de compétences; une mention n'est pas une dépendance.</p>"
        "<ul><li>Declared: binding.</li><li>Mentioned: background only.</li></ul></body></html>\n", encoding="utf-8")
    (OUT / "06-inventory.csv").write_text("agent,revision,declares\nA,1,S release 2\nB,3,S release 2\nC,1,\n",
                                          encoding="utf-8")
    (OUT / "07-readme.txt").write_text(NOTE + "\n\nThis corpus mixes formats on purpose.\n\n"
                                       "Ce corpus mélange volontairement les formats.\n", encoding="utf-8")
    md = ("# Overview / Aperçu\n\n" + NOTE + "\n\n## 1. Scope\n\nAgents, skills and their releases.\n\n"
          "Les agents, les compétences et leurs versions.\n")
    (OUT / "08-overview.md").write_text(md, encoding="utf-8")
    (OUT / "09-copy-of-overview.md").write_text(md, encoding="utf-8")  # byte-identical duplicate
    (OUT / "10-broken.pdf").write_bytes(b"%PDF-1.4\nthis is not a valid PDF body\n")
    (OUT / "11-diagram.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>\n", encoding="utf-8")
    (OUT / "README.md").unlink(missing_ok=True)
    print(f"wrote {len(list(OUT.iterdir()))} files to {OUT}")


if __name__ == "__main__":
    main()
