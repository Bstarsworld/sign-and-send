"""
routes.py: the web address list for the Sign and Send tab (FastAPI). Every call needs a signed-in account on an active
plan, and every document is looked up by the signed-in person's own id, never an id the browser claims.
"""
from __future__ import annotations

import base64
import binascii
import json
import secrets
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import library, pdfgen, service, signing, store
from .service import SendError, host

router = APIRouter(prefix="/api/sign")
MINE_MAX = 20


def _who(request: Request) -> dict:
    me = host.user(request)
    if not host.subscribed(request):
        raise HTTPException(402, "Sign and Send comes with your Content 101 subscription. Choose a plan to use it.")
    return me


@router.get("/status")
def status(request: Request) -> dict:
    me = host.user(request)
    return {"ready": True, "subscribed": host.subscribed(request), "retention_days": store.RETENTION_DAYS}


@router.get("/library")
def lib(request: Request) -> dict:
    me = _who(request)
    with store.db() as con:
        mine = [dict(r) for r in con.execute("SELECT id,title,bytes,created,pages,roles,(fields IS NOT NULL AND fields<>'[]') AS placed FROM mine WHERE pid=? ORDER BY created DESC", (me["pid"],))]
    return {"categories": [{"id": i, "name": n} for i, n in library.CATEGORIES], "docs": library.catalog(), "mine": mine,
            "retention_days": store.RETENTION_DAYS}


@router.get("/preview/{doc_id}")
def preview(doc_id: str, request: Request) -> Response:
    _who(request)
    doc = library.by_id(doc_id)
    if not doc:
        raise HTTPException(404, "That document isn't in the library.")
    pdf, _ = pdfgen.render(doc)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{doc_id}.pdf"'})


class UploadIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    data: str = Field(max_length=12_000_000)          # the PDF, base64


@router.post("/mine")
def upload(body: UploadIn, request: Request) -> dict:
    me = _who(request)
    host.limit(me["pid"], "sign-up", 20, 3600)
    try:
        raw = base64.b64decode(body.data.split(",")[-1], validate=False)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "That file couldn't be read.")
    if len(raw) > service.MAX_UPLOAD:
        raise HTTPException(400, "That PDF is too big. The limit is 8 MB.")
    try:
        pages = signing.check_pdf(raw)
    except signing.PdfError as exc:
        raise HTTPException(400, str(exc))
    mid = secrets.token_urlsafe(9)
    with store.db() as con:
        if con.execute("SELECT COUNT(*) FROM mine WHERE pid=?", (me["pid"],)).fetchone()[0] >= MINE_MAX:
            raise HTTPException(400, f"You can keep {MINE_MAX} of your own documents. Delete one first.")
        con.execute("INSERT INTO mine(id,pid,title,bytes,created,pages,fields,roles) VALUES(?,?,?,?,?,?,?,?)",
                    (mid, me["pid"], body.title.strip()[:100], len(raw), int(time.time()), pages, "[]", "[]"))
    store.mine_path(me["pid"], mid).write_bytes(raw)
    return {"ok": True, "id": mid}


def _mine(me: dict, mid: str):
    with store.db() as con:
        r = con.execute("SELECT * FROM mine WHERE id=? AND pid=?", (mid, me["pid"])).fetchone()
    if not r:
        raise HTTPException(404, "That document is gone.")
    return r


@router.get("/mine/{mid}")
def mine_get(mid: str, request: Request) -> dict:
    """An uploaded document with its page sizes and the signing boxes placed so far."""
    r = _mine(_who(request), mid)
    sizes = signing.page_sizes(store.mine_path(r["pid"], mid).read_bytes())
    return {"id": mid, "title": r["title"], "pages": [{"w": w, "h": h} for w, h in sizes],
            "roles": json.loads(r["roles"] or "[]"), "fields": json.loads(r["fields"] or "[]")}


@router.get("/mine/{mid}/page/{n}.png")
def mine_page(mid: str, n: int, request: Request) -> Response:
    r = _mine(_who(request), mid)
    try:
        png = signing.render_page(store.mine_path(r["pid"], mid).read_bytes(), n)
    except signing.PdfError as exc:
        raise HTTPException(404, str(exc))
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=600"})


KINDS = {"text", "signature", "date", "checkbox", "number"}


class BoxIn(BaseModel):
    name: str = Field(max_length=60)
    type: str = Field(max_length=12)
    role: str = Field(max_length=40)
    required: bool = True
    page: int = Field(ge=1, le=signing.MAX_PAGES)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0.004, le=1)
    h: float = Field(gt=0.004, le=1)


class BoxesIn(BaseModel):
    roles: list[str] = Field(min_length=1, max_length=service.MAX_SIGNERS)
    fields: list[BoxIn] = Field(max_length=250)


