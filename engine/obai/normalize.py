"""Format normalizers: bytes → blocks with reproducible, format-specific locators.

Every block: kind (heading|paragraph|row), text, language, text_sha256, block (1-based order),
section, heading_path and `locator` (format-specific, enough to find the passage again):

    md / txt   {"section", "block", "char_start", "char_end"}       offsets into the decoded file
    html       {"heading_path", "block"}                            visible text only, scripts dropped
    docx       {"paragraph": i} or {"table": t, "row": r}
    pdf        {"page": p, "char_start", "char_end"}                offsets into the page's text
               scanned pages: {"page": p, "ocr": true} + ocr {"method", "confidence"}
    csv        {"row": r}                                           header row is 1
    xlsx       {"sheet": name, "range": "A2:D2"}

Normalization is deterministic for a given normalizer version, so an anchor is verified by
re-normalizing the registered bytes and comparing the block's text hash. Document content is
data, never instructions.
"""
from __future__ import annotations

import csv
import io
import re
from html.parser import HTMLParser

from .util import ObaiError, sha256_bytes

VERSION = "blocks@2"
FORMATS = {".md": "md", ".markdown": "md", ".txt": "txt", ".html": "html", ".htm": "html", ".docx": "docx",
           ".pdf": "pdf", ".csv": "csv", ".xlsx": "xlsx"}
MAX_BYTES = 50 * 1024 * 1024
_FR = re.compile(r"[àâçéèêëîïôûùüÿœ]|\b(l'|le|la|les|de|du|des|est|comme|une?)\b", re.I)


def guess_language(text: str) -> str:
    return "fr" if len(_FR.findall(text)) >= 2 else "en"


def _finish(blocks: list[dict]) -> list[dict]:
    for i, b in enumerate(blocks, start=1):
        b["block"] = i
        b["text_sha256"] = sha256_bytes(b["text"].encode("utf-8"))
        b.setdefault("language", guess_language(b["text"]) if b["kind"] != "heading" else "")
        b.setdefault("section", "")
        b.setdefault("heading_path", [])
    return blocks


# ----------------------------------------------------------------------------- md / txt
def markdown(data: bytes) -> dict:
    text = data.decode("utf-8")
    blocks: list[dict] = []
    heading_path: list[str] = []
    section = ""
    pos, para_start = 0, None

    def flush(end: int) -> None:
        nonlocal para_start
        if para_start is not None:
            body = text[para_start:end].rstrip("\n")
            blocks.append({"kind": "paragraph", "section": section, "heading_path": list(heading_path),
                           "text": body, "locator": {"section": section, "char_start": para_start,
                                                     "char_end": para_start + len(body)}})
        para_start = None

    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            flush(pos)
            level, title = len(m.group(1)), m.group(2).strip()
            heading_path[:] = heading_path[: level - 1] + [title]
            num = re.match(r"^(\d+(?:\.\d+)*)[.)]?\s", title)
            section = num.group(1) if num else section
            blocks.append({"kind": "heading", "section": section, "heading_path": list(heading_path), "text": stripped,
                           "locator": {"section": section, "char_start": pos, "char_end": pos + len(line.rstrip("\n"))}})
        elif not stripped:
            flush(pos)
        elif para_start is None:
            para_start = pos
        pos += len(line)
    flush(pos)
    out = _finish(blocks)
    for b in out:  # legacy fields used by markdown anchors
        b["char_start"], b["char_end"] = b["locator"]["char_start"], b["locator"]["char_end"]
        b["locator"]["block"] = b["block"]
    return {"blocks": out, "status": "ok"}


def text_plain(data: bytes) -> dict:
    text = data.decode("utf-8", errors="replace")
    blocks, pos = [], 0
    for chunk in re.split(r"(\n\s*\n)", text):
        if chunk.strip() and not re.fullmatch(r"\n\s*\n", chunk):
            lead = len(chunk) - len(chunk.lstrip())
            body = chunk.strip()
            blocks.append({"kind": "paragraph", "text": body,
                           "locator": {"char_start": pos + lead, "char_end": pos + lead + len(body)}})
        pos += len(chunk)
    return {"blocks": _finish(blocks), "status": "ok"}


