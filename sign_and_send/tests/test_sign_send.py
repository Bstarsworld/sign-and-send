"""Run from the folder that contains sign_and_send:  python -m sign_and_send.tests.test_sign_send"""
import json
import os
import sys
import tempfile
import time

import httpx

os.environ["C101_DATA_DIR"] = tempfile.mkdtemp()
from sign_and_send import library, pdfgen, service, store  # noqa: E402
from sign_and_send.docuseal import DocuSeal  # noqa: E402

fails = []


def ok(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def count_docs():
    with store.db() as con:
        return con.execute("SELECT COUNT(*) FROM docs").fetchone()[0]


# ---- the library and the PDF layout
ok("19 documents, unique ids", len({d["id"] for d in library.DOCS}) == len(library.DOCS) >= 19)
for d in library.DOCS:
    pdf, fields = pdfgen.render(d)
    roles = {f["role"] for f in fields}
    boxes = [(a["page"], a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]) for f in fields for a in f["areas"]]
    inside = all(0 <= b[1] < b[3] <= 1 and 0 <= b[2] < b[4] <= 1 for b in boxes)
    overlap = any(a[0] == b[0] and a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4] for i, a in enumerate(boxes) for b in boxes[i + 1:])
    ok(d["id"] + ": PDF, every role has boxes, on the page, no overlaps",
       pdf.startswith(b"%PDF-") and set(d["roles"]) <= roles <= set(d["roles"]) and inside and not overlap
       and any(f["type"] == "signature" for f in fields))
sp, sf = pdfgen.signature_page("My doc", ["Client", "Me"])
ok("signature page for an upload", sp.startswith(b"%PDF-") and {f["role"] for f in sf} == {"Client", "Me"})

# ---- a fake DocuSeal
state = {"submissions": {}, "next": 1, "deleted": [], "emails": [], "notes": [], "bell": []}


def handler(req: httpx.Request) -> httpx.Response:
    p = req.url.path
    if p.startswith("/files/"):
        return httpx.Response(200, content=b"%PDF-1.4 signed")
    if req.headers.get("x-auth-token") != "k":
        return httpx.Response(401)
    if req.method == "POST" and p == "/api/templates/pdf":
        b = json.loads(req.content)
        return httpx.Response(200, json={"id": 7, "documents": b["documents"]})
    if req.method == "POST" and p == "/api/submissions":
        b = json.loads(req.content)
        assert b["send_email"] is False
        sid = state["next"]
        state["next"] += 1
        subs = [{"id": 100 + i, "submission_id": sid, "role": s["role"], "email": s["email"], "slug": "slug%d" % i,
                 "embed_src": "https://sign.test/s/slug%d" % i} for i, s in enumerate(b["submitters"])]
        state["submissions"][sid] = {"id": sid, "status": "pending", "submitters": [{"email": s["email"], "status": "awaiting"} for s in subs]}
        return httpx.Response(200, json=subs)
    if req.method == "GET" and p.startswith("/api/submissions/"):
        return httpx.Response(200, json=state["submissions"][int(p.rsplit("/", 1)[1])])
    if req.method == "DELETE":
        state["deleted"].append(p)
        return httpx.Response(200, json={})
    return httpx.Response(404)


service.ds = DocuSeal("https://sign.test", "k", httpx.Client(transport=httpx.MockTransport(handler)))
service.host.send_email = lambda to, subj, text: state["emails"].append((to, subj, text))
service.host.notify = lambda pid, title, body="", link="", email=False: state["bell"].append(title)
service.host.awaiting = lambda pid, task, title, client: 42
service.host.signed = lambda pid, task, title: state["notes"].append(("signed", task))
service.host.note = lambda pid, task, text: state["notes"].append(("note", task))

me = {"pid": "p1", "name": "Alex", "email": "alex@example.com"}
sam = {"role": "Subject", "name": "Sam", "email": "sam@example.com"}
try:
    service.send(me, {"source": "lib:model-release", "signers": [dict(sam, email="bad"), {"role": "Videographer"}]})
    ok("bad email refused", False)
