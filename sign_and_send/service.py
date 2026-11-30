"""
service.py: what Sign and Send does, in plain steps. No web framework in here, so it is easy to test.

  send()      build the PDF and the signing boxes, give each person a private link, email it (through the host's own email)
  submit()    a signer fills their boxes and signs; when the last one signs, the entries are burned into the PDF with a
              certificate page, and the finished file is kept on this machine
  sweep()     delete anything older than RETENTION_DAYS, and warn the owner a few days before

Content 101 plugs itself in through `host` (who is signed in, how to send email, how the planner is told). Nothing in
this folder imports the rest of Content 101.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import time
from pathlib import Path

from . import library, pdfgen, signing, store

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
    sender_name = staticmethod(lambda pid: "")                               # the sender's first name, shown on the signer's page
    client_ip = staticmethod(lambda request: request.client.host if request.client else "")   # the signer's address


host = Host()


class SendError(ValueError):
    """A problem with what the person asked for, in words they can act on."""


class SignError(ValueError):
    """Something a signer can fix or should know, in plain words."""


def _clean(s: object, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _signers(raw: list[dict], me: dict, roles: list[str]) -> list[dict]:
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
    if {s["role"] for s in out} != set(roles):
        raise SendError("Every signer on the document needs a name and an email.")
    if not out or len(out) > MAX_SIGNERS or all(s["self"] for s in out):
        raise SendError(f"Add one to {MAX_SIGNERS} people to sign, at least one besides you.")
    return out


def _build(me: dict, source: str, title: str, signers_raw: list[dict]):
    """-> (title, pdf bytes, fields, signers)"""
    if source.startswith("lib:"):
        doc = library.by_id(source[4:])
        if not doc:
            raise SendError("That document isn't in the library.")
        signers = _signers(signers_raw, me, doc["roles"])
        pdf, fields = pdfgen.render(doc)
        return _clean(title, 100) or doc["title"], pdf, fields, signers
    if source.startswith("mine:"):
        with store.db() as con:
            r = con.execute("SELECT * FROM mine WHERE id=? AND pid=?", (source[5:], me["pid"])).fetchone()
        if not r:
            raise SendError("That upload is gone.")
        fields, roles = json.loads(r["fields"] or "[]"), json.loads(r["roles"] or "[]")
        if not fields or not roles:
            raise SendError("Place the signing boxes on this document first.")
        signers = _signers(signers_raw, me, roles)
        return _clean(title, 100) or r["title"], store.mine_path(me["pid"], r["id"]).read_bytes(), fields, signers
    raise SendError("Pick a document to send.")


PREFILL_TYPES = ("text", "number", "date")


def fillable(fields: list[dict]) -> list[dict]:
    """The boxes a sender may fill in before sending: text, number and date (never signatures or ticks)."""
    return [{"i": i, "name": f["name"], "type": f["type"], "role": f["role"], "required": bool(f.get("required"))}
            for i, f in enumerate(fields) if f["type"] in PREFILL_TYPES][:80]


def _prefill(fields: list[dict], raw) -> dict:
    """The sender's entries -> {"<box number>": text}, plus "_pre": the numbers that are now locked."""
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                i = int(k)
            except (TypeError, ValueError):
                raise SendError("One of the filled-in boxes isn't on this document.")
            if not 0 <= i < len(fields) or fields[i]["type"] not in PREFILL_TYPES:
                raise SendError("One of the filled-in boxes isn't on this document.")
            v = _clean(v, 200)
            if v:
                out[str(i)] = v
    if out:
        out["_pre"] = sorted(int(k) for k in out)
    return out


def source_fields(me: dict, source: str) -> list[dict]:
    """The boxes of a template or of one of this person's own uploads (for the 'fill in before sending' step)."""
    if source.startswith("lib:"):
        doc = library.by_id(source[4:])
        if not doc:
            raise SendError("That document isn't in the library.")
        return fillable(pdfgen.render(doc)[1])
    if source.startswith("mine:"):
        with store.db() as con:
            r = con.execute("SELECT fields FROM mine WHERE id=? AND pid=?", (source[5:], me["pid"])).fetchone()
        if not r:
            raise SendError("That upload is gone.")
        return fillable(json.loads(r["fields"] or "[]"))
    raise SendError("Pick a document to send.")


def email_text(sender: str, title: str, url: str, message: str) -> tuple[str, str]:
    body = [f"{sender} sent you a document to sign: {title}", ""]
    if message:
        body += [f"A note from {sender}:", message, ""]
    body += ["Open it, read it, and sign right in your browser. It works on a phone or a computer, and you don't need an account:", url, "",
             "If you weren't expecting this, you can ignore this email and nothing will be signed."]
    return f"{sender} sent you “{title[:70]}” to sign", "\n".join(body)


