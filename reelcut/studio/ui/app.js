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

$("#nav").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-view]");
  if (b) showView(b.dataset.view);
});
// Page scripts load after this file and register before "load" fires.
window.addEventListener("load", () => { loadTheme(); showView(currentView); });
setInterval(() => { fetch("/api/ping").catch(() => {}); }, 30000);
setInterval(() => {
  refreshJobs();
  if (!document.hidden && Pages[currentView] && Pages[currentView].tick) Pages[currentView].tick();
}, 4000);