except service.SendError:
    ok("bad email refused", True)
try:
    service.send(me, {"source": "lib:model-release", "signers": [sam]})
    ok("missing role refused", False)
except service.SendError:
    ok("missing role refused", True)
r = service.send(me, {"source": "lib:model-release", "message": "Thanks!", "task": "new", "signers": [{"role": "Videographer"}, sam]})
ok("stored as pending, 30 days, tied to the planner project", r["status"] == "pending" and r["days_left"] == 30 and r["task_id"] == 42)
ok("client emailed through the host's email, with the link",
   [e[0] for e in state["emails"]] == ["sam@example.com"] and "https://sign.test/s/slug1" in state["emails"][0][2])
ok("sender's own email address is not put in the client's mail", "alex@example.com" not in state["emails"][0][2])
ok("sender gets their own link", any(s["self"] and s["url"] for s in r["signers"]))
ok("nothing changes while unsigned", service.sync() == 0)

for s in state["submissions"][1]["submitters"]:
    s["status"] = "completed"
state["submissions"][1].update(status="completed", documents=[{"name": "d", "url": "https://sign.test/files/signed.pdf"}],
                               audit_log_url="https://sign.test/files/audit.pdf")
ok("sync saves the signed copy", service.sync() == 1)
with store.db() as con:
    row = con.execute("SELECT * FROM docs").fetchone()
ok("signed, file on disk, audit trail saved",
   row["status"] == "signed" and open(row["signed_path"], "rb").read().startswith(b"%PDF") and bool(row["audit_path"]))
ok("planner told, student told", ("signed", 42) in state["notes"] and any(t.startswith("Signed") for t in state["bell"]))
ok("DocuSeal's copy deleted once ours is saved", any("/submissions/" in d for d in state["deleted"]) and any("/templates/" in d for d in state["deleted"]))
ok("30 days start at signing", 29 <= store.row_json(row)["days_left"] <= 30)

# ---- 30 days, then gone
with store.db() as con:
    con.execute("UPDATE docs SET expires=?", (int(time.time()) + 3 * 86400,))
service.sweep()
ok("warned a few days before", any("deleted soon" in t for t in state["bell"]))
with store.db() as con:
    con.execute("UPDATE docs SET expires=?", (int(time.time()) - 1,))
gone = service.sweep()
ok("sweep deletes the row and the files", gone == 1 and count_docs() == 0 and not os.path.exists(row["signed_path"]))

# ---- uploads
store.mine_path("p1", "u1").write_bytes(b"%PDF-1.4 x")
with store.db() as con:
    con.execute("INSERT INTO mine VALUES('u1','p1','Mine',10,1)")
cy = {"role": "Client", "name": "Cy", "email": "cy@example.com"}
r2 = service.send(me, {"source": "mine:u1", "signers": [cy]})
ok("an uploaded PDF sends with a signature page", r2["status"] == "pending")
try:
    service.send({"pid": "other", "name": "", "email": "o@example.com"}, {"source": "mine:u1", "signers": [cy]})
    ok("can't use someone else's upload", False)
except service.SendError:
    ok("can't use someone else's upload", True)
ok("only the owner can delete", service.delete_doc("other", r2["id"]) is False and service.delete_doc("p1", r2["id"]) is True)

# ---- the PDF viewing fix: previews and signed copies must be frameable by our own site, with no blocking policy
sys.path.insert(0, os.getcwd())
try:
    import auth_gate
    from fastapi.responses import Response
    resp = Response(b"%PDF", media_type="application/pdf")
    auth_gate.add_security_headers(resp, "/api/sign/preview/model-release")
    ok("PDF preview: same-origin framing, minimal policy",
       resp.headers["content-security-policy"] == "frame-ancestors 'self'; base-uri 'none'" and resp.headers["x-frame-options"] == "SAMEORIGIN")
except ImportError:
    print("skip  header check (run from the Content 101 folder)")

print("\nFAILED: %s" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)
