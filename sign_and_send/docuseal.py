"""
docuseal.py: a small client for a self-hosted DocuSeal server (https://github.com/docusealco/docuseal, AGPL-3.0).

Sign and Send talks to DocuSeal only over its REST API. It does not copy, patch or link DocuSeal's code, and it keeps
DocuSeal's own attribution on the pages DocuSeal serves (the signing form). Only calls available on the free, open-source
edition are used: create a template from a PDF, create a submission, read it, download the signed files, delete.

Settings (environment):
  C101_DOCUSEAL_URL   the address of your DocuSeal server, for example https://sign.example.com
  C101_DOCUSEAL_KEY   an API key from DocuSeal (Settings > API). Never sent to the browser.
"""
from __future__ import annotations

import base64
import os

import httpx


class DocuSealError(Exception):
    """Something DocuSeal said or did that we can show in plain words."""


class DocuSeal:
    def __init__(self, base: str | None = None, key: str | None = None, client: httpx.Client | None = None):
        self.base = (base if base is not None else os.environ.get("C101_DOCUSEAL_URL", "")).strip().rstrip("/")
        self.key = key if key is not None else os.environ.get("C101_DOCUSEAL_KEY", "")
        self._client = client

    @property
    def ready(self) -> bool:
        return bool(self.base and self.key)

    def _http(self) -> httpx.Client:
        return self._client or httpx.Client(timeout=60)

    def _call(self, method: str, path: str, **kw):
        if not self.ready:
            raise DocuSealError("Sign and Send isn't switched on yet.")
        try:
            r = self._http().request(method, f"{self.base}/api{path}", headers={"X-Auth-Token": self.key}, **kw)
        except httpx.HTTPError as exc:
            raise DocuSealError("The signing service can't be reached right now. Please try again in a minute.") from exc
        if r.status_code == 404 and method == "DELETE":
            return {}
        if r.status_code >= 400:
            raise DocuSealError("The signing service said no (%d). %s" % (r.status_code, r.text[:200]))
        try:
            return r.json()
        except ValueError:
            return {}

    # ---- templates
    def create_template(self, name: str, docs: list[tuple[str, bytes, list[dict]]], external_id: str = "") -> dict:
        """docs: [(file name, pdf bytes, fields)]. Each field: {name, type, role, required, areas:[{x,y,w,h,page}]}."""
        body = {"name": name[:120], "documents": [
            {"name": fn, "file": base64.b64encode(pdf).decode(), "fields": fields} for fn, pdf, fields in docs]}
        if external_id:
            body["external_id"] = external_id
        return self._call("POST", "/templates/pdf", json=body)

    def delete_template(self, template_id: int) -> None:
        self._call("DELETE", f"/templates/{int(template_id)}", params={"permanently": "true"})

    # ---- submissions
    def create_submission(self, template_id: int, submitters: list[dict], expire_at: str = "") -> list[dict]:
        """submitters: [{role, name, email}]. DocuSeal sends no email: Content 101 sends it. Returns one row per submitter."""
        body = {"template_id": int(template_id), "send_email": False, "send_sms": False, "order": "random", "submitters": submitters}
        if expire_at:
            body["expire_at"] = expire_at
        out = self._call("POST", "/submissions", json=body)
        return out if isinstance(out, list) else (out.get("submitters") or [])

    def get_submission(self, submission_id: int) -> dict:
        return self._call("GET", f"/submissions/{int(submission_id)}")

    def delete_submission(self, submission_id: int) -> None:
        self._call("DELETE", f"/submissions/{int(submission_id)}", params={"permanently": "true"})

    def signing_url(self, submitter: dict) -> str:
        if submitter.get("embed_src"):
            return submitter["embed_src"]
        return f"{self.base}/s/{submitter.get('slug', '')}" if submitter.get("slug") else ""

    def download(self, url: str, limit: int = 40_000_000) -> bytes:
        """Fetch a signed file DocuSeal built. Only from our own DocuSeal host."""
        if not url.startswith("http"):
            url = self.base + "/" + url.lstrip("/")
        own = url.startswith(self.base + "/")          # the API key only ever goes to our own DocuSeal host
        try:
            r = self._http().get(url, headers={"X-Auth-Token": self.key} if own else {}, follow_redirects=own)
        except httpx.HTTPError as exc:
            raise DocuSealError("Couldn't fetch the signed document yet.") from exc
        if r.status_code >= 400 or len(r.content) > limit:
            raise DocuSealError("Couldn't fetch the signed document (%d)." % r.status_code)
        return r.content
