/* Sign and Send (the tab). Part of the open-source sign_and_send folder, AGPL-3.0. See LICENSE.
   Talks only to /api/sign/*. Everything a person types is put on the page as text, never as HTML. */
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
      else { docs = await api("/api/sign/docs?refresh=1"); sentTab(body); }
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

  function mineCard(m) {
    const c = el("article", "sg-card"); c.append(el("h3", "", m.title), el("p", "", "Your own document. A signature page is added at the end for everyone to sign."));
    const row = el("div", "sg-row");
    const d = el("button", "btn-ghost small", "Delete"); d.type = "button";
    d.onclick = async () => { if (!confirm("Delete this saved document?")) return; await api("/api/sign/mine/" + encodeURIComponent(m.id), { method: "DELETE" }); show({ ready: true, subscribed: true, retention_days: lib.retention_days }); };
    const u = el("button", "btn-primary small", "Use this"); u.type = "button"; u.onclick = () => sendForm({ source: "mine:" + m.id, title: m.title, roles: null });
    row.append(d, u); c.append(row); return c;
  }

  function uploadCard() {
    const c = el("article", "sg-card sg-up"); c.append(el("h3", "", "Use your own document"), el("p", "", "Upload a PDF (up to 8 MB). We add a signature page at the end. Your upload is saved here until you delete it."));
    const inp = document.createElement("input"); inp.type = "file"; inp.accept = "application/pdf,.pdf"; inp.hidden = true;
    const b = el("button", "btn-primary small", "Upload a PDF"); b.type = "button"; b.onclick = () => inp.click();
    const s = el("p", "ex-status"); s.setAttribute("role", "status");
    inp.onchange = () => {
      const f = inp.files[0]; if (!f) return;
      if (f.size > 8_000_000) { s.textContent = "That PDF is over 8 MB."; s.className = "ex-status bad"; return; }
      const r = new FileReader(); b.disabled = true; s.className = "ex-status"; s.textContent = "Uploading…";
      r.onload = async () => {
        try { await post("/api/sign/mine", { title: f.name.replace(/\.pdf$/i, "").slice(0, 100), data: String(r.result).split(",")[1] }); show({ ready: true, subscribed: true, retention_days: lib.retention_days }); }
        catch (e) { s.textContent = e.message; s.className = "ex-status bad"; b.disabled = false; }
      };
      r.readAsDataURL(f);
    };
    c.append(inp, b, s); return c;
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
    const roles = doc.roles || ["Client"];
    box.append(el("h4", "sg-h", "Who signs?"));
    roles.forEach((role) => {
      if (SELF.includes(role)) { box.append(el("p", "sg-self", `${role}: you. You'll get your own link to sign your part.`)); rows.push({ role }); return; }
      const g = el("div", "sg-two"), n = el("input"), m = el("input"); n.placeholder = "Full name"; m.placeholder = "Email"; m.type = "email"; n.maxLength = 80;
      g.append(fld(role + " name", n), fld(role + " email", m)); box.append(g); rows.push({ role, n, m });
    });
    if (!doc.roles) {                             // an upload: choose how many people sign
      const add = el("button", "btn-ghost small", "Add another signer"); add.type = "button";
      const more = () => { const g = el("div", "sg-two"), n = el("input"), m = el("input"), r = el("input"); n.placeholder = "Full name"; m.placeholder = "Email"; m.type = "email"; r.placeholder = "Role (Client, Talent…)"; r.maxLength = 40;
        g.append(fld("Role", r), fld("Name", n), fld("Email", m)); box.insertBefore(g, add); rows.push({ r, n, m }); };
      box.append(add); add.onclick = () => { if (rows.length < 6) more(); }; more();
      const me = el("label", "sg-check"); const cb = document.createElement("input"); cb.type = "checkbox"; me.append(cb, el("span", "", " I need to sign it too")); box.append(me);
      box.addEventListener("submit", () => { rows.selfSign = cb.checked; });
    }
    const note = el("textarea"); note.rows = 3; note.maxLength = 500; note.placeholder = "Optional note in the email"; box.append(fld("Message", note));
    const proj = el("select"); proj.append(new Option("Don't link to the planner", ""), new Option("Create a new planner project for this", "new"));
    projects.forEach((p) => proj.append(new Option(`${p.title}${p.client ? " · " + p.client : ""}`, p.id)));
    box.append(fld("Planner", proj), el("p", "note", "When linked, the project starts at “Awaiting signature”. Your client sees that as the first step on their shared link, and it moves on when everyone has signed."));
    const status = el("p", "ex-status"); status.setAttribute("role", "status");
    const go = el("button", "btn-primary", "Send it"); go.type = "submit"; box.append(status, go);
    box.onsubmit = async (e) => {
      e.preventDefault(); go.disabled = true; status.className = "ex-status"; status.textContent = "Sending…";
      const signers = rows.map((r) => r.n ? { role: r.r ? r.r.value : r.role, name: r.n.value, email: r.m.value } : { role: r.role }).filter((s) => s.role);
      if (rows.selfSign) signers.push({ role: "Me" });
      try {
        await post("/api/sign/send", { source: doc.source, title: title.value, message: note.value, signers, task: proj.value || null });
        back.remove(); tab = "sent"; show({ ready: true, subscribed: true, retention_days: lib.retention_days });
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
    const reload = () => show({ ready: true, subscribed: true, retention_days: docs.retention_days });
    if (d.has_file) {
      btn("View", () => viewer(`/api/sign/docs/${encodeURIComponent(d.id)}/file?view=1`, d.title));
      const a = el("a", "btn-primary small", "Download signed PDF"), t = el("a", "btn-ghost small", "Audit trail");
      withTok(`/api/sign/docs/${encodeURIComponent(d.id)}/file`).then((u) => { a.href = u; });
      withTok(`/api/sign/docs/${encodeURIComponent(d.id)}/file?kind=audit`).then((u) => { t.href = u; });
      act.append(a, t);
    }
    if (d.status === "pending") btn("Send a reminder", async function () { try { const r = await post(`/api/sign/docs/${encodeURIComponent(d.id)}/remind`); this.textContent = r.sent ? "Reminder sent" : "Nobody to remind"; } catch (e) { alert(e.message); } });
    if (d.task_id) { const p = el("a", "btn-ghost small", "Open project"); p.href = "#planner:" + d.task_id; act.append(p); }
    btn("Delete", async () => { if (confirm("Delete this document now? A deleted document can't be brought back.")) { await api("/api/sign/docs/" + encodeURIComponent(d.id), { method: "DELETE" }); reload(); } });
    c.append(act); return c;
  }

  boot();
})();
