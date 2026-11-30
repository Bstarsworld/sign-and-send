"""Run from the folder that contains sign_and_send:  python -m sign_and_send.tests.test_sign_send"""
import base64
import io
import json
import os
import sys
import tempfile
import time

os.environ["C101_DATA_DIR"] = tempfile.mkdtemp()
from PIL import Image, ImageDraw  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from sign_and_send import library, pdfgen, service, signing, store  # noqa: E402

fails = []


def ok(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def raises(fn, exc):
    try:
        fn()
    except exc as e:
        return str(e)
    return None


# ---- the library and the PDF layout
ok("35 documents, unique ids, 5 categories", len({d["id"] for d in library.DOCS}) == len(library.DOCS) >= 35 and len(library.CATEGORIES) == 5)
for d in library.DOCS:
    pdf, fields = pdfgen.render(d)
    roles = {f["role"] for f in fields}
    boxes = [(a["page"], a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]) for f in fields for a in f["areas"]]
    inside = all(0 <= b[1] < b[3] <= 1 and 0 <= b[2] < b[4] <= 1 for b in boxes)
    overlap = any(a[0] == b[0] and a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4] for i, a in enumerate(boxes) for b in boxes[i + 1:])
    ok(d["id"] + ": PDF, every role has boxes, on the page, no overlaps, someone signs",
       pdf.startswith(b"%PDF-") and roles == set(d["roles"]) and inside and not overlap and any(f["type"] == "signature" for f in fields))

# ---- a fake host (what Content 101 supplies)
sent, bell, planner = [], [], []
service.host.site_url = "https://example.test"
service.host.send_email = lambda to, subject, text: sent.append((to, subject, text))
service.host.notify = lambda pid, title, body, link="", email=False: bell.append(title)
service.host.awaiting = lambda pid, task, title, client: 7
service.host.signed = lambda pid, task, title: planner.append(("signed", title))
service.host.note = lambda pid, task, text: planner.append(("note", text))
service.host.sender_name = lambda pid: "Bstar"

me = {"pid": "p1", "name": "Bstar", "email": "bstar@x.com"}
other = {"pid": "p2", "name": "Other", "email": "o@x.com"}


def pen():
    im = Image.new("RGBA", (400, 120), (0, 0, 0, 0))
    ImageDraw.Draw(im).line([(10, 90), (80, 20), (150, 100), (250, 30), (380, 80)], fill=(10, 20, 80, 255), width=5)
    b = io.BytesIO()
    im.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def fill(view, role, text="Pat Example"):
    vals = {}
    for f in view["fields"]:
        if f["role"] == role:
            vals[str(f["i"])] = pen() if f["type"] == "signature" else True if f["type"] == "checkbox" else "Nov 30, 2026" if f["type"] == "date" else text
    return vals


# ---- sending
ok("needs a person besides you", raises(lambda: service.send(me, {"source": "lib:model-release", "signers": [{"role": "Videographer"}]}), service.SendError))
ok("needs a valid email", raises(lambda: service.send(me, {"source": "lib:model-release", "signers": [{"role": "Videographer"}, {"role": "Subject", "name": "Pat", "email": "nope"}]}), service.SendError))
doc = service.send(me, {"source": "lib:model-release", "message": "Hi", "task": "new",
                        "signers": [{"role": "Videographer"}, {"role": "Subject", "name": "Pat Client", "email": "pat@client.com"}]})
ok("sent: pending, 30 days, planner linked", doc["status"] == "pending" and doc["days_left"] == 30 and doc["task_id"] == 7)
ok("owner never gets the fields or values in the list", "fields" not in doc and "vals" not in doc)
urls = {s["role"]: s["url"] for s in doc["signers"]}
ok("each signer has their own private link", len(set(urls.values())) == 2 and all(u.startswith("https://example.test/sign/") and len(u) > 50 for u in urls.values()))
ok("the client's email carries only their own link; the sender's isn't emailed",
   len(sent) == 1 and sent[0][0] == "pat@client.com" and urls["Subject"] in sent[0][2] and urls["Videographer"] not in sent[0][2])
tok = {r: u.rsplit("/", 1)[1] for r, u in urls.items()}

# ---- the signer's page
v = service.public_view(tok["Subject"])
ok("signer sees the title, role, pages and fields", v["state"] == "open" and v["role"] == "Subject" and v["title"] == "Model / Talent Release" and v["pages"] and v["fields"])
ok("a page image is served", service.public_page(tok["Subject"], 0).startswith(b"\x89PNG"))
ok("a made-up link opens nothing", raises(lambda: service.public_view("x" * 32), service.SignError))
ok("no signed copy yet", raises(lambda: service.public_signed(tok["Subject"]), service.SignError))

