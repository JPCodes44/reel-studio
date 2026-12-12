"use strict";
// The window, driven by a program (the Reel Studio MCP server): commands arrive from /api/ui/next,
// run like a click or a key would, and the answer goes back with what the page then shows.
(() => {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function one(selector) {
    if (typeof selector !== "string" || !selector) throw new Error("selector must be a CSS selector");
    const found = $$(selector).filter((el) => el.offsetParent !== null || el.closest("dialog[open]"));
    if (!found.length) throw new Error(`nothing visible matches ${selector}`);
    return found[0];
  }

  function describe(el) {
    const out = { tag: el.tagName.toLowerCase(), text: (el.innerText || el.value || "").trim().slice(0, 200) };
    for (const k of ["id", "name", "type", "placeholder", "title", "href"]) if (el.getAttribute(k)) out[k] = el.getAttribute(k);
    if (el.className && typeof el.className === "string") out.class = el.className;
    if ("value" in el && el.tagName !== "BUTTON") out.value = el.type === "checkbox" ? el.checked : el.value;
    if (el.disabled) out.disabled = true;
    for (const a of el.attributes) if (a.name.startsWith("data-") || a.name.startsWith("aria-")) out[a.name] = a.value;
    return out;
  }

  function state() {
    const dialog = $("dialog[open]"), toastEl = $("#toast");
    return {
      view: currentView, hidden: document.hidden, dialog: dialog ? dialog.id || "dialog" : "",
      toast: toastEl && toastEl.className ? toastEl.textContent : "", jobs: $("#jobs").textContent,
      reels: Pages.reels && Pages.reels.state ? Pages.reels.state() : {},
    };
  }

  const ACTS = {
    navigate(a) {
      if (!document.getElementById(`view-${a.view}`)) throw new Error(`there is no page ${a.view}`);
      showView(a.view);
    },
    // Every control of every page: a button, link, tab, card or row, found by a CSS selector.
    click(a) { one(a.selector).click(); },
    set_value(a) {
      const el = one(a.selector);
      if (el.type === "checkbox" || el.type === "radio") el.checked = Boolean(a.value); else el.value = a.value;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    },
    press_key(a) {
      const el = a.selector ? one(a.selector) : document.activeElement && document.activeElement !== document.body ? document.activeElement : document.body;
      const init = { key: a.key, bubbles: true, cancelable: true, ctrlKey: Boolean(a.ctrl), shiftKey: Boolean(a.shift), altKey: Boolean(a.alt) };
      el.dispatchEvent(new KeyboardEvent("keydown", init));
      el.dispatchEvent(new KeyboardEvent("keyup", init));
    },
    submit(a) { one(a.selector).requestSubmit(); },
    query(a) { return $$(a.selector || "*").slice(0, Math.min(a.limit || 50, 500)).map(describe); },
    // What a person could read and press right now, on the open page (or the open dialog).
    snapshot() {
      const scope = $("dialog[open]") || $(".view.on") || document.body;
      const controls = $$("button, input, select, textarea, a[href], [draggable=true], [role=tab], [data-slug], [data-view]", scope)
        .filter((el) => el.offsetParent !== null).slice(0, 400).map(describe);
      return { text: scope.innerText.slice(0, 20000), controls, nav: $$("#nav button").map(describe) };
    },
    reload() { setTimeout(() => location.reload(), 50); },
  };

  async function run(cmd) {
    const args = cmd.args || {};
    if (ACTS[cmd.action]) return ACTS[cmd.action](args);
    const [page, name] = cmd.action.split(".");
    if (!name || !Pages[page] || !Pages[page].act) throw new Error(`the window has no action ${cmd.action}`);
    if (currentView !== page) showView(page);
    return Pages[page].act(name, args);
  }

  async function answer(cmd) {
    const body = { id: cmd.id, ok: true }, toastEl = $("#toast"), reading = cmd.action === "query" || cmd.action === "snapshot";
    try {
      if (!reading) toastEl.className = "";
      body.result = (await run(cmd)) ?? null;
      await sleep(reading ? 0 : 250);  // let the page settle before it is described
      // What the page would tell a person in a red toast is this command's failure.
      if (!reading && toastEl.className.includes("err")) throw new Error(toastEl.textContent);
    } catch (e) {
      body.ok = false;
      body.error = e.message || String(e);
    }
    body.state = state();
    await post("/api/ui/result", body).catch(() => {});
  }

  async function loop() {
    let after = null;
    for (;;) {
      try {
        const j = await api(after === null ? "/api/ui/next" : `/api/ui/next?after=${after}`);
        for (const cmd of j.commands) await answer(cmd);
        after = j.last;
      } catch {
        after = null;  // the server restarted: start from where it is now
        await sleep(2000);
      }
    }
  }

  window.addEventListener("load", () => { loop(); });
  setInterval(() => { post("/api/ui/result", { state: state() }).catch(() => {}); }, 4000);
})();
