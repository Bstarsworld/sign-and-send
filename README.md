# Sign and Send

**Send paperwork, collect signatures, keep the signed copy for 30 days.** This is the Sign and Send tab from
[Content 101](https://content101.app), a school for making content. It gives videographers and other creators a library of 35
plain-language documents (releases, client contracts, crew deals, creator and brand deals and more), lets them upload their own
PDF and mark where each person signs and fills in, and sends it out for signature. The signing is built in: there is no outside
signing service.

This folder is the whole Sign and Send tab and nothing else from Content 101. It is released under the
**GNU Affero General Public License v3.0** (see [LICENSE](LICENSE)).

## How signing works

1. The sender picks a template (or uploads a PDF and clicks where each person signs, fills in a date, ticks a box).
2. Each signer gets their own private link by email. They need no account. The link opens one person's part of one document and nothing else.
3. The signer fills in their boxes, draws or types a signature, tick-agrees to sign electronically, and finishes.
4. When the last person signs, everything they entered is **burned into the PDF** and a **certificate page** is added (each signer's
   name, email, time, device address, and a SHA-256 fingerprint of the signed pages). The sender and every signer can download it.
5. 30 days after it is finished (or after it was sent, if it never got signed) the file and every link to it are deleted automatically.

## What is in here

| File | What it does |
|---|---|
| `library.py`, `library_creators.py` | The 35 document templates, written for this project (original text, same license). |
| `pdfgen.py` | Lays each template out as a PDF and works out where the signing boxes go. |
| `signing.py` | The PDF work: draws pages as images, checks uploads and signature images, burns the entries in, adds the certificate page. |
| `service.py` | The steps: send, sign, decline, remind, delete after 30 days. No web framework. |
| `routes.py` | The sender's web addresses (FastAPI) under `/api/sign/`: library, uploads, box placement, sent list, downloads. |
| `public.py` | The signer's side: the page at `/sign/<link>` and its API at `/api/signing/<link>`. Needs no sign-in. |
| `store.py` | Its own small database and file folder (`sign_send/` inside your data folder). |
| `content101.py` | The glue that plugs the tab into Content 101: sign-in, plan check, email, bell, planner. Only useful inside Content 101; shown so the whole tab's source is here. |
| `ui/` | The sender's screen (`sign_send.js/.css`, including the box placer) and the signer's page (`sign_page.js/.css`). |
| `tests/` | Tests. |

## How it behaves

- **Email comes from your app.** The host emails each signer their private link through its own email setup (Content 101 uses the same SMTP settings as its planner reminders).
- **Private by design.** Every lookup on the sender's side uses the signed-in person's id; ids sent by the browser are never trusted. A signer's link is 24 random bytes, rate limited, and never lists anything else.
- **30 days, then gone.** `store.RETENTION_DAYS`. A warning goes out 5 days before a signed copy is deleted. The screen tells people this up front.
- **Simple on purpose.** Typed or drawn signatures, text, date, number and tick boxes, up to 6 signers, PDFs up to 8 MB and 40 pages. There is no identity checking or cryptographic seal; the certificate page and fingerprints are the audit trail.
- **PDF viewing.** Previews and signed copies are served as inline PDFs. The host app must let its own pages frame them (`frame-ancestors 'self'`) and must not apply a blocking Content-Security-Policy to those responses. Content 101's `add_security_headers` does this for `/api/sign/`.
- **Planner link (Content 101 only).** A document can be tied to a planner project. The project's first step becomes "Awaiting signature" and moves on by itself when everyone has signed.

## Using it in another app

`service.host` is a small set of functions you fill in: who is signed in, whether they may use it, how to send email, how to notify
them, the sender's name, the visitor's address, and optional planner hooks. Mount `routes.router` and `public.router` in FastAPI,
let `/sign/` and `/api/signing/` through your sign-in gate (they use the private link instead), serve `/api/sign/ui.js`, and add a
`<section id="view-sign"><div id="sign-root"></div></section>` and a nav link with `id="nav-sign"`.

Settings (environment): `C101_DATA_DIR`. Needs `fastapi`, `reportlab`, `pypdf`, `pypdfium2`, `Pillow`.

## Run the tests

From the folder that contains `sign_and_send`:

```
python -m sign_and_send.tests.test_sign_send
```

## About the templates

The documents are general starting points, **not legal advice**. Laws differ by country and state, and some documents can't be
signed electronically at all. Have a lawyer look at anything with real money or risk before you rely on it.