def send(me: dict, payload: dict) -> dict:
    title, pdf, fields, signers = _build(me, str(payload.get("source") or ""), payload.get("title") or "", payload.get("signers") or [])
    message = _clean(payload.get("message"), 500)
    vals = _prefill(fields, payload.get("prefill"))
    doc_id = secrets.token_urlsafe(9)
    now = int(time.time())
    for s in signers:
        token = secrets.token_urlsafe(24)
        s.update(token=token, url=f"{host.site_url.rstrip('/')}/sign/{token}", status="pending")
    task = payload.get("task")
    if task:
        task = host.awaiting(me["pid"], task, title, next((s["name"] for s in signers if not s["self"]), "")) or None
    (store.doc_dir(me["pid"], doc_id) / "source.pdf").write_bytes(pdf)
    with store.db() as con:
        con.execute("INSERT INTO docs(id,pid,title,source,status,created,expires,task_id,signers,fields,vals,src_sha) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (doc_id, me["pid"], title, str(payload.get("source"))[:60], "pending", now, now + store.RETENTION_DAYS * DAY,
                     task, json.dumps(signers), json.dumps(fields), json.dumps(vals), hashlib.sha256(pdf).hexdigest()))
        con.executemany("INSERT INTO links(token,doc_id,role) VALUES(?,?,?)", [(s["token"], doc_id, s["role"]) for s in signers])
        row = con.execute("SELECT * FROM docs WHERE id=?", (doc_id,)).fetchone()
    for s in signers:
        if not s["self"]:
            subject, text = email_text(me.get("name") or "Someone", title, s["url"], message)
            host.send_email(s["email"], subject, text)
    return store.row_json(row)


# ---------------------------------------------------------------- the signer's side (no account; the link is the key)

def _lookup(con, token: str):
    link = con.execute("SELECT * FROM links WHERE token=?", (str(token)[:80],)).fetchone() if token else None
    row = con.execute("SELECT * FROM docs WHERE id=?", (link["doc_id"],)).fetchone() if link else None
    if not row:
        raise SignError("This link isn't valid any more. The document may have been deleted. Ask the sender to send it again.")
    return link, row


def _file(row) -> Path:
    d = store.doc_dir(row["pid"], row["id"])
    p = d / ("signed.pdf" if row["status"] == "signed" else "source.pdf")
    if not p.is_file():
        raise SignError("This document has been deleted.")
    return p


