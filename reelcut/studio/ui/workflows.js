"use strict";
(() => {
  const W = { built: false, cards: [], agents: [], timers: {} };
  const view = () => $("#view-workflows");
  const key = (id) => `rs.wf.${id}`;
  const saved = (id) => { try { return JSON.parse(localStorage.getItem(key(id)) || "{}"); } catch { return {}; } };
  const wide = (f) => f.kind === "textarea" || f.kind === "multi";

  function fieldHtml(f, values) {
    const v = values[f.id] ?? f.default ?? "";
    const name = `data-field="${esc(f.id)}"`;
    const label = `<label>${esc(f.label)}</label>`;
    if (f.kind === "select") {
      return label + `<select ${name}>${f.options.map((o) => `<option value="${esc(o.id)}" ${String(v) === o.id ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select>`;
    }
    if (f.kind === "multi") {
      if (!f.options.length) return "";
      const on = Array.isArray(v) ? v : String(v).split(",").map((s) => s.trim()).filter(Boolean);
      return label + `<div ${name} data-multi="1">${f.options.map((o) => `<label class="inline"><input type="checkbox" value="${esc(o.id)}" ${on.includes(o.id) ? "checked" : ""}>${esc(o.label)}</label>`).join("")}</div>`;
    }
    if (f.kind === "textarea") return label + `<textarea ${name} rows="3" placeholder="${esc(f.placeholder)}">${esc(v)}</textarea>`;
    const num = f.kind === "number" ? ` type="number"${f.min !== null ? ` min="${f.min}"` : ""}${f.max !== null ? ` max="${f.max}"` : ""}` : "";
    return label + `<input ${name}${num} value="${esc(v)}" placeholder="${esc(f.placeholder)}">`;
  }

  function readValues(cardEl) {
    const out = {};
    $$("[data-field]", cardEl).forEach((el) => {
      out[el.dataset.field] = el.dataset.multi ? $$("input:checked", el).map((i) => i.value) : el.value;
    });
    return out;
  }

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Workflows</b><span class="muted small">Roblox prompt cards: fill one in, then copy the prompt or run it in Claude or Codex (a terminal opens in the workspace).</span></div>
      <div class="cards" id="wf-cards" style="margin-top:12px"></div></div>`;
    W.built = true;
  }

  function cardHtml(c) {
    const values = saved(c.id);
    const runs = ["claude", "codex"].map((a) => `<button data-act="run" data-agent="${a}" ${W.agents.includes(a) ? "" : 'disabled title="not installed"'}>Run in ${a === "claude" ? "Claude" : "Codex"}</button>`).join("");
    return `<div class="card" data-card="${esc(c.id)}">
      <div class="row"><b>${esc(c.title)}</b><span class="spacer"></span><button data-act="reset" class="ghost small">Reset</button></div>
      <p class="muted small">${esc(c.description)}</p>
      <div class="grid2">${c.fields.filter((f) => !wide(f)).map((f) => `<div>${fieldHtml(f, values)}</div>`).join("")}</div>
      ${c.fields.filter(wide).map((f) => fieldHtml(f, values)).join("")}
      <div class="row" style="margin-top:10px"><button data-act="copy" class="primary">Copy prompt</button>${runs}
        <span class="spacer"></span><span class="muted small" data-count></span></div>
      <pre class="prompt" data-prompt></pre></div>`;
  }

  async function load() {
    const d = await api("/api/workflows");
    W.cards = d.workflows;
    W.agents = d.agents;
    $("#wf-cards").innerHTML = W.cards.map(cardHtml).join("");
    $$("[data-card]").forEach((el) => {
      el.addEventListener("input", () => changed(el));
      el.addEventListener("change", () => changed(el));
      el.addEventListener("click", (e) => { const b = e.target.closest("button[data-act]"); if (b) act(el, b); });
      preview(el);
    });
  }

  function changed(el) {
    localStorage.setItem(key(el.dataset.card), JSON.stringify(readValues(el)));
    clearTimeout(W.timers[el.dataset.card]);
    W.timers[el.dataset.card] = setTimeout(() => preview(el), 250);
  }

  async function fillPrompt(el) {
    const { prompt } = await post("/api/workflows/render", { id: el.dataset.card, values: readValues(el) });
    return prompt;
  }

  async function preview(el) {
    try {
      const text = await fillPrompt(el);
      $("[data-prompt]", el).textContent = text;
      $("[data-count]", el).textContent = `${text.split(/\s+/).filter(Boolean).length} words`;
    } catch (e) {
      $("[data-prompt]", el).textContent = e.message;
    }
  }

  async function act(el, btn) {
    if (btn.dataset.act === "reset") {
      localStorage.removeItem(key(el.dataset.card));
      await load();
      return;
    }
    await busy(btn, async () => {
      if (btn.dataset.act === "copy") {
        await copyText(await fillPrompt(el));
      } else {
        await post("/api/workflows/run", { id: el.dataset.card, values: readValues(el), agent: btn.dataset.agent });
        toast(`Opened ${btn.dataset.agent} in a terminal`);
      }
    });
  }

  Pages.workflows = {
    show() { if (!W.built) { build(); load().catch((e) => toast(e.message, true)); } },
    tick() {},
  };
})();