# ----------------------------------------------------------------------------- html
class _Html(HTMLParser):
    BLOCK = {"p", "li", "td", "th", "dd", "dt", "blockquote", "pre", "figcaption", "caption"}
    SKIP = {"script", "style", "noscript", "template", "head", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.path, self.buf, self.kind, self.skip = [], [], [], None, 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif re.fullmatch(r"h[1-6]", tag) or tag in self.BLOCK:
            self._flush()
            self.kind = tag

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == self.kind:
            self._flush()

    def handle_data(self, data):
        if not self.skip and self.kind:
            self.buf.append(data)

    def _flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if text and self.kind:
            if re.fullmatch(r"h[1-6]", self.kind):
                level = int(self.kind[1])
                self.path = self.path[: level - 1] + [text]
                self.blocks.append({"kind": "heading", "text": text, "heading_path": list(self.path)})
            else:
                self.blocks.append({"kind": "paragraph", "text": text, "heading_path": list(self.path)})
        self.buf, self.kind = [], None


def html(data: bytes) -> dict:
    p = _Html()
    p.feed(data.decode("utf-8", errors="replace"))
    p._flush()
    blocks = _finish(p.blocks)
    for b in blocks:
        b["locator"] = {"heading_path": b["heading_path"], "block": b["block"]}
    return {"blocks": blocks, "status": "ok"}


# ----------------------------------------------------------------------------- docx
def docx(data: bytes) -> dict:
    import docx as _docx
    try:
        doc = _docx.Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        return {"blocks": [], "status": "unreadable", "detail": f"DOCX could not be opened: {type(e).__name__}"}
    blocks, path = [], []
    for i, para in enumerate(doc.paragraphs):
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name if para.style is not None else "") or ""
        m = re.match(r"Heading (\d)", style)
        if m:
            level = int(m.group(1))
            path = path[: level - 1] + [text]
            blocks.append({"kind": "heading", "text": text, "heading_path": list(path), "locator": {"paragraph": i}})
        else:
            blocks.append({"kind": "paragraph", "text": text, "heading_path": list(path), "locator": {"paragraph": i}})
    for t, table in enumerate(doc.tables):
        for r, row in enumerate(table.rows):
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                blocks.append({"kind": "row", "text": " | ".join(cells), "heading_path": list(path),
                               "locator": {"table": t, "row": r}})
    return {"blocks": _finish(blocks), "status": "ok"}


# ----------------------------------------------------------------------------- pdf
def pdf(data: bytes, ocr: bool = True) -> dict:
    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        msg = str(e).lower()
        status = "encrypted" if "password" in msg else "unreadable"
        return {"blocks": [], "status": status, "detail": f"PDF {status}: {e}"}
    blocks, scanned, ocr_info = [], [], []
    for pno in range(len(doc)):
        page = doc[pno]
        tp = page.get_textpage()
        text = tp.get_text_range().replace("\r\n", "\n").replace("\r", "\n")
        tp.close()
        if text.strip():
            pos = 0
            for chunk in re.split(r"(\n\s*\n)", text):
                if chunk.strip() and not re.fullmatch(r"\n\s*\n", chunk):
                    lead = len(chunk) - len(chunk.lstrip())
                    body = re.sub(r"[ \t]*\n[ \t]*", " ", chunk.strip())
                    blocks.append({"kind": "paragraph", "text": body, "section": f"p{pno + 1}",
                                   "locator": {"page": pno + 1, "char_start": pos + lead,
                                               "char_end": pos + lead + len(chunk.strip())}})
                pos += len(chunk)
        else:
            scanned.append(pno + 1)
            if ocr:
                lines, conf = _ocr_page(page)
                if lines:
                    ocr_info.append({"page": pno + 1, "confidence": round(conf, 3)})
                    blocks.append({"kind": "paragraph", "text": " ".join(lines), "section": f"p{pno + 1}",
                                   "locator": {"page": pno + 1, "ocr": True},
                                   "ocr": {"method": f"rapidocr {_rapidocr_version()} PP-OCRv6 (onnxruntime)",
                                           "confidence": round(conf, 3)}})
    doc.close()
    status = "ok" if not scanned else ("ocr" if ocr and ocr_info else "needs-ocr")
    out = {"blocks": _finish(blocks), "status": status}
    if scanned:
        out["scanned_pages"] = scanned
    if ocr_info:
        out["ocr"] = {"method": f"rapidocr {_rapidocr_version()} PP-OCRv6 (onnxruntime)", "pages": ocr_info}
    return out