# ---- checks on signing
vals = fill(v, "Subject")
ok("must agree to sign electronically", raises(lambda: service.submit(tok["Subject"], "Pat Client", vals, False, "1.1.1.1", "UA"), service.SignError))
ok("must type a name", raises(lambda: service.submit(tok["Subject"], "", vals, True, "1.1.1.1", "UA"), service.SignError))
no_sig = {k: ("" if str(x).startswith("data:") else x) for k, x in vals.items()}
ok("must sign", raises(lambda: service.submit(tok["Subject"], "Pat Client", no_sig, True, "1.1.1.1", "UA"), service.SignError))
junk = {k: ("data:image/png;base64,AAAA" if str(x).startswith("data:") else x) for k, x in vals.items()}
ok("a fake signature image is refused", raises(lambda: service.submit(tok["Subject"], "Pat Client", junk, True, "1.1.1.1", "UA"), service.SignError))
ok("a signer can't fill another role's boxes", service.submit(tok["Subject"], "Pat Client", {**vals, **{str(f["i"]): "HACK" for f in v["fields"] if f["role"] == "Videographer"}}, True, "9.9.9.9", "UA Pat")["complete"] is False)
with store.db() as con:
    saved = con.execute("SELECT vals FROM docs").fetchone()[0]
ok("the other party's text never got in", "HACK" not in saved)
ok("can't sign twice", raises(lambda: service.submit(tok["Subject"], "Pat Client", vals, True, "1.1.1.1", "UA"), service.SignError))
ok("waiting state after signing", service.public_view(tok["Subject"])["state"] == "waiting")

# ---- the sender signs their own part last -> finished
v2 = service.public_view(tok["Videographer"])
r = service.submit(tok["Videographer"], "Bstar", fill(v2, "Videographer", "Bstar Media"), True, "2.2.2.2", "UA Me")
ok("last signature finishes it, planner moves on, bell rings", r["complete"] and ("signed", "Model / Talent Release") in planner and any("Signed:" in b for b in bell))
with store.db() as con:
    row = con.execute("SELECT * FROM docs").fetchone()
d = store.row_json(row)
ok("signed: kept 30 days, has a file, original removed", d["status"] == "signed" and d["has_file"] and d["days_left"] == 30 and not (store.doc_dir("p1", row["id"]) / "source.pdf").exists())
final = open(row["signed_path"], "rb").read()
text = "".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(final)).pages)
ok("the entries are burned into the PDF", "Pat Example" in text and "Bstar Media" in text and "Nov 30, 2026" in text)
ok("a certificate page lists both signers, addresses and fingerprints", "Certificate of completion" in text and "Pat Client" in text and "9.9.9.9" in text and "2.2.2.2" in text and "SHA-256" in text)
ok("everyone can download their copy by their link", service.public_signed(tok["Subject"])[1].read_bytes() == final and service.public_view(tok["Subject"])["state"] == "complete")
ok("signing a finished document is refused", raises(lambda: service.submit(tok["Videographer"], "Bstar", fill(v2, "Videographer"), True, "2.2.2.2", "UA"), service.SignError))

# ---- fill in before sending
mr = library.by_id("model-release")
mf = pdfgen.render(mr)[1]
idx = {f["name"]: i for i, f in enumerate(mf)}
ok("the sender is offered text, number and date boxes only", {f["type"] for f in service.source_fields(me, "lib:model-release")} <= {"text", "number", "date"}
   and len(service.source_fields(me, "lib:model-release")) == sum(1 for f in mf if f["type"] in ("text", "number", "date")))
ok("a signature box can't be pre-filled", raises(lambda: service.send(me, {"source": "lib:model-release", "prefill": {str(next(i for i, f in enumerate(mf) if f["type"] == "signature")): "x"},
   "signers": [{"role": "Videographer"}, {"role": "Subject", "name": "Pat", "email": "pat@client.com"}]}), service.SendError))
ok("a box that isn't on the document is refused", raises(lambda: service.send(me, {"source": "lib:model-release", "prefill": {"999": "x"},
   "signers": [{"role": "Videographer"}, {"role": "Subject", "name": "Pat", "email": "pat@client.com"}]}), service.SendError))
pf = service.send(me, {"source": "lib:model-release", "prefill": {str(idx["Subject full name"]): "Pat Prefilled", str(idx["Project name"]): "Summer Reel", str(idx["Videographer / company name"]): "Bstar Media LLC"},
                       "signers": [{"role": "Videographer"}, {"role": "Subject", "name": "Pat", "email": "pat@client.com"}]})
pt = {s["role"]: s["url"].rsplit("/", 1)[1] for s in pf["signers"]}
pv = service.public_view(pt["Subject"])
lk = {f["name"]: f for f in pv["fields"]}
ok("the signer sees the sender's entries already filled in and locked", lk["Subject full name"].get("locked") and lk["Subject full name"]["value"] == "Pat Prefilled" and not lk["Shoot date"].get("locked"))
ok("the signer isn't asked to fill locked boxes", service.submit(pt["Subject"], "Pat", {str(f["i"]): ("HACKED" if f.get("locked") else pen() if f["type"] == "signature" else "Nov 30, 2026" if f["type"] == "date" else "None") for f in pv["fields"] if f["role"] == "Subject"}, True, "5.5.5.5", "UA")["complete"] is False)
pv2 = service.public_view(pt["Videographer"])
ok("the sender's own locked boxes need nothing at signing", all(f.get("locked") for f in pv2["fields"] if f["role"] == "Videographer" and f["type"] == "text"))
service.submit(pt["Videographer"], "Bstar", {str(f["i"]): pen() for f in pv2["fields"] if f["role"] == "Videographer" and f["type"] == "signature"}, True, "6.6.6.6", "UA")
with store.db() as con:
    pp = con.execute("SELECT signed_path FROM docs WHERE id=?", (pf["id"],)).fetchone()[0]
