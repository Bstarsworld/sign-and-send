"""
service.py: what Sign and Send does, in plain steps. No web framework in here, so it is easy to test.

  send()      build the PDF, give DocuSeal the signing boxes, email each person their link (through the host's own email)
  sync()      ask DocuSeal if everyone signed; when they have, save the signed PDF and audit trail on this machine
  sweep()     delete anything older than RETENTION_DAYS, and warn the owner a few days before

Content 101 plugs itself in through `host` (who is signed in, how to send email, how the planner is told). Nothing in
this folder imports the rest of Content 101.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import time

from . import library, pdfgen, store
from .docuseal import DocuSeal, DocuSealError

log = logging.getLogger("sign_send")
DAY = store.DAY
WARN_DAYS = 5
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,200}\.[^@\s]{2,24}$")
MAX_SIGNERS, MAX_UPLOAD = 6, 8_000_000
SELF_ROLES = ("Videographer", "Me")


class Host:
    """Everything Sign and Send needs from the app around it. Content 101 fills these in (see sign_send.py)."""
    site_url = ""
    user = staticmethod(lambda request: {"pid": "", "name": "", "email": ""})   # who is signed in (raise a 401 if nobody)
    subscribed = staticmethod(lambda request: False)                           # paying the monthly plan?
    limit = staticmethod(lambda pid, key, n, seconds: None)                    # raise a 429 when someone goes too fast
    projects = staticmethod(lambda pid: [])                                    # the person's planner projects: [{id,title,client}]
    send_email = staticmethod(lambda to, subject, text: None)               # emails the signing link
    notify = staticmethod(lambda pid, title, body, link="", email=False: None)  # the student's bell
    awaiting = staticmethod(lambda pid, task, title, client: None)           # planner: waiting on signatures -> project id
    signed = staticmethod(lambda pid, task, title: None)                     # planner: signed, move on
    note = staticmethod(lambda pid, task, text: None)                        # planner: a line on the client's timeline


host = Host()
ds = DocuSeal()


class SendError(ValueError):
    """A problem with what the person asked for, in words they can act on."""


def _clean(s: object, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _signers(raw: list[dict], me: dict, roles: list[str] | None) -> list[dict]:
    out, seen = [], set()
    for s in raw or []:
        role, name, email = _clean(s.get("role"), 40), _clean(s.get("name"), 80), _clean(s.get("email"), 254).lower()
        if not role or role in seen:
            continue
        if role in SELF_ROLES:                       # the sender signs their own part with their own account
            name, email = me.get("name") or "Me", (me.get("email") or "").lower()
        if not name:
            raise SendError(f"Add a name for the {role}.")
        if not EMAIL_RE.match(email):
            raise SendError(f"Add a valid email for the {role}.")
        seen.add(role)
        out.append({"role": role, "name": name, "email": email, "self": role in SELF_ROLES})
    if roles is not None and {s["role"] for s in out} != set(roles):
        raise SendError("Every signer on the document needs a name and an email.")
    if not out or len(out) > MAX_SIGNERS or all(s["self"] for s in out):
        raise SendError(f"Add one to {MAX_SIGNERS} people to sign, at least one besides you.")
    return out


def _build(me: dict, source: str, title: str, signers_raw: list[dict]):
    """-> (title, documents for DocuSeal, signers)"""
    if source.startswith("lib:"):
        doc = library.by_id(source[4:])
        if not doc:
            raise SendError("That document isn't in the library.")
        signers = _signers(signers_raw, me, doc["roles"])
        pdf, fields = pdfgen.render(doc)
        return _clean(title, 100) or doc["title"], [(doc["id"] + ".pdf", pdf, fields)], signers
    if source.startswith("mine:"):
        with store.db() as con:
            r = con.execute("SELECT * FROM mine WHERE id=? AND pid=?", (source[5:], me["pid"])).fetchone()
        if not r:
            raise SendError("That upload is gone.")
        signers = _signers(signers_raw, me, None)
        name = _clean(title, 100) or r["title"]
        sig_pdf, sig_fields = pdfgen.signature_page(name, [s["role"] for s in signers])
        return name, [("document.pdf", store.mine_path(me["pid"], r["id"]).read_bytes(), []), ("signature-page.pdf", sig_pdf, sig_fields)], signers
    raise SendError("Pick a document to send.")


def email_text(sender: str, title: str, url: str, message: str) -> tuple[str, str]:
    body = [f"{sender} sent you a document to sign: {title}", ""]
    if message:
        body += [f"A note from {sender}:", message, ""]
    body += ["Open it, read it, and sign right in your browser. It works on a phone or a computer, and you don't need an account:", url, "",
             "If you weren't expecting this, you can ignore this email and nothing will be signed."]
    return f"{sender} sent you “{title[:70]}” to sign", "\n".join(body)


def send(me: dict, payload: dict) -> dict:
    title, docs, signers = _build(me, str(payload.get("source") or ""), payload.get("title") or "", payload.get("signers") or [])
    message = _clean(payload.get("message"), 500)
    doc_id = secrets.token_urlsafe(9)
    try:
        tpl = ds.create_template(title, docs, external_id=doc_id)
        subs = ds.create_submission(tpl["id"], [{"role": s["role"], "name": s["name"], "email": s["email"]} for s in signers])
    except DocuSealError as exc:
        raise SendError(str(exc)) from exc
    by_role = {x.get("role"): x for x in subs}
    now = int(time.time())
    for s in signers:
        x = by_role.get(s["role"]) or {}
        s["url"], s["status"] = ds.signing_url(x), "pending"
    sub_id = (subs[0].get("submission_id") if subs else None) or tpl.get("submission_id")
    task = payload.get("task")
    if task:
        task = host.awaiting(me["pid"], task, title, next((s["name"] for s in signers if not s["self"]), "")) or None
    with store.db() as con:
        con.execute("INSERT INTO docs(id,pid,title,source,status,created,expires,task_id,tpl_id,sub_id,signers) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (doc_id, me["pid"], title, str(payload.get("source"))[:60], "pending", now, now + store.RETENTION_DAYS * DAY,
                     task, tpl.get("id"), sub_id, json.dumps(signers)))
        row = con.execute("SELECT * FROM docs WHERE id=?", (doc_id,)).fetchone()
    for s in signers:
        if not s["self"] and s["url"]:
            subject, text = email_text(me.get("name") or "Someone", title, s["url"], message)
            host.send_email(s["email"], subject, text)
    return store.row_json(row)


def _save_signed(row, sub: dict) -> tuple[str, str]:
    d = store.doc_dir(row["pid"], row["id"])
    docs = sub.get("documents") or []
    signed = d / "signed.pdf"
    if not docs:
        raise DocuSealError("The signed file isn't ready yet.")
    signed.write_bytes(ds.download(docs[0]["url"]))
    audit = ""
    if sub.get("audit_log_url"):
        try:
            (d / "audit-trail.pdf").write_bytes(ds.download(sub["audit_log_url"]))
            audit = str(d / "audit-trail.pdf")
        except DocuSealError:
            log.warning("no audit trail for %s", row["id"])
    return str(signed), audit


def sync(doc_id: str | None = None) -> int:
    """Check every unfinished document (or one). Returns how many changed."""
    changed = 0
    with store.db() as con:
        rows = con.execute("SELECT * FROM docs WHERE status='pending'" + (" AND id=?" if doc_id else ""), (doc_id,) if doc_id else ()).fetchall()
    for r in rows[:60]:
        try:
            sub = ds.get_submission(r["sub_id"])
        except DocuSealError as exc:
            log.warning("sync %s: %s", r["id"], exc)
            continue
        signers = json.loads(r["signers"])
        by_email = {(x.get("email") or "").lower(): x.get("status") for x in sub.get("submitters") or []}
        for s in signers:
            s["status"] = {"completed": "signed", "declined": "declined"}.get(by_email.get(s["email"].lower()), s.get("status", "pending"))
        status = sub.get("status")
        new = "pending"
        if status == "completed" or (signers and all(s["status"] == "signed" for s in signers)):
            new = "signed"
        elif status == "declined" or any(s["status"] == "declined" for s in signers):
            new = "declined"
        now = int(time.time())
        if new == "signed":
            try:
                path, audit = _save_signed(r, sub)
            except DocuSealError as exc:
                log.warning("saving %s: %s", r["id"], exc)
                continue
            with store.db() as con:
                con.execute("UPDATE docs SET status='signed', completed=?, expires=?, signed_path=?, audit_path=?, signers=? WHERE id=?",
                            (now, now + store.RETENTION_DAYS * DAY, path, audit, json.dumps(signers), r["id"]))
            for fn, arg in ((ds.delete_submission, r["sub_id"]), (ds.delete_template, r["tpl_id"])):   # our copy is saved: remove DocuSeal's
                try:
                    fn(arg)
                except DocuSealError:
                    pass
            host.signed(r["pid"], r["task_id"], r["title"]) if r["task_id"] else None
            host.notify(r["pid"], f"Signed: {r['title'][:60]}", f"Everyone signed. The signed PDF is in Sign and Send for {store.RETENTION_DAYS} days. Download it and keep your own copy.",
                        "#sign", True)
            changed += 1
        elif new == "declined":
            with store.db() as con:
                con.execute("UPDATE docs SET status='declined', signers=? WHERE id=?", (json.dumps(signers), r["id"]))
            if r["task_id"]:
                host.note(r["pid"], r["task_id"], f"Document declined: {r['title'][:60]}")
            host.notify(r["pid"], f"Declined: {r['title'][:60]}", "A signer declined to sign. Open Sign and Send to see who.", "#sign", True)
            changed += 1
        elif signers != json.loads(r["signers"]):
            with store.db() as con:
                con.execute("UPDATE docs SET signers=? WHERE id=?", (json.dumps(signers), r["id"]))
            changed += 1
    return changed


def remind(me: dict, doc_id: str) -> int:
    """Email the people who haven't signed yet (at most once an hour per document)."""
    with store.db() as con:
        r = con.execute("SELECT * FROM docs WHERE id=? AND pid=?", (doc_id, me["pid"])).fetchone()
        if not r or r["status"] != "pending":
            raise SendError("That document isn't waiting for signatures.")
        if time.time() - (r["last_remind"] or 0) < 3600:
            raise SendError("You already sent a reminder in the last hour.")
        con.execute("UPDATE docs SET last_remind=? WHERE id=?", (int(time.time()), doc_id))
    n = 0
    for s in json.loads(r["signers"]):
        if not s.get("self") and s.get("status") == "pending" and s.get("url"):
            subject, text = email_text(me.get("name") or "Someone", r["title"], s["url"], "A friendly reminder: this one is still waiting for your signature.")
            host.send_email(s["email"], "Reminder: " + subject, text)
            n += 1
    return n


