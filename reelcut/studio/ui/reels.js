"use strict";
(() => {
  const R = {
    list: [], agents: [], slug: localStorage.getItem("rs.reel") || "", detail: null, sig: "", built: false,
    safe: localStorage.getItem("rs.safe") === "1", pui: localStorage.getItem("rs.pui") !== "0",
    agent: localStorage.getItem("rs.agent") || "claude",
    tab: "reels", media: null, sounds: null, mediaRoot: "", filter: "", soundFilter: "", sel: -1,
    zoom: Number(localStorage.getItem("rs.zoom")) || 1, pps: 100, trimming: false, liveSeek: null, livePos: null, liveSettle: null,
    live: false,  // clips changed since the last render: play the source files until the new render lands
  };
  const MIME_MEDIA = "application/x-rs-media", MIME_CLIP = "application/x-rs-clip", MIME_REEL = "application/x-rs-reel", MIME_SOUND = "application/x-rs-sound";
  const NAMES = { claude: "Claude", codex: "Codex" };
  const view = () => $("#view-reels");

  function build() {
    view().innerHTML = `
      <aside class="list">
        <div class="tabs" role="tablist">
          <button data-tab="reels" role="tab" aria-selected="true">Reels</button>
          <button data-tab="media" role="tab" aria-selected="false">Media</button>
          <button data-tab="audio" role="tab" aria-selected="false">Audio</button>
          <span class="spacer"></span><button id="reel-new">New reel…</button>
        </div>
        <div id="reel-list"></div>
        <div id="media-pane" hidden>
          <input id="media-filter" type="search" placeholder="Filter media…" aria-label="Filter media">
          <div class="small muted" style="padding:6px 2px">Drag a file onto the clip strip or the preview, or out into Claude.</div>
          <div id="media-items"></div>
        </div>
        <div id="audio-pane" hidden>
          <form id="mp3-box" class="dl">
            <div class="row"><input id="mp3-url" type="url" placeholder="Instagram or YouTube link" aria-label="Link to download as an MP3" autocomplete="off">
              <button id="mp3-go" class="primary">Get MP3</button></div>
            <div class="progress" id="mp3-bar" hidden><i></i></div>
            <div class="small muted dl-note" id="mp3-note">Saves only the sound, as an MP3 in downloads/.</div>
          </form>
          <input id="audio-filter" type="search" placeholder="Filter audio…" aria-label="Filter audio">
          <div class="small muted" style="padding:6px 2px">Drag a sound onto the preview or the clip strip to make it the reel's music, or out into Claude.</div>
          <div id="audio-items"></div>
          <audio id="audio-preview" hidden></audio>
        </div>
      </aside>
      <div class="stage" id="reel-stage"></div>
      <aside class="inspector">
        <form id="dl-box" class="dl">
          <h2>Download</h2>
          <div class="row"><input id="dl-url" type="url" placeholder="Instagram or YouTube link" aria-label="Link to download" autocomplete="off">
            <button id="dl-go" class="primary">Download</button></div>
          <div class="progress" id="dl-bar" hidden><i></i></div>
          <div class="small muted dl-note" id="dl-note">Saved to downloads/ in the media folder.</div>
        </form>
        <div id="reel-inspector"></div>
      </aside>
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
    // A reel drags onto the timeline as a clip, and out as the path of its video (its folder before a render), the way a media file does.
    $("#reel-list").addEventListener("dragstart", (e) => {
      const it = e.target.closest(".item"), r = it && R.list.find((x) => x.slug === it.dataset.slug);
      if (!r || !r.path) return;
      e.dataTransfer.setData("text/plain", shellQuote(r.path));
      if (r.video) e.dataTransfer.setData(MIME_REEL, r.slug);  // onto the timeline or preview: its video as a clip
      e.dataTransfer.effectAllowed = "copy";
    });
    $$(".tabs button[data-tab]").forEach((b) => { b.onclick = () => setTab(b.dataset.tab); });
    $("#media-filter").oninput = (e) => { R.filter = e.target.value; renderMedia(); };
    $("#media-items").addEventListener("dragstart", (e) => {
      const it = e.target.closest(".mitem");
      if (!it) return;
      e.dataTransfer.setData(MIME_MEDIA, it.dataset.rel);
      // Outside this window the drag is the file's path as text, which a terminal (Claude Code) pastes.
      // Only text: a file URL or download entry turns it into a link drag that this window won't take back.
      if (R.mediaRoot) {
        setPath(e, it.dataset.rel);
      }
      e.dataTransfer.effectAllowed = "copy";
    });
    $("#audio-filter").oninput = (e) => { R.soundFilter = e.target.value; renderSounds(); };
    const items = $("#audio-items"), preview = $("#audio-preview");
    items.addEventListener("dragstart", (e) => {
      const it = e.target.closest(".lib-audio");
      if (!it) return;
      e.dataTransfer.setData(MIME_SOUND, it.dataset.rel);
      setPath(e, it.dataset.rel);
      e.dataTransfer.effectAllowed = "copy";
    });
    items.onclick = (e) => {  // a sound's play button: hear it before using it
      const row = e.target.closest("button") && e.target.closest(".lib-audio");
      if (!row) return;
      const rel = row.dataset.rel;
      if (preview.dataset.rel === rel && !preview.paused) { preview.pause(); return; }
      if (preview.dataset.rel !== rel) { preview.dataset.rel = rel; preview.src = `/media/file?rel=${encodeURIComponent(rel)}`; }
      preview.play().catch((err) => toast(`Can't play this file: ${err.message}`, true));
    };
    ["play", "pause", "ended"].forEach((n) => preview.addEventListener(n, markPlaying));
    // Space plays or pauses the preview; Delete or Backspace removes the selected clip; Escape lets go of it.
    // Never while typing in a field.
    document.addEventListener("keydown", (e) => {
      if (currentView !== "reels" || R.trimming || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.target.closest("textarea, select, [contenteditable], dialog[open], input:not([type=checkbox]):not([type=range]):not([type=radio])")) return;
      if (e.key === " ") {
        const v = $("#reel-video"), img = $("#reel-still");
        if (!v) return;
        e.preventDefault();  // or a focused button is pressed, the page scrolls, or the player toggles twice
        if (e.repeat) return;
        if (v.hidden && img) img.click();  // a photo clip: its own play and pause
        else if (v.paused) v.play().catch(() => {});
        else v.pause();
        return;
      }
      if (R.sel < 0 || !R.detail || R.detail.error || R.sel >= R.detail.spec.clips.length) return;
      if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); clipEdit({ op: "remove", index: R.sel }); }
      else if (e.key === "Escape") selectClip(-1);
    });
    R.built = true;
    // The list comes with the page (/boot/media.js), so it is there at once; a fresh one replaces it if it differs.
    if (window.RS_MEDIA) { R.media = window.RS_MEDIA.files; R.sounds = window.RS_MEDIA.sounds || null; R.mediaRoot = window.RS_MEDIA.root; }
    renderMedia();
    renderSounds();
    loadMedia().catch(() => {});
    if (location.hash === "#media") setTab("media");
    if (location.hash === "#audio") setTab("audio");
    window.addEventListener("resize", () => { if (currentView === "reels") renderStrip(); });
    Object.keys(DL).forEach((key) => $(DL[key].box).addEventListener("submit", (e) => { e.preventDefault(); download(key); }));
    // A download started before a reload is still running: pick it up again.
    api("/api/jobs").then(({ jobs }) => Object.keys(DL).forEach((key) => {
      const j = jobs.find((x) => x.kind === DL[key].kind && x.status === "running");
      if (j) followDownload(key, j);
    })).catch(() => {});
  }

  // The two download boxes: a link as a video (beside the reel), or only its sound as an MP3 (the Audio tab).
  const DL = {
    video: { box: "#dl-box", url: "#dl-url", go: "#dl-go", bar: "#dl-bar", note: "#dl-note", kind: "download", tab: "media", filter: "#media-filter", items: "#media-items" },
    mp3: { box: "#mp3-box", url: "#mp3-url", go: "#mp3-go", bar: "#mp3-bar", note: "#mp3-note", kind: "download-mp3", tab: "audio", filter: "#audio-filter", items: "#audio-items" },
  };

  async function download(key) {
    const d = DL[key], url = $(d.url).value.trim();
    if (!url || $(d.go).disabled) return;
    try { followDownload(key, (await post("/api/media/download", { url, audio: key === "mp3" })).job); }
    catch (e) { dlNote(d, e.message, true); }
  }

  function dlNote(d, text, err = false) {
    const n = $(d.note);
    n.textContent = text;
    n.className = err ? "small err dl-note" : "small muted dl-note";
  }

  async function followDownload(key, first) {
    const d = DL[key], go = $(d.go), bar = $(d.bar);
    go.disabled = true; bar.hidden = false;
    const tick = (j) => { $("i", bar).style.width = `${Math.round(j.progress * 100)}%`; dlNote(d, `Downloading… ${Math.round(j.progress * 100)}%`); };
    tick(first);
    let job;
    try { job = await watchJob(first.id, tick); }
    catch (e) { job = { status: "failed", message: e.message }; }
    go.disabled = false; bar.hidden = true; $("i", bar).style.width = "0";
    if (job.status !== "done") { dlNote(d, job.message || "The download failed.", true); return; }
    $(d.url).value = "";
    dlNote(d, `Saved ${job.result.rel}`);
    R.fresh = job.result.rel;
    if (key === "mp3") R.soundFilter = ""; else R.filter = "";
    $(d.filter).value = "";
    setTab(d.tab);  // loads the list again
    await loadMedia().catch(() => {});
    renderMedia();
    renderSounds();
    const item = $(`${d.items} .fresh`);
    if (item) item.scrollIntoView({ block: "nearest" });
  }

  // The file's full path as text, quoted for a shell when it needs it: dropped on a terminal, Claude gets the file.
  function setPath(e, rel) {
    if (!R.mediaRoot) return;
    e.dataTransfer.setData("text/plain", shellQuote(`${R.mediaRoot}/${rel}`));
  }

  function shellQuote(path) {
    return /^[\w@%+=:,./-]+$/.test(path) ? path : `'${path.replace(/'/g, "'\\''")}'`;
  }

  function setTab(tab) {
    R.tab = tab;
    $$(".tabs button[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
    $("#reel-list").hidden = tab !== "reels";
    $("#media-pane").hidden = tab !== "media";
    $("#audio-pane").hidden = tab !== "audio";
    if (tab !== "audio") $("#audio-preview").pause();
    if (tab !== "reels") loadMedia().catch((e) => toast(e.message, true));
  }

  async function loadMedia() {
    const j = await api("/api/media");
    R.mediaRoot = j.root;
    const media = j.sidebar;
    const same = JSON.stringify(media) === JSON.stringify(R.media), sameSounds = JSON.stringify(j.sounds) === JSON.stringify(R.sounds);
    R.media = media;
    R.sounds = j.sounds;
    if (!same) renderMedia();
    if (!sameSounds) renderSounds();
    if (R.detail && !R.detail.error) renderStrip();
  }

  function renderMedia() {
    const el = $("#media-items");
    if (!R.media) { el.innerHTML = '<p class="muted small">Loading…</p>'; return; }
    const q = R.filter.trim().toLowerCase();
    const shown = R.media.filter((f) => !q || f.rel.toLowerCase().includes(q));
    el.innerHTML = shown.length ? shown.map((f) => `
      <div class="mitem${f.rel === R.fresh ? " fresh" : ""}" draggable="true" data-rel="${esc(f.rel)}" title="${esc(f.rel)}">
        <div class="mt">${f.thumb ? `<img loading="lazy" decoding="async" alt="" src="${esc(f.thumb)}">` : ""}</div>
        <div style="min-width:0"><div class="t">${esc(f.rel)}</div>
          <div class="s">${f.kind === "reel" ? "Reelcut project" : f.kind === "image" ? "photo" : esc(fmtSeconds(f.duration))}${f.error ? ' · <span class="err">unreadable</span>' : ""}</div></div>
      </div>`).join("") : `<p class="muted small" style="padding:8px">${R.media.length ? "No match." : "No MP4s with sound or .reel projects in the media folder yet."}</p>`;
  }

  function renderSounds() {
    const el = $("#audio-items");
    if (!R.sounds) { el.innerHTML = '<p class="muted small">Loading…</p>'; return; }
    const q = R.soundFilter.trim().toLowerCase();
    const shown = R.sounds.filter((f) => !q || f.rel.toLowerCase().includes(q));
    el.innerHTML = shown.length ? shown.map((f) => {
      const cut = f.rel.lastIndexOf("/"), where = cut < 0 ? "" : f.rel.slice(0, cut);
      return `<div class="lib-audio${f.rel === R.fresh ? " fresh" : ""}" draggable="true" data-rel="${esc(f.rel)}" title="${esc(f.rel)}">
        <button class="ghost" title="Play or pause">▶</button>
        <div style="min-width:0"><div class="t">${esc(f.rel.slice(cut + 1))}</div>
          <div class="s">${[fmtSeconds(f.duration), where].filter(Boolean).map(esc).join(" · ")}${f.error ? ' · <span class="err">unreadable</span>' : ""}</div></div>
      </div>`;
    }).join("") : `<p class="muted small" style="padding:8px">${R.sounds.length ? "No match." : "No MP3s or other sounds in the media folder yet. Paste a link above to get one."}</p>`;
    markPlaying();
  }

  // The row that is playing shows a pause sign.
  function markPlaying() {
    const p = $("#audio-preview");
    $$("#audio-items .lib-audio").forEach((r) => {
      const on = !p.paused && !p.ended && p.dataset.rel === r.dataset.rel;
      r.classList.toggle("playing", on);
      $("button", r).textContent = on ? "⏸" : "▶";
    });
  }

  // A sound dropped on the preview or the clip strip becomes the reel's music; with no file the music comes off.
  async function setMusic(file) {
    try {
      await post("/api/reel/music", { slug: R.slug, file });
    } catch (e) {
      toast(e.message, true);
      return;
    }
    toast(file ? "Music set. It plays in the next render." : "Music removed");
    await refresh(true);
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
      <div class="item ${r.slug === R.slug ? "on" : ""}" draggable="true" data-slug="${esc(r.slug)}">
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
    R.sel = -1;
    R.live = false;
    R.swap = false;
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
    el.ondragover = el.ondragleave = el.ondrop = null;
    cancelAnimationFrame(R.raf);
    const old = $("#reel-video"), was = Boolean(old && !old.paused && old.dataset.live);
    clearTimeout(R.stillTimer);
    // A <video> taken out of the page keeps playing its sound, with nothing left on screen to pause it.
    // So the old one is stopped and unloaded before the stage is rebuilt.
    if (old) {
      old.onplay = old.onpause = old.ontimeupdate = old.onended = old.onloadedmetadata = null;
      old.pause();
      old.removeAttribute("src");
      old.load();
    }
    if (!d) {
      el.innerHTML = `<div class="drop-new muted">${R.list.length ? "Pick a reel, or drag" : "No reel yet. Drag"} a file from Media here to start one.</div>`;
      wireNew(el);
      return;
    }
    if (d.error) { el.innerHTML = `<div class="err" style="max-width:460px;white-space:pre-wrap">${esc(d.error)}</div>`; return; }
    const s = d.safe;
    const live = d.spec.clips.length > 0 && (R.live || !d.video || d.outdated);  // an old render of other clips is never shown as this reel
    el.innerHTML = `
      <div class="phone">
        ${live ? '<video id="reel-video" playsinline preload="auto"></video><video id="reel-scrub" muted playsinline preload="auto" hidden></video><img id="reel-still" alt="" hidden>'
          : d.video && d.spec.clips.length ? `<video id="reel-video" src="${d.video}" ${d.poster ? `poster="${esc(d.poster)}"` : ""} loop playsinline preload="metadata"></video>`
                    // An empty timeline shows nothing, even when an old render of it is still on disk.
                    : `<div class="empty">${d.spec.clips.length ? "Not rendered yet." : "No clips."}<br>Drag media in to preview it.</div>`}
        <div class="pui" ${R.pui ? "" : "hidden"}>
          <div class="tag">${esc(d.platform)}</div>
          <div class="side"><i></i><i></i><i></i><i></i></div>
          <div class="who"><b>@you</b>${esc(d.spec.post.caption.slice(0, 90))}</div>
        </div>
        <div class="safe" ${R.safe ? "" : "hidden"} style="left:${s.left * 100}%;top:${s.top * 100}%;width:${(s.right - s.left) * 100}%;height:${(s.bottom - s.top) * 100}%"></div>
      </div>
      <div class="tl" id="tl">
        <div class="row tl-bar">
          <button id="tl-split" title="Cut the clip in two at the playhead">Split at playhead</button>
          <span class="small muted" id="tl-time"></span>
          <span class="spacer"></span>
          <label class="inline small muted">Zoom <input type="range" id="tl-zoom" min="1" max="20" step="0.5" value="${R.zoom}" aria-label="Timeline zoom"></label>
        </div>
        <div class="tl-body">
          <div class="tl-gutter" aria-hidden="true"><i></i><b>V1</b><b>A1</b></div>
          <div class="tl-scroll" id="tl-scroll">
            <div class="tl-inner" id="tl-inner">
              <div class="ruler" id="tl-ruler" title="Drag to move the playhead"></div>
              <div class="strip" id="clip-strip" aria-label="Clips in order"></div>
              <div class="playhead" id="tl-head" hidden></div>
            </div>
          </div>
        </div>
      </div>
      <div class="row">
        <label class="inline"><input type="checkbox" id="reel-pui" ${R.pui ? "checked" : ""}> Platform UI</label>
        <label class="inline"><input type="checkbox" id="reel-safe" ${R.safe ? "checked" : ""}> Safe zone</label>
      </div>
      <div class="row">
        <button id="reel-open">Open folder</button>
      </div>`;
    wireDrop($(".phone", el));
    quietLoad($("#reel-video"));
    R.liveSeek = R.livePos = R.liveSettle = null;
    if (live) playLive(d.spec.clips, was || R.playNext);
    R.playNext = false;
    renderStrip();
    wireTimeline();
    $("#reel-pui").onchange = (e) => { R.pui = e.target.checked; localStorage.setItem("rs.pui", R.pui ? "1" : "0"); $(".pui", el).hidden = !R.pui; };
    $("#reel-safe").onchange = (e) => { R.safe = e.target.checked; localStorage.setItem("rs.safe", R.safe ? "1" : "0"); $(".safe", el).hidden = !R.safe; };
    $("#reel-open").onclick = (e) => busy(e.currentTarget, () => post("/api/reel/open", { slug: R.slug }));
  }

  // The browser draws a dark loading circle over a <video controls> until it has a frame to show.
  // So the controls are only on while there is a frame: no circle when a reel is opened or a clip changes.
  function quietLoad(v) {
    if (!v) return;
    const on = () => { v.controls = true; }, off = () => { v.controls = false; };
    v.addEventListener("loadstart", off);
    v.addEventListener("loadeddata", on);
    v.addEventListener("canplay", on);
  }

  // Jump a video to a time while the pointer keeps moving. Setting currentTime again before the last jump
  // has drawn its frame throws that frame away, so a fast drag showed nothing until the pointer rested. Here
  // one jump runs at a time and only the newest wanted time waits behind it: every jump ends in a drawn frame.
  function glide(v, t) {
    if (!v.dataset.glide) {
      v.dataset.glide = "1";
      const step = () => {
        const want = v._want;
        v._want = null;
        if (want == null || Math.abs(v.currentTime - want) < 0.001) { v._busy = false; return; }
        v._busy = true;
        v.currentTime = want;
      };
      v._step = step;
      v.addEventListener("seeked", step);
      for (const ev of ["emptied", "error", "loadstart"]) v.addEventListener(ev, () => { v._busy = false; v._want = null; });
    }
    v._want = t;
    if (!v._busy) v._step();
  }
  // Where a video is, or is headed while a jump is still in flight (so the playhead does not lag the pointer).
  function nowOf(v) { return v._want ?? v.currentTime; }

  // Instant preview: the clips played in order straight from the media files, each from its start to its
  // end at its speed. No render is needed, so a dropped file plays at once; texts and looks need a render.
  function playLive(clips, autoplay) {
    const v = $("#reel-video"), img = $("#reel-still"), sc = $("#reel-scrub");
    // The scrub copy of the clip on screen (see /media/scrub), loaded behind the scenes so it is ready by
    // the time an edge is dragged. Until it is, and for files that have none, the file itself is scrubbed.
    const warm = (c) => {
      if (sc.dataset.rel === c.file) return;
      sc.hidden = true;
      sc.dataset.rel = c.file;
      sc.src = `/media/scrub?rel=${encodeURIComponent(c.file)}`;
    };
    let settle = null;  // source seconds the file itself must show once the drag ends
    const url = (c) => `/media/file?rel=${encodeURIComponent(c.file)}`;
    const still = (c) => /\.(png|jpe?g|webp|gif|bmp)$/i.test(c.file);
    let i = -1, playing = autoplay;
    v.dataset.live = "1";
    const show = (k, at) => {
      i = k % clips.length;
      const c = clips[i];
      clearTimeout(R.stillTimer);
      sc.hidden = true; settle = null; v._want = null;
      if (still(c)) {
        v.pause(); v.hidden = true; img.hidden = false; img.src = url(c);
        if (playing) R.stillTimer = setTimeout(() => show(i + 1), (c.end - c.start) * 1000);
        return;
      }
      img.hidden = true; v.hidden = false;
      warm(c);
      const start = () => { v.currentTime = at ?? c.start; v.playbackRate = c.speed || 1; v.muted = c.volume === 0; if (playing) v.play().catch(() => {}); };
      if (v.dataset.rel === c.file) start();
      else { v.dataset.rel = c.file; v.src = url(c); v.onloadedmetadata = start; }
    };
    v.onplay = () => { playing = true; };
    v.onpause = () => {
      if (v.hidden || v.seeking || v.currentTime >= clips[i].end - 0.05) return;
      playing = false;
      if (R.swap) { R.swap = false; R.live = false; refresh(true).catch(() => {}); }  // a render landed while it played
    };
    v.ontimeupdate = () => {
      const c = clips[i];
      if (v.hidden || !c || R.trimming) return;
      if (v.currentTime >= c.end - 0.03 || v.ended) { playing = playing || !v.paused; show(i + 1); }
      else if (v.currentTime < c.start - 0.3) v.currentTime = c.start;
    };
    v.onended = () => show(i + 1);
    img.onclick = () => { playing = !playing; show(i); };
    // The timeline's way in: where playback is (clip and source seconds), and a jump to any point.
    // hold stops playback first, for showing the frame under a trim handle.
    R.livePos = () => (i < 0 ? null : { k: i, t: v.hidden ? clips[i].start : !sc.hidden ? nowOf(sc) : nowOf(v) });
    R.liveSeek = (k, t, hold) => {
      const c = clips[k];
      if (!c) return;
      if (hold) { playing = false; if (!v.paused) v.pause(); }
      if (still(c)) { if (i !== k) show(k); return; }
      if (i === k && !v.hidden && v.dataset.rel === c.file && v.readyState >= 1) {
        // Paused (a trim, or a drag of the playhead while stopped): the scrub copy keeps up with the pointer.
        if (v.paused && sc.dataset.rel === c.file && sc.readyState >= 2 && !sc.error && t <= sc.duration + 0.05) { sc.hidden = false; settle = t; glide(sc, t); }
        else { sc.hidden = true; settle = null; glide(v, t); }
      } else show(k, t);
    };
    // The drag is over: the file itself takes the frame the scrub copy was showing.
    R.liveSettle = () => {
      if (settle === null) return;
      const t = settle, done = () => { sc.hidden = true; };
      settle = null;
      if (Math.abs(v.currentTime - t) < 0.001) return done();
      v.addEventListener("seeked", done, { once: true });
      setTimeout(done, 1500);
      glide(v, t);
    };
    show(R.sel >= 0 && R.sel < clips.length ? R.sel : 0);
  }

  // ---- clip strip and drag and drop ----
  function clipTime(c) { return `${(+c.start).toFixed(1)}–${(+c.end).toFixed(1)} s`; }

  function clipLen(c) { return (c.end - c.start) / (c.speed || 1); }  // seconds of the reel it fills
  function reelLen() { return R.detail && !R.detail.error ? R.detail.spec.clips.reduce((a, c) => a + clipLen(c), 0) : 0; }
  function clock(t) { return `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`; }
  const r3 = (x) => Math.round(x * 1000) / 1000;

  // The timeline: every clip as wide as it is long, picture on top (V1), its sound as a waveform below (A1).
  function renderStrip() {
    const el = $("#clip-strip");
    if (!el || !R.detail || R.detail.error || R.trimming) return;
    const clips = R.detail.spec.clips, total = reelLen();
    // Zoom 1 fits the whole reel in the width; higher zooms scroll.
    R.pps = (total > 0 ? Math.max($("#tl-scroll").clientWidth - 1, 100) / total : 100) * R.zoom;
    const thumbOf = (rel) => { const m = R.media && R.media.find((f) => f.rel === rel); return m && m.thumb ? m.thumb : `/thumb?rel=${encodeURIComponent(rel)}`; };
    el.innerHTML = clips.length ? clips.map((c, i) => `
      <div class="tile ${i === R.sel ? "on" : ""} ${c.volume === 0 ? "mute" : ""}" draggable="true" data-i="${i}" title="${esc(c.file)} · ${esc(clipTime(c))}" style="width:${(clipLen(c) * R.pps).toFixed(2)}px">
        <div class="tt" style="background-image:url('${esc(thumbOf(c.file))}')"><span class="tn">${i + 1}. ${esc(c.file.split("/").pop())}</span></div>
        <div class="ta"><canvas class="tw"></canvas><span class="tm">${esc(clipTime(c))}</span></div>
        <button class="x ghost" data-del="${i}" aria-label="Remove clip ${i + 1}" title="Remove">×</button>
        <i class="trim l" data-trim="l" title="Drag to trim the start"></i><i class="trim r" data-trim="r" title="Drag to trim the end"></i>
      </div>`).join("") : '<div class="muted small strip-empty">Drag media here to add clips.</div>';
    $$(".tile", el).forEach((t) => drawWave($(".tw", t), clips[Number(t.dataset.i)]));
    renderRuler(total);
    wireStrip(el);
  }

  function renderRuler(total) {
    const el = $("#tl-ruler");
    const span = Math.max(total, $("#tl-scroll").clientWidth / R.pps);
    const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300].find((x) => x * R.pps >= 56) || 600;
    let html = "";
    for (let k = 0; k * step <= span; k++) {
      const t = k * step;
      html += `<span style="left:${(t * R.pps).toFixed(1)}px">${step < 1 ? t.toFixed(1) : t < 60 ? `${t}s` : clock(t).slice(0, -2)}</span>`;
    }
    el.innerHTML = html;
  }

  const PEAKS = new Map();
  function peaksFor(rel) {
    if (!PEAKS.has(rel)) PEAKS.set(rel, api(`/api/media/peaks?rel=${encodeURIComponent(rel)}`).catch(() => { PEAKS.delete(rel); return { rate: 0, peaks: [] }; }));
    return PEAKS.get(rel);
  }

  // The part of the file's waveform between start and end, one bar per pixel, mirrored around the middle.
  function drawWave(canvas, c, start = c.start, end = c.end) {
    peaksFor(c.file).then((p) => {
      if (!canvas.isConnected) return;
      const ratio = window.devicePixelRatio || 1;
      const w = canvas.width = Math.max(1, Math.round(canvas.clientWidth * ratio)), h = canvas.height = Math.max(1, Math.round(canvas.clientHeight * ratio));
      const g = canvas.getContext("2d");
      g.clearRect(0, 0, w, h);
      if (!p.peaks.length) return;
      g.fillStyle = getComputedStyle(canvas).color;
      const from = start * p.rate, span = (end - start) * p.rate;
      for (let x = 0; x < w; x++) {
        const a = Math.floor(from + (x / w) * span), b = Math.max(a + 1, Math.floor(from + ((x + 1) / w) * span));
        let top = 0;
        for (let k = a; k < b && k < p.peaks.length; k++) top = Math.max(top, p.peaks[k]);
        const bar = Math.max(1, (top / 100) * h);
        g.fillRect(x, (h - bar) / 2, 1, bar);
      }
    });
  }

  // ---- playhead ----
  // Reel seconds where playback is: from the source files while they play, else the rendered video's own time.
  function headTime() {
    const v = $("#reel-video");
    if (!v || !R.detail || R.detail.error) return null;
    if (!R.livePos) return nowOf(v);
    const p = R.livePos(), clips = R.detail.spec.clips;
    if (!p || !clips[p.k]) return null;
    const c = clips[p.k];
    let t = 0;
    for (let k = 0; k < p.k; k++) t += clipLen(clips[k]);
    return t + Math.min(Math.max(p.t - c.start, 0), c.end - c.start) / (c.speed || 1);
  }

  // Reel seconds to the clip and source seconds there.
  function locate(T) {
    const clips = R.detail.spec.clips;
    let acc = 0;
    for (let k = 0; k < clips.length; k++) {
      const len = clipLen(clips[k]);
      if (T < acc + len || k === clips.length - 1) return { k, t: clips[k].start + Math.min(Math.max(T - acc, 0), len) * (clips[k].speed || 1) };
      acc += len;
    }
    return null;
  }

  function seekReel(T) {
    const p = locate(Math.min(Math.max(T, 0), reelLen())), v = $("#reel-video");
    if (!p) return;
    if (R.liveSeek) R.liveSeek(p.k, p.t);
    else if (v && v.readyState >= 1) glide(v, Math.min(Math.max(T, 0), v.duration || T));
    else if (v) v.currentTime = Math.max(T, 0);
  }

  function wireTimeline() {
    const head = $("#tl-head"), scroll = $("#tl-scroll"), ruler = $("#tl-ruler"), time = $("#tl-time"), split = $("#tl-split");
    const frame = () => {
      if (!head.isConnected) return;
      const T = headTime(), total = reelLen(), v = $("#reel-video");
      head.hidden = T === null || !total;
      split.disabled = head.hidden;
      if (!head.hidden) {
        const x = Math.min(T, total) * R.pps;
        head.style.transform = `translateX(${x.toFixed(1)}px)`;
        time.textContent = `${clock(Math.min(T, total))} / ${clock(total)}`;
        // Zoomed in and playing: keep the playhead in sight.
        if (v && !v.paused && !R.scrub && (x < scroll.scrollLeft || x > scroll.scrollLeft + scroll.clientWidth - 24)) scroll.scrollLeft = Math.max(0, x - 40);
      } else time.textContent = "";
      R.raf = requestAnimationFrame(frame);
    };
    cancelAnimationFrame(R.raf);
    frame();
    const at = (e) => seekReel((e.clientX - $("#tl-inner").getBoundingClientRect().left) / R.pps);
    ruler.onpointerdown = (e) => {
      if (e.button) return;
      e.preventDefault();
      ruler.setPointerCapture(e.pointerId);
      R.scrub = true;
      at(e);
      ruler.onpointermove = at;
      ruler.onpointerup = ruler.onpointercancel = () => { ruler.onpointermove = null; R.scrub = false; if (R.liveSettle) R.liveSettle(); };
    };
    split.onclick = () => {
      const T = headTime();
      const p = T === null ? null : R.livePos ? R.livePos() : locate(T);
      if (p) clipEdit({ op: "split", index: p.k, at: r3(p.t) });
    };
    $("#tl-zoom").oninput = (e) => {
      R.zoom = Number(e.target.value) || 1;
      localStorage.setItem("rs.zoom", String(R.zoom));
      renderStrip();
    };
  }

  // Dragging a clip's edge trims it: the preview shows the frame under the handle, and letting go saves.
  function startTrim(e, handle) {
    const tile = handle.closest(".tile"), i = Number(tile.dataset.i), c = R.detail.spec.clips[i];
    const left = handle.dataset.trim === "l", speed = c.speed || 1, x0 = e.clientX, pps = R.pps;
    const known = R.media && R.media.find((f) => f.rel === c.file);
    const limit = known && known.duration ? known.duration : Infinity;  // the server holds it inside the file anyway
    let start = c.start, end = c.end;
    e.preventDefault();
    tile.draggable = false;  // or the browser starts dragging the whole clip
    tile.classList.add("trimming");
    handle.setPointerCapture(e.pointerId);
    R.trimming = true;
    handle.onpointermove = (ev) => {
      const d = ((ev.clientX - x0) / pps) * speed;
      if (left) start = Math.min(Math.max(0, c.start + d), end - 0.1);
      else end = Math.max(Math.min(limit, c.end + d), start + 0.1);
      tile.style.width = `${(((end - start) / speed) * pps).toFixed(2)}px`;
      $(".tm", tile).textContent = clipTime({ start, end });
      drawWave($(".tw", tile), c, start, end);
      if (R.liveSeek) R.liveSeek(i, left ? start : Math.max(start, end - 0.04), true);
    };
    handle.onpointerup = handle.onpointercancel = () => {
      handle.onpointermove = handle.onpointerup = handle.onpointercancel = null;
      R.trimming = false;
      tile.draggable = true;
      tile.classList.remove("trimming");
      if (r3(start) !== c.start || r3(end) !== c.end) clipEdit({ op: "trim", index: i, start: r3(start), end: r3(end) });
      else { renderStrip(); if (R.liveSettle) R.liveSettle(); }
    };
  }

  function insertAt(el, x) {
    const tiles = $$(".tile", el);
    let at = tiles.length;
    for (let k = 0; k < tiles.length; k++) {
      const r = tiles[k].getBoundingClientRect();
      if (x < r.left + r.width / 2) { at = k; break; }
    }
    return at;
  }

  function showMark(el, at) {
    $$(".tile", el).forEach((t, k) => {
      t.classList.toggle("mark-before", k === at);
      t.classList.toggle("mark-after", at === $$(".tile", el).length && k === at - 1);
    });
    el.classList.toggle("mark-empty", at === 0 && !$(".tile", el));
  }

  function clearMark(el) { $$(".tile", el).forEach((t) => t.classList.remove("mark-before", "mark-after")); el.classList.remove("mark-empty", "over"); }

  function wireStrip(el) {
    el.onpointerdown = (e) => { const h = e.target.closest(".trim"); if (h && !e.button) startTrim(e, h); };
    el.ondragstart = (e) => {
      const t = e.target.closest(".tile");
      if (!t) return;
      e.dataTransfer.setData(MIME_CLIP, t.dataset.i);
      const clip = R.detail && R.detail.spec.clips[Number(t.dataset.i)];
      if (clip) setPath(e, clip.file);
      e.dataTransfer.effectAllowed = "copyMove";  // move within the strip, copy out into a terminal
      t.classList.add("dragging");
    };
    el.ondragend = () => { $$(".tile", el).forEach((t) => t.classList.remove("dragging")); clearMark(el); };
    el.ondragover = (e) => {
      const types = e.dataTransfer.types;
      if (types.includes(MIME_SOUND)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; el.classList.add("over"); return; }
      if (!types.includes(MIME_MEDIA) && !types.includes(MIME_CLIP) && !types.includes(MIME_REEL)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = types.includes(MIME_CLIP) ? "move" : "copy";
      el.classList.add("over");
      showMark(el, insertAt(el, e.clientX));
    };
    el.ondragleave = (e) => { if (!el.contains(e.relatedTarget)) clearMark(el); };
    el.ondrop = (e) => {
      e.preventDefault();
      const at = insertAt(el, e.clientX);
      clearMark(el);
      const sound = e.dataTransfer.getData(MIME_SOUND);
      if (sound) { setMusic(sound); return; }
      const rel = e.dataTransfer.getData(MIME_MEDIA), from = e.dataTransfer.getData(MIME_CLIP), reel = e.dataTransfer.getData(MIME_REEL);
      if (rel) clipEdit({ op: "add", file: rel, index: at });
      else if (reel) clipEdit({ op: "add", reel, index: at });
      else if (from !== "") {
        const f = Number(from), to = at > f ? at - 1 : at;
        if (to !== f) clipEdit({ op: "move", from: f, to });
      }
    };
    el.onclick = (e) => {
      if (e.target.closest(".trim")) return;
      const del = e.target.closest("[data-del]");
      if (del) { e.stopPropagation(); clipEdit({ op: "remove", index: Number(del.dataset.del) }); return; }
      const t = e.target.closest(".tile");
      selectClip(t ? Number(t.dataset.i) : -1);  // a click beside the clips selects none
    };
    el.ondblclick = (e) => { const t = e.target.closest(".tile"); if (t) selectClip(Number(t.dataset.i)); };
  }

  // Dropping a media file on the phone preview appends it.
  function wireDrop(phone) {
    phone.ondragover = (e) => {
      if (![MIME_MEDIA, MIME_REEL, MIME_SOUND].some((m) => e.dataTransfer.types.includes(m))) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
      phone.classList.add("over");
    };
    phone.ondragleave = () => phone.classList.remove("over");
    phone.ondrop = (e) => {
      e.preventDefault();
      phone.classList.remove("over");
      const rel = e.dataTransfer.getData(MIME_MEDIA), reel = e.dataTransfer.getData(MIME_REEL), sound = e.dataTransfer.getData(MIME_SOUND);
      if (sound) setMusic(sound);
      else if (rel) clipEdit({ op: "add", file: rel });
      else if (reel) clipEdit({ op: "add", reel });
    };
  }

  // With no reel open there is no strip or preview: a media file dropped on the stage starts a reel.
  function wireNew(stage) {
    const box = $(".drop-new", stage);
    stage.ondragover = (e) => {
      if (!e.dataTransfer.types.includes(MIME_MEDIA)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
      box.classList.add("over");
    };
    stage.ondragleave = (e) => { if (!stage.contains(e.relatedTarget)) box.classList.remove("over"); };
    stage.ondrop = async (e) => {
      e.preventDefault();
      box.classList.remove("over");
      const rel = e.dataTransfer.getData(MIME_MEDIA);
      if (!rel) return;
      try {
        const { slug } = await post("/api/reel/new", { file: rel });
        await loadList();
        await select(slug);
        const v = $("#reel-video");
        if (v) v.play().catch(() => {});  // the drop is a click as far as the browser cares: start playing
      } catch (err) {
        toast(err.message, true);
      }
    };
  }

  function selectClip(i) {
    R.sel = i;
    $$("#clip-strip .tile").forEach((t) => t.classList.toggle("on", Number(t.dataset.i) === i));
    if (i < 0) $$("#reel-inspector .edit.sel").forEach((x) => x.classList.remove("sel"));
    // Keys go to the timeline, not to a field left focused: Delete removes the clip, not a character.
    if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
    const box = $(`#reel-inspector [data-clip="${i}"]`);
    if (box) {
      box.scrollIntoView({ behavior: "smooth", block: "center" });
      $$("#reel-inspector .edit.sel").forEach((x) => x.classList.remove("sel"));
      box.classList.add("sel");
    }
  }

  async function clipEdit(body) {
    const slug = R.slug;
    try {
      await post("/api/reel/clips", { slug, ...body });
    } catch (e) {
      toast(e.message, true);
      return;
    }
    R.live = true;
    R.swap = false;
    if (body.op === "add") R.playNext = true;  // a dropped file starts playing at once
    if (body.op === "add") R.sel = body.index === undefined ? R.detail.spec.clips.length : body.index;
    else if (body.op === "remove") R.sel = -1;
    else if (body.op === "move") R.sel = body.to;
    else R.sel = body.op === "split" ? body.index + 1 : body.index;  // after a split the playhead stays at the cut
    await refresh(true);
    if (body.reel) loadMedia().catch(() => {});  // the reel's video is a new media file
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
      ${s.captions.source === "words.json" ? `<div class="row" style="margin-top:8px"><button id="reel-transcribe">${d.has_words ? "Re-transcribe captions" : "Transcribe captions"}</button></div>` : ""}
      <h2>Post</h2>
      <label>Caption</label><textarea data-path="post.caption" rows="4">${esc(s.post.caption)}</textarea>
      <label>Hashtags</label><input data-path="post.hashtags" type="text" value="${esc(s.post.hashtags.join(" "))}">
      <div class="row" style="margin-top:8px"><button id="reel-post" class="primary">Post</button><button id="reel-copy">Copy caption</button></div>
      <h2>Clips</h2>
      ${s.clips.map((c, i) => `<div class="edit ${i === R.sel ? "sel" : ""}" data-clip="${i}"><div class="small"><b>${i + 1}.</b> ${esc(c.file)}</div></div>`).join("")
        || '<div class="small muted">No clips.</div>'}
      <h2>Music</h2>
      ${s.music ? `<div class="row small"><span class="music-name" title="${esc(s.music.file)}">${esc(s.music.file)}</span><span class="spacer"></span><button id="reel-music-off">Remove</button></div>
        <label>Volume (0 to 2)</label><input data-path="music.volume" type="number" min="0" max="2" step="0.05" value="${s.music.volume}">`
        : '<div class="small muted">None. Drag a sound from the Audio tab onto the preview.</div>'}
      <h2>Revise with an agent</h2>
      ${reviseBlock()}`;
    const off = $("#reel-music-off");
    if (off) off.onclick = () => setMusic(null);
    $$("[data-path]", el).forEach((input) => input.addEventListener("change", () => save(input)));
    $("#reel-copy").onclick = () => copyText(d.caption_text).catch((e) => toast(e.message, true));
    // Posting is planned on the Schedule page: open its form with this reel picked, where "when" and "how" are chosen.
    $("#reel-post").onclick = () => Pages.schedule.plan(d.slug);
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
    // A render made elsewhere (an agent, the command line) landed: show it instead of the source files.
    const seen = cur ? `${cur.slug}|${cur.video}` : "";
    if (R.seen && seen !== R.seen && cur && cur.video && R.seen.startsWith(`${cur.slug}|`)) R.live = false;
    R.seen = seen;
    const active = document.activeElement;
    const typing = active && active.closest && active.closest("#reel-inspector") && /INPUT|TEXTAREA/.test(active.tagName);
    const video = $("#reel-video");
    const playing = video && !video.paused;
    if (R.trimming) return;
    if (force || (sig !== R.sig && !typing && !playing)) {
      R.sig = sig;
      await loadDetail();
      renderStage();
      renderInspector();
    }
  }

  // ---- for programs driving the window (bridge.js): what the page shows, and its controls by name ----
  function state() {
    const v = $("#reel-video"), d = R.detail && !R.detail.error ? R.detail : null;
    return {
      reel: R.slug, tab: R.tab, media_filter: R.filter, clips: d ? d.spec.clips.length : 0, selected_clip: R.sel,
      preview: !v ? "none" : v.dataset.live ? "clips" : "render", playing: Boolean(v && !v.paused),
      time: headTime(), duration: v && !v.dataset.live && v.duration ? v.duration : reelLen(),
      zoom: R.zoom, platform_ui: R.pui, safe_zone: R.safe, error: R.detail && R.detail.error ? R.detail.error : "",
    };
  }

  function setInput(sel, value, event) {
    const el = $(sel);
    if (!el) throw new Error("open a reel first");
    if (el.type === "checkbox") el.checked = Boolean(value); else el.value = value;
    el.dispatchEvent(new Event(event, { bubbles: true }));
  }

  const ACTS = {
    async select_reel(a) {
      if (!R.list.some((r) => r.slug === a.slug)) { await loadList(); if (!R.list.some((r) => r.slug === a.slug)) throw new Error(`there is no reel named ${a.slug}`); }
      await select(a.slug);
    },
    tab(a) { if (!["reels", "media", "audio"].includes(a.tab)) throw new Error("tab must be reels, media or audio"); setTab(a.tab); },
    select_clip(a) {
      const n = R.detail && !R.detail.error ? R.detail.spec.clips.length : 0, i = a.index ?? -1;
      if (!Number.isInteger(i) || i < -1 || i >= n) throw new Error(`index must be -1 (none) to ${n - 1}`);
      selectClip(i);
      if (i >= 0 && R.liveSeek) R.liveSeek(i, R.detail.spec.clips[i].start);
    },
    async playback(a) {
      const v = $("#reel-video"), img = $("#reel-still");
      if (!v) throw new Error("there is nothing to play");
      const want = a.action === "toggle" ? v.paused : a.action === "play";
      if (!["play", "pause", "toggle"].includes(a.action)) throw new Error("action must be play, pause or toggle");
      if (v.hidden && img) { if (a.action === "toggle") img.click(); }
      else if (want) await v.play();
      else v.pause();
    },
    seek(a) { if (typeof a.seconds !== "number") throw new Error("seconds must be a number"); seekReel(a.seconds); },
    split() { const b = $("#tl-split"); if (!b || b.disabled) throw new Error("there is no playhead to split at"); b.click(); },
    options(a) {
      if (a.zoom !== undefined) setInput("#tl-zoom", a.zoom, "input");
      if (a.platform_ui !== undefined) setInput("#reel-pui", a.platform_ui, "change");
      if (a.safe_zone !== undefined) setInput("#reel-safe", a.safe_zone, "change");
      if (a.media_filter !== undefined) setInput("#media-filter", a.media_filter, "input");
    },
    async refresh() { await refresh(true); },
  };

  Pages.reels = {
    show() { if (!R.built) build(); refresh(true).catch((e) => toast(e.message, true)); },
    tick() { if (R.built) refresh().catch(() => {}); },
    state() { return R.built ? state() : {}; },
    async act(name, args) {
      if (!ACTS[name]) throw new Error(`the Reels page has no action ${name}`);
      if (!R.built) { build(); await refresh(true); }
      return ACTS[name](args);
    },
  };
})();
