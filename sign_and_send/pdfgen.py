"""
pdfgen.py: turn a library document (or a signature page for an uploaded PDF) into a PDF plus the list of signing fields
and where they sit on the page, in the shape DocuSeal's "create template from PDF" call expects.

Field positions are fractions of the page (0 to 1), measured from the top left, which is what DocuSeal's areas use.
"""
from __future__ import annotations

import io

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from . import library

W, H = letter
M = 56                       # side margin
TOP, BOTTOM = H - 60, 64     # writing area
FONT, BOLD = "Helvetica", "Helvetica-Bold"
SIZE, LEAD = 10.5, 16.0

TYPE = {"text": "text", "num": "number", "date": "date", "sig": "signature", "check": "checkbox"}
BOX_W = {"text": 150, "num": 44, "date": 86, "sig": 176, "check": 12}
BOX_H = {"text": 16, "num": 16, "date": 16, "sig": 38, "check": 12}


class _Layout:
    def __init__(self, title: str, footer: str):
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=letter)
        self.c.setTitle(title)
        self.page, self.y, self.fields, self.names, self.footer = 1, TOP, [], set(), footer

    # ---- pages
    def _foot(self) -> None:
        self.c.setFont(FONT, 7)
        self.c.setFillGray(0.45)
        self.c.drawString(M, 36, self.footer[:150])
        self.c.drawRightString(W - M, 36, "Page %d" % self.page)
        self.c.setFillGray(0)

    def new_page(self) -> None:
        self._foot()
        self.c.showPage()
        self.page += 1
        self.y = TOP

    def need(self, h: float) -> None:
        if self.y - h < BOTTOM:
            self.new_page()

    def finish(self) -> bytes:
        self._foot()
        self.c.save()
        return self.buf.getvalue()

    # ---- fields
    def _unique(self, name: str) -> str:
        n, i = name, 2
        while n in self.names:
            n, i = "%s %d" % (name, i), i + 1
        self.names.add(n)
        return n

    def field(self, kind: str, label: str, role: str, x: float, bottom: float) -> None:
        w, h = BOX_W[kind], BOX_H[kind]
        self.fields.append({"name": self._unique(label), "type": TYPE[kind], "role": role, "required": kind != "check", "areas": [{
            "x": round(x / W, 5), "y": round((H - (bottom + h)) / H, 5), "w": round(w / W, 5), "h": round(h / H, 5), "page": self.page}]})
        self.c.setStrokeGray(0.55)
        self.c.setLineWidth(0.6)
        if kind == "check":
            self.c.rect(x, bottom, w, h)
        else:
            self.c.line(x, bottom, x + w, bottom)
        self.c.setStrokeGray(0)

    # ---- text
    def paragraph(self, tokens: list[tuple], font: str = FONT, size: float = SIZE, gap: float = 4) -> None:
        space = stringWidth(" ", font, size)
        lines, cur, x = [], [], 0.0
        maxw = W - 2 * M
        for t in tokens:
            w = stringWidth(t[1], font, size) if t[0] == "w" else BOX_W[t[1]] + (stringWidth(" " + t[2], FONT, size) if t[1] == "check" else 0)
            if cur and x + w > maxw:
                lines.append(cur)
                cur, x = [], 0.0
            cur.append((t, x, w))
            x += w + space
        if cur:
            lines.append(cur)
        for ln in lines:
            h = max(LEAD, max((BOX_H[t[1]] + 8 for t, _, _ in ln if t[0] == "f"), default=0))
            self.need(h)
            base = self.y - h + 5
            for t, lx, w in ln:
                if t[0] == "w":
                    self.c.setFont(font, size)
                    self.c.drawString(M + lx, base, t[1])
                else:
                    self.field(t[1], t[2], t[3], M + lx, base - 3)
                    if t[1] == "check":
                        self.c.setFont(FONT, size)
                        self.c.drawString(M + lx + BOX_W["check"] + space, base, t[2])
            self.y -= h
        self.y -= gap

    def heading(self, text: str, size: float = 12.5, before: float = 8) -> None:
        self.need(size + before + 24)
        self.y -= before
        self.paragraph([("w", w) for w in text.split()], BOLD, size, 2)

    def sigrow(self, items: list[tuple[str, str]]) -> None:
        """Boxes side by side, each with a small caption underneath."""
        self.need(BOX_H["sig"] + 34)
        self.y -= 16
        bottom = self.y - BOX_H["sig"]
        x = M
        for role, label in items:
            kind = "date" if "date" in label.lower() else "sig"
            self.field(kind, label, role, x, bottom if kind == "sig" else bottom)
            self.c.setFont(FONT, 7.5)
            self.c.setFillGray(0.4)
            self.c.drawString(x, bottom - 10, label)
            self.c.setFillGray(0)
            x += BOX_W[kind] + 26
        self.y = bottom - 18


def render(doc: dict) -> tuple[bytes, list[dict]]:
    """A library document -> (pdf bytes, fields)."""
    lay = _Layout(doc["title"], library.DISCLAIMER)
    lay.paragraph([("w", w) for w in doc["title"].split()], BOLD, 19, 8)
    for b in doc["body"]:
        k = b[0]
        if k == "h":
            lay.heading(b[1])
        elif k == "p":
            lay.paragraph(library.inline(b[1]))
        elif k == "li":
            for item in b[1]:
                lay.paragraph([("w", "-")] + library.inline(item), gap=2)
        elif k == "sig":
            lay.sigrow([(b[1], b[2])])
        elif k == "sigrow":
            lay.sigrow(list(b[1]))
    return lay.finish(), lay.fields


def signature_page(title: str, signers: list[str]) -> tuple[bytes, list[dict]]:
    """For a PDF the person uploaded: one extra page that collects every signer's printed name, signature and date."""
    lay = _Layout("Signature page", library.DISCLAIMER)
    lay.paragraph([("w", w) for w in "Signature page".split()], BOLD, 19, 8)
    lay.paragraph([("w", w) for w in ('This page belongs to the document "%s". By signing below, each person confirms they have read '
                                      'the document and agree to it.' % title[:120]).split()])
    for role in signers:
        lay.heading(role, 11.5, 12)
        lay.paragraph([("w", "Printed"), ("w", "name:"), ("f", "text", role + " printed name", role)])
        lay.sigrow([(role, role + " signature"), (role, role + " date")])
    return lay.finish(), lay.fields
