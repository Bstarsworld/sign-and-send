"""
content101.py: plugs the Sign and Send tab (the sign_and_send package) into Content 101.

What this file connects, and nothing more:
  - who is signed in, and whether their plan is active (signing is part of the paid subscription)
  - email: the same SMTP setup the planner reminders use, so clients get their signing link from Content 101
  - the bell: "Everyone signed", "Will be deleted soon"
  - the Planner: a document can be tied to a project. The project's first stage becomes "Awaiting signature", the client's
    shared link shows it as the first square, and it moves on by itself when the document is signed.
"""
from __future__ import annotations

import os
import secrets
import time

from fastapi import HTTPException, Request

import auth_gate
import billing
import campus_plus
import community as cm
import tracker
from . import public, routes, service
from .service import SendError

router = routes.router
public_router = public.router          # the signer's page and links: no account needed (see auth_gate.OPEN_PREFIX)
loop = service.loop
AWAITING = "Awaiting signature"
_sub: dict[str, tuple[float, bool]] = {}


def _account(request: Request) -> dict:
    u = auth_gate.user_from_request(request)
    if not u:
        raise HTTPException(401, "Please sign in.")
    return u


def user(request: Request) -> dict:
    u = _account(request)
    row = cm.me(request)
    return {"pid": row["pid"], "name": tracker._first_name(row["name"]) or "A Content 101 member", "email": u.get("email") or ""}


def subscribed(request: Request) -> bool:
    """Signing is part of the monthly plan: an active subscription (or the site owner). Credits alone don't count."""
    u = _account(request)
    hit = _sub.get(u["id"])
    if hit and hit[0] > time.time():
        return hit[1]
    ok = False
    try:
        if (u.get("email") or "").lower() in auth_gate._admin_emails():
            import admin_routes
            ok = bool(admin_routes._email_confirmed(u["id"]))
        if not ok:
            ok = (billing.account(u["id"]).get("subscription") or {}).get("status") in auth_gate.ACTIVE
    except Exception:  # noqa: BLE001  (can't check right now: no signing until we can)
        ok = False
    _sub[u["id"]] = (time.time() + 45, ok)
    return ok


def sender_name(pid: str) -> str:
    with cm.db() as con:
        row = con.execute("SELECT name FROM users WHERE pid=?", (pid,)).fetchone()
    return (tracker._first_name(row["name"]) if row else "") or "A Content 101 member"


def limit(pid: str, key: str, n: int, seconds: int) -> None:
    cm._limit(pid, key, n, seconds)


def send_email(to: str, subject: str, text: str) -> None:
    campus_plus.send_email(to, subject, text, footer=False)     # the same mail setup as the planner reminders


def notify(pid: str, title: str, body: str = "", link: str = "", email: bool = False) -> None:
    with cm.db() as con:
        campus_plus.notify(con, pid, "sign", title, body, link, email_kind="planner" if email else None)


# ---- planner ----------------------------------------------------------------

def _task(con, pid: str, tid):
    try:
        t = con.execute("SELECT * FROM tasks WHERE id=? AND pid=?", (int(tid), pid)).fetchone()
    except (TypeError, ValueError):
        t = None
    if not t:
        raise SendError("That planner project isn't yours or is gone.")
    return t


def projects(pid: str) -> list[dict]:
    with cm.db() as con:
        rows = con.execute("SELECT * FROM tasks WHERE pid=? ORDER BY updated DESC LIMIT 80", (pid,)).fetchall()
    return [{"id": r["id"], "title": r["title"], "client": r["client"]} for r in rows if tracker.cur_stage(r) < len(tracker.stages_of(r)) - 1]


def awaiting(pid: str, task, title: str, client: str):
    """A document went out. Put the project into 'Awaiting signature' (a new project, or one you already have)."""
    import json
    now = int(time.time())
    with cm.db() as con:
        if task == "new":
            stages = [AWAITING] + list(tracker.PRESETS["edit"])
            date = time.strftime("%Y-%m-%d", time.localtime(now + 7 * 86400))
            tid = con.execute("INSERT INTO tasks(pid,title,client,date,time,notes,color,remind_at,remind_email,done,created,updated,stages,stage,"
                              "share_token,share_on,chat_on) VALUES(?,?,?,?,?,?,?,?,?,0,?,?,?,0,?,1,1)",
                              (pid, title[:120], client[:80], date, "", "", "gold", None, 0, now, now, json.dumps(stages), secrets.token_urlsafe(16))).lastrowid
            tracker.start_event(con, tid, AWAITING)
            tracker.set_stage(con, con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone(), 0, f"Waiting for your signature: {title[:80]}")
            return tid
        t = _task(con, pid, task)
        stages, cur = tracker.stages_of(t), tracker.cur_stage(t)
        if cur == 0 and stages[0] != AWAITING and len(stages) < tracker.MAX_STAGES:   # hasn't started: waiting on the signature comes first
            con.execute("UPDATE tasks SET stages=?, stage=0, done=0, updated=? WHERE id=?", (json.dumps([AWAITING] + stages), now, t["id"]))
            tracker.start_event(con, t["id"], AWAITING)
            t = _task(con, pid, task)
            cur = 0
        tracker.set_stage(con, t, cur, f"Waiting for your signature: {title[:80]}" if tracker.stages_of(t)[cur] == AWAITING else f"Document sent for signature: {title[:80]}")
        return t["id"]


def signed(pid: str, task, title: str) -> None:
    with cm.db() as con:
        try:
            t = _task(con, pid, task)
        except SendError:
            return
        st, cur = tracker.stages_of(t), tracker.cur_stage(t)
        nxt = cur + 1 if st[cur] == AWAITING and cur + 1 < len(st) else cur
        tracker.set_stage(con, t, nxt, f"Signed: {title[:80]}")


def note(pid: str, task, text: str) -> None:
    with cm.db() as con:
        try:
            t = _task(con, pid, task)
        except SendError:
            return
        tracker.set_stage(con, t, tracker.cur_stage(t), text)


def wipe_account(sid: str) -> int:
    """Delete-my-account: everything this person has in Sign and Send."""
    with cm.db() as con:
        row = con.execute("SELECT pid FROM users WHERE sid_hash=?", (cm._hash(sid),)).fetchone() if sid else None
    return service.wipe_account(row["pid"]) if row else 0


def install() -> None:
    h = service.host
    h.site_url = campus_plus.SITE_URL
    h.user, h.subscribed, h.limit, h.projects = user, subscribed, limit, projects
    h.send_email, h.notify = send_email, notify
    h.awaiting, h.signed, h.note = awaiting, signed, note
    h.sender_name = sender_name
    h.client_ip = auth_gate.client_ip


install()
