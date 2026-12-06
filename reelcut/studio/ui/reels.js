"use strict";
(() => {
  const R = {
    list: [], agents: [], slug: localStorage.getItem("rs.reel") || "", detail: null, sig: "", built: false,
    safe: localStorage.getItem("rs.safe") === "1", pui: localStorage.getItem("rs.pui") !== "0",
    agent: localStorage.getItem("rs.agent") || "claude",
  };
  const NAMES = { claude: "Claude", codex: "Codex" };
  const view = () => $("#view-reels");

  function build() {
    view().innerHTML = `
      <aside class="list">
        <div class="row" style="padding:4px 4px 8px"><b>Reels</b><span class="spacer"></span><button id="reel-new">New reel…</button></div>
        <div id="reel-list"></div>
      </aside>
      <div class="stage" id="reel-stage"></div>
      <aside class="inspector" id="reel-inspector"></aside>
      <dialog id="reel-new-dialog">
        <h2>New reel</h2>
        <p class="muted small">The agent reads the AI brief (context pack), writes the spec, lints it and makes a draft render.</p>
        <label>What should it be about?</label>
        <textarea id="reel-brief" rows="4" placeholder="A 20 s hook-first reel about ..."></textarea>
        <div class="row" style="margin-top:12px" id="reel-new-agents"></div>
        <div class="row" style="margin-top:8px"><span class="spacer"></span><button id="reel-new-close" class="ghost">Close</button></div>
      </dialog>`;
    $("#reel-new").onclick = openNew;
    $("#reel-new-close").onclick = () => $("#reel-new-dialog").close();
    $("#reel-list").onclick = (e) => { const it = e.target.closest(".item"); if (it) select(it.dataset.slug); };
    R.built = true;
  }

  function agentButtons(label) {
    if (!R.agents.length) return '<span class="muted small">Install Claude Code or Codex to use this.</span>';
    return R.agents.map((a) => `<button data-agent="${esc(a)}" class="${a === R.agent ? "primary" : ""}">${esc(label)} ${esc(NAMES[a] || a)}</button>`).join("");
  }

  function rememberAgent(a) { R.agent = a; localStorage.setItem("rs.agent", a); }

  function openNew() {
    $("#reel-new-agents").innerHTML = agentButtons("Make it with");
    $$("#reel-new-agents button[data-agent]").forEach((b) => { b.onclick = () => busy(b, async () => {
      rememberAgent(b.dataset.agent);
      await post("/api/agent", { task: "new", agent: R.agent, brief: $("#reel-brief").value });
      $("#reel-new-dialog").close();
      toast(`${NAMES[R.agent] || R.agent} is starting in a terminal`);
    }); });
    $("#reel-new-dialog").showModal();
  }

  async function loadList() {
    const j = await api("/api/reels");
    R.list = j.reels;
    R.agents = j.agents;
    if (!R.list.some((r) => r.slug === R.slug)) R.slug = R.list.length ? R.list[0].slug : "";
    renderList();
  }

  function renderList() {
    const el = $("#reel-list");
    if (!R.list.length) {
      el.innerHTML = '<p class="muted small" style="padding:8px">No reels yet. Click “New reel…”, or ask Claude to write one into reels/&lt;slug&gt;/spec.json.</p>';
      return;
    }
    const plural = (n, w) => `${n} ${w}${n > 1 ? "s" : ""}`;
    el.innerHTML = R.list.map((r) => `
      <div class="item ${r.slug === R.slug ? "on" : ""}" data-slug="${esc(r.slug)}">
        <div class="thumb" style="${r.poster ? `background-image:url('${r.poster}')` : ""}"></div>
        <div style="min-width:0">
          <div class="t">${esc(r.title)}</div>
          <div class="s"><span class="badge ${esc(r.status)}">${esc(r.status)}</span>${r.stale ? ' <span class="warn">changed since render</span>' : ""}</div>
          <div class="s">${esc(r.platform)}${r.errors ? ` · <span class="err">${plural(r.errors, "error")}</span>` : ""}${r.warnings ? ` · <span class="warn">${plural(r.warnings, "warning")}</span>` : ""}</div>
        </div>
      </div>`).join("");
  }

  async function select(slug) {
    R.slug = slug;
    localStorage.setItem("rs.reel", slug);
    renderList();
    await loadDetail();
    renderStage();
    renderInspector();
  }

  async function loadDetail() {
    if (!R.slug) { R.detail = null; return; }
    try { R.detail = await api(`/api/reel?slug=${encodeURIComponent(R.slug)}`); }
    catch (e) { R.detail = { error: e.message }; }
  }

  function renderStage() {
    const d = R.detail, el = $("#reel-stage");
    if (!d) { el.innerHTML = '<div class="muted">Pick a reel.</div>'; return; }
    if (d.error) { el.innerHTML = `<div class="err" style="max-width:460px;white-space:pre-wrap">${esc(d.error)}</div>`; return; }
    const s = d.safe;
    el.innerHTML = `
      <div class="phone">
        ${d.video ? `<video id="reel-video" src="${d.video}" controls loop playsinline preload="metadata"></video>`
                  : '<div class="empty">Not rendered yet.<br>Render or Draft render to preview it.</div>'}
        <div class="pui" ${R.pui ? "" : "hidden"}>
          <div class="tag">${esc(d.platform)}</div>
          <div class="side"><i></i><i></i><i></i><i></i></div>
          <div class="who"><b>@you</b>${esc(d.spec.post.caption.slice(0, 90))}</div>
        </div>
        <div class="safe" ${R.safe ? "" : "hidden"} style="left:${s.left * 100}%;top:${s.top * 100}%;width:${(s.right - s.left) * 100}%;height:${(s.bottom - s.top) * 100}%"></div>
      </div>
      <div class="row">
        <label class="inline"><input type="checkbox" id="reel-pui" ${R.pui ? "checked" : ""}> Platform UI</label>
        <label class="inline"><input type="checkbox" id="reel-safe" ${R.safe ? "checked" : ""}> Safe zone</label>
        ${d.is_draft ? '<span class="badge">draft render</span>' : ""}
      </div>
      <div class="row">
        <button class="primary" id="reel-render">Render</button>
        <button id="reel-draft">Draft render</button>
        <button id="reel-open">Open folder</button>
      </div>
      <div class="progress" id="reel-progress" hidden><i></i></div>
      <div class="small muted" id="reel-progress-text"></div>`;
    $("#reel-pui").onchange = (e) => { R.pui = e.target.checked; localStorage.setItem("rs.pui", R.pui ? "1" : "0"); $(".pui", el).hidden = !R.pui; };
    $("#reel-safe").onchange = (e) => { R.safe = e.target.checked; localStorage.setItem("rs.safe", R.safe ? "1" : "0"); $(".safe", el).hidden = !R.safe; };
    $("#reel-render").onclick = (e) => render(false, e.currentTarget);
    $("#reel-draft").onclick = (e) => render(true, e.currentTarget);
    $("#reel-open").onclick = (e) => busy(e.currentTarget, () => post("/api/reel/open", { slug: R.slug }));
  }

  async function render(draft, btn) {
    const slug = R.slug;
    await busy(btn, async () => {
      const { job } = await post("/api/reel/render", { slug, draft });
      const bar = $("#reel-progress"), text = $("#reel-progress-text");
      bar.hidden = false;
      const done = await watchJob(job.id, (j) => {
        $("i", bar).style.width = `${Math.round(j.progress * 100)}%`;
        text.textContent = `${draft ? "Draft render" : "Render"} ${Math.round(j.progress * 100)}%`;
      });
      if (done.status === "done") {
        const n = (done.result.warnings || []).length;
        toast(`${draft ? "Draft" : "Render"} finished${n ? ` with ${n} warning${n > 1 ? "s" : ""}` : ""}`);
      } else {
        toast(done.message || "Render failed", true);
      }
      await refresh(true);
    });
  }

  function field(label, path, value, step = "0.1") {
    return `<div><label>${label}</label><input data-path="${path}" type="number" step="${step}" value="${esc(value ?? "")}"></div>`;
  }

  function reviseBlock() {
    return `<textarea id="reel-note" rows="3" placeholder="What should change? (blank: make the hook stronger, fix warnings)"></textarea>
      <div class="row" style="margin-top:8px" id="reel-agents">${agentButtons("Revise with")}</div>`;
  }

  function wireRevise() {
    $$("#reel-agents button[data-agent]").forEach((b) => { b.onclick = () => busy(b, async () => {
      rememberAgent(b.dataset.agent);
      await post("/api/reel/agent", { slug: R.slug, agent: R.agent, note: $("#reel-note").value });
      toast(`${NAMES[R.agent] || R.agent} is starting in a terminal`);
    }); });
  }

  function renderInspector() {
    const d = R.detail, el = $("#reel-inspector");
    if (!d) { el.innerHTML = ""; return; }
    if (d.error) { el.innerHTML = `<h2>Fix it with an agent</h2>${reviseBlock()}`; wireRevise(); return; }
    const s = d.spec;
    el.innerHTML = `
      <h2>${esc(d.title)}</h2>
      <div class="row small"><span class="badge ${esc(d.status)}">${esc(d.status)}</span>
        <span class="muted">${esc(d.slug)} · ${esc(d.platform)} · ${s.fps} fps · ${d.revisions} revision${d.revisions === 1 ? "" : "s"}</span></div>
      <h2>Problems</h2>
      ${d.issues.length ? d.issues.map((i) => `<div class="issue ${esc(i.level)}"><b>${esc(i.where)}</b>: ${esc(i.message)}</div>`).join("")
                        : '<div class="small ok">No problems.</div>'}
      ${s.captions.source === "words.json" ? `<div class="row" style="margin-top:8px"><button id="reel-transcribe">${d.has_words ? "Re-transcribe captions" : "Transcribe captions"}</button></div>` : ""}
      <h2>Post</h2>
      <label>Caption</label><textarea data-path="post.caption" rows="4">${esc(s.post.caption)}</textarea>
      <label>Hashtags</label><input data-path="post.hashtags" type="text" value="${esc(s.post.hashtags.join(" "))}">
      <div class="row" style="margin-top:8px"><button id="reel-copy">Copy caption</button></div>
      <h2>Texts</h2>
      ${s.texts.map((t, i) => `<div class="edit"><label>Text ${i + 1}</label><textarea data-path="texts.${i}.text" rows="2">${esc(t.text)}</textarea>
        <div class="grid3">${field("At (s)", `texts.${i}.at`, t.at)}${field("Duration", `texts.${i}.duration`, t.duration)}${field("Y (0–1)", `texts.${i}.y`, t.y, "0.01")}</div></div>`).join("")
        || '<div class="small muted">No texts.</div>'}
      <h2>Clips</h2>
      ${s.clips.map((c, i) => `<div class="edit"><div class="small"><b>${i + 1}.</b> ${esc(c.file)}</div>
        <div class="grid3">${field("Start", `clips.${i}.start`, c.start)}${field("End", `clips.${i}.end`, c.end)}${field("Speed", `clips.${i}.speed`, c.speed, "0.05")}</div></div>`).join("")
        || '<div class="small muted">No clips.</div>'}
      <h2>Revise with an agent</h2>
      ${reviseBlock()}`;
    $$("[data-path]", el).forEach((input) => input.addEventListener("change", () => save(input)));
    $("#reel-copy").onclick = () => copyText(d.caption_text).catch((e) => toast(e.message, true));
    const tr = $("#reel-transcribe");
    if (tr) tr.onclick = (e) => transcribe(e.currentTarget);
    wireRevise();
  }

  async function transcribe(btn) {
    const slug = R.slug;
    await busy(btn, async () => {
      const { job } = await post("/api/reel/transcribe", { slug, force: Boolean(R.detail && R.detail.has_words) });
      toast("Transcribing… this can take a minute");
      const done = await watchJob(job.id);
      if (done.status === "done") toast(`Captions ready: ${done.result.words} words`);
      else toast(done.message || "Transcription failed", true);
      await refresh(true);
    });
  }

  async function save(input) {
    let value = input.value;
    if (input.type === "number") {
      if (String(value).trim() === "") { toast("Enter a number (nothing was changed)", true); await refresh(true); return; }
      value = Number(value);
      if (!Number.isFinite(value)) { toast("That isn't a number", true); return; }
    }
    try {
      await post("/api/reel/patch", { slug: R.slug, path: input.dataset.path, value });
      toast("Saved");
    } catch (e) {
      toast(e.message, true);
    }
    await refresh(true);
  }

  async function refresh(force = false) {
    await loadList();
    const cur = R.list.find((r) => r.slug === R.slug);
    const sig = cur ? [cur.slug, cur.updated, cur.video, cur.status, cur.errors, cur.warnings].join("|") : "";
    const active = document.activeElement;
    const typing = active && active.closest && active.closest("#reel-inspector") && /INPUT|TEXTAREA/.test(active.tagName);
    const video = $("#reel-video");
    const playing = video && !video.paused;
    if (force || (sig !== R.sig && !typing && !playing)) {
      R.sig = sig;
      await loadDetail();
      renderStage();
      renderInspector();
    }
  }

  Pages.reels = {
    show() { if (!R.built) build(); refresh(true).catch((e) => toast(e.message, true)); },
    tick() { if (R.built) refresh().catch(() => {}); },
  };
})();