def delete_doc(pid: str, doc_id: str) -> bool:
    with store.db() as con:
        r = con.execute("SELECT * FROM docs WHERE id=? AND pid=?", (doc_id, pid)).fetchone()
        if not r:
            return False
        con.execute("DELETE FROM docs WHERE id=?", (doc_id,))
    store.remove_doc_files(pid, doc_id)
    for fn, arg in ((ds.delete_submission, r["sub_id"]), (ds.delete_template, r["tpl_id"])):
        try:
            if arg:
                fn(arg)
        except DocuSealError:
            pass
    return True


def sweep() -> int:
    """Delete everything past its 30 days, warn about what is about to go. Returns how many were deleted."""
    now, gone = int(time.time()), 0
    with store.db() as con:
        old = con.execute("SELECT id,pid FROM docs WHERE expires<=?", (now,)).fetchall()
        soon = con.execute("SELECT * FROM docs WHERE status='signed' AND warned=0 AND expires<=?", (now + WARN_DAYS * DAY,)).fetchall()
        for r in soon:
            con.execute("UPDATE docs SET warned=1 WHERE id=?", (r["id"],))
    for r in old:
        gone += delete_doc(r["pid"], r["id"])
    for r in soon:
        if r["expires"] > now:
            host.notify(r["pid"], f"“{r['title'][:50]}” will be deleted soon",
                        f"Sign and Send keeps signed documents for {store.RETENTION_DAYS} days. Download it in the next {WARN_DAYS} days to keep a copy.", "#sign", True)
    return gone


async def loop() -> None:
    """Started by the host app: look for finished signatures every two minutes, clean up hourly."""
    import asyncio
    tick = 0
    while True:
        try:
            if ds.ready:
                await asyncio.to_thread(sync)
                if tick % 30 == 0:
                    await asyncio.to_thread(sweep)
        except Exception as exc:  # noqa: BLE001  (a bad check must never stop the loop)
            log.warning("sign and send loop: %r", exc)
        tick += 1
        await asyncio.sleep(120)
