"use strict";
// Shared helpers for every page. Page scripts register Pages.<view> = { show(), tick() }.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const Pages = {};
let currentView = localStorage.getItem("rs.view") || "reels";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = err ? "on err" : "on";
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.className = ""), err ? 7000 : 2500);
}

async function api(path) {
  const r = await fetch(path);
  let j;
  try { j = await r.json(); } catch { throw new Error(`HTTP ${r.status}`); }
  if (!r.ok || j.ok === false) throw new Error((j.errors || [`HTTP ${r.status}`]).join("\n"));
  return j;
}

async function post(path, body = {}) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-RS": "1" }, body: JSON.stringify(body) });
  let j;
  try { j = await r.json(); } catch { throw new Error(`HTTP ${r.status}`); }
  if (!r.ok || j.ok === false) throw new Error((j.errors || [`HTTP ${r.status}`]).join("\n"));
  return j;
}

async function busy(btn, fn) {
  if (btn) { btn.disabled = true; btn.classList.add("busy"); }
  try { return await fn(); }
  catch (e) { toast(e.message, true); }
  finally { if (btn) { btn.disabled = false; btn.classList.remove("busy"); } }
}

async function watchJob(id, onTick) {
  for (;;) {
    const { job } = await api(`/api/job?id=${encodeURIComponent(id)}`);
    if (onTick) onTick(job);
    if (job.status !== "running") return job;
    await new Promise((r) => setTimeout(r, 700));
  }
}

async function copyText(text) {
  await navigator.clipboard.writeText(text);
  toast("Copied");
}

function fmtSeconds(s) {
  if (s === null || s === undefined) return "";
  const m = Math.floor(s / 60);
  return m ? `${m}:${String(Math.round(s % 60)).padStart(2, "0")}` : `${s.toFixed(1)} s`;
}

async function loadTheme() {
  try {
    const t = await api("/api/theme");
    const set = (k, v) => document.documentElement.style.setProperty(k, v);
    set("--bg", t.background); set("--bg-2", t.dark_background); set("--bg-3", t.lighter_background);
    set("--sel", t.selection); set("--fg", t.foreground); set("--muted", t.dark_foreground);
    set("--accent", t.accent); set("--red", t.red); set("--yellow", t.yellow); set("--green", t.green);
  } catch { /* keep the built-in colors */ }
}

function showView(name) {
  if (!document.getElementById("view-" + name)) name = "reels";
  currentView = name;
  localStorage.setItem("rs.view", name);
  $$("#nav button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === name)));
  $$(".view").forEach((v) => v.classList.toggle("on", v.id === "view-" + name));
  if (Pages[name] && Pages[name].show) Pages[name].show();
}

async function refreshJobs() {
  try {
    const { jobs } = await api("/api/jobs");
    const running = jobs.filter((j) => j.status === "running");
    $("#jobs").textContent = running.length ? `${running.length} job${running.length > 1 ? "s" : ""} running` : "";
  } catch { /* server gone; the next tick tries again */ }
}

// The header's Higgsfield meter: credits left of this month's allotment. Hidden with no sign-in on this computer.
async function refreshHiggsfield(force = false) {
  const el = $("#hf");
  let h;
  try { h = await api("/api/higgsfield" + (force ? "?refresh=1" : "")); } catch { return; }  // server gone; the next tick tries again
  el.hidden = !h.connected;
  if (!h.connected) return;
  const n = (v) => Math.round(v).toLocaleString();
  const day = (iso) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const known = h.left !== null && h.left !== undefined;
  const pct = known ? Math.round(h.fraction_left * 100) : 0;
  el.classList.toggle("nobar", !known);
  el.classList.toggle("low", known && h.fraction_left < 0.25);
  el.classList.toggle("out", known && h.fraction_left < 0.1);
  el.classList.toggle("stale", Boolean(h.error));
  $("i", el).style.width = pct + "%";
  $(".hf-num", el).textContent = known ? `${n(h.left)} of ${n(h.allotment)} left`
    : h.balance !== undefined ? `${n(h.balance)} credits` : "can't read credits";
  const lines = [];
  if (known) lines.push(`${pct}% of this month's Higgsfield credits left`, `Spent ${n(h.spent)} since ${day(h.granted)}`);
  if (h.resets) lines.push(`Resets ${day(h.resets)}`);
  if (h.balance !== undefined) lines.push(`Balance ${n(h.balance)} credits${h.plan ? ` (${h.plan} plan)` : ""}`);
  if (h.error) lines.push(`Not updated: ${h.error}`);
  lines.push("Click to check now");
  el.title = lines.join("\n");
  el.setAttribute("aria-label", "Higgsfield: " + $(".hf-num", el).textContent);
}
$("#hf").addEventListener("click", (e) => busy(e.currentTarget, () => refreshHiggsfield(true)));

// The header's Modal meter: this month's spend against the monthly credit. Hidden when Modal is not set up here.
async function refreshModal(force = false) {
  const el = $("#modal");
  let m;
  try { m = await api("/api/modal" + (force ? "?refresh=1" : "")); } catch { return; }
  el.hidden = !m.connected;
  if (!m.connected) return;
  const usd = (v) => "$" + v.toFixed(2), known = m.spent !== undefined;
  el.classList.toggle("nobar", !known);
  el.classList.toggle("low", known && m.spent >= m.limit * 0.75);
  el.classList.toggle("out", known && m.spent >= m.limit);
  el.classList.toggle("stale", Boolean(m.error));
  $("i", el).style.width = (known ? Math.max(m.fraction * 100, m.spent > 0 ? 2 : 0) : 0) + "%";
  $(".hf-num", el).textContent = known ? `${usd(m.spent)} of $${Math.round(m.limit)}` : "can't read usage";
  const lines = [];
  if (known) {
    lines.push(`${usd(m.spent)} of this month's $${Math.round(m.limit)} Modal credit used`);
    const parts = Object.entries(m.breakdown || {}).map(([k, v]) => `${k.replace(/_/g, " ")} ${usd(v)}`);
    if (parts.length) lines.push(`Metered ${usd(m.metered)}: ${parts.join(", ")}`);
    if (m.billed > 0) lines.push(`Billed past the credit: ${usd(m.billed)}`);
  }
  if (m.error) lines.push(`Not updated: ${m.error}`);
  lines.push("Click to check now");
  el.title = lines.join("\n");
  el.setAttribute("aria-label", "Modal: " + $(".hf-num", el).textContent);
}
$("#modal").addEventListener("click", (e) => busy(e.currentTarget, () => refreshModal(true)));

$("#nav").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-view]");
  if (b) showView(b.dataset.view);
});
// Page scripts load after this file and register before "load" fires.
window.addEventListener("load", () => { loadTheme(); showView(currentView); refreshHiggsfield(); refreshModal(); });
setInterval(() => { fetch("/api/ping").catch(() => {}); }, 30000);
setInterval(() => { if (!document.hidden) { refreshHiggsfield(); refreshModal(); } }, 60000);
setInterval(() => {
  refreshJobs();
  if (!document.hidden && Pages[currentView] && Pages[currentView].tick) Pages[currentView].tick();
}, 4000);
