"use strict";
// Storyboards: a reel planned scene by scene. Each scene is a text and its photos, dragged in from the
// library on the right (~/Pictures and ~/Downloads, newest added first). One music track, dragged from the
// library's Audio tab, plays under the whole storyboard. Everything saves by itself.
(() => {
  const LIB = "application/x-rs-library", PHOTO = "application/x-rs-photo", AUDIO = "application/x-rs-audio", REEL = "application/x-rs-reel";
  const SRC = { image: [["", "All"], ["pictures", "Pictures"], ["downloads", "Downloads"]], audio: [["", "All"], ["videos", "Videos"], ["music", "Music"], ["downloads", "Downloads"]] };
  // The setup of the whole reel, filled in before the scenes: [key, label, what to write, spans both columns].
  const FIELDS = [
    ["idea", "Main idea", "One sentence: what happens in this reel?", true],
    ["why", "Why", "What should the viewer feel, believe or do afterwards?"],
    ["audience", "Who it's for", "Who is watching, and what do they care about?"],
    ["hook", "Hook", "The first 1 to 3 seconds: what stops the scroll?"],
    ["ending", "Ending", "How it ends, and the call to action if there is one."],
    ["where", "Where", "The place and time of day every scene shares, unless a scene says otherwise."],
    ["look", "Look", "The visual style: camera, lighting, colour, texture."],
    ["tone", "Tone", "The mood: funny, tense, warm, deadpan…"],
    ["avoid", "Avoid", "What must not appear: text on screen, extra people, logos…"],
    ["format", "Format", "Platform, shape and length, e.g. Instagram Reel, 9:16, 20 s, voiceover and captions", true],
  ];
  // What a scene holds besides what happens in it: [key, label, what to write, spans both columns].
  const SCENE = [
    ["length", "Length", "How long it lasts, e.g. 5 s"],
    ["camera", "Shot and camera", "How close, from where, one move: close-up, low angle, slow push in"],
    ["who", "Who's in it", "The characters in this scene"],
    ["where", "Where and light", "Only what differs from the setup"],
    ["says", "Dialogue or voiceover", "What is said, word for word", true],
    ["sound", "Sound", "Music, sound effects, silence"],
    ["onscreen", "Text on screen", "Words the viewer reads"],
  ];
  // The Remix page: the reference reel remade with Higgsfield Genjutsu. [key, label, what it does].
  const RMODES = [
    ["motion", "Copy the motion onto my character", "Genjutsu Lite: your character does what the person in the reel does, moves and camera included. Needs 1 to 10 photos; the result is at most 15 s."],
    ["swap", "Swap someone or something in the reel", "Genjutsu replace: the reel's own footage stays, and the person, product or object you name is replaced by the one in your photos. Needs 1 to 10 photos; the part used must be 4 to 30 s."],
    ["style", "Redraw the reel in a look", "Genjutsu Styles: every frame is redrawn in a named look (Knitted Yarn World, Rounded Toy CGI…), motion and framing kept. Photos are optional, up to 5; the part used must be 4 to 30 s."],
  ];
  const RFIELDS = [
    ["background", "Background and setting", "Keep the reel's, or describe the new place"],
    ["lighting", "Lighting", "Keep the reel's, or: golden hour, neon night, soft studio…"],
    ["voice", "Voice and sound", "Keep the reel's sound, mute it, or describe the new voice and what it says"],
    ["style", "Look or style", "Photoreal, anime, 3D toy… For a redraw, the name of the Genjutsu style"],
    ["who", "Who or what changes", "The dancer becomes my character; the can becomes my bottle…"],
    ["part", "Part of the reel", "Which seconds to remix, e.g. 0:03 to 0:15. Empty: the whole reel, up to the longest the mode allows"],
    ["keep", "Must stay the same", "Timing, camera moves, text on screen, outfits…"],
    ["avoid", "Avoid", "Watermarks, the creator's face or name, logos, extra people…"],
  ];
  // What happens to Genjutsu's result before it counts as done. [value, label]
  const RFINISH = [
    ["smooth", "Sync to the reel and smooth the motion (free, on this computer)"],
    ["upscale", "Sync, smooth and upscale to 4K with Topaz (best; paid on Higgsfield)"],
    ["none", "Leave Genjutsu's result as it comes"],
  ];
  const FOLDER = { pictures: "Pictures", downloads: "Downloads", music: "Music", videos: "Videos" };
  const S = { built: false, skills: [], skillsDir: "", list: [], slug: localStorage.getItem("rs.board") || "", board: null, page: localStorage.getItem("rs.board.page") === "remix" ? "remix" : "board", dirty: false, timer: 0,
              chain: Promise.resolve(), trends: { items: [], query: "", limit: 21, seq: 0, stop() {} }, lib: { items: [], total: 0, kind: "image", source: "", loading: false, loaded: false } };
  const view = () => $("#view-storyboards");
  const newId = () => Math.random().toString(36).slice(2, 10).padEnd(8, "0");
  const photoUrl = (name, thumb) => `/api/storyboard/image?slug=${encodeURIComponent(S.slug)}&name=${encodeURIComponent(name)}${thumb ? "&thumb=1" : ""}`;

  function build() {
    view().innerHTML = `
      <div class="list" id="sb-side">
        <div class="row" style="padding:0 0 8px"><b>Storyboards</b><span class="spacer"></span><button id="sb-new" class="primary">New</button></div>
        <div id="sb-list"></div>
        <div class="sb-trends">
          <div class="row"><b>Reference reels</b><span class="spacer"></span><button id="sb-trends-refresh" class="ghost" title="Ask again">↻</button></div>
          <div class="tabs" id="sb-reels-mode"><button data-mode="trends">Trending</button><button data-mode="creators">Creators</button></div>
          <input id="sb-trends-q" type="search" placeholder="Search formats: dance, pet, product…" aria-label="Search trending reel formats" autocomplete="off">
          <div id="sb-creators" hidden>
            <form id="sb-creator-add" class="row"><input id="sb-creator-name" placeholder="@creator or their Instagram link" aria-label="Instagram creator to add" autocomplete="off"><button class="primary">Add</button></form>
            <div class="sb-chips" id="sb-creator-chips"></div>
            <div class="tabs" id="sb-creator-sort"><button data-sort="new">Newest</button><button data-sort="top">Most viewed</button></div>
          </div>
          <div class="muted small" id="sb-trends-note"></div>
          <div class="sb-trend-grid" id="sb-trend-grid"></div>
          <button id="sb-trends-more" class="sb-add small" hidden>Show more</button>
        </div>
      </div>
      <div class="sb-main" id="sb-main"></div>
      <div class="sb-lib">
        <div class="tabs" id="sb-kind">
          <button data-kind="image" aria-selected="true">Images</button><button data-kind="audio">Audio</button>
          <span class="spacer"></span><button id="sb-refresh" class="ghost" title="Look for new files">↻</button>
        </div>
        <form id="sb-mp3" class="dl" hidden>
          <div class="row"><input id="sb-mp3-url" type="url" placeholder="Instagram or YouTube link" aria-label="Link to download as an MP3" autocomplete="off">
            <button id="sb-mp3-go" class="primary">Get MP3</button></div>
          <div class="progress" id="sb-mp3-bar" hidden><i></i></div>
          <div class="small muted dl-note" id="sb-mp3-note">Saves only the sound, as an MP3 in downloads/.</div>
        </form>
        <div class="tabs" id="sb-src"></div>
        <div class="muted small" id="sb-lib-note">Drag an image onto a scene.</div>
        <div class="sb-grid" id="sb-grid"></div>
        <audio id="sb-preview" hidden></audio>
      </div>
      <dialog id="sb-zoom"><img alt=""><div class="row" style="margin-top:10px"><span class="muted small" id="sb-zoom-name"></span><span class="spacer"></span><button id="sb-zoom-close">Close</button></div></dialog>`;
    $("#sb-new").onclick = (e) => busy(e.currentTarget, createBoard);
    $("#sb-list").onclick = (e) => { const it = e.target.closest(".item"); if (it && it.dataset.slug !== S.slug) open(it.dataset.slug); };
    wireTrends();
    $("#sb-src").onclick = (e) => {
      const b = e.target.closest("button[data-src]");
      if (!b) return;
      S.lib.source = b.dataset.src;
      renderSrc();
      loadLibrary(true);
    };
    $("#sb-kind").onclick = (e) => {
      const b = e.target.closest("button[data-kind]");
      if (!b || b.dataset.kind === S.lib.kind) return;
      S.lib.kind = b.dataset.kind; S.lib.source = "";
      $$("#sb-kind button[data-kind]").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
      $("#sb-mp3").hidden = S.lib.kind !== "audio";
      renderSrc();
      loadLibrary(true);
    };
    renderSrc();
    // The Reels page's "Get MP3" box, here too: a link's sound lands in downloads/ and shows up at the top of Audio.
    const mp3Note = (text, err = false) => { const n = $("#sb-mp3-note"); n.textContent = text; n.className = err ? "small err dl-note" : "small muted dl-note"; };
    const followMp3 = async (first) => {
      const go = $("#sb-mp3-go"), bar = $("#sb-mp3-bar");
      go.disabled = true; bar.hidden = false;
      const tick = (j) => { $("i", bar).style.width = `${Math.round(j.progress * 100)}%`; mp3Note(`Downloading… ${Math.round(j.progress * 100)}%`); };
      tick(first);
      let job;
      try { job = await watchJob(first.id, tick); }
      catch (e) { job = { status: "failed", message: e.message }; }
      go.disabled = false; bar.hidden = true; $("i", bar).style.width = "0";
      if (job.status !== "done") { mp3Note(job.message || "The download failed.", true); return; }
      $("#sb-mp3-url").value = "";
      mp3Note(`Saved ${job.result.rel}`);
      if (S.lib.kind === "audio") { S.lib.source = ""; renderSrc(); loadLibrary(true); }  // newest first: it is at the top
    };
    $("#sb-mp3").onsubmit = async (e) => {
      e.preventDefault();
      const url = $("#sb-mp3-url").value.trim();
      if (!url || $("#sb-mp3-go").disabled) return;
      try { followMp3((await post("/api/media/download", { url, audio: true })).job); }
      catch (err) { mp3Note(err.message, true); }
    };
    // One started before a reload (here or on the Reels page) is still running: pick it up again.
    api("/api/jobs").then(({ jobs }) => { const j = jobs.find((x) => x.kind === "download-mp3" && x.status === "running"); if (j) followMp3(j); }).catch(() => {});
    const preview = $("#sb-preview");
    const marks = () => $$("#sb-grid .lib-audio").forEach((r) => { const on = !preview.paused && preview.dataset.key === r.dataset.source + "/" + r.dataset.rel; r.classList.toggle("playing", on); $("button", r).textContent = on ? "❚❚" : "▶"; });
    preview.onplay = preview.onpause = preview.onended = marks;
    $("#sb-refresh").onclick = () => loadLibrary(true);
    const grid = $("#sb-grid");
    grid.onscroll = () => { if (grid.scrollTop + grid.clientHeight > grid.scrollHeight - 600) loadLibrary(false); };
    grid.ondragstart = (e) => {
      const it = e.target.closest(".lib-item, .lib-audio");
      if (!it) return;
      e.dataTransfer.setData(it.classList.contains("lib-audio") ? AUDIO : LIB, JSON.stringify({ source: it.dataset.source, rel: it.dataset.rel }));
      e.dataTransfer.effectAllowed = "copy";
    };
    grid.onclick = (e) => {  // a sound's play button: hear it before using it
      const row = e.target.closest("button") && e.target.closest(".lib-audio");
      if (!row) return;
      const key = row.dataset.source + "/" + row.dataset.rel;
      if (preview.dataset.key === key && !preview.paused) { preview.pause(); return; }
      if (preview.dataset.key !== key) { preview.dataset.key = key; preview.src = row.dataset.url; }
      preview.play().catch((err) => toast(`Can't play this file: ${err.message}`, true));
    };
    $("#sb-zoom-close").onclick = () => $("#sb-zoom").close();
    $("#sb-zoom").onclick = (e) => { if (e.target.id === "sb-zoom") e.target.close(); };
    wireMain($("#sb-main"));
    S.built = true;
  }

  // ---- saving: one queue, so a save and a photo drop never cross ----
  function enqueue(fn) {
    S.chain = S.chain.then(fn).catch((e) => { toast(e.message, true); status("Not saved", true); });
    return S.chain;
  }
  function status(text, err = false) {
    const el = $("#sb-status");
    if (el) { el.textContent = text; el.className = err ? "err small" : "muted small"; }
  }
  const snapshot = () => ({ slug: S.slug, title: S.board.title.trim() || "Untitled storyboard", scenes: S.board.scenes, setup: S.board.setup, skills: S.board.skills, remix: S.board.remix });
  const slots = () => [...S.board.scenes, ...S.board.setup.characters, S.board.setup, S.board.remix];  // everything that holds photos
  const slotById = (id) => (id === "refs" ? S.board.setup : id === "remix" ? S.board.remix : slots().find((s) => s.id === id));
  const firstImage = (b) => ([...b.scenes, ...b.setup.characters, b.setup, b.remix].find((s) => s.images.length) || { images: [] }).images[0] || null;
  function touch() {
    S.dirty = true;
    status("Saving…");
    clearTimeout(S.timer);
    S.timer = setTimeout(flush, 600);
  }
  function flush() {
    clearTimeout(S.timer);
    if (!S.dirty || !S.board) return S.chain;
    return enqueue(async () => {
      // Read what to save now, not when it was asked for: a photo dropped meanwhile has joined the board by now,
      // and a save without it would make the server throw its copy away.
      if (!S.dirty || !S.board) return;
      S.dirty = false;
      const body = snapshot();
      await post("/api/storyboard/save", body);
      const row = S.list.find((b) => b.slug === body.slug);
      if (row) { row.title = body.title; row.scenes = body.scenes.length; row.image = firstImage(body); }
      renderList();
      if (!S.dirty) status("Saved");
      // A newly ticked skill has just been turned on for Claude and Codex: show it.
      if (body.skills.some((n) => { const k = S.skills.find((x) => x.name === n); return k && !k.enabled.length; })) loadSkills().catch(() => {});
    });
  }
  window.addEventListener("pagehide", () => {  // the window closing mid-sentence still keeps the words
    if (!S.dirty || !S.board) return;
    fetch("/api/storyboard/save", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json", "X-RS": "1" }, body: JSON.stringify(snapshot()) });
  });

  // ---- the list ----
  async function loadList() {
    S.list = (await api("/api/storyboards")).storyboards;
    renderList();
    if (!S.board) {
      const want = S.list.find((b) => b.slug === S.slug) || S.list[0];
      if (want) await open(want.slug); else renderBoard();
    }
  }
  function renderList() {
    $("#sb-list").innerHTML = S.list.map((b) => `
      <div class="item ${b.slug === S.slug ? "on" : ""}" data-slug="${esc(b.slug)}">
        <div class="thumb"${b.image ? ` style="background-image:url('/api/storyboard/image?slug=${encodeURIComponent(b.slug)}&name=${encodeURIComponent(b.image)}&thumb=1')"` : ""}></div>
        <div style="min-width:0"><div class="t">${esc(b.title)}</div><div class="s">${b.scenes} scene${b.scenes === 1 ? "" : "s"}</div></div>
      </div>`).join("") || '<div class="muted small" style="padding:8px">No storyboard yet.</div>';
  }
  async function open(slug) {
    await flush();
    const { storyboard } = await api(`/api/storyboard?slug=${encodeURIComponent(slug)}`);
    S.slug = slug;
    S.board = storyboard;
    localStorage.setItem("rs.board", slug);
    renderList();
    renderBoard();
  }
  async function createBoard() {
    await flush();
    const { slug, storyboard } = await post("/api/storyboard/new", { title: "Untitled storyboard" });
    S.slug = slug;
    S.board = storyboard;
    localStorage.setItem("rs.board", slug);
    S.list = (await api("/api/storyboards")).storyboards;
    renderList();
    renderBoard();
    const t = $("#sb-title");
    t.focus(); t.select();
  }
  async function deleteBoard() {
    if (!confirm(`Delete the storyboard “${S.board.title}”? It moves to the workspace's .trash folder.`)) return;
    clearTimeout(S.timer);
    S.dirty = false;
    await S.chain;
    await post("/api/storyboard/delete", { slug: S.slug });
    toast("Storyboard deleted");
    S.board = null; S.slug = "";
    localStorage.removeItem("rs.board");
    await loadList();
  }

  // ---- reference reels: trending formats (MakeViral's free list), played on hover, dragged onto the storyboard ----
  // Two lists share the grid: trending formats (MakeViral's free list) and the recent reels of creators you saved
  // (Instagram's official lookup). A card is a still picture. One video element serves them all: it moves into the
  // card under the pointer and plays with sound, and lets go of what it downloaded when the pointer leaves, so a
  // long list costs no more memory than a short one. Cards off screen are neither laid out nor painted.
  const PAGE_TRENDS = 21, MAX_TRENDS = 50;  // rows of three; 50 is all the trends API gives
  const compact = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}K` : String(n));
  const ago = (iso) => { const d = Math.floor((Date.now() - Date.parse(iso)) / 864e5); return Number.isNaN(d) ? "" : d < 1 ? "today" : d < 30 ? `${d} d ago` : d < 365 ? `${Math.floor(d / 30)} mo ago` : `${Math.floor(d / 365)} y ago`; };
  const trendCard = (t) => ({ key: t.slug, title: t.name, tip: t.summary, poster: t.poster, video: t.video, badge: t.rank ? `#${t.rank}` : "",
    sub: `${t.seconds ? `${t.seconds} s` : ""}${t.creator ? `${t.seconds ? " · " : ""}@${t.creator}` : ""}`,
    ref: { url: t.video, title: t.name, by: t.creator, poster: t.poster, page: t.page, original: t.original } });
  // A reel's picture and video addresses expire, so the reference keeps its page link: that is what gets watched.
  const reelCard = (r, by) => { const line = r.caption.split("\n")[0].trim(); return { key: r.id, title: line || "Reel", tip: `${r.caption}${r.video ? "" : "\n\nInstagram gives no preview for this reel: open it from its link."}`, poster: r.poster, video: r.video,
    badge: r.views == null ? "" : `▶ ${compact(r.views)}`, sub: [ago(r.posted), r.likes == null ? "" : `♥ ${compact(r.likes)}`].filter(Boolean).join(" · "),
    ref: { url: r.url, title: line.slice(0, 120), by, poster: "", page: "", original: "" } }; };
  const cardHtml = (c) => `
      <div class="sb-trend${c.video ? "" : " still-only"}" draggable="true" tabindex="0" data-key="${esc(c.key)}" title="${esc(c.tip)}">
        ${c.poster ? `<img src="${esc(c.poster)}" alt="" loading="lazy" decoding="async" draggable="false" referrerpolicy="no-referrer">` : '<div class="still"></div>'}
        ${c.badge ? `<span class="rank">${esc(c.badge)}</span>` : ""}
        <button class="use" data-use="${esc(c.key)}" title="Use as this storyboard's reference reel">Use</button>
        <div class="t">${esc(c.title)}</div>
        <div class="s">${esc(c.sub)}</div>
      </div>`;
  function wireTrends() {
    const T = S.trends, grid = $("#sb-trend-grid");
    Object.assign(T, { limit: PAGE_TRENDS, mode: localStorage.getItem("rs.board.reels") === "creators" ? "creators" : "trends", creators: [], connected: true,
                       creator: localStorage.getItem("rs.board.creator") || "", reels: [], after: "", sort: "new" });
    const player = Object.assign(document.createElement("video"), { loop: true, playsInline: true, preload: "auto" });
    player.setAttribute("draggable", "false");
    let timer = 0, wait = 0, on = null;
    const stop = () => {
      clearTimeout(wait);
      if (!on) return;
      on.classList.remove("playing");
      on = null;
      player.pause();
      player.removeAttribute("src");
      player.load();  // drops the buffered video
      player.remove();
    };
    T.stop = stop;
    const cardOf = (el) => { const c = el && el.closest && el.closest(".sb-trend"); return c ? [c, T.items.find((x) => x.key === c.dataset.key)] : [null, null]; };
    const start = (card, c) => {
      if (card === on) return;
      stop();
      if (!c || !c.video) return;
      // A short wait: the pointer crossing the list on its way elsewhere downloads nothing.
      wait = setTimeout(() => {
        if (!card.isConnected) return;
        on = card;
        player.muted = false;
        player.src = c.video;
        card.prepend(player);
        player.onplaying = () => { if (on === card) card.classList.add("playing"); };
        player.play().catch((e) => {
          if (on !== card || e.name !== "NotAllowedError") return;
          player.muted = true;  // sound needs one click in the window first: play silently until then
          player.play().catch(() => {});
        });
      }, 140);
    };
    $("#sb-trends-q").oninput = (e) => { clearTimeout(timer); timer = setTimeout(() => { T.query = e.target.value.trim(); T.limit = PAGE_TRENDS; loadTrends(); }, 350); };
    $("#sb-trends-refresh").onclick = () => (T.mode === "trends" ? loadTrends() : loadCreator(true, true));
    $("#sb-trends-more").onclick = () => { if (T.mode === "trends") { T.limit = Math.min(MAX_TRENDS, T.limit + PAGE_TRENDS); loadTrends(); } else loadCreator(false); };
    $("#sb-reels-mode").onclick = (e) => { const b = e.target.closest("button[data-mode]"); if (b && b.dataset.mode !== T.mode) { T.mode = b.dataset.mode; localStorage.setItem("rs.board.reels", T.mode); showReels(); } };
    $("#sb-creator-sort").onclick = (e) => { const b = e.target.closest("button[data-sort]"); if (b && b.dataset.sort !== T.sort) { T.sort = b.dataset.sort; renderReels(false); } };
    $("#sb-creator-add").onsubmit = (e) => {
      e.preventDefault();
      const box = $("#sb-creator-name"), name = box.value.trim();
      if (!name) return;
      busy($("button", e.currentTarget), async () => {
        const before = T.creators;
        const d = await post("/api/storyboard/creators", { username: name });
        box.value = "";
        T.creators = d.creators;
        T.creator = d.creators.find((n) => !before.includes(n)) || T.creator || d.creators[0] || "";
        localStorage.setItem("rs.board.creator", T.creator);
        renderChips(); loadCreator(true);
      });
    };
    $("#sb-creator-chips").onclick = (e) => {
      const chip = e.target.closest(".sb-chip");
      if (!chip) return;
      if (e.target.closest(".x")) {
        post("/api/storyboard/creators", { username: chip.dataset.name, remove: true }).then((d) => {
          T.creators = d.creators;
          if (T.creator === chip.dataset.name) { T.creator = d.creators[0] || ""; localStorage.setItem("rs.board.creator", T.creator); loadCreator(true); }
          renderChips();
        }).catch((err) => toast(err.message, true));
        return;
      }
      if (chip.dataset.name === T.creator) return;
      T.creator = chip.dataset.name; localStorage.setItem("rs.board.creator", T.creator);
      renderChips(); loadCreator(true);
    };
    grid.addEventListener("mouseover", (e) => { const [el, c] = cardOf(e.target); if (el) start(el, c); });
    grid.addEventListener("mouseout", (e) => { const [el] = cardOf(e.target); if (el && !el.contains(e.relatedTarget)) stop(); });
    grid.addEventListener("focusin", (e) => { const [el, c] = cardOf(e.target); if (el) start(el, c); });
    grid.addEventListener("focusout", (e) => { const [el] = cardOf(e.target); if (el && !el.contains(e.relatedTarget)) stop(); });
    document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
    grid.ondragstart = (e) => {
      const [, c] = cardOf(e.target);
      if (!c) return;
      stop();
      e.dataTransfer.setData(REEL, JSON.stringify(c.ref));
      e.dataTransfer.effectAllowed = "copy";
    };
    grid.onclick = (e) => {  // no mouse to drag with: the button does the same
      const b = e.target.closest("button[data-use]"), c = b && T.items.find((x) => x.key === b.dataset.use);
      if (!c) return;
      if (!S.board) { toast("Open or make a storyboard first", true); return; }
      setReference(c.ref);
    };
  }
  function note(text, err = false) { const n = $("#sb-trends-note"); n.textContent = text; n.className = err ? "err small" : "muted small"; }
  // Shows `cards`. A longer list that starts with the cards already there keeps them (and their loaded pictures).
  function renderCards(cards, more) {
    const T = S.trends, grid = $("#sb-trend-grid"), had = $$(".sb-trend", grid).map((c) => c.dataset.key);
    const grows = had.length > 0 && had.length <= cards.length && had.every((k, i) => cards[i].key === k);
    T.items = cards;
    if (grows) grid.insertAdjacentHTML("beforeend", cards.slice(had.length).map(cardHtml).join(""));
    else { T.stop(); grid.innerHTML = cards.map(cardHtml).join(""); }
    $("#sb-trends-more").hidden = !more;
  }
  function showReels() {
    const T = S.trends, creators = T.mode === "creators";
    $$("#sb-reels-mode button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.mode === T.mode)));
    $("#sb-trends-q").hidden = creators;
    $("#sb-creators").hidden = !creators;
    T.seq++;
    renderCards([], false);
    if (creators) loadCreators(); else loadTrends();
  }
  async function loadTrends() {
    const T = S.trends, seq = ++T.seq;
    note("Loading…");
    let d;
    try { d = await api(`/api/storyboard/trends?limit=${T.limit}&query=${encodeURIComponent(T.query)}`); }
    catch (e) { d = { trends: [], more: false, error: e.message }; }
    if (seq !== T.seq || T.mode !== "trends") return;
    renderCards(d.trends.map(trendCard), d.more && T.limit < MAX_TRENDS);
    if (d.error) note(`${d.error}.${d.stale ? " Showing the last list." : " Storyboards work without it: drop any reel's link on the Setup."}`, true);
    else note(T.items.length ? "Hover to play with sound. Drag one onto the storyboard." : "No format matches that.");
  }
  function renderChips() {
    const T = S.trends;
    $("#sb-creator-chips").innerHTML = T.creators.map((n) => `<span class="sb-chip${n === T.creator ? " on" : ""}" data-name="${esc(n)}"><button class="name" title="Show @${esc(n)}'s reels">@${esc(n)}</button><button class="x" title="Take @${esc(n)} off the list">×</button></span>`).join("");
    $("#sb-creator-sort").hidden = !T.creators.length;
    $$("#sb-creator-sort button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.sort === T.sort)));
  }
  async function loadCreators() {
    const T = S.trends, seq = T.seq;
    note("Loading…");
    let d;
    try { d = await api("/api/storyboard/creators"); } catch (e) { note(e.message, true); return; }
    if (seq !== T.seq || T.mode !== "creators") return;
    T.creators = d.creators; T.connected = d.connected;
    if (!T.creators.includes(T.creator)) T.creator = T.creators[0] || "";
    renderChips();
    $("#sb-creator-add").hidden = !d.connected;
    if (!d.connected) { note("Creator lookup isn't set up on this computer: it needs an Instagram lookup token in ~/.config/reelcut/instagram-discovery.json. Any reel's link still works: drop it on the Setup.", true); return; }
    if (!T.creator) { note("Add a creator you like to browse their reels. Only business and creator accounts can be read."); return; }
    loadCreator(true);
  }
  async function loadCreator(reset, fresh = false) {
    const T = S.trends, seq = ++T.seq, name = T.creator;
    if (!name) { T.reels = []; renderCards([], false); note("Add a creator you like to browse their reels."); return; }
    if (reset) { T.reels = []; T.after = ""; renderCards([], false); }
    note("Loading…");
    let d;
    try { d = await api(`/api/storyboard/creator?username=${encodeURIComponent(name)}${reset ? "" : `&after=${encodeURIComponent(T.after)}`}${fresh ? "&fresh=1" : ""}`); }
    catch (e) { d = { reels: [], after: "", error: e.message, creator: { username: name } }; }
    if (seq !== T.seq || T.mode !== "creators" || name !== T.creator) return;
    const have = new Set(T.reels.map((r) => r.id));
    T.reels = T.reels.concat(d.reels.filter((r) => !have.has(r.id)));
    T.after = d.after || "";
    T.who = d.creator || { username: name };
    renderReels(true, d);
  }
  function renderReels(keep, d = {}) {
    const T = S.trends, list = T.sort === "top" ? [...T.reels].sort((a, b) => (b.views || 0) - (a.views || 0)) : T.reels;
    $$("#sb-creator-sort button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.sort === T.sort)));
    if (!keep) $("#sb-trend-grid").innerHTML = "";
    renderCards(list.map((r) => reelCard(r, T.creator)), Boolean(T.after));
    if (d.error) { note(`${d.error}.${d.stale ? " Showing the last list." : ""}`, true); return; }
    const who = T.who || {}, quiet = T.reels.filter((r) => !r.video).length;
    note(T.reels.length ? `@${who.username || T.creator}${who.followers == null ? "" : ` · ${compact(who.followers)} followers`} · ${T.reels.length} reel${T.reels.length === 1 ? "" : "s"}${T.sort === "top" ? ", most viewed first" : ", newest first"}.${quiet ? ` ${quiet} ha${quiet === 1 ? "s" : "ve"} no preview.` : ""} Hover to play; drag one onto the storyboard.` : `No reels among @${T.creator}'s latest posts.${T.after ? " Show more looks further back." : ""}`);
  }
  // The storyboard's reference reel, at the top of the Setup: a trending format dragged from the left, or any reel's
  // link dropped or pasted. The copied storyboard tells the agent to watch it first.
  const asLink = (text) => { try { const u = new URL(String(text).trim().split(/\s/)[0]); return /^https?:$/.test(u.protocol) ? u.href : ""; } catch { return ""; } };
  function refHtml() {
    const r = S.board.setup.reference;
    if (!r) return `<div class="sb-ref empty" id="sb-ref"><span>Reference reel: drag one from the left, drop a link to any reel, or paste it here.</span><input id="sb-ref-url" type="url" placeholder="Instagram, TikTok or YouTube link, or a video address" aria-label="Link to the reference reel" autocomplete="off"></div>`;
    const direct = /\.(mp4|webm|mov)(\?|#|$)/i.test(r.url);
    return `<div class="sb-ref" id="sb-ref">
      ${direct ? `<video src="${esc(r.url)}"${r.poster ? ` poster="${esc(r.poster)}"` : ""} muted loop playsinline controls preload="none"></video>` : r.poster ? `<img src="${esc(r.poster)}" alt="">` : `<div class="sb-ref-none">▶</div>`}
      <div class="sb-ref-about">
        <div class="row"><b>Reference reel</b><span class="spacer"></span><button class="ghost danger" id="sb-unref" title="Take the reference reel off">Remove</button></div>
        <div class="t">${esc(r.title || "A reel to follow")}${r.by ? ` <span class="muted">by @${esc(r.by)}</span>` : ""}</div>
        <a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.url)}</a>
        ${r.original ? `<a href="${esc(r.original)}" target="_blank" rel="noopener noreferrer">The original reel</a>` : ""}
        <div class="muted small">${S.page === "remix" ? "This is the reel that gets remixed. The Storyboard page shares it." : "Copy storyboard tells the agent to watch this first and follow its format."}</div>
      </div></div>`;
  }
  function setReference(ref) {
    S.board.setup.reference = ref;
    const el = $("#sb-ref");
    if (el) el.outerHTML = refHtml();
    touch();
    if (ref && $("#sb-setup") && !$("#sb-setup").open) toast("Reference reel set (it is at the top of the Setup)");
  }

  // ---- the open storyboard ----
  function renderBoard() {
    const el = $("#sb-main");
    if (!S.board) {
      el.innerHTML = `<div class="empty-page" style="text-align:center"><p>Plan a reel scene by scene: what happens, and the photos that go with it.</p><button class="primary" id="sb-first">New storyboard</button></div>`;
      $("#sb-first").onclick = (e) => busy(e.currentTarget, createBoard);
      return;
    }
    el.innerHTML = `
      <div class="sb-head">
        <input id="sb-title" value="${esc(S.board.title)}" maxlength="120" placeholder="Storyboard title" aria-label="Storyboard title">
        <span id="sb-status" class="muted small">Saved</span>
        ${S.page === "remix" ? '<button id="sb-copy" title="Copy the remix as a job for Claude or Codex: the reel, your photos, the changes, and the Higgsfield steps. The agent quotes the credits and waits for your yes before it spends any">Copy remix</button>'
          : '<button id="sb-copy" title="Copy the setup and every scene as text, with the paths of the photos and the music. With a workflow skill ticked, the copy is the whole prompt of that workflow with this storyboard as its story">Copy storyboard</button>'}
        <button id="sb-delete" class="danger">Delete</button>
      </div>
      <div class="tabs" id="sb-page"><button data-page="board" aria-selected="${S.page !== "remix"}">Storyboard</button><button data-page="remix" aria-selected="${S.page === "remix"}" title="Remake the reference reel with Higgsfield Genjutsu, without writing a storyboard">Remix</button></div>`;
    if (S.page === "remix") { el.insertAdjacentHTML("beforeend", remixHtml()); $$("#sb-remix textarea").forEach(grow); return; }
    el.insertAdjacentHTML("beforeend", `
      <div id="sb-skills" class="card sb-skills"></div>
      <details id="sb-setup" class="card sb-setup"${localStorage.getItem("rs.board.setup") === "closed" ? "" : " open"}></details>
      <div id="sb-music" class="card sb-music"></div>
      <div id="sb-scenes"></div>
      <button id="sb-add" class="sb-add">+ Add scene</button>`);
    $("#sb-setup").ontoggle = (e) => { localStorage.setItem("rs.board.setup", e.currentTarget.open ? "open" : "closed"); $$("#sb-setup textarea").forEach(grow); };
    renderSetup();
    renderSkills();
    renderMusic();
    renderScenes();
  }
  // ---- the Remix page: the reference reel, the photos to put in, and what to change. It makes nothing itself:
  // "Copy remix" is a job for the agent, which quotes the credits and waits before it spends any.
  const remixMode = () => RMODES.find(([k]) => k === S.board.remix.mode) || RMODES[0];
  // Every size is offered on both pages. Not every model has every one: the agent's price check says when one is refused.
  const sizeOptions = (now) => [["480p", "480p (cheapest)"], ["720p", "720p"], ["1080p", "1080p (costs more)"], ["4k", "4K (costs the most)"]].map(([v, t]) => `<option value="${v}"${v === now ? " selected" : ""}>${t}</option>`).join("");
  function remixHtml() {
    const r = S.board.remix;
    return `
      <div id="sb-remix" class="card sb-setup sb-remix">
        <div class="row"><b>Remix with Higgsfield Genjutsu</b><span class="muted small">Nothing is generated or paid for here. Copy remix hands the job to the agent, which tells you the credits first.</span></div>
        ${refHtml()}
        <label>What to do</label>
        <div class="sb-skill-row" id="sb-remix-mode">${RMODES.map(([k, label, how]) =>
          `<label class="sb-skill${k === r.mode ? " on" : ""}" title="${esc(how)}"><input type="radio" name="sb-remix-mode" value="${k}"${k === r.mode ? " checked" : ""}> ${label}</label>`).join("")}</div>
        <div class="muted small sb-remix-how" id="sb-remix-how">${esc(remixMode()[2])}</div>
        <label>Photos of your character, product or object</label>
        <div class="slot" data-id="remix"><div class="holders">${holdersHtml(r.images, emptyText("remix"))}</div></div>
        <div class="sb-fields">${RFIELDS.map(([k, label, hint, wide]) => `
          <div${wide ? ' class="wide"' : ""}><label for="sb-r-${k}">${label}</label><textarea id="sb-r-${k}" data-r="${k}" rows="1" placeholder="${esc(hint)}">${esc(r[k])}</textarea></div>`).join("")}
        </div>
        <label for="sb-remix-size">Resolution</label>
        <select id="sb-remix-size">${sizeOptions(r.resolution)}</select>
        <label for="sb-remix-finish">Finish</label>
        <select id="sb-remix-finish">${RFINISH.map(([v, t]) => `<option value="${v}"${v === r.finish ? " selected" : ""}>${t}</option>`).join("")}</select>
      </div>`;
  }
  // The steps after Genjutsu, by the Finish chosen. Genjutsu returns 24 fps footage whose cuts drift up to ~0.2 s
  // behind the reel's (and so behind the reel's own sound): `reelcut remix-finish` puts it back on the reel's clock.
  function finishSteps(b, r) {
    if (r.finish === "none") return [];
    const cmd = "`reelcut remix-finish` (run reelcut the way AGENTS.md says)";
    const steps = [`8. Finish it on this computer with ${cmd}: \`reelcut remix-finish ${b.dir}/remix/source-cut.mp4 <result> -o ${b.dir}/remix/<result name>-finished.mp4\`. It finds the reel's cuts and beats in the result and maps the result onto the reel's timing, makes real in-between frames with RIFE (rife-ncnn-vulkan, never across a cut), and writes the reel's frame rate, length and own sound. It prints the largest drift before and after: after must be at most about 70 ms (two frames); if it is not, or fewer than three beats were synced, say so. Pull frames around each cut and in the fastest motion and look for ghosting or smearing.`];
    if (r.finish === "upscale") steps.push(`   Then upscale: upload the finished file and run upscale_video with provider topaz, resolution 2160p, aspect_ratio 9:16. It has no price preview: read the balance before and after and tell me what it cost. Download it, then run \`reelcut remix-finish ${b.dir}/remix/source-cut.mp4 <the upscaled file> -o ${b.dir}/remix/<result name>-4k.mp4 --no-smooth\` to put it back on the reel's clock and sound (an upscaler can move both). The -4k file is the one to use.`);
    return steps;
  }
  function asRemix() {
    const b = S.board, r = b.remix, ref = b.setup.reference, [mode, label] = remixMode(), cap = mode === "motion" ? "at most 15 s" : "4 to 30 s", max = mode === "motion" ? 15 : 30;
    const out = [`Remix a reel with Higgsfield Genjutsu: ${b.title}`, `Folder: ${b.dir}`, ""];
    if (ref) out.push(`Reel to remix: ${ref.url}`, ...(ref.title || ref.by ? [`It is ${ref.title ? `"${ref.title}"` : "a reel"}${ref.by ? ` by @${ref.by}` : ""}.`] : []), ...(ref.original ? [`The original reel: ${ref.original}`] : []));
    else out.push("Reel to remix: none is set yet. Ask me for its link before you do anything else.");
    out.push("", `What to do: ${label.toLowerCase()}.`);
    if (r.images.length) out.push(`My photos (${r.images.length}): what goes into the reel.`, ...r.images.map((n) => `  ${b.dir}/images/${n}`));
    else out.push(mode === "style" ? "No photo is given: redraw the reel as it is." : "No photo is given yet: ask me for the photos before you price or make anything.");
    RFIELDS.filter(([k]) => r[k].trim()).forEach(([k, name]) => out.push(`${name}: ${r[k].trim()}`));
    out.push(`Resolution: ${r.resolution} (if the model does not offer it, say so and use the nearest it has)`, "", "How to do it",
      "1. Read the `higgsfield-rules` skill if you have it, then load Higgsfield's own steps: get_preset_instructions with preset \"/genjutsu\". Where they differ from this text on tool names or limits, they are newer: follow them.",
      `2. Get the reel as a video file: a direct video address is downloaded as it is; a page link (Instagram, TikTok, YouTube) with Reel Studio's media_download or yt-dlp. Cut it with ffmpeg to the part named above (${cap} for this kind of remix). With no part named, use the whole reel and do not shorten it; only a reel longer than ${max} s is cut, to its first ${max} s, and then tell me what was left out. Keep the cut in ${b.dir}/remix/ as source-cut.mp4. Then measure the reel and the cut with ffprobe: the cut must be as long as the reel, or as the part named. Do not trust a cut that is already in the folder: measure it too, and make it again if its length is wrong.`,
      "3. Look before you write the prompt. You cannot watch motion or hear sound yourself: have the cut watched with the `gemini-watch` skill (who is in it, what they wear, what they do, the place, the light, the other people, the camera, the sound, any text on screen; if Gemini is out of quota, pull frames every second and look at them yourself). Look at my photos too: crop each to just the character or object (no borders, window edges, mouse cursor or other people) into the scratchpad, and upload the crops, not the originals.",
      "4. Upload the cut and my cropped photos to Higgsfield (media_upload, then the PUT, then media_confirm) and use the media ids it returns.",
      mode === "style"
        ? "5. Find the style with get_presets (source genjutsu, category genjutsu-styles, query: the look named above). If none matches, or no look is named, show me the list and let me pick; never substitute another. Price it with get_presets: its preset_id, the video, my photos as references and the resolution."
        : `5. Use generate_video with model \`${mode === "motion" ? "hf_mult_motion_control_flash" : "hf_mult_replace_object_flash"}\` (Genjutsu Lite): my photos as the image references and the cut as the one video. Genjutsu has no settings for the background, the light or the voice: its only inputs are the prompt, the media and the resolution. So write one plain prompt that says everything above, and say afterwards what the result did not follow.${mode === "swap" ? " If a Higgsfield rule or guard on this computer blocks this model, stop and tell me: do not reach the same thing through another tool." : ""}`,
      ...(mode === "style" ? [] : [
        "   The base is an EXACT copy of the reel: everything the fields above do not change stays as it is in the reel. Write the prompt in this shape, filled in from what was watched in step 3:",
        `   - "${mode === "swap" ? "Replace ONLY <the person or object, named by what they wear or look like in the reel and what they do> with the one in the reference image, in every shot from the first frame to the last." : "The person in the reference image does exactly what <the person in the reel> does, in every shot from the first frame to the last."}"`,
        "   - The reference look in full, item by item (hat, top, layers, trousers, shoes, jewellery, hair), and: \"Keep the face, hair and clothes identical in every frame, including in fast motion.\"",
        "   - \"Copy the original's exact motion, poses, gestures, timing and mouth movement.\"",
        "   - \"Change nothing else: keep the exact same <the place, named concretely: ground, buildings, signs, weather>, <the light and colours>, <every other person and object, named>, the same camera moves, framing, cuts and timing, and the same on-screen text.\" Leave out of this list only what a field above changes, and say that change instead.",
        "   - End with: \"Photorealistic, no restyling, no new lighting, no added people.\" (or the look named above, if one is). Never add a place, weather or mood the reel does not have and no field asks for.",
      ]),
      `6. Quote before you spend: ask for the price first (${mode === "style" ? "the cost get_presets returns" : "get_cost: true"}), tell me the model, the length of the cut beside the length of the reel (like \"21.3 s of 21.3 s\"), the resolution and the credits in one line, and wait for my yes. Then generate once: no variants, and no second try without asking.`,
      `7. Wait for it with jobs_wait and download the result into ${b.dir}/remix/ (an MP4 there shows up in Media by itself, unless its name starts with \"source\").`,
      ...finishSteps(b, r),
      `${r.finish === "none" ? 8 : 9}. Check it against the reel: frames every second side by side with the cut (same place, light, people, camera, text; the character the same in every frame), and the sound. Tell me the final file's path and everything that came out different from the reel, with timestamps.`);
    if (r.voice.trim()) out.push("About the voice: Genjutsu does not set one. Check what sound the result kept. If the voice still has to change, that is a second paid step (Higgsfield's dubbing workflow: get_preset_instructions with preset \"/dubbing\"): quote it on its own and wait for my yes.");
    return out.join("\n");
  }

  // ---- style skills: ticked ones are named in the copied storyboard and turned on for Claude and Codex ----
  async function loadSkills() {
    const d = await api("/api/storyboard/skills");
    S.skills = d.skills; S.skillsDir = d.dir;
    if (S.board) renderSkills();
  }
  const pickedSkills = () => S.board.skills.map((n) => S.skills.find((k) => k.name === n)).filter(Boolean);
  function renderSkills() {
    const el = $("#sb-skills");
    if (!el) return;
    const on = new Set(S.board.skills);
    const who = (k) => (k.enabled.length ? `On for ${k.enabled.map((a) => (a === "claude" ? "Claude" : "Codex")).join(" and ")}` : "Turned on for Claude and Codex when picked");
    // One plain list, one pick: a storyboard is made with a single skill.
    el.innerHTML = `<div class="row"><b>Style skill</b><span class="muted small">${on.size ? "Named in the copied storyboard" : "Pick the one skill this reel is made with"}</span><span class="spacer"></span><button class="ghost" id="sb-skills-open" title="${esc(S.skillsDir)}: a folder with a SKILL.md added here becomes one more skill">Open folder</button></div>`
      + (S.skills.length ? `<div class="sb-skill-row">${S.skills.map((k) =>
        `<label class="sb-skill${on.has(k.name) ? " on" : ""}" title="${esc(k.prompt)}&#10;&#10;${esc(who(k))}"><input type="checkbox" data-skill="${esc(k.name)}"${on.has(k.name) ? " checked" : ""}> ${esc(k.label)}</label>`).join("")}</div>`
        : '<div class="muted small">Loading…</div>');
    el.onchange = (e) => {
      const name = e.target.dataset.skill;
      if (!name) return;
      S.board.skills = e.target.checked ? [name] : [];  // picking one drops any other
      renderSkills();
      touch();
    };
    $("#sb-skills-open").onclick = (e) => busy(e.currentTarget, () => post("/api/storyboard/skills/open", {}));
  }
  const holdersHtml = (images, empty) => images.map((name) => `
      <div class="holder" draggable="true" data-name="${esc(name)}"><img src="${photoUrl(name, true)}" alt="" loading="lazy"><button class="x" data-act="unphoto" title="Take this photo off">×</button></div>`).join("") + `<div class="holder empty">${images.length ? "+" : empty}</div>`;
  const emptyText = (id) => (id === "refs" ? "Drop photos of the place or the look" : id === "remix" ? "Drop photos to put in the reel" : slotById(id) && "name" in slotById(id) ? "Drop photos of them" : "Drop photos here");
  function renderHolders(id) {
    const el = $(`.slot[data-id="${id}"] .holders`), s = slotById(id);
    if (el && s) el.innerHTML = holdersHtml(s.images, emptyText(id));
  }
  function setupCount() {
    const s = S.board.setup, n = FIELDS.filter(([k]) => s[k].trim()).length;
    $("#sb-setup-count").textContent = `${n} of ${FIELDS.length} filled${s.characters.length ? ` · ${s.characters.length} character${s.characters.length === 1 ? "" : "s"}` : ""}`;
  }
  function renderSetup() {
    const s = S.board.setup;
    $("#sb-setup").innerHTML = `
      <summary><b>Setup</b><span class="muted small">The whole reel, before any scene</span><span class="spacer"></span><span id="sb-setup-count" class="muted small"></span></summary>
      ${refHtml()}
      <div class="sb-fields">${FIELDS.map(([k, label, hint, wide]) => `
        <div${wide ? ' class="wide"' : ""}><label for="sb-f-${k}">${label}</label><textarea id="sb-f-${k}" data-f="${k}" rows="1" placeholder="${esc(hint)}">${esc(s[k])}</textarea></div>`).join("")}
      </div>
      <label for="sb-size">Resolution</label>
      <select id="sb-size" class="sb-size">${sizeOptions(s.resolution)}</select>
      <label>Reference photos for the place and the look</label>
      <div class="slot" data-id="refs"><div class="holders">${holdersHtml(s.images, emptyText("refs"))}</div></div>
      <label>Characters</label>
      <div id="sb-chars"></div>
      <button id="sb-addchar" class="sb-add small">+ Add character</button>`;
    renderChars();
    setupCount();
  }
  function renderChars() {
    $("#sb-chars").innerHTML = S.board.setup.characters.map((c) => `
      <div class="char slot" data-id="${esc(c.id)}">
        <div class="row"><input data-c="name" value="${esc(c.name)}" maxlength="120" placeholder="Name" aria-label="Character name"><button class="ghost danger" data-act="unchar" title="Remove this character">Remove</button></div>
        <textarea data-c="text" rows="1" placeholder="Who they are in the story, and how they look in every scene: age, face, hair, clothes." aria-label="Character description">${esc(c.text)}</textarea>
        <div class="holders">${holdersHtml(c.images, "Drop photos of them")}</div>
      </div>`).join("");
    $$("#sb-setup textarea").forEach(grow);
  }
  // The music card: the track as a waveform with two handles for the part the reel uses, and a player for that part.
  const M = { peaks: [], rate: 0, dur: 0, key: "", drag: null, raf: 0 };
  const clock = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;
  const musicEnd = () => (S.board.music.end == null ? M.dur : Math.min(S.board.music.end, M.dur || S.board.music.end));
  function renderMusic() {
    const m = S.board.music, el = $("#sb-music");
    if (m) { m.start = Number(m.start) || 0; m.end = m.end == null ? null : Number(m.end); }  // a board from before the trim has neither
    cancelAnimationFrame(M.raf);
    el.classList.toggle("empty", !m);
    el.innerHTML = m
      ? `<div class="row"><b>♪ Music</b><span class="sb-music-name" title="${esc(S.board.dir)}/music/${esc(m.file)}">${esc(m.name)}</span><span class="spacer"></span><button class="ghost danger" id="sb-unmusic" title="Take the music off this storyboard">Remove</button></div>
         <div class="sb-wave" id="sb-wave" title="Drag the two handles to choose the part of the track the reel uses. Click anywhere to listen from there.">
           <canvas></canvas>
           <div class="sb-wave-handle" data-h="start" role="slider" tabindex="0" aria-label="Where the music starts"></div>
           <div class="sb-wave-handle" data-h="end" role="slider" tabindex="0" aria-label="Where the music ends"></div>
         </div>
         <div class="row sb-wave-bar"><button id="sb-mplay" title="Play or pause the chosen part">▶</button><span id="sb-mtime" class="sb-music-name"></span><span class="spacer"></span><button class="ghost" id="sb-mwhole" title="Use the whole track again">Whole track</button></div>
         <audio id="sb-maudio" preload="metadata" src="/api/storyboard/music/file?slug=${encodeURIComponent(S.slug)}&v=${encodeURIComponent(m.file)}"></audio>`
      : `<span>♪ Music for the whole storyboard: drag a track here from the Audio tab on the right.</span>`;
    if (!m) return;
    const key = S.slug + "/" + m.file, audio = $("#sb-maudio");
    audio.addEventListener("play", () => { $("#sb-mplay").textContent = "❚❚"; tick(); });
    audio.addEventListener("pause", () => { $("#sb-mplay").textContent = "▶"; drawWave(); });
    audio.addEventListener("loadedmetadata", () => { if (!M.dur) { M.dur = audio.duration || 0; drawWave(); } audio.currentTime = S.board.music.start; });
    if (M.key === key) { drawWave(); return; }
    Object.assign(M, { peaks: [], rate: 0, dur: 0, key });
    drawWave();
    api(`/api/storyboard/music/peaks?slug=${encodeURIComponent(S.slug)}`).then((d) => {
      if (M.key !== key) return;
      Object.assign(M, { peaks: d.peaks, rate: d.rate, dur: d.duration || M.dur });
      drawWave();
    }).catch(() => {});
  }
  function tick() {
    const audio = $("#sb-maudio");
    if (!audio || audio.paused) return;
    if (M.dur && audio.currentTime >= musicEnd()) { audio.pause(); audio.currentTime = musicEnd(); return; }  // the chosen part only; play starts it over
    drawWave();
    M.raf = requestAnimationFrame(tick);
  }
  function drawWave() {
    const box = $("#sb-wave"), m = S.board && S.board.music;
    if (!box || !m) return;
    const c = $("canvas", box), w = box.clientWidth, h = box.clientHeight, dpr = window.devicePixelRatio || 1, css = getComputedStyle(box);
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    const g = c.getContext("2d"), dur = M.dur || 1, a = m.start / dur * w, b = musicEnd() / dur * w;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    g.fillStyle = css.getPropertyValue("--sel"); g.fillRect(a, 0, Math.max(b - a, 1), h);
    const per = M.peaks.length / w;
    for (let x = 0; x < w; x += 2) {
      let top = 0;
      for (let k = Math.floor(x * per); k < (x + 2) * per && k < M.peaks.length; k++) top = Math.max(top, M.peaks[k]);
      const bar = Math.max(1, top / 100 * (h - 6));
      g.fillStyle = css.getPropertyValue(x >= a && x <= b ? "--accent" : "--muted");
      g.globalAlpha = x >= a && x <= b ? 1 : 0.45;
      g.fillRect(x, (h - bar) / 2, 1.4, bar);
    }
    g.globalAlpha = 1;
    const audio = $("#sb-maudio");
    if (audio && M.dur && (audio.currentTime > 0 || !audio.paused)) { g.fillStyle = css.getPropertyValue("--fg"); g.fillRect(audio.currentTime / dur * w - 1, 0, 2, h); }
    const hs = $$(".sb-wave-handle", box), end = musicEnd();
    hs[0].style.left = `${Math.max(a, 7)}px`; hs[1].style.left = `${Math.min(b, w - 7)}px`;  // grabbable at the edges
    hs[0].setAttribute("aria-valuenow", m.start.toFixed(1)); hs[1].setAttribute("aria-valuenow", end.toFixed(1));
    hs.forEach((x) => { x.setAttribute("aria-valuemin", "0"); x.setAttribute("aria-valuemax", dur.toFixed(1)); });
    const whole = m.start === 0 && m.end == null;
    $("#sb-mtime").textContent = M.dur ? `${clock(m.start)} to ${clock(end)} · ${(end - m.start).toFixed(1)} s${whole ? " (whole track)" : ` of ${clock(M.dur)}`}` : "";
    $("#sb-mwhole").hidden = whole;
  }
  // Moves one end of the chosen part; at least a second stays. The end at the very end of the track means "to the end".
  function moveTrim(which, t) {
    const m = S.board.music, end = musicEnd();
    if (which === "start") m.start = Math.round(Math.max(0, Math.min(t, end - 1)) * 10) / 10;
    else { const e = Math.round(Math.max(m.start + 1, Math.min(t, M.dur)) * 10) / 10; m.end = e >= Math.floor(M.dur * 10) / 10 ? null : e; }
    const audio = $("#sb-maudio");
    if (which === "start") { audio.pause(); audio.currentTime = m.start; M.replay = true; }  // a moved start is heard from the new start
    else if (audio.currentTime > musicEnd()) { audio.pause(); audio.currentTime = musicEnd(); M.replay = true; }  // the end went past the playhead
    drawWave();
  }
  function saveTrim() {
    const slug = S.slug, { start, end } = S.board.music, audio = $("#sb-maudio");
    if (M.replay && audio) { M.replay = false; audio.currentTime = start; audio.play().catch(() => {}); }
    status("Saving…");
    enqueue(async () => {
      await post("/api/storyboard/music/trim", { slug, start, end });
      if (S.slug === slug && !S.dirty) status("Saved");
    });
  }
  function wireMusic(el) {
    const at = (e) => { const r = $("#sb-wave").getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * M.dur; };
    el.addEventListener("pointerdown", (e) => {
      const box = e.target.closest("#sb-wave");
      if (!box || !M.dur || e.button) return;
      const h = e.target.closest(".sb-wave-handle");
      if (h) { M.drag = h.dataset.h; box.setPointerCapture(e.pointerId); e.preventDefault(); return; }
      const audio = $("#sb-maudio"), t = at(e), start = S.board.music.start, end = musicEnd();
      if (t >= end) { audio.pause(); audio.currentTime = end; }  // a click outside the chosen part snaps to its nearer edge
      else { audio.currentTime = Math.max(t, start); audio.play().catch(() => {}); }
      drawWave();
    });
    el.addEventListener("pointermove", (e) => { if (M.drag) moveTrim(M.drag, at(e)); });
    const done = () => { if (M.drag) { M.drag = null; saveTrim(); } };
    el.addEventListener("pointerup", done);
    el.addEventListener("pointercancel", done);
    el.addEventListener("keydown", (e) => {
      const h = e.target.closest(".sb-wave-handle"), step = { ArrowLeft: -0.1, ArrowRight: 0.1, ArrowDown: -1, ArrowUp: 1 }[e.key];
      if (!h || !step || !M.dur) return;
      e.preventDefault();
      moveTrim(h.dataset.h, (h.dataset.h === "start" ? S.board.music.start : musicEnd()) + step * (e.shiftKey ? 10 : 1));
      clearTimeout(M.keyT); M.keyT = setTimeout(saveTrim, 500);
    });
    window.addEventListener("resize", drawWave);
  }
  function setMusic(item) {
    const slug = S.slug;
    status("Saving…");
    enqueue(async () => {
      const { storyboard } = await post("/api/storyboard/music", item ? { slug, source: item.source, rel: item.rel } : { slug });
      if (S.slug !== slug) return;
      S.board.music = storyboard.music;
      renderMusic();
      if (!S.dirty) status("Saved");
    });
  }
  function sceneHtml(s, i, n) {
    return `
      <div class="scene slot card${s.ai ? " ai" : ""}" data-id="${esc(s.id)}">
        <div class="row scene-head"><b>Scene ${i + 1}</b>
          <label class="inline scene-ai" title="Leave this scene to the AI: it invents what happens so it fits the setup and the scenes around it"><input type="checkbox" data-act="ai"${s.ai ? " checked" : ""}> Let AI imagine this scene</label><span class="spacer"></span>
          <button class="ghost" data-act="up" title="Move up"${i === 0 ? " disabled" : ""}>↑</button>
          <button class="ghost" data-act="down" title="Move down"${i === n - 1 ? " disabled" : ""}>↓</button>
          <button class="ghost danger" data-act="remove" title="Remove this scene">Remove</button></div>
        <div class="scene-ai-note muted small">The AI invents this scene to fit the setup and the scenes around it. Untick to write it yourself; what you had written is kept.</div>
        <textarea class="scene-text" placeholder="What happens: one clear action, start to finish." aria-label="Scene ${i + 1}: what happens">${esc(s.text)}</textarea>
        <div class="sb-fields">${SCENE.map(([k, label, hint, wide]) => `
          <div${wide ? ' class="wide"' : ""}><label>${label}<textarea data-s="${k}" rows="1" placeholder="${esc(hint)}">${esc(s[k] || "")}</textarea></label></div>`).join("")}
        </div>
        <div class="holders">${holdersHtml(s.images, "Drop photos here")}</div>
      </div>`;
  }
  const grow = (t) => { t.style.height = "auto"; t.style.height = `${t.scrollHeight + 2}px`; };
  function renderScenes() {
    const n = S.board.scenes.length;
    const all = n > 0 && S.board.scenes.every((s) => s.ai);
    $("#sb-scenes").innerHTML = (n && !all ? "" : `<div class="card sb-whole">${n ? "Every scene is left to the AI" : "There are no scenes"}: the AI imagines the whole reel from the Setup alone${n ? `, in ${n} scene${n === 1 ? "" : "s"}` : ""}.</div>`)
      + S.board.scenes.map((s, i) => sceneHtml(s, i, n)).join("");
    $$("#sb-scenes textarea").forEach(grow);
  }
  const sceneOf = (el) => { const c = el.closest(".scene"); return c ? S.board.scenes.find((s) => s.id === c.dataset.id) : null; };
  const slotOf = (el) => { const c = el.closest(".slot"); return (c && slotById(c.dataset.id)) || null; };

  function wireMain(el) {
    wireMusic(el);
    el.addEventListener("input", (e) => {
      if (e.target.id === "sb-title") { S.board.title = e.target.value; touch(); return; }
      if (e.target.dataset.r) { S.board.remix[e.target.dataset.r] = e.target.value; grow(e.target); touch(); return; }
      if (e.target.dataset.f) { S.board.setup[e.target.dataset.f] = e.target.value; grow(e.target); setupCount(); touch(); return; }
      if (e.target.dataset.c) { slotOf(e.target)[e.target.dataset.c] = e.target.value; if (e.target.matches("textarea")) grow(e.target); touch(); return; }
      const s = e.target.matches("textarea") && sceneOf(e.target);
      if (s) { s[e.target.dataset.s || "text"] = e.target.value; grow(e.target); touch(); }
    });
    el.addEventListener("change", (e) => {
      if (e.target.id === "sb-ref-url") {  // a pasted or typed link (change: on Enter or on leaving the box)
        const url = asLink(e.target.value);
        if (url) setReference({ url, title: "", by: "", poster: "", page: "", original: "" });
        else if (e.target.value.trim()) toast("That is not a link", true);
        return;
      }
      if (e.target.name === "sb-remix-mode") {
        S.board.remix.mode = e.target.value;
        $$("#sb-remix-mode .sb-skill").forEach((l) => l.classList.toggle("on", $("input", l).checked));
        $("#sb-remix-how").textContent = remixMode()[2];
        touch();
        return;
      }
      if (e.target.id === "sb-size") { S.board.setup.resolution = e.target.value; touch(); return; }
      if (e.target.id === "sb-remix-size") { S.board.remix.resolution = e.target.value; touch(); return; }
      if (e.target.id === "sb-remix-finish") { S.board.remix.finish = e.target.value; touch(); return; }
      const s = e.target.dataset.act === "ai" && sceneOf(e.target);
      if (s) { s.ai = e.target.checked; renderScenes(); touch(); }
    });
    el.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) {
        const img = e.target.closest(".holder[data-name]");
        if (img) { $("#sb-zoom img").src = photoUrl(img.dataset.name, false); $("#sb-zoom-name").textContent = `${S.board.dir}/images/${img.dataset.name}`; $("#sb-zoom").showModal(); }
        return;
      }
      if (b.id === "sb-add") {
        S.board.scenes.push({ id: newId(), text: "", ...Object.fromEntries(SCENE.map(([k]) => [k, ""])), ai: false, images: [] });
        renderScenes(); touch();
        const t = $("#sb-scenes .scene:last-child .scene-text");
        t.focus(); t.scrollIntoView({ block: "center", behavior: "smooth" });
      } else if (b.dataset.page) {
        if (b.dataset.page === S.page) return;
        S.page = b.dataset.page;
        localStorage.setItem("rs.board.page", S.page);
        renderBoard();
        if (!S.dirty) status("Saved");
        return;
      } else if (b.id === "sb-copy") busy(b, async () => copyText(S.page === "remix" ? asRemix() : await asPrompt()));
      else if (b.id === "sb-delete") busy(b, deleteBoard);
      else if (b.id === "sb-unmusic") setMusic(null);
      else if (b.id === "sb-unref") setReference(null);
      else if (b.id === "sb-mplay") { const a = $("#sb-maudio"); if (a.paused) { if (a.currentTime < S.board.music.start || a.currentTime >= musicEnd() - 0.05) a.currentTime = S.board.music.start; a.play().catch(() => {}); } else a.pause(); }
      else if (b.id === "sb-mwhole") { S.board.music.start = 0; S.board.music.end = null; drawWave(); saveTrim(); }
      else if (b.id === "sb-addchar") {
        if (S.board.setup.characters.length >= 12) { toast("A storyboard holds at most 12 characters", true); return; }
        S.board.setup.characters.push({ id: newId(), name: "", text: "", images: [] });
        renderChars(); setupCount(); touch();
        $("#sb-chars .char:last-child input").focus();
      }
      if (b.dataset.act === "unphoto") {
        const slot = slotOf(b);
        slot.images = slot.images.filter((x) => x !== b.closest(".holder").dataset.name);
        renderHolders(b.closest(".slot").dataset.id); touch();
        return;
      }
      if (b.dataset.act === "unchar") {
        const c = slotOf(b), people = S.board.setup.characters;
        people.splice(people.indexOf(c), 1);
        renderChars(); setupCount(); touch();
        return;
      }
      const s = b.dataset.act && sceneOf(b);
      if (!s) return;
      const list = S.board.scenes, i = list.indexOf(s);
      if (b.dataset.act === "remove") list.splice(i, 1); else if (b.dataset.act === "up" && i > 0) [list[i - 1], list[i]] = [list[i], list[i - 1]];
      else if (b.dataset.act === "down" && i < list.length - 1) [list[i + 1], list[i]] = [list[i], list[i + 1]];
      else return;
      renderScenes(); touch();
    });
    // photos: in from the library, or from one holder row (a scene, a character, the setup) to another
    el.addEventListener("dragstart", (e) => {
      const h = e.target.closest && e.target.closest(".holder[data-name]");
      if (!h) return;
      e.dataTransfer.setData(PHOTO, JSON.stringify({ from: h.closest(".slot").dataset.id, name: h.dataset.name }));
      e.dataTransfer.effectAllowed = "move";
    });
    const clear = () => $$(".over", el).forEach((c) => c.classList.remove("over"));
    el.addEventListener("dragover", (e) => {
      const card = e.target.closest(".slot"), types = e.dataTransfer.types;
      if (types.includes(AUDIO) && S.board && $("#sb-music")) {  // a track is for the whole storyboard: anywhere on it will do
        e.preventDefault();
        e.dataTransfer.dropEffect = "copy";
        $("#sb-music").classList.add("over");
        return;
      }
      const ref = $("#sb-ref");
      if (S.board && (types.includes(REEL) || (ref && ref.contains(e.target) && (types.includes("text/uri-list") || types.includes("text/plain"))))) {
        e.preventDefault();  // a trending format is for the whole storyboard: anywhere on it will do. A link: on the spot itself
        e.dataTransfer.dropEffect = "copy";
        if (ref && !ref.classList.contains("over")) { clear(); ref.classList.add("over"); }
        return;
      }
      const outside = types.includes("Files") || types.includes("text/uri-list") || types.includes("text/html");  // a web page, the file manager
      if (!card || !(types.includes(LIB) || types.includes(PHOTO) || outside)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = types.includes(PHOTO) ? "move" : "copy";
      if (!card.classList.contains("over")) { clear(); card.classList.add("over"); }
    });
    el.addEventListener("dragleave", (e) => { if (!el.contains(e.relatedTarget)) clear(); });
    el.addEventListener("dragend", clear);
    el.addEventListener("drop", (e) => {
      const audio = e.dataTransfer.getData(AUDIO);
      const s = S.board && slotOf(e.target), id = s && e.target.closest(".slot").dataset.id;
      clear();
      if (audio && S.board) { e.preventDefault(); if ($("#sb-music")) setMusic(JSON.parse(audio)); else toast("Music belongs to the Storyboard page", true); return; }
      const reel = e.dataTransfer.getData(REEL);
      if (reel && S.board) { e.preventDefault(); setReference(JSON.parse(reel)); return; }
      if (S.board && e.target.closest("#sb-ref")) {
        const url = asLink(e.dataTransfer.getData("text/uri-list").split(/\r?\n/).find((u) => u && !u.startsWith("#")) || e.dataTransfer.getData("text/plain"));
        e.preventDefault();
        if (url) setReference({ url, title: "", by: "", poster: "", page: "", original: "" }); else toast("There is no link in what you dropped", true);
        return;
      }
      if (!s) return;
      const lib = e.dataTransfer.getData(LIB), photo = e.dataTransfer.getData(PHOTO);
      if (!lib && !photo) {
        const from = outsideSources(e.dataTransfer);
        if (!from) return;
        e.preventDefault();
        from.then((sources) => (sources.length ? attach(id, { sources }) : toast("There is no picture in what you dropped", true)));
        return;
      }
      e.preventDefault();
      if (lib) attach(id, JSON.parse(lib));
      else {
        const { from, name } = JSON.parse(photo), src = slotById(from);
        if (!src || src === s) return;
        src.images = src.images.filter((x) => x !== name);
        if (!s.images.includes(name)) s.images.push(name);
        renderHolders(from); renderHolders(id); touch();
      }
    });
  }

  // What a drop from outside this window holds, best first: the file itself, the full-size picture a search
  // result links to, then the picture as the page showed it (often a small preview). Null when it is not ours to take.
  function outsideSources(dt) {
    const files = [...dt.files].filter((f) => f.type.startsWith("image/"));
    const html = dt.getData("text/html"), uris = dt.getData("text/uri-list").split(/\r?\n/).filter((u) => u && !u.startsWith("#"));
    if (!files.length && !html && !uris.length) return null;
    const out = [];
    for (const u of uris) {  // Google Images wraps each result in a link that names the original picture
      try { const orig = new URL(u).searchParams.get("imgurl"); if (/^https?:/.test(orig || "")) out.push(orig); } catch { /* not an address */ }
    }
    for (const img of new DOMParser().parseFromString(html || "", "text/html").querySelectorAll("img[src]")) {
      const src = img.getAttribute("src");
      if (/^(https?:|data:image\/)/.test(src)) out.push(src);
    }
    for (const u of uris) if (/^https?:/.test(u) && !out.includes(u)) out.push(u);
    const read = (f) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(r.error); r.readAsDataURL(f); });
    return Promise.all(files.slice(0, 1).map(read)).then((data) => [...data, ...out].slice(0, 6), () => out.slice(0, 6));
  }
  function attach(sceneId, item) {
    const slug = S.slug;
    S.dirty = true;  // the scene may be new: the server has to know it before a photo can join it
    flush();
    status(item.sources ? "Getting the picture…" : "Saving…");
    enqueue(async () => {
      const { name } = item.sources
        ? await post("/api/storyboard/import", { slug, scene: sceneId, sources: item.sources })
        : await post("/api/storyboard/attach", { slug, scene: sceneId, source: item.source, rel: item.rel });
      if (S.slug !== slug) return;
      const s = slotById(sceneId);
      if (s && !s.images.includes(name)) s.images.push(name);
      renderHolders(sceneId);
      const row = S.list.find((b) => b.slug === slug);
      if (row && !row.image) { row.image = name; renderList(); }
      if (!S.dirty) status("Saved");
    });
  }

  // A ticked skill that stands for a Workflows card turns the copy into that card's whole prompt, with the
  // storyboard as its story: the same text the Workflows page would give.
  async function asPrompt() {
    const text = asText(), cards = pickedSkills().filter((k) => k.workflow);
    if (!cards.length) return text;
    const story = "This reel is planned as a Reel Studio storyboard. It is the story: follow its scenes, setup, photos and music, and where it says something different from the defaults above (length, voice, cast, ending), the storyboard wins.\n\n" + text;
    const prompts = [];
    for (const k of cards) prompts.push((await post("/api/workflows/render", { id: k.workflow.id, values: { ...k.workflow.values, [k.workflow.field]: story } })).prompt);
    return prompts.length > 1 ? prompts.map((p, i) => `PRODUCTION ROUTE ${i + 1} OF ${prompts.length} (${cards[i].label}): make one version of the reel per route.\n\n${p}`).join("\n\n==========\n\n") : prompts[0];
  }

  function asText() {
    const b = S.board, out = [`Storyboard: ${b.title}`, `Folder: ${b.dir}`];
    const photos = (images) => images.map((n) => `  ${b.dir}/images/${n}`);
    const filled = FIELDS.filter(([k]) => b.setup[k].trim());
    out.push("", "Setup (applies to every scene)");
    filled.forEach(([k, label]) => out.push(`${label}: ${b.setup[k].trim()}`));
    out.push(`Resolution: ${b.setup.resolution} (generate and render at this size; if a model does not offer it, say so and use the nearest it has)`);
    if (b.setup.images.length) out.push("Reference photos for the place and the look:", ...photos(b.setup.images));
    const ref = b.setup.reference;
    if (ref) {
      out.splice(2, 0, "", `Reference reel (watch it before you write or make anything): ${ref.url}`,
        ...(ref.title || ref.by ? [`It is ${ref.title ? `"${ref.title}"` : "a reel"}${ref.by ? ` by @${ref.by}` : ""}.`] : []),
        ...(ref.original ? [`The original reel: ${ref.original}`] : []), ...(ref.page ? [`About the format: ${ref.page}`] : []),
        "You cannot watch motion or hear sound yourself: get the video as a file (a page link: download it with yt-dlp) and have it watched with the `gemini-watch` skill, or any tool you have that watches video with its sound. Ask for the hook in the first 2 seconds, every shot with its length, the camera, the text on screen, the voice, music and sounds, and what keeps people watching; check its answer against a few frames.",
        "Make this reel in that format: the same hook mechanism, pacing and structure, with this storyboard's own idea, characters, place and words. Where the storyboard says something different, the storyboard wins. Do not reuse the reference's footage, people, logos or wording.");
    }
    b.setup.characters.forEach((c, i) => {
      out.push(`Character: ${c.name.trim() || `(unnamed ${i + 1})`}${c.text.trim() ? `. ${c.text.trim()}` : ""}`);
      if (c.images.length) out.push(...photos(c.images));
    });
    const skills = pickedSkills();
    if (skills.length) {
      out.push("", "Style skills (make the reel this way: use each skill, reading its SKILL.md before you start)");
      skills.forEach((k) => out.push(`- ${k.label}: skill \`${k.name}\` (${k.path})`, `  ${k.prompt}`));
      if (skills.filter((k) => k.group === "Look").length > 1) out.push("  More than one look is ticked: make one version per look, from the same script and voiceover.");
    }
    if (b.music) {
      out.push("", `Music: ${b.dir}/music/${b.music.file} (${b.music.name})`);
      if (b.music.start > 0 || b.music.end != null) out.push(`Use only this part of the track: from ${clock(b.music.start)} to ${b.music.end == null ? "the end" : clock(b.music.end)}${b.music.end == null ? "" : ` (${(b.music.end - b.music.start).toFixed(1)} s)`}. The reel's music starts at ${clock(b.music.start)} of the file; do not use what comes before it.`);
    }
    const mine = b.scenes.filter((s) => !s.ai).length;
    if (!mine) out.push("", b.scenes.length ? `No scene is written: imagine the whole reel from the setup above, in ${b.scenes.length} scene${b.scenes.length === 1 ? "" : "s"}.` : "No scene is written: imagine the whole reel from the setup above, and choose how many scenes it needs.");
    b.scenes.forEach((s, i) => {
      if (s.ai) { if (mine) out.push("", `Scene ${i + 1}`, "Left to you: invent this scene so it fits the setup and the scenes around it."); return; }
      out.push("", `Scene ${i + 1}`, s.text.trim() || "(no description yet)");
      SCENE.filter(([k]) => (s[k] || "").trim()).forEach(([k, label]) => out.push(`${label}: ${s[k].trim()}`));
      if (s.images.length) out.push(`Photos:`, ...s.images.map((n) => `${b.dir}/images/${n}`));
    });
    return out.join("\n");
  }

  // ---- the image library ----
  const dayOf = (t) => {
    const d = new Date(t * 1000), now = new Date(), days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
    return days === 0 ? "Today" : days === 1 ? "Yesterday" : d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: d.getFullYear() === now.getFullYear() ? undefined : "numeric" });
  };
  function renderSrc() {
    $("#sb-src").innerHTML = SRC[S.lib.kind].map(([id, label]) => `<button data-src="${id}" aria-selected="${id === S.lib.source}">${label}</button>`).join("");
  }
  const size = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
  async function loadLibrary(reset) {
    const L = S.lib;
    if (L.loading || (!reset && L.loaded && L.items.length >= L.total)) return;
    L.loading = true;
    const source = L.source, kind = L.kind, offset = reset ? 0 : L.items.length;
    try {
      const d = await api(`/api/storyboard/library?kind=${kind}&source=${source}&offset=${offset}`);
      if (source !== L.source || kind !== L.kind) return;
      L.items = reset ? d.images : L.items.concat(d.images);
      L.total = d.total; L.loaded = true;
      const grid = $("#sb-grid");
      if (reset) { grid.innerHTML = ""; grid.scrollTop = 0; grid.classList.toggle("audio", kind === "audio"); $("#sb-preview").pause(); }
      let last = offset ? dayOf(L.items[offset - 1].added) : "";
      grid.insertAdjacentHTML("beforeend", d.images.map((i) => {
        const day = dayOf(i.added), head = day === last ? "" : `<div class="lib-day">${esc(day)}</div>`;
        last = day;
        if (kind === "audio") return `${head}<div class="lib-audio" draggable="true" data-source="${esc(i.source)}" data-rel="${esc(i.rel)}" data-url="${esc(i.url)}" title="${esc(FOLDER[i.source])}/${esc(i.rel)}"><button class="ghost" title="Play or pause">▶</button><div style="min-width:0"><div class="t">${esc(i.name)}</div><div class="s">${esc(FOLDER[i.source])}${i.rel.includes("/") ? "/" + esc(i.rel.slice(0, i.rel.lastIndexOf("/"))) : ""} · ${size(i.size)}</div></div></div>`;
        return `${head}<div class="lib-item" draggable="true" data-source="${esc(i.source)}" data-rel="${esc(i.rel)}" title="${esc(i.name)}\n${esc(FOLDER[i.source])}/${esc(i.rel)}"><img src="${esc(i.thumb)}" alt="${esc(i.name)}" loading="lazy" draggable="false"></div>`;
      }).join(""));
      const what = kind === "audio" ? "track" : "image";
      $("#sb-lib-note").textContent = L.total ? `${L.total.toLocaleString()} ${what}${L.total === 1 ? "" : "s"}, newest first. Drag one onto ${kind === "audio" ? "the storyboard" : "a scene"}.` : `No ${what}s found here.`;
    } catch (e) { toast(e.message, true); }
    finally {
      L.loading = false;
      if (source !== L.source || kind !== L.kind) loadLibrary(true);  // the tab changed while this was on its way
    }
  }

  Pages.storyboards = {
    show() {
      if (!S.built) build();
      loadList().catch((e) => toast(e.message, true));
      loadSkills().catch((e) => toast(e.message, true));
      loadLibrary(true);
      if (!S.trends.items.length) showReels();
    },
  };
})();