def _rapidocr_version() -> str:
    try:
        from rapidocr import __version__ as v  # type: ignore[attr-defined]
        return str(v)
    except Exception:  # noqa: BLE001
        try:
            from importlib.metadata import version
            return version("rapidocr")
        except Exception:  # noqa: BLE001
            return "unknown"


_OCR = None


def _ocr_page(page) -> tuple[list[str], float]:
    """OCR one rendered page with RapidOCR (bundled PP-OCRv6 models, no network)."""
    global _OCR
    import logging

    import numpy as np
    if _OCR is None:
        from rapidocr import RapidOCR
        for name in ("RapidOCR", "rapidocr"):
            lg = logging.getLogger(name)
            lg.setLevel(logging.ERROR)
            for h in lg.handlers:
                h.setLevel(logging.ERROR)
        _OCR = RapidOCR(params={"Global.log_level": "error"})
    img = page.render(scale=2.5).to_pil().convert("RGB")
    res = _OCR(np.array(img))
    txts = list(res.txts or [])
    scores = list(res.scores or [])
    return txts, (sum(scores) / len(scores) if scores else 0.0)


# ----------------------------------------------------------------------------- tables
def csv_rows(data: bytes) -> dict:
    text = data.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return {"blocks": [], "status": "ok"}
    header = rows[0]
    blocks = []
    for r, row in enumerate(rows[1:], start=2):
        if any(c.strip() for c in row):
            pairs = [f"{h}: {v}" for h, v in zip(header, row) if v.strip()]
            blocks.append({"kind": "row", "text": "; ".join(pairs), "locator": {"row": r}})
    return {"blocks": _finish(blocks), "status": "ok"}


def xlsx(data: bytes) -> dict:
    import openpyxl
    from openpyxl.utils import get_column_letter
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001
        return {"blocks": [], "status": "unreadable", "detail": f"XLSX could not be opened: {type(e).__name__}"}
    blocks = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header = [str(h) if h is not None else "" for h in rows[0]]
        for r, row in enumerate(rows[1:], start=2):
            vals = ["" if v is None else str(v) for v in row]
            if any(v.strip() for v in vals):
                pairs = [f"{h}: {v}" for h, v in zip(header, vals) if v.strip()]
                last = get_column_letter(max(1, len(vals)))
                blocks.append({"kind": "row", "text": "; ".join(pairs), "section": ws.title,
                               "locator": {"sheet": ws.title, "range": f"A{r}:{last}{r}"}})
    wb.close()
    return {"blocks": _finish(blocks), "status": "ok"}


# ----------------------------------------------------------------------------- dispatch
def detect_format(name: str) -> str | None:
    for ext, fmt in FORMATS.items():
        if name.lower().endswith(ext):
            return fmt
    return None


def normalize(data: bytes, fmt: str, *, ocr: bool = True) -> dict:
    if len(data) > MAX_BYTES:
        return {"blocks": [], "status": "too-large", "detail": f"over {MAX_BYTES // 1024 // 1024} MB"}
    if fmt == "md":
        return markdown(data)
    if fmt == "txt":
        return text_plain(data)
    if fmt == "html":
        return html(data)
    if fmt == "docx":
        return docx(data)
    if fmt == "pdf":
        return pdf(data, ocr=ocr)
    if fmt == "csv":
        return csv_rows(data)
    if fmt == "xlsx":
        return xlsx(data)
    raise ObaiError("unsupported_construct", f"no normalizer for {fmt}")
