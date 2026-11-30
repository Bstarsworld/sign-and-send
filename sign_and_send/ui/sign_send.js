/* Sign and Send (the tab). Part of the open-source sign_and_send folder, AGPL-3.0. See LICENSE.
   Talks only to /api/sign/*. The signer's own page is sign_page.js. Everything a person types is put on the page as text, never as HTML. */
(function () {
  "use strict";
  const root = document.getElementById("sign-root"), nav = document.getElementById("nav-sign");
  if (!root || !nav) return;
  try { const l = document.createElement("link"); l.rel = "stylesheet"; l.href = "/api/sign/ui.css"; document.head.append(l); } catch (e) { /* the tab still works */ }

  const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  // Content 101 gives every page a short-lived token that must ride along with requests (it stops other sites acting for you).
  const tok = async () => { try { if (window.Studio) { await window.Studio.ready; return window.Studio.token || ""; } } catch (e) { /* no token: the server will say so */ } return ""; };
  const withTok = async (u) => u + (u.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(await tok());   // for links and the PDF frame, which can't send headers
  const api = async (u, o) => {
    o = Object.assign({}, o); o.headers = Object.assign({ "x-studio-token": await tok() }, o.headers || {});
    const r = await fetch(u, o), d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((typeof d.detail === "string" && d.detail) || "Something went wrong. Please try again.");
    return d;
  };
  const post = (u, b) => api(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) });
  const SELF = ["Videographer", "Me"];
  let lib = null, docs = null, cat = "all", tab = "send";

  const retention = (days) => {
    const b = el("div", "sg-keep"); b.setAttribute("role", "note");
    b.append(el("b", "", `Signed documents are kept for ${days} days.`),
      el("span", "", " After that they are deleted automatically, including anything still waiting for a signature. Download your signed copies and keep your own records."));
    return b;
  };

  async function boot() {
    let st; try { st = await api("/api/sign/status"); } catch (e) { return; }
    if (!st.ready) return;                       // not switched on yet: the tab stays hidden
    nav.hidden = false;
    const on = () => { if (location.hash.slice(1).split(":")[0] === "sign") show(st); };
    window.addEventListener("hashchange", on); on();
  }

  async function show(st) {
    root.textContent = "";
    if (!st.subscribed) {
      const c = el("div", "sg-card"); c.append(el("h3", "", "Sign and Send comes with your subscription"),
        el("p", "", "Send contracts and releases, collect signatures and keep the signed copies, for free as part of your monthly plan."));
      const a = el("a", "btn-primary small", "Choose a plan"); a.href = "/choose-plan"; c.append(a); root.append(c); return;
    }
    root.append(retention(st.retention_days));
    const tabs = el("div", "sg-tabs"); tabs.setAttribute("role", "tablist");
    [["send", "Send a document"], ["sent", "Sent and signed"]].forEach(([k, label]) => {
      const b = el("button", "sg-tab" + (tab === k ? " on" : ""), label); b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", tab === k);
      b.onclick = () => { tab = k; show(st); }; tabs.append(b);
    });
    root.append(tabs);
    const body = el("div", "sg-body"); root.append(body);
    try {
      if (tab === "send") { lib = await api("/api/sign/library"); sendTab(body); }
      else { docs = await api("/api/sign/docs"); sentTab(body); }
    } catch (e) { body.append(el("p", "ac-err", e.message)); }
  }

  // ---------------------------------------------------------------- viewer (same-origin PDF in a frame)
  async function viewer(url, title) {
    url = await withTok(url);
    const back = el("div", "sg-back"), box = el("div", "sg-modal sg-wide");
    const head = el("div", "sg-mh"); head.append(el("b", "", title));
    const x = el("button", "sg-x", "Close"); x.type = "button"; x.onclick = () => back.remove(); head.append(x);
    const f = document.createElement("iframe"); f.className = "pdf-frame"; f.src = url; f.title = title;
    box.append(head, f); back.append(box); back.onclick = (e) => { if (e.target === back) back.remove(); }; document.body.append(back);
  }

  // ---------------------------------------------------------------- send tab
  function sendTab(body) {
    const chips = el("div", "sg-chips");
    [{ id: "all", name: "All" }, ...lib.categories, { id: "mine", name: "My documents" }].forEach((c) => {
      const b = el("button", "ex-chip" + (cat === c.id ? " on" : ""), c.name); b.type = "button"; b.onclick = () => { cat = c.id; body.textContent = ""; sendTab(body); }; chips.append(b);
    });
    body.append(chips);
    const grid = el("div", "sg-grid");
    if (cat === "mine" || cat === "all") grid.append(uploadCard());
    if (cat === "mine") lib.mine.forEach((m) => grid.append(mineCard(m)));
    else lib.docs.filter((d) => cat === "all" || d.category === cat).forEach((d) => grid.append(docCard(d)));
    body.append(grid);
    if (cat === "all") lib.mine.forEach((m) => grid.append(mineCard(m)));
    body.append(el("p", "note sg-legal", "The templates are general starting points, not legal advice. Laws differ by place, so ask a lawyer about anything with real money or risk."));
  }

  function docCard(d) {
    const c = el("article", "sg-card"); c.append(el("h3", "", d.title), el("p", "", d.blurb));
    const m = el("div", "ex-meta"); d.roles.forEach((r) => m.append(el("span", "ex-chip on", r))); c.append(m);
    const row = el("div", "sg-row");
    const p = el("button", "btn-ghost small", "Read it"); p.type = "button"; p.onclick = () => viewer(`/api/sign/preview/${encodeURIComponent(d.id)}`, d.title);
    const u = el("button", "btn-primary small", "Use this"); u.type = "button"; u.onclick = () => sendForm({ source: "lib:" + d.id, title: d.title, roles: d.roles });
    row.append(p, u); c.append(row); return c;
  }

  const reload = () => show({ ready: true, subscribed: true, retention_days: lib ? lib.retention_days : 30 });
  const reloadLib = async () => { try { lib = await api("/api/sign/library"); } catch (e) { /* the list refreshes next time */ } reload(); };

  function mineCard(m) {
    const c = el("article", "sg-card"); c.append(el("h3", "", m.title));
    c.append(el("p", "", m.placed ? "Your own document, ready to send. You can still move the signing boxes." : "Your own document. Pick where each person signs and fills in, then send it."));
    const row = el("div", "sg-row");
    const d = el("button", "btn-ghost small", "Delete"); d.type = "button";
    d.onclick = async () => { if (!confirm("Delete this saved document?")) return; await api("/api/sign/mine/" + encodeURIComponent(m.id), { method: "DELETE" }); reload(); };
    const e = el("button", m.placed ? "btn-ghost small" : "btn-primary small", m.placed ? "Edit boxes" : "Place the boxes"); e.type = "button"; e.onclick = () => placer(m);
    row.append(d, e);
    if (m.placed) { const u = el("button", "btn-primary small", "Use this"); u.type = "button"; u.onclick = () => sendForm({ source: "mine:" + m.id, title: m.title, roles: JSON.parse(m.roles || "[]") }); row.append(u); }
    c.append(row); return c;
  }

  function uploadCard() {
    const c = el("article", "sg-card sg-up"); c.append(el("h3", "", "Use your own document"), el("p", "", "Upload a PDF (up to 8 MB), then click where each person signs and fills in. It's saved here until you delete it."));
    const inp = document.createElement("input"); inp.type = "file"; inp.accept = "application/pdf,.pdf"; inp.hidden = true;
    const b = el("button", "btn-primary small", "Upload a PDF"); b.type = "button"; b.onclick = () => inp.click();
    const s = el("p", "ex-status"); s.setAttribute("role", "status");
    inp.onchange = () => {
      const f = inp.files[0]; if (!f) return;
      if (f.size > 8_000_000) { s.textContent = "That PDF is over 8 MB."; s.className = "ex-status bad"; return; }
      const r = new FileReader(); b.disabled = true; s.className = "ex-status"; s.textContent = "Uploading…";
      r.onload = async () => {
        try { const t = f.name.replace(/\.pdf$/i, "").slice(0, 100); const up = await post("/api/sign/mine", { title: t, data: String(r.result).split(",")[1] }); placer({ id: up.id, title: t }); }
        catch (e) { s.textContent = e.message; s.className = "ex-status bad"; b.disabled = false; }
      };
      r.readAsDataURL(f);
    };
    c.append(inp, b, s); return c;
  }

  // ---------------------------------------------------------------- place the boxes on your own document
  const KIND = [["signature", "Signature"], ["text", "Text"], ["date", "Date"], ["checkbox", "Checkbox"], ["number", "Number"]];
  const COLORS = ["#2a6df4", "#e2862c", "#2fa36b", "#b04ad9", "#d6455d", "#18a3b8"];
  const SIZE = { signature: [0.28, 0.05], text: [0.25, 0.022], date: [0.16, 0.022], number: [0.12, 0.022], checkbox: [0.022, 0.022] };

  async function placer(m) {
    let meta; try { meta = await api("/api/sign/mine/" + encodeURIComponent(m.id)); } catch (e) { alert(e.message); return; }
    const roles = meta.roles.length ? meta.roles.slice() : ["Videographer", "Client"];
    const boxes = meta.fields.map((f) => ({ name: f.name, type: f.type, role: f.role, required: f.required, page: f.areas[0].page, x: f.areas[0].x, y: f.areas[0].y, w: f.areas[0].w, h: f.areas[0].h }));
    let role = roles.includes("Client") ? "Client" : roles[0], tool = "signature", sel = null;
    const back = el("div", "sg-back sg-pl"), box = el("div", "sg-pl-box");
    const head = el("div", "sg-mh"); head.append(el("b", "", "Place the boxes: " + m.title));
    const x = el("button", "sg-x", "Close without saving"); x.type = "button"; x.onclick = () => { back.remove(); reloadLib(); }; head.append(x);
    const help = el("p", "note", "1) Pick who signs. 2) Pick a box type. 3) Click on the page where it goes. Drag a box to move it, pull the corner dot to resize. Every signer needs a signature box.");
    const bar = el("div", "sg-pl-bar"), roleRow = el("div", "sg-pl-row"), toolRow = el("div", "sg-pl-row"), selRow = el("div", "sg-pl-row");
    bar.append(roleRow, toolRow, selRow);
    const pagesBox = el("div", "sg-pl-pages"), status = el("p", "ex-status"); status.setAttribute("role", "status");
    const save = el("button", "btn-primary", "Save and continue"); save.type = "button";
    box.append(head, help, bar, pagesBox, status, save); back.append(box); document.body.append(back);
    const col = (r) => COLORS[Math.max(0, roles.indexOf(r)) % COLORS.length];
    const layers = [];

    function drawBar() {
      roleRow.textContent = ""; roleRow.append(el("span", "sg-pl-l", "Who signs:"));
      roles.forEach((r) => { const b = el("button", "sg-pl-chip" + (r === role ? " on" : ""), r === "Videographer" ? "Videographer (you)" : r); b.type = "button"; b.style.setProperty("--c", col(r)); b.onclick = () => { role = r; drawBar(); }; roleRow.append(b); });
      if (roles.length < 6) { const add = el("button", "sg-pl-chip add", "+ Add signer"); add.type = "button"; add.onclick = () => { const n = (prompt("Name this signer (for example Client, Talent, Owner)") || "").trim().slice(0, 40); if (n && !roles.includes(n)) { roles.push(n); role = n; drawBar(); } }; roleRow.append(add); }
      toolRow.textContent = ""; toolRow.append(el("span", "sg-pl-l", "Box type:"));
      KIND.forEach(([k, label]) => { const b = el("button", "sg-pl-chip" + (tool === k ? " on" : ""), label); b.type = "button"; b.onclick = () => { tool = k; drawBar(); }; toolRow.append(b); });
      selRow.textContent = "";
      if (sel) {
        const lab = document.createElement("input"); lab.value = sel.name; lab.maxLength = 60; lab.setAttribute("aria-label", "What this box is for (the signer sees this)"); lab.oninput = () => { sel.name = lab.value; draw(true); };
        const req = document.createElement("input"); req.type = "checkbox"; req.checked = sel.required; req.disabled = sel.type === "checkbox"; req.onchange = () => { sel.required = req.checked; };
        const rs = document.createElement("select"); roles.forEach((r) => rs.append(new Option(r, r, false, r === sel.role))); rs.onchange = () => { sel.role = rs.value; draw(); };
        const del = el("button", "btn-ghost small", "Delete this box"); del.type = "button"; del.onclick = () => { boxes.splice(boxes.indexOf(sel), 1); sel = null; draw(); };
        const rl = el("label", "sg-check"); rl.append(req, el("span", "", " Required"));
        selRow.append(el("span", "sg-pl-l", "Selected:"), lab, rs, rl, del);
      } else selRow.append(el("span", "sg-pl-l sg-faint", "Click a box to rename it or change who it belongs to."));
    }

    function draw(keepBar) {
      layers.forEach((l, i) => { l.textContent = ""; boxes.filter((b) => b.page === i + 1).forEach((b) => l.append(node(b, l))); });
      if (!keepBar) drawBar();
    }

    function node(b, layer) {
      const n = el("div", "sg-bx" + (b === sel ? " sel" : "")); n.style.setProperty("--c", col(b.role));
      n.style.left = b.x * 100 + "%"; n.style.top = b.y * 100 + "%"; n.style.width = b.w * 100 + "%"; n.style.height = b.h * 100 + "%";
      n.append(el("span", "", (b.type === "signature" ? "✍ " : "") + (b.type === "checkbox" ? "" : b.name)));
      n.onpointerdown = (e) => {
        if (e.target.classList.contains("sg-h2")) return;
        e.stopPropagation(); e.preventDefault(); sel = b; n.setPointerCapture(e.pointerId);
        const r = layer.getBoundingClientRect(), sx = e.clientX, sy = e.clientY, ox = b.x, oy = b.y;
        n.onpointermove = (ev) => { b.x = Math.min(1 - b.w, Math.max(0, ox + (ev.clientX - sx) / r.width)); b.y = Math.min(1 - b.h, Math.max(0, oy + (ev.clientY - sy) / r.height)); n.style.left = b.x * 100 + "%"; n.style.top = b.y * 100 + "%"; };
        n.onpointerup = () => { n.onpointermove = n.onpointerup = null; draw(); };
      };
      const h = el("i", "sg-h2"); h.onpointerdown = (e) => {
        e.stopPropagation(); e.preventDefault(); sel = b; h.setPointerCapture(e.pointerId);
        const r = layer.getBoundingClientRect(), sx = e.clientX, sy = e.clientY, ow = b.w, oh = b.h;
        h.onpointermove = (ev) => { b.w = Math.min(1 - b.x, Math.max(0.012, ow + (ev.clientX - sx) / r.width)); b.h = Math.min(1 - b.y, Math.max(0.012, oh + (ev.clientY - sy) / r.height)); n.style.width = b.w * 100 + "%"; n.style.height = b.h * 100 + "%"; };
        h.onpointerup = () => { h.onpointermove = h.onpointerup = null; draw(); };
      };
      n.append(h); return n;
    }

    meta.pages.forEach((pg, i) => {
      const wrap = el("div", "sg-pg"); wrap.style.aspectRatio = `${pg.w} / ${pg.h}`;
      const img = document.createElement("img"); img.alt = "Page " + (i + 1); img.loading = i < 2 ? "eager" : "lazy"; img.draggable = false;
      withTok(`/api/sign/mine/${encodeURIComponent(m.id)}/page/${i}.png`).then((u) => { img.src = u; });
      const layer = el("div", "sg-layer"); layers[i] = layer;
      layer.onpointerdown = (e) => {
        if (e.target !== layer) return;
        const r = layer.getBoundingClientRect(); const w = SIZE[tool][0]; const h = tool === "checkbox" ? w * pg.w / pg.h : SIZE[tool][1];
        const who = role === "Videographer" ? "My" : role;
        const nb = { name: `${who} ${tool}`, type: tool, role, required: tool !== "checkbox", page: i + 1, w, h,
          x: Math.min(1 - w, Math.max(0, (e.clientX - r.left) / r.width - w / 2)), y: Math.min(1 - h, Math.max(0, (e.clientY - r.top) / r.height - h / 2)) };
        boxes.push(nb); sel = nb; draw();
      };
      wrap.append(img, layer); pagesBox.append(wrap, el("p", "sg-pl-n", `Page ${i + 1} of ${meta.pages.length}`));
    });
    draw();

    save.onclick = async () => {
      status.className = "ex-status"; status.textContent = "Saving…"; save.disabled = true;
      const used = roles.filter((r) => boxes.some((b) => b.role === r));
      try {
        await api("/api/sign/mine/" + encodeURIComponent(m.id) + "/fields", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ roles: used, fields: boxes.filter((b) => used.includes(b.role)) }) });
        back.remove(); await reloadLib(); sendForm({ source: "mine:" + m.id, title: m.title, roles: used });
      } catch (e) { status.textContent = e.message; status.classList.add("bad"); save.disabled = false; }
    };
  }

  // ---------------------------------------------------------------- the send form
  async function sendForm(doc) {
    let projects = []; try { projects = (await api("/api/sign/docs")).projects || []; } catch (e) { /* the link to a project is optional */ }
    const back = el("div", "sg-back"), box = el("form", "sg-modal"); box.noValidate = true;
    const head = el("div", "sg-mh"); head.append(el("b", "", "Send for signature"));
    const x = el("button", "sg-x", "Close"); x.type = "button"; x.onclick = () => back.remove(); head.append(x); box.append(head);
    const fld = (label, input) => { const f = el("label", "sg-fld"); f.append(el("span", "", label), input); return f; };
    const title = el("input"); title.value = doc.title; title.maxLength = 100; box.append(fld("Document name", title));
    const rows = [];
    const roles = doc.roles;
    box.append(el("h4", "sg-h", "Who signs?"));
    roles.forEach((role) => {
      if (SELF.includes(role)) { box.append(el("p", "sg-self", `${role}: you. You'll get your own link to sign your part.`)); rows.push({ role }); return; }
      const g = el("div", "sg-two"), n = el("input"), m = el("input"); n.placeholder = "Full name"; m.placeholder = "Email"; m.type = "email"; n.maxLength = 80;
      g.append(fld(role + " name", n), fld(role + " email", m)); box.append(g); rows.push({ role, n, m });
    });
    // fill in before sending: the client's name, company, project, fee... (text, number and date boxes, any signer's)
    const pre = []; const preBox = el("div", "sg-pre");
    box.append(preBox);
    api("/api/sign/fields?source=" + encodeURIComponent(doc.source)).then((r) => {
      if (!r.fields.length) return;
      preBox.append(el("h4", "sg-h", "Fill in before sending (optional)"), el("p", "note", "Type anything that is already known, like the client's name, company, project or fee. It's filled in and locked on the document before they open it. Leave a box empty and its signer fills it in."));
      const by = {}; r.fields.forEach((f) => { (by[f.role] = by[f.role] || []).push(f); });
      Object.keys(by).forEach((role) => {
        preBox.append(el("p", "sg-pre-role", role === "Videographer" ? "Your boxes" : role + "'s boxes"));
        const g = el("div", "sg-two sg-pre-grid");
        by[role].forEach((f) => { const i = document.createElement("input"); i.maxLength = 200; i.placeholder = f.name; i.setAttribute("aria-label", f.name); if (f.type === "date") i.type = "date"; else if (f.type === "number") i.inputMode = "decimal";
          pre.push({ f, i }); g.append(fld(f.name, i)); });
        preBox.append(g);
      });
    }).catch(() => { /* the step is optional: the form still works without it */ });
    const note = el("textarea"); note.rows = 3; note.maxLength = 500; note.placeholder = "Optional note in the email"; box.append(fld("Message", note));
    const proj = el("select"); proj.append(new Option("Don't link to the planner", ""), new Option("Create a new planner project for this", "new"));
    projects.forEach((p) => proj.append(new Option(`${p.title}${p.client ? " · " + p.client : ""}`, p.id)));
    box.append(fld("Planner", proj), el("p", "note", "When linked, the project starts at “Awaiting signature”. Your client sees that as the first step on their shared link, and it moves on when everyone has signed."));
    const status = el("p", "ex-status"); status.setAttribute("role", "status");
    const go = el("button", "btn-primary", "Send it"); go.type = "submit"; box.append(status, go);
    box.onsubmit = async (e) => {
      e.preventDefault(); go.disabled = true; status.className = "ex-status"; status.textContent = "Sending…";
      const signers = rows.map((r) => r.n ? { role: r.role, name: r.n.value, email: r.m.value } : { role: r.role });
      try {
        const prefill = {};
        pre.forEach(({ f, i }) => { const v = i.value.trim(); if (v) prefill[String(f.i)] = f.type === "date" ? new Date(v + "T00:00:00").toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" }) : v; });
        await post("/api/sign/send", { source: doc.source, title: title.value, message: note.value, signers, task: proj.value || null, prefill });
        back.remove(); tab = "sent"; reload();
      } catch (err) { status.textContent = err.message; status.classList.add("bad"); go.disabled = false; }
    };
    back.append(box); back.onclick = (e) => { if (e.target === back) back.remove(); }; document.body.append(back);
    title.focus();
  }

  // ---------------------------------------------------------------- sent tab
  const LABEL = { pending: "Awaiting signatures", signed: "Signed", declined: "Declined" };
  function sentTab(body) {
    if (!docs.docs.length) { body.append(el("p", "note", "Nothing sent yet. Pick a document on the Send tab.")); return; }
    docs.docs.forEach((d) => body.append(row(d)));
  }

  function row(d) {
    const c = el("article", "sg-doc " + d.status), top = el("div", "sg-top");
    top.append(el("h3", "", d.title), el("span", "sg-chip " + d.status, LABEL[d.status] || d.status)); c.append(top);
    const who = el("ul", "sg-who");
    d.signers.forEach((s) => {
      const li = el("li", s.status || "pending"); li.append(el("b", "", s.name), el("span", "", ` · ${s.role}${s.self ? " (you)" : ""} · ${s.status === "signed" ? "signed" : s.status === "declined" ? "declined" : "waiting"}`));
      if (s.status !== "signed" && s.status !== "declined" && s.url && d.status === "pending") {
        const b = el("button", "sg-link", s.self ? "Sign your part" : "Copy link"); b.type = "button";
        b.onclick = async () => { if (s.self) { window.open(s.url, "_blank", "noopener"); return; } try { await navigator.clipboard.writeText(s.url); b.textContent = "Copied"; } catch (e) { prompt("Copy this link", s.url); } };
        li.append(b);
      }
      who.append(li);
    });
    c.append(who);
    const keep = el("p", "sg-days" + (d.days_left <= 5 ? " warn" : ""), d.status === "signed" ? `Kept for ${d.days_left} more day${d.days_left === 1 ? "" : "s"}, then deleted automatically.` : `Deleted automatically in ${d.days_left} day${d.days_left === 1 ? "" : "s"} if not finished.`);
    c.append(keep);
    const act = el("div", "sg-row"), btn = (t, f, cls) => { const b = el("button", cls || "btn-ghost small", t); b.type = "button"; b.onclick = f; act.append(b); return b; };
    if (d.has_file) {
      btn("View", () => viewer(`/api/sign/docs/${encodeURIComponent(d.id)}/file?view=1`, d.title));
      const a = el("a", "btn-primary small", "Download signed PDF");
      withTok(`/api/sign/docs/${encodeURIComponent(d.id)}/file`).then((u) => { a.href = u; });
      act.append(a);
    }
    if (d.status === "pending") btn("Send a reminder", async function () { try { const r = await post(`/api/sign/docs/${encodeURIComponent(d.id)}/remind`); this.textContent = r.sent ? "Reminder sent" : "Nobody to remind"; } catch (e) { alert(e.message); } });
    if (d.task_id) { const p = el("a", "btn-ghost small", "Open project"); p.href = "#planner:" + d.task_id; act.append(p); }
    btn("Delete", async () => { if (confirm("Delete this document now? A deleted document can't be brought back.")) { await api("/api/sign/docs/" + encodeURIComponent(d.id), { method: "DELETE" }); reload(); } });
    c.append(act); return c;
  }

  boot();
})();
