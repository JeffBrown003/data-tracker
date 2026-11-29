/* Shared code for all pages: navigation, data loading, CSV parsing, the move
   rule, formatting, shortlist storage, theme, install prompt, service worker. */
"use strict";

const NUMERIC = ["price_usd", "prev_close_usd", "change_usd", "change_pct", "day_high_usd",
  "day_low_usd", "volume_shares", "week52_high_usd", "week52_low_usd", "pct_below_52w_high"];
const LABELS = {
  price_usd: "Price ($)", prev_close_usd: "Prev. close ($)", change_usd: "Day change ($)",
  change_pct: "Day change (%)", day_high_usd: "Day high ($)", day_low_usd: "Day low ($)",
  volume_shares: "Volume (shares)", week52_high_usd: "52-wk high ($)", week52_low_usd: "52-wk low ($)",
  pct_below_52w_high: "Below 52-wk high (%)",
};
const TOP_MOVES = 10; // same rule as the daily GitHub Issue (tracker/moves.py)

/* ---------------- storage (per-viewer, may be unavailable) ---------------- */
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const shortlist = {
  all() { return new Set(store.get("dt-shortlist", [])); },
  has(id) { return this.all().has(id); },
  toggle(id) { const s = this.all(); s.has(id) ? s.delete(id) : s.add(id); store.set("dt-shortlist", [...s].sort()); return s.has(id); },
};

/* ---------------- theme ---------------- */
(function initTheme() {
  const t = store.get("dt-theme", null);
  if (t) document.documentElement.dataset.theme = t;
})();
function currentTheme() {
  const t = document.documentElement.dataset.theme;
  if (t) return t;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}
const themeListeners = [];
function onTheme(fn) { themeListeners.push(fn); }
function toggleTheme() {
  const next = currentTheme() === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  store.set("dt-theme", next);
  themeListeners.forEach((f) => f());
}
matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => themeListeners.forEach((f) => f()));
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/* ---------------- DOM helpers ---------------- */
function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "html") n.innerHTML = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") for (const [sk, sv] of Object.entries(v)) n.style.setProperty(sk.replace(/[A-Z]/g, (m) => "-" + m.toLowerCase()), sv);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) n.append(c.nodeType ? c : String(c));
  return n;
}
const $ = (s, r = document) => r.querySelector(s);

/* ---------------- formatting ---------------- */
const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const usd = (v) => isNum(v) ? v.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—";
const pct = (v, d = 2) => isNum(v) ? (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d) + "%" : "—";
const num = (v, d = 2) => isNum(v) ? v.toLocaleString("en-US", { maximumFractionDigits: d }) : "—";
const compact = (v) => isNum(v) ? Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v) : "—";
const dirClass = (v) => !isNum(v) || Math.abs(v) < 0.005 ? "flat" : v > 0 ? "up" : "down";
const arrow = (v) => !isNum(v) || Math.abs(v) < 0.005 ? "■" : v > 0 ? "▲" : "▼";
function fmtCol(col, v) {
  if (col === "volume_shares") return compact(v);
  if (col === "change_pct" || col === "pct_below_52w_high") return isNum(v) ? v.toFixed(2) + "%" : "—";
  return usd(v);
}
function fmtDate(d) { // YYYY-MM-DD -> "Mon, Nov 30"
  if (!d) return "—";
  const [y, m, dd] = d.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, dd)).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
}
function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });
}
function ago(iso) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 5400) return Math.round(s / 60) + " min ago";
  if (s < 129600) return Math.round(s / 3600) + " h ago";
  return Math.round(s / 86400) + " days ago";
}

/* ---------------- CSV ---------------- */
function parseCSV(text) {
  const rows = []; let row = [], field = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"') { if (text[i + 1] === '"') { field += '"'; i++; } else q = false; }
      else field += c;
    } else if (c === '"') q = true;
    else if (c === ",") { row.push(field); field = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(field); field = ""; if (row.length > 1 || row[0] !== "") rows.push(row); row = [];
    } else field += c;
  }
  if (field !== "" || row.length) { row.push(field); rows.push(row); }
  const head = rows.shift() || [];
  return rows.map((r) => {
    const o = {};
    head.forEach((h, i) => {
      const v = r[i] ?? "";
      o[h] = NUMERIC.includes(h) ? (v === "" ? null : Number(v)) : v;
    });
    return o;
  });
}

