"use strict";
(() => {
  const R = { built: false, sig: "" };
  const view = () => $("#view-results");
  const n = (x) => Number(x || 0).toLocaleString();
  const verdictBadge = (v) => (v ? `<span class="badge ${v === "winner" ? "posted" : v === "solid" ? "rendered" : v === "flop" ? "failed" : "linted"}">${esc(v)}</span>` : '<span class="muted small">-</span>');

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Results</b><span class="spacer"></span><span id="res-times" class="muted small"></span></div>
      <div class="card" style="margin:12px 0">
        <b class="small">Log a post's numbers</b>
        <form id="res-log" class="row" style="margin-top:6px">
          <select name="slug" id="res-reel" style="width:220px"></select>
          <select name="platform"><option value="">reel's platform</option><option>instagram</option><option>tiktok</option><option>youtube</option><option>facebook</option></select>
          <input name="views" type="number" min="0" placeholder="views" style="width:110px" required>
          <input name="likes" type="number" min="0" placeholder="likes" style="width:90px">
          <input name="comments" type="number" min="0" placeholder="comments" style="width:100px">
          <input name="shares" type="number" min="0" placeholder="shares" style="width:90px">
          <button class="primary">Log</button>
        </form>
        <p class="muted small">Logging the same reel and platform again replaces its numbers. <code>reelcut log &lt;slug&gt; &lt;views&gt;</code> does the same from a terminal.</p>
      </div>
      <p id="res-needs" class="muted"></p>
      <h2>Platforms</h2><table><thead><tr><th>Platform</th><th class="num">Posts</th><th class="num">Views</th><th class="num">Average</th><th class="num">Likes</th><th>Best reel</th></tr></thead><tbody id="res-platforms"></tbody></table>
      <h2>Top hooks</h2><div id="res-hooks"></div>
      <h2>Posts</h2><table><thead><tr><th>Reel</th><th>Platform</th><th>Posted</th><th class="num">Views</th><th class="num">Likes</th><th class="num">vs median</th><th>Verdict</th></tr></thead><tbody id="res-posts"></tbody></table>
      <h2>Reels</h2><table><thead><tr><th>Reel</th><th>Hook</th><th>Platforms</th><th class="num">Views</th><th class="num">Likes</th><th class="num">Comments</th><th class="num">Shares</th></tr></thead><tbody id="res-reels"></tbody></table>
    </div>`;
    $("#res-log").onsubmit = (e) => {
      e.preventDefault();
      const f = e.currentTarget;
      busy(f.querySelector("button"), async () => {
        const body = { slug: f.slug.value, platform: f.platform.value, views: f.views.value, likes: f.likes.value, comments: f.comments.value, shares: f.shares.value };
        const { entry } = await post("/api/log", body);
        toast(`Logged ${n(entry.views)} views for ${entry.slug} on ${entry.platform}`);
        f.views.value = f.likes.value = f.comments.value = f.shares.value = "";
        await load(true);
      });
    };
    R.built = true;
  }

  async function load(force = false) {
    const [d, reels] = await Promise.all([api("/api/results"), api("/api/reels")]);
    const sig = JSON.stringify([d, reels.reels.map((r) => r.slug)]);
    if (!force && sig === R.sig) return;
    R.sig = sig;
    const chosen = $("#res-reel").value;
    $("#res-reel").innerHTML = reels.reels.map((r) => `<option value="${esc(r.slug)}">${esc(r.title)}</option>`).join("");
    if (chosen) $("#res-reel").value = chosen;
    $("#res-times").textContent = `Best posting times${d.best_times_source === "performance" ? "" : " (defaults until 3 posts have a time)"}: ${d.best_times.join(", ")}`;
    $("#res-needs").textContent = d.needs ? `Log ${d.needs} more post${d.needs > 1 ? "s" : ""} to get verdicts (they compare each post with the median).` : `Median: ${n(d.median)} views.`;
    $("#res-platforms").innerHTML = d.platforms.map((p) => `<tr><td>${esc(p.platform)}</td><td class="num">${p.posts}</td><td class="num">${n(p.views)}</td><td class="num">${n(p.avg_views)}</td><td class="num">${n(p.likes)}</td><td>${esc(p.best)}</td></tr>`).join("") || '<tr><td colspan="6" class="muted">Nothing logged yet.</td></tr>';
    $("#res-hooks").innerHTML = d.hooks.map((h) => `<div class="issue"><b>${n(h.views)}</b> · ${esc(h.hook)} <span class="muted">(${esc(h.slug)}, ${esc(h.platform)})</span></div>`).join("") || '<p class="muted small">Hooks show once posts are logged.</p>';
    $("#res-posts").innerHTML = d.posts.map((p) => `<tr><td>${esc(p.title || p.slug)}</td><td>${esc(p.platform)}</td><td>${esc((p.posted_at || p.date).replace("T", " "))}</td><td class="num">${n(p.views)}</td><td class="num">${n(p.likes)}</td><td class="num">${p.ratio === null ? "" : p.ratio + "×"}</td><td>${verdictBadge(p.verdict)}</td></tr>`).join("");
    $("#res-reels").innerHTML = d.reels.map((r) => `<tr><td>${esc(r.title || r.slug)}</td><td class="small">${esc(r.hook)}</td><td>${esc(r.platforms.join(", "))}</td><td class="num">${n(r.views)}</td><td class="num">${n(r.likes)}</td><td class="num">${n(r.comments)}</td><td class="num">${n(r.shares)}</td></tr>`).join("");
  }

  Pages.results = {
    show() { if (!R.built) build(); load(true).catch((e) => toast(e.message, true)); },
    tick() { if (R.built && document.activeElement.tagName !== "INPUT") load().catch(() => {}); },
  };
})();