@router.put("/mine/{mid}/fields")
def mine_fields(mid: str, body: BoxesIn, request: Request) -> dict:
    """Save where each person signs and fills in. Positions are fractions of the page, measured from the top left."""
    me = _who(request)
    r = _mine(me, mid)
    roles = [service._clean(x, 40) for x in body.roles]
    if len(set(roles)) != len(roles) or not all(roles):
        raise HTTPException(400, "Each signer needs their own name, like Videographer or Client.")
    if all(x in service.SELF_ROLES for x in roles):
        raise HTTPException(400, "Add at least one person besides yourself to sign.")
    out, pages = [], int(r["pages"] or 1)
    for b in body.fields:
        if b.type not in KINDS or b.role not in roles or b.page > pages or b.x + b.w > 1.001 or b.y + b.h > 1.001:
            raise HTTPException(400, "One of the boxes is off the page or has no signer. Check them and save again.")
        out.append({"name": service._clean(b.name, 60) or b.type.title(), "type": b.type, "role": b.role, "required": b.required and b.type != "checkbox",
                    "areas": [{"x": round(b.x, 5), "y": round(b.y, 5), "w": round(b.w, 5), "h": round(b.h, 5), "page": b.page}]})
    for role in roles:
        if not any(f["role"] == role and f["type"] == "signature" for f in out):
            raise HTTPException(400, f"Add a signature box for the {role}.")
    with store.db() as con:
        con.execute("UPDATE mine SET fields=?, roles=? WHERE id=? AND pid=?", (json.dumps(out), json.dumps(roles), mid, me["pid"]))
    return {"ok": True, "roles": roles, "count": len(out)}


@router.delete("/mine/{mid}")
def delete_mine(mid: str, request: Request) -> dict:
    me = _who(request)
    with store.db() as con:
        gone = con.execute("DELETE FROM mine WHERE id=? AND pid=?", (mid, me["pid"])).rowcount
    if gone:
        store.mine_path(me["pid"], mid).unlink(missing_ok=True)
    return {"ok": True}


class SignerIn(BaseModel):
    role: str = Field(max_length=40)
    name: str = Field("", max_length=80)
    email: str = Field("", max_length=254)


class SendIn(BaseModel):
    source: str = Field(max_length=70)                 # "lib:model-release" or "mine:<id>"
    title: str = Field("", max_length=100)
    message: str = Field("", max_length=500)
    signers: list[SignerIn] = Field(max_length=service.MAX_SIGNERS + 1)
    task: str | int | None = None                      # a planner project id, or "new"
    prefill: dict[str, str] = Field(default_factory=dict, max_length=80)   # boxes the sender filled in before sending: {"<box number>": text}


@router.get("/fields")
def fields(request: Request, source: str) -> dict:
    """The boxes the sender can fill in before sending."""
    me = _who(request)
    try:
        return {"fields": service.source_fields(me, source[:70])}
    except SendError as exc:
        raise HTTPException(400, str(exc))


@router.post("/send")
def send(body: SendIn, request: Request) -> dict:
    me = _who(request)
    host.limit(me["pid"], "sign-send", 30, 3600)
    try:
        return {"ok": True, "doc": service.send(me, body.model_dump())}
    except SendError as exc:
        raise HTTPException(400, str(exc))


@router.get("/docs")
def docs(request: Request, refresh: int = 0) -> dict:
    me = _who(request)
    now = int(time.time())
    with store.db() as con:
        rows = con.execute("SELECT * FROM docs WHERE pid=? ORDER BY created DESC LIMIT 300", (me["pid"],)).fetchall()
    return {"docs": [store.row_json(r, now) for r in rows], "retention_days": store.RETENTION_DAYS, "projects": host.projects(me["pid"])}


def _mine_doc(me: dict, doc_id: str):
    with store.db() as con:
        r = con.execute("SELECT * FROM docs WHERE id=? AND pid=?", (doc_id, me["pid"])).fetchone()
    if not r:
        raise HTTPException(404, "That document is gone.")
    return r


@router.post("/docs/{doc_id}/remind")
def remind(doc_id: str, request: Request) -> dict:
    me = _who(request)
    _mine_doc(me, doc_id)
    try:
        return {"ok": True, "sent": service.remind(me, doc_id)}
    except SendError as exc:
        raise HTTPException(400, str(exc))


@router.get("/docs/{doc_id}/file")
def file(doc_id: str, request: Request, view: int = 0) -> FileResponse:
    me = _who(request)
    r = _mine_doc(me, doc_id)
    path = r["signed_path"]
    from pathlib import Path
    if not path or not Path(path).is_file():
        raise HTTPException(404, "That file isn't ready or has been deleted.")
    safe = "".join(c for c in r["title"] if c.isalnum() or c in " -_")[:60].strip() or "document"
    return FileResponse(path, media_type="application/pdf", filename=f"{safe} (signed).pdf",
                        content_disposition_type="inline" if view else "attachment")


@router.delete("/docs/{doc_id}")
def delete(doc_id: str, request: Request) -> dict:
    me = _who(request)
    _mine_doc(me, doc_id)
    service.delete_doc(me["pid"], doc_id)
    return {"ok": True}


UI = __import__("pathlib").Path(__file__).parent / "ui"


def ui_version() -> str:
    try:
        return str(int(max(p.stat().st_mtime for p in UI.iterdir())))
    except (OSError, ValueError):
        return "0"


@router.get("/ui.js")
def ui_js() -> FileResponse:           # the site's sign-in gate already guards this address
    return FileResponse(UI / "sign_send.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/ui.css")
def ui_css() -> FileResponse:
    return FileResponse(UI / "sign_send.css", media_type="text/css", headers={"Cache-Control": "no-cache"})
