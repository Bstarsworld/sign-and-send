/* Sign and Send: the page a signer opens from their emailed link. No account needed. Part of the open-source
   sign_and_send folder, AGPL-3.0. Everything typed is put on the page as text, never as HTML. */
(function () {
  "use strict";
  const root = document.getElementById("sp-root");
  const token = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
  const api = (p, o) => fetch("/api/signing/" + encodeURIComponent(token) + p, o).then(async (r) => {
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((typeof d.detail === "string" && d.detail) || "Something went wrong. Please try again.");
    return d;
  });
  const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  const INK = "#0b1a5c";

  function card(title, body, extra) {
    root.textContent = "";
    const c = el("div", "sp-card"); c.append(el("h1", "", title)); if (body) c.append(el("p", "", body)); if (extra) c.append(extra);
    root.append(c);
  }

  // ---------------------------------------------------------------- signature pad (draw or type)
  function signaturePad(done, name) {
    const back = el("div", "sp-back"), box = el("div", "sp-modal");
    box.append(el("h2", "", "Add your signature"));
    const tabs = el("div", "sp-tabs"), dTab = el("button", "on", "Draw"), tTab = el("button", "", "Type");
    dTab.type = tTab.type = "button"; tabs.append(dTab, tTab); box.append(tabs);
    const cv = document.createElement("canvas"); cv.width = 900; cv.height = 300; cv.className = "sp-canvas";
    const ctx = cv.getContext("2d"); ctx.lineWidth = 6; ctx.lineCap = ctx.lineJoin = "round"; ctx.strokeStyle = INK;
    let mode = "draw", drawn = false, down = false;
    const pos = (e) => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * cv.width / r.width, (e.clientY - r.top) * cv.height / r.height]; };
    cv.addEventListener("pointerdown", (e) => { if (mode !== "draw") return; down = true; cv.setPointerCapture(e.pointerId); const [x, y] = pos(e); ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 0.1, y + 0.1); ctx.stroke(); drawn = true; });
    cv.addEventListener("pointermove", (e) => { if (!down) return; const [x, y] = pos(e); ctx.lineTo(x, y); ctx.stroke(); });
    const up = () => { down = false; }; cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
    const typed = el("input", "sp-typed"); typed.placeholder = "Type your name"; typed.maxLength = 40; typed.value = name || ""; typed.hidden = true;
    const clear = () => { ctx.clearRect(0, 0, cv.width, cv.height); drawn = false; };
    const paintTyped = () => {
      ctx.clearRect(0, 0, cv.width, cv.height); ctx.fillStyle = INK; ctx.textBaseline = "middle"; ctx.textAlign = "center";
      let size = 120; const f = (s) => `${s}px "Segoe Script","Brush Script MT","Snell Roundhand","Apple Chancery","Lucida Handwriting",cursive`;
      ctx.font = f(size); while (size > 30 && ctx.measureText(typed.value).width > cv.width - 40) { size -= 6; ctx.font = f(size); }
      ctx.fillText(typed.value, cv.width / 2, cv.height / 2);
    };
    typed.oninput = paintTyped;
    dTab.onclick = () => { mode = "draw"; dTab.className = "on"; tTab.className = ""; typed.hidden = true; clear(); };
    tTab.onclick = () => { mode = "type"; tTab.className = "on"; dTab.className = ""; typed.hidden = false; typed.focus(); paintTyped(); };
    const row = el("div", "sp-row");
    const x = el("button", "sp-ghost", "Cancel"), cl = el("button", "sp-ghost", "Clear"), ok = el("button", "sp-primary", "Use this signature");
    x.type = cl.type = ok.type = "button";
    x.onclick = () => back.remove();
    cl.onclick = () => { if (mode === "draw") clear(); else { typed.value = ""; ctx.clearRect(0, 0, cv.width, cv.height); } };
    ok.onclick = () => {
      if (mode === "draw" ? !drawn : !typed.value.trim()) { msg.textContent = "Draw or type your signature first."; return; }
      done(cv.toDataURL("image/png")); back.remove();
    };
    const msg = el("p", "sp-err"); row.append(x, cl, ok);
    box.append(cv, typed, msg, row, el("p", "sp-fine", "Your drawn or typed signature will be placed on the document."));
    back.append(box); document.body.append(back);
  }

  // ---------------------------------------------------------------- the document
  function show(d) {
    if (d.state === "complete") return finished(d, "Everyone has signed", "This document is complete. Download your signed copy and keep it for your records.");
    if (d.state === "declined") return card(d.title, "This document was declined, so it can't be signed.");
    if (d.state === "waiting") return card("Thank you, you've signed", `You've signed “${d.title}”. We're waiting on ${d.waiting_on.join(", ") || "the others"}. Come back to this link later: when everyone has signed, you can download the finished copy here.`);

    root.textContent = "";
    const head = el("header", "sp-head");
    head.append(el("h1", "", d.title), el("p", "", `${d.sender} asked you to sign as ${d.role}. Fill in the highlighted boxes, then sign.`));
    root.append(head);
    const doc = el("div", "sp-doc"); root.append(doc);
    let sig = "", inputs = [];
    const today = () => new Date().toISOString().slice(0, 10);
    const fmt = (iso) => { try { return new Date(iso + "T00:00:00").toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" }); } catch (e) { return iso; } };

    d.pages.forEach((pg, pi) => {
      const wrap = el("div", "sp-page"); wrap.style.aspectRatio = `${pg.w} / ${pg.h}`;
      const img = document.createElement("img"); img.alt = `Page ${pi + 1} of ${d.pages.length}`; img.loading = pi < 2 ? "eager" : "lazy"; img.src = `/api/signing/${encodeURIComponent(token)}/page/${pi}.png`;
      wrap.append(img);
      d.fields.filter((f) => f.page === pi + 1).forEach((f) => {
        const own = f.role === d.role && !f.locked, b = own ? null : el("div", f.locked ? "sp-fixed" : "sp-other");
        const place = (n) => { n.style.left = f.x * 100 + "%"; n.style.top = f.y * 100 + "%"; n.style.width = f.w * 100 + "%"; n.style.height = f.h * 100 + "%"; };
        if (f.locked) { place(b); b.textContent = f.value || ""; b.title = "Filled in by " + d.sender; wrap.append(b); return; }
        if (!own) { place(b); b.title = `For ${f.role}`; if (f.type === "signature") b.append(el("span", "", f.role)); wrap.append(b); return; }
        let node, get, filled;
        if (f.type === "signature") {
          node = el("button", "sp-sig"); node.type = "button"; node.setAttribute("aria-label", "Sign here");
          const paint = () => { node.textContent = ""; if (sig) { const i = document.createElement("img"); i.src = sig; i.alt = "Your signature"; node.append(i); } else node.append(el("span", "", "Click to sign")); node.classList.toggle("done", !!sig); };
          node.onclick = () => signaturePad((v) => { sig = v; inputs.forEach((x) => x.paint && x.paint()); update(); }, nameBox.value);
          get = () => sig; filled = () => !!sig; inputs.push({ paint, f, get, filled, node }); paint();
        } else if (f.type === "checkbox") {
          node = el("button", "sp-check"); node.type = "button"; node.setAttribute("role", "checkbox"); node.setAttribute("aria-checked", "false"); node.setAttribute("aria-label", f.name);
          node.onclick = () => { const on = node.getAttribute("aria-checked") !== "true"; node.setAttribute("aria-checked", on); node.textContent = on ? "✓" : ""; update(); };
          get = () => node.getAttribute("aria-checked") === "true"; filled = () => true; inputs.push({ f, get, filled, node });
        } else {
          node = document.createElement("input"); node.className = "sp-in"; node.setAttribute("aria-label", f.name); node.placeholder = f.name;
          if (f.type === "date") { node.type = "date"; if (new RegExp("^" + d.role.toLowerCase() + " (signature )?date$").test(f.name.toLowerCase())) node.value = today(); }
          else if (f.type === "number") { node.inputMode = "decimal"; node.maxLength = 30; } else node.maxLength = 120;
          node.oninput = update; get = () => (f.type === "date" && node.value ? fmt(node.value) : node.value.trim()); filled = () => !!node.value.trim(); inputs.push({ f, get, filled, node });
        }
        node.classList.add("mine"); node.dataset.req = f.required ? "1" : ""; place(node); wrap.append(node);
      });
      doc.append(wrap);
    });
    const fit = () => doc.querySelectorAll(".sp-page").forEach((p) => { p.style.setProperty("--h", Math.max(9, p.clientWidth * 0.0135) + "px"); });
    new ResizeObserver(fit).observe(doc); fit();

    // the bar at the bottom: what's left, name, agreement, finish
    const bar = el("div", "sp-bar"), left = el("button", "sp-ghost", "");
    left.type = "button";
    const nameBox = el("input", "sp-name"); nameBox.placeholder = "Your full name"; nameBox.value = d.name || ""; nameBox.maxLength = 80; nameBox.setAttribute("aria-label", "Your full name");
    const agree = el("label", "sp-agree"), cb = document.createElement("input"); cb.type = "checkbox";
    agree.append(cb, el("span", "", ` I agree to sign this document electronically. My drawn or typed signature counts as my handwritten signature, and I may ask ${d.sender} for a paper copy instead.`));
    const go = el("button", "sp-primary", "Finish and sign"); go.type = "button"; go.disabled = true;
    const err = el("p", "sp-err"); err.setAttribute("role", "alert");
    const decl = el("button", "sp-link", "I don't want to sign this"); decl.type = "button";
    bar.append(left, nameBox, agree, err, go, decl); root.append(bar);
    function missing() { return inputs.filter((x) => x.f.required && !x.filled()); }
    function update() {
      const m = missing(); inputs.forEach((x) => x.node.classList.toggle("need", m.includes(x)));
      left.textContent = m.length ? `${m.length} to fill in. Next →` : "All filled in ✓"; left.disabled = !m.length;
      go.disabled = !!m.length || !cb.checked || nameBox.value.trim().length < 2;
    }
    left.onclick = () => { const x = missing()[0]; if (x) { x.node.scrollIntoView({ block: "center", behavior: "smooth" }); if (x.node.focus) x.node.focus({ preventScroll: true }); } };
    cb.onchange = nameBox.oninput = update; update();
    go.onclick = async () => {
      go.disabled = true; err.textContent = "";
      const values = {}; inputs.forEach((x) => { const v = x.get(); values[String(x.f.i)] = v; });
      try {
        const r = await api("/sign", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: nameBox.value, consent: true, values }) });
        scrollTo(0, 0);
        if (r.complete) { const d2 = await api(""); finished(d2, "All signed", "You were the last to sign. Download your signed copy and keep it for your records."); }
        else card("Thank you, you've signed", `We'll let ${d.sender} know. Come back to this link later: when everyone has signed, you can download the finished copy here.`);
      } catch (e) { err.textContent = e.message; update(); }
    };
    decl.onclick = async () => {
      const why = prompt("You can tell " + d.sender + " why (optional). Declining stops this document for everyone.");
      if (why === null) return;
      try { await api("/decline", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reason: why }) }); card("Declined", "You declined, and we let the sender know. Nothing was signed."); }
      catch (e) { err.textContent = e.message; }
    };
  }

  function finished(d, title, body) {
    const a = el("a", "sp-primary", "Download signed PDF"); a.href = `/api/signing/${encodeURIComponent(token)}/pdf`;
    card(title, body, a);
    const keep = el("p", "sp-fine", `This copy is kept for ${d.days_left} more day${d.days_left === 1 ? "" : "s"}, then deleted automatically. Please save your own copy.`); root.firstChild.append(keep);
  }

  api("").then(show).catch((e) => card("This link can't be opened", e.message));
})();
