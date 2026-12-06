"use strict";
(() => {
  const M = { data: null, built: false, sig: "" };
  const view = () => $("#view-media");
  const size = (n) => (n > 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`);

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Media</b><span class="muted small" id="media-root"></span><span class="spacer"></span>
        <button id="media-open">Open folder</button><button id="media-refresh">Refresh</button></div>
      <div class="card" style="margin:12px 0">
        <div class="row"><b class="small">Speech model</b><span class="muted small" id="media-model-note"></span></div>
        <div class="row" style="margin-top:6px">
          <input id="media-model" placeholder="Path to a whisper.cpp ggml-*.bin model (blank: find one)" style="flex:1">
          <input id="media-lang" style="width:90px" placeholder="auto"><button id="media-model-save">Save</button></div>
      </div>
      <table><thead><tr><th></th><th>File</th><th>Kind</th><th class="num">Length</th><th class="num">Size</th><th class="num">Words</th><th class="num">Silences</th><th></th></tr></thead>
        <tbody id="media-rows"></tbody></table>
      <p class="muted small" id="media-empty" hidden>Put clips, music and images in the media folder (any subfolders), then Refresh.</p>
    </div>`;
    $("#media-open").onclick = (e) => busy(e.currentTarget, () => post("/api/media/open"));
    $("#media-refresh").onclick = () => load(true).catch((e) => toast(e.message, true));
    $("#media-model-save").onclick = (e) => busy(e.currentTarget, async () => {
      const j = await post("/api/settings/whisper", { model: $("#media-model").value, language: $("#media-lang").value || "auto" });
      toast(j.model_in_use ? `Using ${j.model_in_use}` : "No speech model found", !j.model_in_use);
      await load(true);
    });
    $("#media-rows").onclick = (e) => { const b = e.target.closest("button[data-act]"); if (b) act(b); };
    M.built = true;
  }

  async function load(force = false) {
    const d = await api("/api/media");
    const sig = JSON.stringify([d.files, d.model_in_use]);
    if (!force && sig === M.sig) return;
    M.sig = sig;
    M.data = d;
    render();
  }

  function render() {
    const d = M.data;
    $("#media-root").textContent = d.root;
    if (document.activeElement !== $("#media-model")) $("#media-model").value = d.whisper_model;
    if (document.activeElement !== $("#media-lang")) $("#media-lang").value = d.whisper_language;
    $("#media-model-note").innerHTML = d.model_in_use ? `using ${esc(d.model_in_use)}` : '<span class="err">no model found: install one or set the path</span>';
    $("#media-empty").hidden = d.files.length > 0;
    $("#media-rows").innerHTML = d.files.map((f) => `<tr>
      <td>${f.thumb ? `<img class="mthumb" loading="lazy" src="${esc(f.thumb)}" alt="">` : '<div class="mthumb"></div>'}</td>
      <td><b>${esc(f.rel)}</b>${f.words ? `<div class="small muted" style="max-width:420px">${esc(f.words.preview)}${f.words.count > 40 ? "…" : ""}</div>` : ""}${f.error ? '<div class="small err">unreadable</div>' : ""}</td>
      <td>${esc(f.kind)}</td>
      <td class="num">${f.duration ? esc(fmtSeconds(f.duration)) : ""}</td>
      <td class="num">${size(f.size)}</td>
      <td class="num">${f.words ? f.words.count : ""}</td>
      <td class="num">${f.silences ? f.silences.count : ""}</td>
      <td><div class="row">${f.kind === "video" || f.kind === "audio" ? `<button data-act="transcribe" data-rel="${esc(f.rel)}">${f.words ? "Re-transcribe" : "Transcribe"}</button><button data-act="silences" data-rel="${esc(f.rel)}">Find silences</button>` : ""}</div></td>
    </tr>`).join("");
  }

  async function act(btn) {
    const rel = btn.dataset.rel, what = btn.dataset.act;
    await busy(btn, async () => {
      const { job } = await post(`/api/media/${what}`, { rel });
      toast(what === "transcribe" ? `Transcribing ${rel}…` : `Finding silences in ${rel}…`);
      const done = await watchJob(job.id);
      if (done.status === "done") toast(`${rel}: ${done.message}`);
      else toast(done.message || "Failed", true);
      await load(true);
    });
  }

  Pages.media = {
    show() { if (!M.built) build(); load(true).catch((e) => toast(e.message, true)); },
    tick() { if (M.built) load().catch(() => {}); },
  };
})();
