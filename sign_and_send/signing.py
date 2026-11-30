"""
signing.py: the PDF work for Sign and Send. No web framework in here.

  check_pdf()    is this a PDF we can use? how many pages?
  page_sizes()   width and height of each page, as the person sees it
  render_page()  one page as a PNG (shown in the browser behind the signing boxes)
  clean_sig()    a drawn or typed signature (a PNG from the browser), checked and re-saved
  finalize()     burn everyone's entries into the pages, add a certificate page, return the finished PDF

Libraries: pypdfium2 (draws pages, BSD/Apache), pypdf (merges pages, BSD), reportlab (draws the entries, BSD), Pillow.
"""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import io
import re

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

MAX_PAGES = 40
SIG_MAX_BYTES = 400_000


class PdfError(ValueError):
    """A problem with a PDF, in words a person can act on."""


def check_pdf(raw: bytes) -> int:
    """-> page count, or PdfError."""
    if not raw.startswith(b"%PDF-"):
        raise PdfError("Upload a PDF. (Save a Word document as PDF first.)")
    try:
        r = PdfReader(io.BytesIO(raw))
        if r.is_encrypted:
            raise PdfError("That PDF is password protected. Save an unprotected copy and upload that.")
        n = len(r.pages)
        doc = pdfium.PdfDocument(raw)
        try:
            if len(doc) != n:
                raise PdfError("That PDF couldn't be read. Try saving it again as a new PDF.")
            doc[0].render(scale=0.1)
        finally:
            doc.close()
    except PdfError:
        raise
    except Exception as exc:  # noqa: BLE001  (a broken file is the person's to fix)
        raise PdfError("That PDF couldn't be read. Try saving it again as a new PDF.") from exc
    if n < 1:
        raise PdfError("That PDF has no pages.")
    if n > MAX_PAGES:
        raise PdfError(f"That PDF has {n} pages. The limit is {MAX_PAGES}.")
    return n


def page_sizes(raw: bytes) -> list[tuple[float, float]]:
    doc = pdfium.PdfDocument(raw)
    try:
        return [tuple(round(v, 2) for v in doc[i].get_size()) for i in range(len(doc))]
    finally:
        doc.close()


def render_page(raw: bytes, n: int, width_px: int = 1100) -> bytes:
    doc = pdfium.PdfDocument(raw)
    try:
        if not 0 <= n < len(doc):
            raise PdfError("No such page.")
        page = doc[n]
        w, _ = page.get_size()
        img = page.render(scale=max(0.3, min(3.0, width_px / max(w, 1)))).to_pil().convert("RGB")
        out = io.BytesIO()
        img.save(out, "PNG", optimize=False)
        return out.getvalue()
    finally:
        doc.close()