txt = "".join(p.extract_text() or "" for p in PdfReader(pp).pages)
ok("the prefilled text is burned in, and the signer couldn't overwrite it", "Pat Prefilled" in txt and "Summer Reel" in txt and "Bstar Media LLC" in txt and "HACKED" not in txt)

# ---- decline
doc2 = service.send(me, {"source": "lib:nda", "signers": [{"role": "Videographer"}, {"role": "Client", "name": "Cy", "email": "cy@client.com"}]})
t2 = doc2["signers"][1]["url"].rsplit("/", 1)[1]
service.decline(t2, "Not for me")
ok("decline stops the document and tells the owner", service.public_view(t2)["state"] == "declined" and any("Declined" in b for b in bell))

# ---- someone else's document
ok("another account can't delete it", service.delete_doc(other["pid"], row["id"]) is False)

# ---- 30 days, then gone (files and links too)
with store.db() as con:
    con.execute("UPDATE docs SET expires=?", (int(time.time()) - 5,))
ok("sweep deletes them all after 30 days", service.sweep() >= 2)
ok("files and links are gone", not os.path.exists(row["signed_path"]) and raises(lambda: service.public_view(tok["Subject"]), service.SignError))

# ---- the person's own upload: a PDF with the boxes placed on it
raw = pdfgen.render(library.by_id("nda"))[0]
ok("an uploaded PDF is checked", signing.check_pdf(raw) == 1 and raises(lambda: signing.check_pdf(b"hello"), signing.PdfError) and raises(lambda: signing.check_pdf(b"%PDF-1.4 junk"), signing.PdfError))
fields = [{"name": "Client signature", "type": "signature", "role": "Client", "required": True, "areas": [{"x": .1, "y": .8, "w": .3, "h": .05, "page": 1}]},
          {"name": "My signature", "type": "signature", "role": "Videographer", "required": True, "areas": [{"x": .5, "y": .8, "w": .3, "h": .05, "page": 1}]},
          {"name": "Client email", "type": "text", "role": "Client", "required": True, "areas": [{"x": .1, "y": .7, "w": .3, "h": .02, "page": 1}]}]
with store.db() as con:
    con.execute("INSERT INTO mine(id,pid,title,bytes,created,pages,fields,roles) VALUES('m1','p1','My contract',?,?,1,?,?)", (len(raw), int(time.time()), json.dumps(fields), json.dumps(["Videographer", "Client"])))
store.mine_path("p1", "m1").write_bytes(raw)
ok("can't send someone else's upload", raises(lambda: service.send(other, {"source": "mine:m1", "signers": [{"role": "Videographer"}, {"role": "Client", "name": "C", "email": "c@x.com"}]}), service.SendError))
d3 = service.send(me, {"source": "mine:m1", "signers": [{"role": "Videographer"}, {"role": "Client", "name": "Dee", "email": "dee@client.com"}]})
t3 = {s["role"]: s["url"].rsplit("/", 1)[1] for s in d3["signers"]}
service.submit(t3["Client"], "Dee", {"0": pen(), "2": "dee@client.com"}, True, "3.3.3.3", "UA")
service.submit(t3["Videographer"], "Bstar", {"1": pen()}, True, "4.4.4.4", "UA")
with store.db() as con:
    p3 = con.execute("SELECT signed_path FROM docs WHERE id=?", (d3["id"],)).fetchone()[0]
ok("an upload is signed and filled the same way", "dee@client.com" in "".join(p.extract_text() or "" for p in PdfReader(p3).pages))

# ---- delete my account wipes it all
n_before = service.send(me, {"source": "lib:nda", "signers": [{"role": "Videographer"}, {"role": "Client", "name": "Cy", "email": "cy@client.com"}]})
keep = service.send(other, {"source": "lib:nda", "signers": [{"role": "Videographer"}, {"role": "Client", "name": "Cy", "email": "cy@client.com"}]})
ok("delete-my-account removes that person's documents, uploads and files", service.wipe_account("p1") >= 1
   and not (store.root() / "mine" / "p1").exists() and not (store.root() / "files" / "p1").exists())
with store.db() as con:
    left = [r["pid"] for r in con.execute("SELECT pid FROM docs")]
    mine_left = con.execute("SELECT COUNT(*) FROM mine WHERE pid='p1'").fetchone()[0]
    links = con.execute("SELECT COUNT(*) FROM links WHERE doc_id=?", (n_before["id"],)).fetchone()[0]
ok("and their links, and nobody else's", left == ["p2"] and mine_left == 0 and links == 0)

print("\nALL PASSED" if not fails else "\nFAILED: %d" % len(fails))
sys.exit(1 if fails else 0)