/* ---------------- data ---------------- */
async function fetchText(url) {
  const r = await fetch(url, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return { text: await r.text(), cached: r.headers.get("x-sw-cache") === "1" };
}
async function loadData() {
  const [h, s] = await Promise.all([fetchText("data/history.csv"), fetchText("data/status.json")]);
  const rows = parseCSV(h.text);
  const status = JSON.parse(s.text);
  const byDate = new Map();
  for (const r of rows) {
    if (!byDate.has(r.date)) byDate.set(r.date, new Map());
    byDate.get(r.date).set(r.item_id, r);
  }
  const dates = [...byDate.keys()].sort();
  const latest = dates.at(-1), prev = dates.at(-2) ?? null;
  const items = [...(byDate.get(latest)?.values() ?? [])];
  const data = { rows, status, byDate, dates, latest, prev, items, fromCache: h.cached || s.cached };
  // change since previous run, per item (the move rule)
  for (const it of items) {
    const p = prev ? byDate.get(prev).get(it.item_id) : null;
    it.prev_run_price = p ? p.price_usd : null;
    it.move_pct = p && isNum(p.price_usd) && p.price_usd ? (it.price_usd - p.price_usd) / p.price_usd * 100 : null;
    it.move_usd = p && isNum(p.price_usd) ? it.price_usd - p.price_usd : null;
  }
  return data;
}

/** The move rule, identical to tracker/moves.py: rank items present on both
    dates by |% change in price_usd|, ties by item_id, keep the top N nonzero. */
function computeMoves(prevMap, curMap, top = TOP_MOVES) {
  const moves = [];
  for (const [id, c] of curMap) {
    const p = prevMap.get(id);
    if (!p || !isNum(p.price_usd) || !isNum(c.price_usd) || p.price_usd === 0) continue;
    moves.push({ item_id: id, item: c.item, old: p.price_usd, new: c.price_usd, pct: (c.price_usd - p.price_usd) / p.price_usd * 100 });
  }
  moves.sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct) || (a.item_id < b.item_id ? -1 : 1));
  return {
    all: moves,
    top: moves.filter((m) => Math.abs(m.pct) >= 0.00005).slice(0, top),
    up: moves.filter((m) => m.pct > 0).length,
    down: moves.filter((m) => m.pct < 0).length,
    appeared: [...curMap.keys()].filter((k) => !prevMap.has(k)).sort(),
    disappeared: [...prevMap.keys()].filter((k) => !curMap.has(k)).sort(),
  };
}

/* ---------------- nav + shell ---------------- */
let deferredInstall = null;
function renderNav(active) {
  const pages = [["index.html", "Today"], ["browse.html", "Browse"], ["trends.html", "Trends"]];
  const installBtn = el("button", { class: "btn primary", id: "install", hidden: true, onclick: async () => {
    if (!deferredInstall) return;
    deferredInstall.prompt(); await deferredInstall.userChoice; deferredInstall = null; installBtn.hidden = true;
  } }, "⬇ Install app");
  const net = el("span", { class: "pill", id: "net" });
  const nav = el("header", { class: "nav" }, el("div", { class: "nav-in" },
    el("a", { class: "brand", href: "index.html" }, el("img", { src: "icons/icon-192.png", alt: "" }), "Tech Stock Tracker"),
    el("nav", { class: "links", "aria-label": "Pages" },
      pages.map(([href, label]) => el("a", { href, "aria-current": href === active ? "page" : null }, label))),
    el("div", { class: "nav-right" }, net, installBtn,
      el("button", { class: "btn", title: "Toggle light/dark", "aria-label": "Toggle light or dark theme", onclick: toggleTheme }, "◐"))));
  document.body.prepend(nav);
  const setNet = () => { net.textContent = navigator.onLine ? "online" : "offline"; net.classList.toggle("off", !navigator.onLine); };
  setNet(); addEventListener("online", setNet); addEventListener("offline", setNet);
  if (deferredInstall) installBtn.hidden = false;
  document.body.append(el("footer", {},
    "Data: Yahoo Finance (primary) and Nasdaq (fallback), downloaded daily by GitHub Actions. ",
    el("a", { href: "data/history.csv" }, "history.csv"), " · ",
    el("a", { href: "data/status.json" }, "status.json"), " · Not investment advice."));
}
addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault(); deferredInstall = e;
  const b = $("#install"); if (b) b.hidden = false;
});
addEventListener("appinstalled", () => { const b = $("#install"); if (b) b.hidden = true; });
if ("serviceWorker" in navigator) {
  addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => {}));
}

function offlineBanner(data) {
  if (navigator.onLine && !data.fromCache) return null;
  return el("div", { class: "banner" }, "📴 You are offline. Showing the last data this device loaded (run of ",
    fmtTime(data.status.run_time), ").");
}
function errorBox(err) {
  return el("div", { class: "banner" }, "Could not load the data files. ", String(err.message || err),
    navigator.onLine ? "" : " You are offline and this device has not loaded the data yet.");
}

/* ---------------- charts ---------------- */
const SLOTS = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6", "--s7", "--s8"];
function chartDefaults() {
  if (!window.Chart) return;
  Chart.defaults.font.family = css("--font") || "system-ui";
  Chart.defaults.color = css("--ink-2");
  Chart.defaults.borderColor = css("--hair");
  Chart.defaults.plugins.tooltip.backgroundColor = css("--surface");
  Chart.defaults.plugins.tooltip.titleColor = css("--ink");
  Chart.defaults.plugins.tooltip.bodyColor = css("--ink");
  Chart.defaults.plugins.tooltip.borderColor = css("--hair");
  Chart.defaults.plugins.tooltip.borderWidth = 1;
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.plugins.legend.labels.boxHeight = 8;
  Chart.defaults.animation = { duration: 250 };
  Chart.defaults.maintainAspectRatio = false;
}
function scales(yTitle, opts = {}) {
  return {
    x: { grid: { display: false }, border: { color: css("--axis") }, ticks: { maxRotation: 0, autoSkip: true }, ...(opts.x || {}) },
    y: { grid: { color: css("--hair") }, border: { display: false }, title: { display: !!yTitle, text: yTitle },
      ticks: { callback: opts.yfmt || ((v) => v.toLocaleString()) }, ...(opts.y || {}) },
  };
}
/** a <details> with a table of the numbers behind a chart */
function dataTable(head, rows, summary = "Show the numbers") {
  return el("details", {}, el("summary", {}, summary), el("div", { class: "table-wrap" },
    el("table", {}, el("thead", {}, el("tr", {}, head.map((h, i) => el("th", { class: i ? "n" : null }, h)))),
      el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c, i) => el("td", { class: i ? "n" : null }, c))))))));
}
