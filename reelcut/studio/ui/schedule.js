"use strict";
(() => {
  const S = { data: null, start: null, built: false, sig: "", entry: null };
  const view = () => $("#view-schedule");
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const shift = (days) => { const d = new Date(S.start + "T00:00"); d.setDate(d.getDate() + days); S.start = iso(d); };
  const checks = (name, all, on) => all.map((p) => `<label class="inline"><input type="checkbox" name="${name}" value="${p}" ${on.includes(p) ? "checked" : ""}>${p}</label>`).join("");
  const checked = (form, name) => $$(`input[name=${name}]:checked`, form).map((i) => i.value);

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Schedule</b><button id="sch-prev" class="ghost">‹</button><span id="sch-range" class="muted small"></span>
        <button id="sch-next" class="ghost">›</button><button id="sch-today">Today</button><span class="spacer"></span>
        <span id="sch-slots" class="muted small"></span><button id="sch-add" class="primary">Plan a post</button><button id="sch-settings">Settings</button></div>
      <p id="sch-postiz" class="small warn" hidden>Nothing to post with yet: open Settings and connect your Instagram account. Manual posting works without it.</p>
      <p id="sch-direct" class="small muted" hidden></p>
      <div class="week" id="sch-week" style="margin-top:12px"></div>
    </div>
    <dialog id="sch-add-dlg"><form method="dialog" id="sch-add-form">
      <h2>Plan a post</h2>
      <label>Reel</label><select name="slug" id="sch-add-reel"></select>
      <label>When</label><input type="datetime-local" name="when" id="sch-add-when" required>
      <div id="sch-add-hint" class="small muted"></div>
      <label>Platforms</label><div id="sch-add-platforms"></div>
      <label>How</label><select name="channel"><option value="direct">Straight to Instagram</option><option value="postiz">Through Postiz</option><option value="manual">I'll post it myself</option></select>
      <label>Note</label><input name="note">
      <div class="row" style="margin-top:14px"><span class="spacer"></span><button value="cancel" formnovalidate>Cancel</button><button value="ok" class="primary">Plan</button></div>
    </form></dialog>
    <dialog id="sch-entry-dlg"><div id="sch-entry"></div></dialog>
    <dialog id="sch-set-dlg"><form method="dialog" id="sch-set-form">
      <h2>Instagram, direct</h2>
      <p class="small muted">Posts straight to Instagram with an access token, the way Reelcut does. No service in between.</p>
      <div id="sch-direct-who" class="small"></div>
      <label>Access token</label><input name="ig_token" type="password" placeholder="Paste a token for the account to post as" autocomplete="off">
      <div class="row" style="margin-top:6px"><button type="button" id="sch-direct-connect">Connect</button><button type="button" id="sch-direct-import" hidden></button><button type="button" id="sch-direct-off" class="danger" hidden>Disconnect</button></div>
      <label>Scheduler address (for posts planned for later) <span id="sch-sched-hint" class="muted"></span></label><input name="scheduler_url" placeholder="https://<deployment>.convex.cloud">
      <label>Scheduler key</label><input name="scheduler_key" type="password" placeholder="Leave blank to keep the saved key" autocomplete="off">
      <h2>Postiz</h2>
      <label>API URL</label><input name="base_url">
      <label>API key <span id="sch-key-hint" class="muted"></span></label><input name="api_key" type="password" placeholder="Leave blank to keep the saved key" autocomplete="off">
      <div class="row" style="margin-top:6px"><button type="button" id="sch-load-channels">Load channels</button><span class="muted small">Saves the key first, then asks Postiz</span></div>
      <div id="sch-channels"></div>
      <div class="grid3">
        <div><label>TikTok sends as</label><select name="tiktok_method"><option value="UPLOAD">Draft in the TikTok inbox</option><option value="DIRECT_POST">Direct post</option></select></div>
        <div><label>TikTok privacy</label><select name="tiktok_privacy"><option>PUBLIC_TO_EVERYONE</option><option>MUTUAL_FOLLOW_FRIENDS</option><option>FOLLOWER_OF_CREATOR</option><option>SELF_ONLY</option></select></div>
        <div><label>YouTube privacy</label><select name="youtube_privacy"><option>public</option><option>unlisted</option><option>private</option></select></div>
      </div>
      <h2>Posting</h2>
      <label>Default platforms</label><div id="sch-set-platforms"></div>
      <label>Posting times (HH:MM, comma separated; used until Results knows better)</label><input name="slots">
      <div class="row" style="margin-top:14px"><button type="button" class="danger" id="sch-clear-key">Forget the key</button><span class="spacer"></span><button value="cancel" formnovalidate>Close</button><button value="ok" class="primary">Save</button></div>
    </form></dialog>`;
    $("#sch-prev").onclick = () => { shift(-7); load(true); };
    $("#sch-next").onclick = () => { shift(7); load(true); };
    $("#sch-today").onclick = () => { S.start = iso(new Date()); load(true); };
    $("#sch-add").onclick = () => openAdd();
    $("#sch-settings").onclick = () => openSettings().catch((e) => toast(e.message, true));
    $("#sch-week").onclick = (e) => {
      const el = e.target.closest("[data-entry]");
      if (el) openEntry(el.dataset.entry);
      const day = e.target.closest("[data-add-day]");
      if (day && !el) openAdd(day.dataset.addDay);
    };
    $("#sch-add-dlg").addEventListener("close", () => { if ($("#sch-add-dlg").returnValue === "ok") submitAdd(); });
    $("#sch-set-dlg").addEventListener("close", () => { if ($("#sch-set-dlg").returnValue === "ok") saveSettings().catch((e) => toast(e.message, true)); });
    $("#sch-load-channels").onclick = (e) => busy(e.currentTarget, loadChannels);
    const direct = (path, body, done) => (e) => busy(e.currentTarget, async () => {
      const d = await post(path, body ? body() : {});
      $("#sch-set-form").ig_token.value = "";
      toast(done(d));
      await openSettings();
      await load(true);
    }).catch((err) => toast(err.message, true));
    $("#sch-direct-connect").onclick = direct("/api/direct/connect", () => ({ token: $("#sch-set-form").ig_token.value }), (d) => `Connected as @${d.username}`);
    $("#sch-direct-import").onclick = direct("/api/direct/import", null, (d) => `Connected as @${d.username}`);
    $("#sch-direct-off").onclick = direct("/api/direct/disconnect", null, () => "Disconnected");
    $("#sch-clear-key").onclick = (e) => busy(e.currentTarget, async () => {
      await post("/api/settings", { postiz: { clear_key: true } });
      toast("Key forgotten");
      await openSettings();
    });
    S.start = iso(new Date());
    S.built = true;
  }

  async function load(force = false) {
    const d = await api(`/api/schedule?start=${S.start}`);
    const sig = JSON.stringify(d);
    if (!force && sig === S.sig) return;
    S.sig = sig;
    S.data = d;
    render();
  }

  function render() {
    const d = S.data;
    $("#sch-range").textContent = `${d.days[0].label} – ${d.days[6].label}`;
    $("#sch-slots").textContent = `Best times${d.slots_source === "performance" ? " (from your results)" : ""}: ${d.slots.join(", ")}`;
    $("#sch-postiz").hidden = d.postiz_ready || Boolean(d.direct.username);
    $("#sch-direct").hidden = !d.direct.username;
    $("#sch-direct").textContent = d.direct.username ? `Posting straight to Instagram as @${d.direct.username}${d.direct.scheduler ? "" : ". The scheduler isn't set up, so only “Post now” works: add it in Settings."}` : "";
    $("#sch-week").innerHTML = d.days.map((day) => `<div class="day ${day.today ? "today" : ""}">
      <h3>${esc(day.label)}</h3>
      ${day.entries.map((e) => `<div class="entry" data-entry="${esc(e.id)}">
        <div class="row"><b>${esc(e.when.slice(11))}</b><span class="badge ${esc(e.status)}">${esc(e.status)}</span></div>
        <div>${esc(e.title)}</div><div class="muted">${esc(e.platforms.join(", "))}${e.channel === "manual" ? " · manual" : e.channel === "direct" ? " · direct" : ""}</div>
      </div>`).join("")}
      <button class="ghost small" data-add-day="${day.date}">+ plan</button></div>`).join("");
  }

  function findEntry(id) {
    for (const day of S.data.days) for (const e of day.entries) if (e.id === id) return e;
    return null;
  }

  function openAdd(date, slug) {
    const d = S.data;
    if (!d.reels.length) { toast("Make a reel first", true); return; }
    $("#sch-add-reel").innerHTML = d.reels.map((r) => `<option value="${esc(r.slug)}">${esc(r.title)}${r.rendered ? "" : " (not rendered)"}</option>`).join("");
    if (slug && d.reels.some((r) => r.slug === slug)) $("#sch-add-reel").value = slug;
    $("#sch-add-when").value = date ? `${date}T${d.slots[0]}` : d.next_slot;
    $("#sch-add-hint").textContent = `Next free posting time: ${d.next_slot.replace("T", " ")}`;
    $("#sch-add-platforms").innerHTML = checks("platform", d.platforms, d.default_platforms);
    $("#sch-add-form").channel.value = d.direct.username ? "direct" : "postiz";
    $("#sch-add-dlg").showModal();
  }

  async function submitAdd() {
    const f = $("#sch-add-form");
    try {
      await post("/api/schedule/add", { slug: f.slug.value, when: f.when.value, platforms: checked(f, "platform"), channel: f.channel.value, note: f.note.value });
      toast("Planned");
      await load(true);
    } catch (e) { toast(e.message, true); }
  }

  function openEntry(id) {
    const e = findEntry(id);
    if (!e) return;
    S.entry = e;
    const sent = e.status === "posted" || (e.status === "queued" && (e.postiz.length || e.direct_id));
    // Direct when the post was planned that way, or when an account is connected and it wasn't planned for Postiz.
    const direct = e.channel === "direct" || (e.channel !== "postiz" && Boolean(S.data.direct.username));
    S.via = direct ? "direct" : "postiz";
    const who = direct ? (S.data.direct.username ? `to @${S.data.direct.username}` : "to Instagram") : "via Postiz";
    const postizBtns = sent ? "" : `<button data-act="schedule" class="primary">Schedule ${esc(who)}</button><button data-act="now">Post now</button>`;
    $("#sch-entry").innerHTML = `<div class="row">${e.poster ? `<div class="thumb" style="background-image:url('${esc(e.poster)}')"></div>` : ""}
        <div><b>${esc(e.title)}</b><div class="muted small">${esc(e.when.replace("T", " "))} · ${esc(e.platforms.join(", "))}</div></div>
        <span class="spacer"></span><span class="badge ${esc(e.status)}">${esc(e.status)}</span></div>
      ${e.error ? `<p class="err small">${esc(e.error)}</p>` : ""}
      ${e.link ? `<p class="small"><a href="${esc(e.link)}" target="_blank" rel="noopener">${esc(e.link)}</a></p>` : ""}
      <label>When</label><input type="datetime-local" id="sch-e-when" value="${esc(e.when)}" ${sent ? "disabled" : ""}>
      <label>Note</label><input id="sch-e-note" value="${esc(e.note)}">
      <div class="row" style="margin-top:10px">${postizBtns}<button data-act="manual">Post it myself</button>
        ${e.status !== "posted" ? '<button data-act="posted">Mark as posted</button>' : ""}</div>
      <h2>History</h2><div class="events">${e.events.map((v) => `<div><span class="muted">${esc(v.at.replace("T", " "))}</span> ${esc(v.text)}</div>`).join("")}</div>
      <div class="row" style="margin-top:14px"><button data-act="delete" class="danger">${e.status === "queued" && e.postiz.length ? "Cancel in Postiz and remove" : e.status === "queued" && e.direct_id ? "Cancel and remove" : "Remove"}</button>
        <span class="spacer"></span><button data-act="close">Close</button><button data-act="save" class="primary">Save</button></div>`;
    $("#sch-entry").onclick = (ev) => { const b = ev.target.closest("button[data-act]"); if (b) entryAction(b); };
    if (!$("#sch-entry-dlg").open) $("#sch-entry-dlg").showModal();
  }

  async function entryAction(btn) {
    const e = S.entry, act = btn.dataset.act;
    if (act === "close") { $("#sch-entry-dlg").close(); return; }
    await busy(btn, async () => {
      if (act === "save") {
        const changes = { id: e.id, note: $("#sch-e-note").value };
        if (!$("#sch-e-when").disabled && $("#sch-e-when").value !== e.when) changes.when = $("#sch-e-when").value;
        await post("/api/schedule/update", changes);
        toast("Saved");
      } else if (act === "posted") {
        await post("/api/schedule/update", { id: e.id, status: "posted" });
        toast("Marked as posted. Log its views on the Results page later.");
      } else if (act === "delete") {
        if (!confirm("Remove this post from the schedule?")) return;
        await post("/api/schedule/delete", { id: e.id });
        $("#sch-entry-dlg").close();
        toast("Removed");
      } else if (act === "manual") {
        const j = await post("/api/schedule/manual", { id: e.id });
        await copyText(j.caption);
        toast(`Caption copied and the folder is open${j.first_comment ? ". First comment: " + j.first_comment : ""}`);
      } else if (act === "schedule" || act === "now") {
        const direct = S.via === "direct", acct = S.data.direct.username;
        const where = direct ? `Instagram${acct ? ` as @${acct}` : ""}` : e.platforms.join(", ");
        if (act === "now" && !confirm(`Post "${e.title}" to ${where} right now?`)) return;
        if (act === "schedule" && direct && !confirm(`Schedule "${e.title}" on ${where} for ${e.when.replace("T", " ")}?`)) return;
        const { job } = await post(`/api/schedule/${S.via}`, { id: e.id, now: act === "now" });
        toast(direct ? "Uploading…" : "Uploading to Postiz…");
        const done = await watchJob(job.id);
        if (done.status === "done") toast(done.message || "Sent");
        else toast(done.message || "Sending failed", true);
      }
      await load(true);
      const fresh = findEntry(e.id);
      if (fresh && $("#sch-entry-dlg").open) openEntry(e.id);
      else if (!fresh) $("#sch-entry-dlg").close();
    });
  }

  async function openSettings() {
    const s = await api("/api/settings");
    const f = $("#sch-set-form");
    const dr = s.direct;
    $("#sch-direct-who").innerHTML = dr.username ? `Connected as <b>@${esc(dr.username)}</b> <span class="muted">(token ${esc(dr.token_hint)})</span>` : '<span class="warn">No account connected.</span>';
    f.ig_token.value = "";
    $("#sch-direct-off").hidden = !dr.username;
    const imp = $("#sch-direct-import");
    imp.hidden = !dr.reelcut.username || dr.reelcut.username === dr.username;
    imp.textContent = `Use Reelcut's account (@${dr.reelcut.username})`;
    f.scheduler_url.value = dr.scheduler_url;
    f.scheduler_key.value = "";
    $("#sch-sched-hint").textContent = dr.scheduler_key_hint ? `(key saved: ${dr.scheduler_key_hint})` : dr.reelcut.scheduler ? "(Reelcut's is used when you connect)" : "(none saved)";
    f.base_url.value = s.postiz.base_url;
    f.api_key.value = "";
    $("#sch-key-hint").textContent = s.postiz.key_hint ? `(saved: ${s.postiz.key_hint})` : "(none saved)";
    f.tiktok_method.value = s.postiz.tiktok_method;
    f.tiktok_privacy.value = s.postiz.tiktok_privacy;
    f.youtube_privacy.value = s.postiz.youtube_privacy;
    f.slots.value = s.slots.join(", ");
    $("#sch-set-platforms").innerHTML = checks("dplatform", S.data.platforms, s.default_platforms);
    S.channels = s.postiz.channels;
    renderChannels(null);
    if (!$("#sch-set-dlg").open) $("#sch-set-dlg").showModal();
  }

  function renderChannels(found) {
    const plats = S.data.platforms;
    $("#sch-channels").innerHTML = `<div class="grid2">${plats.map((p) => {
      const saved = S.channels[p];
      const opts = (found || []).filter((c) => c.platform === p && !c.disabled);
      const choices = opts.length ? opts : saved ? [{ id: saved.id, name: saved.name }] : [];
      return `<div><label>${p}</label><select data-channel="${p}"><option value="">Not connected</option>${choices.map((c) => `<option value="${esc(c.id)}" data-name="${esc(c.name)}" ${saved && saved.id === c.id ? "selected" : ""}>${esc(c.name || c.id)}</option>`).join("")}</select></div>`;
    }).join("")}</div>`;
  }

  async function loadChannels() {
    const f = $("#sch-set-form");
    if (f.api_key.value.trim() || f.base_url.value.trim()) await post("/api/settings", { postiz: { api_key: f.api_key.value, base_url: f.base_url.value } });
    const { channels } = await post("/api/postiz/channels", {});
    renderChannels(channels);
    toast(`${channels.length} channel${channels.length === 1 ? "" : "s"} found`);
  }

  async function saveSettings() {
    const f = $("#sch-set-form");
    const channels = {};
    $$("select[data-channel]", f).forEach((sel) => {
      if (sel.value) channels[sel.dataset.channel] = { id: sel.value, name: sel.selectedOptions[0].dataset.name || "" };
    });
    await post("/api/settings", {
      postiz: { base_url: f.base_url.value, api_key: f.api_key.value, channels, tiktok_method: f.tiktok_method.value, tiktok_privacy: f.tiktok_privacy.value, youtube_privacy: f.youtube_privacy.value },
      scheduler: { url: f.scheduler_url.value, key: f.scheduler_key.value },
      default_platforms: checked(f, "dplatform"),
      slots: f.slots.value.split(",").map((s) => s.trim()).filter(Boolean),
    });
    toast("Settings saved");
    await load(true);
  }

  Pages.schedule = {
    show() {
      if (!S.built) build();
      load(true).then(() => {
        const slug = S.plan;
        S.plan = null;
        if (slug && !$("dialog[open]")) openAdd(null, slug);
      }).catch((e) => toast(e.message, true));
    },
    // Called from a reel's sidebar: switch here and open "Plan a post" for that reel.
    plan(slug) { S.plan = slug; showView("schedule"); },
    tick() { if (S.built && !$("dialog[open]")) load().catch(() => {}); },
  };
})();
