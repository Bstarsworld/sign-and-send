# Sign and Send

**Send paperwork, collect signatures, keep the signed copy for 30 days.** This is the Sign and Send tab from
[Content 101](https://content101.app), a school for making content. It gives videographers and other creators a library of
plain-language documents (model release, location release, client contract, crew deal memo and more), lets them upload their
own PDFs, and sends everything out for signature. Signing is powered by [DocuSeal](https://github.com/docusealco/docuseal).

This folder is the whole Sign and Send tab and nothing else from Content 101. It is released under the
**GNU Affero General Public License v3.0** (see [LICENSE](LICENSE)).

## What is in here (inside `sign_and_send/`)

| File | What it does |
|---|---|
| `library.py` | The 19 document templates, written for this project (original text, same license). |
| `pdfgen.py` | Lays each document out as a PDF and works out where the signing boxes go. Also makes the signature page added to a person's own upload. |
| `docuseal.py` | A small client for DocuSeal's REST API. |
| `service.py` | The steps: send, check for signatures, save the signed copy, send reminders, delete after 30 days. |
| `store.py` | Its own small database and file folder (`sign_send/` inside your data folder). |
| `content101.py` | The glue that plugs the tab into Content 101: sign-in, plan check, email, bell, planner. Only useful inside Content 101; shown so the whole tab's source is here. |
| `routes.py` | The web addresses (FastAPI) under `/api/sign/`, including the tab's script and styles. |
| `ui/` | The tab's screen: `sign_send.js` and `sign_send.css`. |
| `tests/` | Tests with a pretend DocuSeal. |

## How it behaves

- **Email comes from your app, not from DocuSeal.** DocuSeal is told not to send mail. The host app emails each signer their
  private signing link through its own email setup (Content 101 uses the same SMTP settings as its planner reminders).
- **30 days, then gone.** When everyone has signed, the signed PDF and its audit trail are saved on the machine that runs the
  app. They are deleted automatically 30 days later, and so is anything still unsigned after 30 days. A warning goes out
  5 days before. The screen tells people this up front. See `store.RETENTION_DAYS`.
- **DocuSeal keeps nothing.** Once the signed copy is saved locally, the submission and template are deleted from DocuSeal.
- **Each person only sees their own documents.** Every lookup uses the signed-in person's id; ids sent by the browser are never trusted.
- **PDF viewing.** Previews and signed copies are served as inline PDFs. The host app must let its own pages frame them
  (`frame-ancestors 'self'`) and must not apply a blocking Content-Security-Policy to those responses, or the browser's PDF viewer draws nothing.
  Content 101's `add_security_headers` does this for `/api/sign/`.
- **Planner link (Content 101 only).** A document can be tied to a planner project. The project's first step becomes
  "Awaiting signature" (the client's shared link shows it as the first square) and it moves on by itself when everyone has signed.
  That glue is `content101.py` in this folder (it imports Content 101's own modules, so it only runs inside Content 101); the `Host` class in `service.py` lists everything the tab needs from the app around it.

## Using it in another app

`service.host` is a small set of functions you fill in: who is signed in, whether they may use it, how to send email, how to
notify them, and optional planner hooks. Mount `routes.router` in FastAPI, serve `/api/sign/ui.js`, and add a
`<section id="view-sign"><div id="sign-root"></div></section>` and a nav link with `id="nav-sign"`.

Settings (environment): `C101_DOCUSEAL_URL`, `C101_DOCUSEAL_KEY`, `C101_DATA_DIR`. Needs `reportlab`, `httpx`, `fastapi`.
To run DocuSeal itself see [DEPLOY.md](DEPLOY.md).

## Run the tests

From the folder that contains `sign_and_send`:

```
python -m sign_and_send.tests.test_sign_send
```

## About the templates

The documents are general starting points, **not legal advice**. Laws differ by country and state, and some documents can't be
signed electronically at all. Have a lawyer look at anything with real money or risk before you rely on it.

## DocuSeal and this project

Sign and Send does not copy, modify or bundle DocuSeal's code. It talks to a DocuSeal server you run, over its REST API, and uses
only features DocuSeal offers in its free open-source edition. DocuSeal's signing page keeps its own attribution, as its license
requires. If you want to remove DocuSeal's branding or embed its forms and builder in your own pages, DocuSeal sells a Pro
license for that; see [NOTICE.md](NOTICE.md).