def clean_sig(data_url: str) -> str:
    """A signature from the browser: 'data:image/png;base64,...' -> a normalized data URL, or '' if it isn't a real PNG."""
    m = re.match(r"^data:image/png;base64,([A-Za-z0-9+/=]+)$", str(data_url or ""))
    if not m or len(m.group(1)) > SIG_MAX_BYTES * 4 // 3:
        return ""
    try:
        raw = base64.b64decode(m.group(1), validate=True)
        im = Image.open(io.BytesIO(raw))
        if im.format != "PNG" or im.width * im.height > 4_000_000:
            return ""
        im = im.convert("RGBA")
        im.thumbnail((900, 300))
        if not im.getchannel("A").getbbox():          # nothing drawn
            return ""
        out = io.BytesIO()
        im.save(out, "PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
    except (binascii.Error, ValueError, OSError):
        return ""


def _latin(s: str) -> str:
    return str(s).replace("’", "'").replace("“", '"').replace("”", '"').encode("latin-1", "replace").decode("latin-1")


def _draw(c: canvas.Canvas, f: dict, v: str, W: float, H: float) -> None:
    a = f["areas"][0]
    x, w, h = a["x"] * W, a["w"] * W, a["h"] * H
    bottom = H - (a["y"] + a["h"]) * H
    t = f["type"]
    if t == "signature":
        try:
            img = ImageReader(io.BytesIO(base64.b64decode(v.split(",", 1)[1])))
        except Exception:  # noqa: BLE001
            return
        c.drawImage(img, x, bottom, w, h, preserveAspectRatio=True, anchor="c", mask="auto")
    elif t == "checkbox":
        if v:
            c.setStrokeColorRGB(0.05, 0.1, 0.35)
            c.setLineWidth(max(1.0, min(w, h) / 8))
            c.line(x + w * .18, bottom + h * .5, x + w * .42, bottom + h * .2)
            c.line(x + w * .42, bottom + h * .2, x + w * .85, bottom + h * .82)
    elif v:
        txt = _latin(v)
        size = max(6.0, min(11.0, h * 0.72))
        while size > 5 and stringWidth(txt, "Helvetica", size) > w - 4:
            size -= 0.5
        while len(txt) > 1 and stringWidth(txt, "Helvetica", size) > w - 2:
            txt = txt[:-1]
        c.setFillColorRGB(0.05, 0.1, 0.35)
        c.setFont("Helvetica", size)
        c.drawString(x + 2, bottom + max(2.5, (h - size) / 2 + size * 0.18), txt)


def stamp(pdf: bytes, fields: list[dict], values: dict[str, str]) -> bytes:
    """Burn the entries into the pages. fields: [{type, areas:[{x,y,w,h,page(1-based)}]}]; values keyed by the field's position."""
    r = PdfReader(io.BytesIO(pdf))
    w = PdfWriter()
    for p in r.pages:
        if p.get("/Rotate"):
            p.transfer_rotation_to_content()
        try:
            p.mediabox = p.cropbox
        except Exception:  # noqa: BLE001
            pass
        w.add_page(p)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    sizes = []
    for p in w.pages:
        W, H = float(p.mediabox.width), float(p.mediabox.height)
        L, B = float(p.mediabox.left), float(p.mediabox.bottom)
        sizes.append((W, H))
        c.setPageSize((W + L, H + B))
        c.saveState()
        c.translate(L, B)
        pi = len(sizes)
        for i, f in enumerate(fields):
            v = values.get(str(i))
            if v and f["areas"][0].get("page") == pi:
                _draw(c, f, v, W, H)
        c.restoreState()
        c.showPage()
    c.save()
    over = PdfReader(io.BytesIO(buf.getvalue()))
    for p, o in zip(w.pages, over.pages):
        p.merge_page(o)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def _certificate(title: str, doc_id: str, sender: str, original_sha: str, signed_sha: str, signers: list[dict], footer: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Certificate of completion")
    W, H = letter
    M, y = 56, H - 70

    def line(txt, size=10, bold=False, gap=15, gray=0.0, x=M):
        nonlocal y
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.setFillGray(gray)
        c.drawString(x, y, _latin(txt)[:110])
        y -= gap

    line("Certificate of completion", 20, True, 28)
    line("Signed with Content 101 Sign and Send", 10, False, 26, 0.4)
    line("Document", 9, True, 13, 0.4)
    line(title[:90], 12, True, 20)
    line("Document ID: " + doc_id, 9, False, 13, 0.3)
    line("Sent by: " + sender, 9, False, 13, 0.3)
    line("Fingerprint of the original (SHA-256):", 9, False, 12, 0.3)
    line(original_sha, 7.5, False, 12, 0.3)
    line("Fingerprint of the signed pages (SHA-256):", 9, False, 12, 0.3)
    line(signed_sha, 7.5, False, 26, 0.3)
    line("Signers", 11, True, 18)
    for s in signers:
        if y < 150:
            break
        line(f"{s.get('signed_name') or s.get('name')}  ({s['role']})", 10.5, True, 13)
        line(f"Email: {s.get('email', '')}    Signed: {s.get('signed_at_text', '')}", 9, False, 12, 0.25)
        line(f"Address of the device: {s.get('ip') or 'not recorded'}", 9, False, 12, 0.25)
        line("Device: " + (s.get("ua") or "not recorded")[:95], 8, False, 12, 0.4)
        line("Agreed to sign this document electronically.", 8.5, False, 20, 0.25)
    y = 92
    c.setFillGray(0.4)
    for t in ("Each signer agreed to use an electronic signature and to be bound by this document. The fingerprints above let anyone check that the",
              "signed pages were not changed after signing: save the file and compute its SHA-256 if you ever need to prove it.",
              footer):
        c.setFont("Helvetica", 7.5)
        c.drawString(M, y, _latin(t)[:140])
        y -= 11
    c.save()
    return buf.getvalue()


def finalize(pdf: bytes, fields: list[dict], values: dict[str, str], *, title: str, doc_id: str, sender: str,
             signers: list[dict], footer: str) -> bytes:
    """The finished PDF: the original pages with everything burned in, then a certificate page."""
    stamped = stamp(pdf, fields, values)
    cert = _certificate(title, doc_id, sender, hashlib.sha256(pdf).hexdigest(), hashlib.sha256(stamped).hexdigest(), signers, footer)
    w = PdfWriter()
    for src in (stamped, cert):
        for p in PdfReader(io.BytesIO(src)).pages:
            w.add_page(p)
    w.add_metadata({"/Title": title[:100] + " (signed)", "/Producer": "Content 101 Sign and Send"})
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def when(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
