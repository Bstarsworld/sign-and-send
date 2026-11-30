"""
public.py: the signer's side of Sign and Send. A signer has no account: the long random link they were emailed is their key.
Each link opens exactly one signer's part of exactly one document. It never lists or reaches anything else.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from . import service
from .service import SignError, host

router = APIRouter()
UI = Path(__file__).parent / "ui"
_hits: dict[str, deque] = defaultdict(deque)
NOINDEX = {"X-Robots-Tag": "noindex, noarchive", "Referrer-Policy": "no-referrer"}


def _slow_down(request: Request, token: str, n: int = 90, seconds: int = 300) -> None:
    """Per address and link, so a guessed or leaked link can't be hammered."""
    key, now = f"{host.client_ip(request)}|{token[:12]}", time.time()
    q = _hits[key]
    while q and q[0] < now - seconds:
        q.popleft()
    if len(q) >= n:
        raise HTTPException(429, "Too many tries. Please wait a few minutes.")
    q.append(now)
    if len(_hits) > 5000:
        for k in [k for k, v in _hits.items() if not v or v[-1] < now - seconds][:2000]:
            _hits.pop(k, None)


def _fail(exc: SignError, code: int = 400):
    raise HTTPException(code, str(exc))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,noarchive"><title>Sign a document</title>
<link rel="stylesheet" href="/sign/app.css"></head>
<body><div id="sp-root"><p class="sp-note">Loading your document…</p></div>
<script src="/sign/app.js"></script></body></html>"""


@router.get("/sign/app.js")
def app_js() -> FileResponse:
    return FileResponse(UI / "sign_page.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/sign/app.css")
def app_css() -> FileResponse:
    return FileResponse(UI / "sign_page.css", media_type="text/css", headers={"Cache-Control": "no-cache"})


@router.get("/sign/{token}")
def page(token: str) -> HTMLResponse:
    return HTMLResponse(PAGE, headers={"Cache-Control": "no-store", **NOINDEX})


@router.get("/api/signing/{token}")
def view(token: str, request: Request) -> Response:
    _slow_down(request, token)
    try:
        d = service.public_view(token)
    except SignError as exc:
        _fail(exc, 404)
    import json
    return Response(json.dumps(d), media_type="application/json", headers={"Cache-Control": "no-store", **NOINDEX})


@router.get("/api/signing/{token}/page/{n}.png")
def page_png(token: str, n: int, request: Request) -> Response:
    _slow_down(request, token, 400)
    try:
        png = service.public_page(token, n)
    except SignError as exc:
        _fail(exc, 404)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=300", **NOINDEX})


class SignIn(BaseModel):
    name: str = Field(max_length=80)
    consent: bool = False
    values: dict[str, str | bool] = Field(default_factory=dict, max_length=300)


@router.post("/api/signing/{token}/sign")
def sign(token: str, body: SignIn, request: Request) -> dict:
    _slow_down(request, token, 30)
    try:
        return service.submit(token, body.name, body.values, body.consent is True, host.client_ip(request), request.headers.get("user-agent", ""))
    except SignError as exc:
        _fail(exc)


class DeclineIn(BaseModel):
    reason: str = Field("", max_length=200)


@router.post("/api/signing/{token}/decline")
def decline(token: str, body: DeclineIn, request: Request) -> dict:
    _slow_down(request, token, 20)
    try:
        service.decline(token, body.reason)
    except SignError as exc:
        _fail(exc)
    return {"ok": True}


@router.get("/api/signing/{token}/pdf")
def pdf(token: str, request: Request) -> FileResponse:
    _slow_down(request, token, 30)
    try:
        row, path = service.public_signed(token)
    except SignError as exc:
        _fail(exc, 404)
    safe = "".join(c for c in row["title"] if c.isalnum() or c in " -_")[:60].strip() or "document"
    return FileResponse(path, media_type="application/pdf", filename=f"{safe} (signed).pdf", content_disposition_type="attachment",
                        headers={"Cache-Control": "no-store", **NOINDEX})
