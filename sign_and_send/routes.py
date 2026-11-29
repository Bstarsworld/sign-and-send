"""
routes.py: the web address list for the Sign and Send tab (FastAPI). Every call needs a signed-in account on an active
plan, and every document is looked up by the signed-in person's own id, never an id the browser claims.
"""
from __future__ import annotations

import base64
import binascii
import secrets
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import library, pdfgen, service, store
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
    return {"ready": service.ds.ready, "subscribed": host.subscribed(request), "retention_days": store.RETENTION_DAYS}


@router.get("/library")
def lib(request: Request) -> dict:
    me = _who(request)
    with store.db() as con:
        mine = [dict(r) for r in con.execute("SELECT id,title,bytes,created FROM mine WHERE pid=? ORDER BY created DESC", (me["pid"],))]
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
    if not raw.startswith(b"%PDF-"):
        raise HTTPException(400, "Upload a PDF. (Save a Word document as PDF first.)")
    if len(raw) > service.MAX_UPLOAD:
        raise HTTPException(400, "That PDF is too big. The limit is 8 MB.")
    mid = secrets.token_urlsafe(9)
    with store.db() as con:
        if con.execute("SELECT COUNT(*) FROM mine WHERE pid=?", (me["pid"],)).fetchone()[0] >= MINE_MAX:
            raise HTTPException(400, f"You can keep {MINE_MAX} of your own documents. Delete one first.")
        con.execute("INSERT INTO mine(id,pid,title,bytes,created) VALUES(?,?,?,?,?)", (mid, me["pid"], body.title.strip()[:100], len(raw), int(time.time())))
    store.mine_path(me["pid"], mid).write_bytes(raw)
    return {"ok": True, "id": mid}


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
    if refresh:
        host.limit(me["pid"], "sign-refresh", 30, 600)
        service.sync()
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
def file(doc_id: str, request: Request, kind: str = "signed", view: int = 0) -> FileResponse:
    me = _who(request)
    r = _mine_doc(me, doc_id)
    path = r["audit_path"] if kind == "audit" else r["signed_path"]
    from pathlib import Path
    if not path or not Path(path).is_file():
        raise HTTPException(404, "That file isn't ready or has been deleted.")
    safe = "".join(c for c in r["title"] if c.isalnum() or c in " -_")[:60].strip() or "document"
    return FileResponse(path, media_type="application/pdf", filename=f"{safe}{' audit trail' if kind == 'audit' else ' (signed)'}.pdf",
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