def public_view(token: str) -> dict:
    with store.db() as con:
        link, row = _lookup(con, token)
    signers, fields = json.loads(row["signers"]), json.loads(row["fields"] or "[]")
    me = next(s for s in signers if s["role"] == link["role"])
    sizes = signing.page_sizes(_file(row).read_bytes())
    if row["status"] == "signed":
        sizes = sizes[:-1]                      # the last page is the certificate
    vals = json.loads(row["vals"] or "{}")
    locked = set(vals.get("_pre") or [])
    state = "complete" if row["status"] == "signed" else "declined" if row["status"] == "declined" else "waiting" if me.get("status") == "signed" else "open"
    return {"title": row["title"], "role": link["role"], "name": me["name"], "state": state,
            "sender": host.sender_name(row["pid"]) or "the sender", "pages": [{"w": w, "h": h} for w, h in sizes],
            "waiting_on": [s["role"] for s in signers if s["role"] != link["role"] and s.get("status") != "signed"],
            "days_left": max(0, -(-(int(row["expires"] or 0) - int(time.time())) // DAY)),
            "fields": [{"i": i, "type": f["type"], "name": f["name"], "role": f["role"], "required": bool(f.get("required")),
                        "page": f["areas"][0]["page"], "x": f["areas"][0]["x"], "y": f["areas"][0]["y"], "w": f["areas"][0]["w"], "h": f["areas"][0]["h"],
                        **({"locked": True, "value": vals.get(str(i), "")} if i in locked else {})}
                       for i, f in enumerate(fields)]}


def public_page(token: str, n: int) -> bytes:
    with store.db() as con:
        link, row = _lookup(con, token)
    try:
        return signing.render_page(_file(row).read_bytes(), int(n))
    except signing.PdfError as exc:
        raise SignError(str(exc)) from exc


def public_signed(token: str):
    with store.db() as con:
        link, row = _lookup(con, token)
    if row["status"] != "signed" or not row["signed_path"] or not Path(row["signed_path"]).is_file():
        raise SignError("The signed copy isn't ready yet. It's ready when everyone has signed.")
    return row, Path(row["signed_path"])


def _value(f: dict, raw) -> str:
    t, label = f["type"], f["name"]
    if t == "signature":
        v = signing.clean_sig(raw)
        if not v and f.get("required"):
            raise SignError(f"Please add your signature ({label}).")
        return v
    if t == "checkbox":
        return "1" if raw in (True, 1, "1", "true", "on") else ""
    v = _clean(raw, 200)
    if not v and f.get("required"):
        raise SignError(f"Please fill in “{label}”.")
    return v


def submit(token: str, name: str, values: dict, consent: bool, ip: str, ua: str) -> dict:
    name = _clean(name, 80)
    if len(name) < 2:
        raise SignError("Type your full name.")
    if consent is not True:
        raise SignError("Please tick the box to agree to sign electronically.")
    now, done, partly = int(time.time()), None, None
    with store.db() as con:
        link, row = _lookup(con, token)
        signers, fields = json.loads(row["signers"]), json.loads(row["fields"] or "[]")
        if row["status"] != "pending":
            raise SignError("This document is already finished or was declined.")
        me = next(s for s in signers if s["role"] == link["role"])
        if me.get("status") == "signed":
            raise SignError("You have already signed this.")
        vals, got = json.loads(row["vals"] or "{}"), {}
        locked = set(vals.get("_pre") or [])
        for i, f in enumerate(fields):
            if f["role"] == link["role"] and i not in locked:
                got[str(i)] = _value(f, (values or {}).get(str(i)))
        vals.update({k: v for k, v in got.items() if v})
        me.update(status="signed", signed_name=name, signed_at=now, ip=(ip or "")[:45], ua=_clean(ua, 160))
        if all(s.get("status") == "signed" for s in signers):
            d = store.doc_dir(row["pid"], row["id"])
            for s in signers:
                s["signed_at_text"] = signing.when(s["signed_at"])
            final = signing.finalize((d / "source.pdf").read_bytes(), fields, vals, title=row["title"], doc_id=row["id"],
                                     sender=host.sender_name(row["pid"]) or "Sender", signers=signers, footer=library.DISCLAIMER)
            (d / "signed.pdf").write_bytes(final)
            (d / "source.pdf").unlink(missing_ok=True)
            con.execute("UPDATE docs SET status='signed', completed=?, expires=?, signed_path=?, signers=?, vals=? WHERE id=?",
                        (now, now + store.RETENTION_DAYS * DAY, str(d / "signed.pdf"), json.dumps(signers), json.dumps(vals), row["id"]))
            done = row
        else:
            con.execute("UPDATE docs SET signers=?, vals=? WHERE id=?", (json.dumps(signers), json.dumps(vals), row["id"]))
            partly = row
    if done:
        if done["task_id"]:
            host.signed(done["pid"], done["task_id"], done["title"])
        host.notify(done["pid"], f"Signed: {done['title'][:60]}",
                    f"Everyone signed. The signed PDF is in Sign and Send for {store.RETENTION_DAYS} days. Download it and keep your own copy.", "#sign", True)
    elif partly:
        host.notify(partly["pid"], f"{name[:40]} signed: {partly['title'][:50]}", "Still waiting on the others. Open Sign and Send to see who.", "#sign", False)
    return {"ok": True, "complete": bool(done)}


def decline(token: str, reason: str) -> None:
    with store.db() as con:
        link, row = _lookup(con, token)
        if row["status"] != "pending":
            raise SignError("This document is already finished.")
        signers = json.loads(row["signers"])
        for s in signers:
            if s["role"] == link["role"]:
                s["status"] = "declined"
        con.execute("UPDATE docs SET status='declined', signers=? WHERE id=?", (json.dumps(signers), row["id"]))
    if row["task_id"]:
        host.note(row["pid"], row["task_id"], f"Document declined: {row['title'][:60]}")
    why = _clean(reason, 200)
    host.notify(row["pid"], f"Declined: {row['title'][:60]}",
                "A signer declined to sign." + (f" They wrote: {why}." if why else "") + " Open Sign and Send to see who.", "#sign", True)


# ---------------------------------------------------------------- the owner's side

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
        r = con.execute("SELECT id FROM docs WHERE id=? AND pid=?", (doc_id, pid)).fetchone()
        if not r:
            return False
        con.execute("DELETE FROM docs WHERE id=?", (doc_id,))
    store.remove_doc_files(pid, doc_id)           # the files and every signing link for it
    return True


def wipe_account(pid: str) -> int:
    """Delete everything one person has: sent documents (and their signing links), saved uploads, and the files. Returns how many documents went."""
    import shutil
    with store.db() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM docs WHERE pid=?", (pid,))]
        for i in ids:
            con.execute("DELETE FROM links WHERE doc_id=?", (i,))
        con.execute("DELETE FROM docs WHERE pid=?", (pid,))
        con.execute("DELETE FROM mine WHERE pid=?", (pid,))
    for part in ("files", "mine"):
        shutil.rmtree(store.root() / part / pid, ignore_errors=True)
    return len(ids)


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
    """Started by the host app: clean up (30-day deletions and warnings) every hour."""
    import asyncio
    while True:
        try:
            await asyncio.to_thread(sweep)
        except Exception as exc:  # noqa: BLE001  (a bad check must never stop the loop)
            log.warning("sign and send loop: %r", exc)
        await asyncio.sleep(3600)
