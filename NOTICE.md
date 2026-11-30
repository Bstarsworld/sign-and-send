# Notice

**Sign and Send** is free software under the GNU Affero General Public License, version 3 (see `LICENSE`).
Copyright (C) 2026 Content 101.

## Libraries it uses (not bundled; installed with pip)

- [pypdfium2](https://github.com/pypdfium2-team/pypdfium2): draws PDF pages as images (BSD-3-Clause / Apache-2.0)
- [pypdf](https://github.com/py-pdf/pypdf): merges the signed entries into the pages (BSD-3-Clause)
- [ReportLab](https://www.reportlab.com/opensource/): lays out the templates and draws the entries (BSD-style)
- [Pillow](https://python-pillow.org/): checks signature images (HPND)
- [FastAPI](https://fastapi.tiangolo.com/) and Pydantic (MIT)

Sign and Send once talked to a self-hosted DocuSeal server for signing. It no longer does, and contains no DocuSeal code.

## Templates

The documents in `library.py` and `library_creators.py` were written for this project. They are not copied from anyone else's
forms. They are not legal advice.
