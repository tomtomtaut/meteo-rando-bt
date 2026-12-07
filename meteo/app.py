"""L'app (une seule page) : Le point · Carte · Activités · Comprendre.

Le script Python ne produit que les données (data.json, grid.json) ; cette page les affiche.
Trois niveaux d'information : coup d'œil (étiquette, note, créneau) → fiche (chiffres clés et leur lecture)
→ « Tout le détail » (heure par heure, calcul, sources).
DATA_BASE permet de lire les données ailleurs que là où la page est hébergée (laisser vide = même dossier).
"""

from __future__ import annotations

from html import escape

from . import apprendre

DATA_BASE = ""


def page(data_base: str = DATA_BASE) -> str:
    toc, sections = apprendre.content()
    toc_html = "".join(f'<a class="chip" href="#comprendre/{a}">{escape(t)}</a>' for a, t in toc)
    return (TEMPLATE.replace("%%DATA_BASE%%", data_base)
            .replace("%%TOC%%", toc_html).replace("%%COMPRENDRE%%", sections))


MANIFEST = """{
  "name": "Où sortir · Guadeloupe et Dominique",
  "short_name": "Sortir GP",
  "start_url": "./index.html#point",
  "scope": "./",
  "display": "standalone",
  "background_color": "#f6f5f1",
  "theme_color": "#1f6f4a",
  "lang": "fr",
  "icons": [
    {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
    {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
    {"src": "icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}
  ]
}
"""

# Service worker : l'app et Leaflet en cache ; données d'abord depuis le réseau, sinon le dernier rapport gardé.
SW = """const V = "sortir-v1";
const SHELL = ["./", "./index.html", "./manifest.webmanifest", "./icon-192.png", "./icon-512.png",
  "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css", "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"];
self.addEventListener("install", e => { e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.hostname.includes("tile.opentopomap") || u.hostname.includes("windy")) return;
  const fresh = e.request.mode === "navigate" || /\\.json$/.test(u.pathname) || u.pathname.endsWith("/");
  if (fresh) {
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(V).then(x => x.put(e.request, c)); return r; })
      .catch(() => caches.match(e.request, {ignoreSearch: true}).then(r => r || caches.match("./index.html"))));
  } else {
    e.respondWith(caches.match(e.request).then(r => r || fetch(e.request).then(n => { const c = n.clone(); caches.open(V).then(x => x.put(e.request, c)); return n; })));
  }
});
"""

TEMPLATE = r"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#1f6f4a">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Sortir GP">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="icon" href="icon-192.png">
<title>Où sortir · Guadeloupe et Dominique</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
:root { --bg:#f6f5f1; --fg:#1d1d1b; --muted:#6b6b66; --card:#fff; --line:rgba(128,128,128,.22); --acc:#1f6f4a;
  --tabh:58px; --safe:env(safe-area-inset-bottom, 0px); }
@media (prefers-color-scheme: dark) { :root { --bg:#141413; --fg:#ecebe6; --muted:#9c9b95; --card:#1f1f1d; --acc:#5cc492; } }
* { box-sizing:border-box; -webkit-tap-highlight-color:transparent; }
html, body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.45 -apple-system, system-ui, "Segoe UI", sans-serif; }
button { font:inherit; color:inherit; }
a { color:var(--acc); }
.muted { color:var(--muted); } .small { font-size:.85rem; } .xs { font-size:.75rem; }
/* En-tête : le même partout */
header.top { position:sticky; top:0; z-index:500; background:var(--bg); padding:calc(8px + env(safe-area-inset-top, 0px)) 14px 8px;
  border-bottom:1px solid var(--line); }
.hrow { display:flex; justify-content:space-between; align-items:baseline; gap:8px; }
.hrow b { font-size:1.05rem; }
.zsel { display:flex; gap:2px; background:var(--card); border:1px solid var(--line); border-radius:999px; padding:2px; margin-right:auto; }
.zsel button { border:0; background:none; border-radius:999px; padding:3px 10px; font-size:.78rem; cursor:pointer; }
.zsel button.on { background:var(--acc); color:#fff; }
.hrow { align-items:center; flex-wrap:wrap; row-gap:4px; }
@media (max-width: 999px) { #age { width:100%; order:3; } }
#age { font-size:.75rem; cursor:pointer; } #age.old { color:#b06000; font-weight:600; }
.seg { display:flex; gap:4px; margin-top:8px; background:var(--card); border-radius:12px; padding:3px; border:1px solid var(--line); }
.seg button { flex:1; border:0; background:none; padding:6px 2px; border-radius:9px; font-size:.82rem; line-height:1.15; cursor:pointer; }
.seg button small { display:block; font-size:.7rem; color:var(--muted); }
.seg button.on { background:var(--acc); color:#fff; } .seg button.on small { color:rgba(255,255,255,.85); }
/* Contenu */
main { max-width:720px; margin:0 auto; padding:10px 12px calc(var(--tabh) + var(--safe) + 24px); }
.card { background:var(--card); border-radius:14px; padding:12px 14px; margin:10px 0; box-shadow:0 1px 2px rgba(0,0,0,.06); }
.card h2 { font-size:1rem; margin:0; }
.ch { display:flex; justify-content:space-between; align-items:center; gap:8px; }
.more { border:0; background:none; color:var(--acc); padding:6px 0 0; font-size:.85rem; cursor:pointer; }
.chips { display:flex; gap:6px; overflow-x:auto; padding:2px 0 6px; scrollbar-width:none; }
.chips::-webkit-scrollbar { display:none; }
.chip { flex:none; border:1px solid var(--line); background:var(--card); color:var(--fg); border-radius:999px; padding:6px 12px;
  font-size:.85rem; white-space:nowrap; cursor:pointer; text-decoration:none; }
.chip.on { background:var(--acc); border-color:var(--acc); color:#fff; }
/* Note : une seule forme partout */
.badge { display:inline-flex; align-items:center; justify-content:center; min-width:44px; height:28px; padding:0 8px; border-radius:8px;
  color:#fff; font-weight:700; font-size:.9rem; flex:none; }
.badge.sm { min-width:30px; height:22px; font-size:.75rem; border-radius:6px; padding:0 5px; }
.lab { font-size:.72rem; font-weight:600; }
/* Lignes d'activité */
.row { display:flex; gap:10px; align-items:center; padding:10px 0; border-bottom:1px solid var(--line); cursor:pointer; }
.row:last-child { border-bottom:0; }
.row.off { opacity:.55; }
.seg button small.tend { color:#b06000; }
.seg button.on small.tend { color:#ffd9a8; }
.search { width:100%; box-sizing:border-box; border:1px solid var(--line); border-radius:999px; padding:8px 14px; font-size:.9rem;
  background:var(--card); color:var(--fg); margin:4px 0 8px; }
.star { color:#c58a00; }
.row .t { flex:1; min-width:0; }
.row .n { font-weight:600; font-size:.93rem; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.row .s { font-size:.78rem; color:var(--muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.row .cmp { display:flex; gap:3px; }
.kv { display:grid; grid-template-columns:1fr 1fr; gap:10px 14px; margin:10px 0 0; }
.kv div { min-width:0; } .kv .k { font-size:.72rem; color:var(--muted); } .kv .v { font-size:.9rem; font-weight:600; line-height:1.25; }
ul.l { margin:6px 0; padding-left:1.1em; font-size:.86rem; } ul.l li { margin:.3em 0; }
.q { display:inline-block; width:1.2em; height:1.2em; line-height:1.15em; text-align:center; border-radius:50%; border:1px solid currentColor;
  color:var(--acc); font-size:.7rem; font-weight:700; text-decoration:none; margin-left:4px; vertical-align:1px; }
.warn { color:#b06000; font-size:.85rem; } .bad { color:#b3261e; font-size:.85rem; }
.riv { border:1px solid var(--line); border-radius:12px; padding:8px 10px; margin:10px 0; font-size:.85rem; }
.riv .alert { background:#b3261e; color:#fff; border-radius:8px; padding:6px 8px; margin:6px 0; font-weight:600; }
.riv svg { width:100%; height:56px; display:block; margin:4px 0; }
.tag.hot { color:#b3261e; border-color:#b3261e; }
.tag { font-size:.68rem; border:1px solid currentColor; border-radius:6px; padding:0 4px; color:var(--muted); white-space:nowrap; }
.conf { color:#fff; border-radius:999px; padding:2px 9px; font-size:.75rem; font-weight:600; white-space:nowrap; }
/* Barres horaires */
.strip { display:flex; gap:2px; margin:6px 0 2px; }
.strip span { flex:1; height:22px; border-radius:4px; color:#fff; font-size:.62rem; font-weight:600; display:flex; align-items:center;
  justify-content:center; cursor:pointer; text-shadow:0 0 2px rgba(0,0,0,.45); }
.strip span.sel { outline:2px solid var(--fg); } .strip span.faded { opacity:.45; }
.strip span.in { box-shadow:inset 0 -5px 0 rgba(0,0,0,.55); }
table.hh tr.inw td { background:rgba(128,128,128,.14); }
.why { font-size:.82rem; background:rgba(128,128,128,.08); border-radius:10px; padding:6px 10px; margin-top:6px; }
.why ul { margin:4px 0; padding-left:1.1em; }
/* Tableau heure par heure */
.tw { overflow-x:auto; } table.hh { border-collapse:collapse; font-size:.75rem; margin:6px 0; }
table.hh td, table.hh th { padding:4px 6px; border-bottom:1px solid var(--line); text-align:left; white-space:nowrap; }
/* Barre d'onglets : la même partout, en bas */
nav.tabs { position:fixed; left:0; right:0; bottom:0; z-index:900; display:flex; background:var(--card); border-top:1px solid var(--line);
  padding-bottom:var(--safe); }
nav.tabs a { flex:1; height:var(--tabh); display:flex; flex-direction:column; align-items:center; justify-content:center; gap:2px;
  text-decoration:none; color:var(--muted); font-size:.7rem; }
nav.tabs a svg { width:22px; height:22px; stroke:currentColor; fill:none; stroke-width:1.8; }
nav.tabs a.on { color:var(--acc); font-weight:600; }
/* Carte */
#mapwrap { position:fixed; left:0; right:0; bottom:calc(var(--tabh) + var(--safe)); top:var(--top, 110px); display:none; }
#mapwrap.on { display:block; }
#map { position:absolute; inset:0; }
.mapctl { position:absolute; left:8px; right:8px; z-index:600; }
.mapctl.t { top:8px; } .mapctl.b { bottom:10px; background:var(--card); border-radius:12px; padding:6px 10px; box-shadow:0 1px 4px rgba(0,0,0,.2); }
.mapctl .chips { padding:0; }
.hour { display:flex; align-items:center; gap:10px; } .hour input { flex:1; accent-color:var(--acc); }
.grad { height:6px; border-radius:3px; margin-top:4px; background:linear-gradient(90deg,#b3261e,#e06c3c 30%,#f0a500 50%,#7cb342 70%,#1f9d55); }
.camicon { font-size:18px; line-height:22px; text-align:center; background:none; border:0; }
/* Fiche (monte du bas) */
#sheet { position:fixed; inset:0; z-index:1000; display:none; }
#sheet.on { display:block; }
#sheet .bg { position:absolute; inset:0; background:rgba(0,0,0,.35); }
#sheet .pane { position:absolute; left:0; right:0; bottom:0; max-height:88vh; overflow-y:auto; background:var(--bg); border-radius:18px 18px 0 0;
  padding:8px 14px calc(20px + var(--safe)); max-width:720px; margin:0 auto; }
#sheet .grip { width:40px; height:4px; border-radius:2px; background:var(--line); margin:4px auto 8px; }
#sheet .x { position:absolute; right:10px; top:8px; border:0; background:var(--card); border-radius:50%; width:32px; height:32px; font-size:1.1rem; cursor:pointer; }
#sheet h2 { font-size:1.1rem; margin:4px 40px 4px 0; }
/* Comprendre */
#v-comprendre section { background:var(--card); border-radius:14px; padding:12px 14px; margin:12px 0; scroll-margin-top:130px; }
#v-comprendre h2 { font-size:1.02rem; margin:0 0 .4em; }
#v-comprendre table { border-collapse:collapse; width:100%; font-size:.82rem; margin:.4em 0; }
#v-comprendre td, #v-comprendre th { padding:4px 6px; border-bottom:1px solid var(--line); text-align:left; }
.b { font-size:.66rem; font-weight:600; border-radius:6px; padding:1px 6px; vertical-align:2px; white-space:nowrap; }
.b.ech { background:#1f6f4a; color:#fff; } .b.outil { background:#f0a500; color:#1d1d1b; }
.src { font-size:.78rem; color:var(--muted); } .src a { color:inherit; }
.piege { font-size:.86rem; background:rgba(240,165,0,.12); border-radius:8px; padding:6px 10px; }
iframe.cam { width:100%; height:210px; border:0; border-radius:10px; margin-top:6px; }
.ever { display:flex; gap:8px; align-items:center; }
.ever.on { background:rgba(240,165,0,.14); border:2px solid #f0a500; }
/* Grand écran : onglets dans l'en-tête, commandes de carte groupées, fiche en panneau à droite */
#sheet { pointer-events:none; } #sheet .bg, #sheet .pane { pointer-events:auto; }
@media (min-width: 1000px) {
  header.top { padding:10px 20px; }
  .hrow { justify-content:flex-start; gap:16px; margin-right:470px; }
  .seg { max-width:480px; }
  nav.tabs { top:0; bottom:auto; left:auto; right:16px; background:none; border:0; padding:12px 0 0; gap:4px; }
  nav.tabs a { flex:none; flex-direction:row; height:38px; padding:0 14px; gap:6px; font-size:.88rem; border-radius:999px; }
  nav.tabs a svg { width:18px; height:18px; }
  nav.tabs a.on { background:rgba(31,111,74,.12); }
  main { padding-bottom:40px; }
  #mapwrap { bottom:0; }
  .mapctl.t, .mapctl.b { right:auto; width:440px; }
  #sheet .pane { left:auto; right:0; top:var(--top, 110px); bottom:0; width:440px; max-height:none; border-radius:0;
    box-shadow:-2px 0 12px rgba(0,0,0,.15); padding-bottom:20px; }
  #sheet .grip { display:none; }
  body.map #sheet .bg { display:none; }
}
</style></head>
<body>
<header class="top" id="top">
  <div class="hrow"><b>Où sortir</b><span class="zsel" id="zones"></span><span id="age" class="muted"></span></div>
  <div class="seg" id="days"></div>
</header>
<main id="view"><p class="muted">Chargement…</p></main>
<div id="mapwrap">
  <div id="map"></div>
  <div class="mapctl t"><div class="chips" id="mapcats"></div></div>
  <div class="mapctl b">
    <div class="hour"><input type="range" id="hour" min="0" max="14" step="1"><span class="small"><b id="hlabel"></b> <span class="muted xs" id="hsrc"></span></span></div>
    <div class="grad"></div><div class="xs muted" id="legend"></div>
  </div>
</div>
<div id="sheet"><div class="bg"></div><div class="pane"><div class="grip"></div><button class="x" aria-label="Fermer">×</button><div id="sheet-body"></div></div></div>
<nav class="tabs">
  <a href="#point" data-t="point"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/></svg>Le point</a>
  <a href="#carte" data-t="carte"><svg viewBox="0 0 24 24"><path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3z"/><path d="M9 3v15M15 6v15"/></svg>Carte</a>
  <a href="#activites" data-t="activites"><svg viewBox="0 0 24 24"><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/></svg>Activités</a>
  <a href="#comprendre" data-t="comprendre"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17.5v.5"/></svg>Comprendre</a>
</nav>
<template id="t-comprendre"><div class="chips" style="flex-wrap:wrap">%%TOC%%</div>%%COMPRENDRE%%</template>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
"use strict";
const BASE = "%%DATA_BASE%%";
const CATS = {rando: "Randos", riviere: "Rivières", sommet: "Sommets", mer: "Mer calme", surf: "Surf", kite: "Kite / wing"};
const LEG = {rando: "pluie, rafales, chaleur, orages", riviere: "pluie des 24 h avant + pluie à l'heure", sommet: "comme rando + nuage au sommet",
  mer: "petite mer, peu de vent", surf: "hauteur et période de houle", kite: "vent établi 22-45 km/h"};
const SRC = {"AROME": "AROME 2,5 km", "ECMWF-ens": "ECMWF (tendance)", "ECMWF": "ECMWF (tendance)", "mixte": "AROME + ECMWF"};
const DIRS = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"];
let D = null, G = null, map = null, rects = [], markers = [], SP = {};
const ZC = {gp: [16.15, -61.42, 10], dm: [15.42, -61.35, 10]};
const S = Object.assign({day: 0, cat: "all", ile: "all", cmp: false, h: null, zone: "gp", src: "all", q: ""}, (() => {
  try { return JSON.parse(localStorage.getItem("sortir") || "{}"); } catch (e) { return {}; } })());
const save = () => { try { localStorage.setItem("sortir", JSON.stringify({cat: S.cat, ile: S.ile, cmp: S.cmp, zone: S.zone, src: S.src})); } catch (e) {} };
const zoneOf = lat => lat < 15.75 ? "dm" : "gp";
const Z = () => (day().zones || {})[S.zone] || {};

const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const n = (x, d = 0) => x === null || x === undefined || Number.isNaN(x) ? "—" : Number(x).toFixed(d).replace(".", ",");
const Q = a => a ? `<a class="q" href="#comprendre/${a}" aria-label="Comment lire">?</a>` : "";
const dirName = d => d === null || d === undefined ? "—" : DIRS[Math.floor(((d % 360) + 22.5) / 45) % 8];
function color(s) {
  if (s === null || s === undefined) return "#999";
  const st = [[0, [179, 38, 30]], [30, [224, 108, 60]], [50, [240, 165, 0]], [70, [124, 179, 66]], [100, [31, 157, 85]]];
  for (let k = 1; k < st.length; k++) { const [a, ca] = st[k - 1], [b, cb] = st[k];
    if (s <= b) { const t = (s - a) / (b - a); return `rgb(${ca.map((v, i) => Math.round(v + t * (cb[i] - v))).join(",")})`; } }
  return "rgb(31,157,85)";
}
const label = s => s === null || s === undefined ? "—" : s >= 75 ? "Top" : s >= 55 ? "Bien" : s >= 35 ? "Moyen" : "À éviter";
function badge(r, sm) {
  if (!r || r.score === null || r.score === undefined) return `<span class="badge ${sm ? "sm" : ""}" style="background:#999">—</span>`;
  const no = r.label === "Non";
  return `<span class="badge ${sm ? "sm" : ""}" style="background:${no ? "#7a1f1a" : color(r.score)}" title="${esc(r.label)}">${no ? "Non" : r.score}</span>`;
}
const day = () => D.days[S.day] || D.days[0];
const sc = id => (day().scores || {})[id] || {};
const isToday = () => day().date === new Date().toLocaleDateString("en-CA", {timeZone: "America/Guadeloupe"});

/* ---------- En-tête : jour et âge du rapport ---------- */
function header() {
  const box = $("#days"); box.innerHTML = "";
  D.days.forEach((dd, i) => {
    const [a, b] = dd.title.split(" · ");
    const nm = a === "Aujourd'hui" ? "Auj." : a === "Après-demain" ? "Après-dem." : a === "Dans 3 jours" ? "J+3" : a;
    const btn = document.createElement("button"); btn.className = i === S.day ? "on" : "";
    btn.innerHTML = `${esc(nm)}<small${dd.tendance ? ' class="tend"' : ""}>${esc(dd.tendance ? "tendance" : b.split(" ").slice(0, 2).join(" "))}</small>`;
    if (dd.tendance) btn.title = `${b} : au-delà d'AROME, modèle global corrigé du relief (moins fiable)`;
    btn.onclick = () => { S.day = i; render(); }; box.appendChild(btn);
  });
  $("#zones").innerHTML = Object.entries(D.zones || {gp: {nom: "Guadeloupe"}}).map(([k, z]) =>
    `<button class="${S.zone === k ? "on" : ""}" data-zone="${k}">${esc(z.nom)}</button>`).join("");
  const h = (Date.now() - new Date(D.generated_utc).getTime()) / 36e5, mj = D.maj || {};
  const el = $("#age"); el.className = h > 14 ? "old" : "muted";
  el.textContent = (navigator.onLine === false ? "hors ligne · " : "") + `rapport ${D.generated.split(" à ")[1] || ""}` +
    (h >= 1 ? ` · il y a ${Math.round(h)} h` : "") +
    (mj.prochaine_publication && new Date(mj.prochaine_publication) > Date.now() ? ` · suivant vers ${hm(mj.prochaine_publication)}` : "") + " ⓘ";
  el.onclick = majInfo;
  document.documentElement.style.setProperty("--top", $("#top").offsetHeight + "px");
}

/* ---------- Fraîcheur du rapport ---------- */
function hm(iso) {  // heure de Guadeloupe, « 15h30 »
  const [hh, mm] = new Date(iso).toLocaleTimeString("fr-FR", {timeZone: "America/Guadeloupe", hour: "2-digit", minute: "2-digit"}).split(":");
  return `${+hh}h${mm}`;
}
function dur(min) { return min < 60 ? `${Math.max(0, min)} min` : `${Math.floor(min / 60)} h${min % 60 ? " " + String(min % 60).padStart(2, "0") : ""}`; }
function majInfo() {
  const mj = D.maj || {}, h = (Date.now() - new Date(D.generated_utc).getTime()) / 36e5;
  let t = `<h2>Fraîcheur du rapport</h2><p>Calculé à <b>${hm(D.generated_utc)}</b>${h >= 1 ? ` (${ago(h)})` : ""}.</p><ul class="small">`;
  if (mj.arome_run) {
    const ec = mj.ecart_min;
    t += `<li><b>AROME</b> (2,5 km, sert jusqu'à J+1) : run de ${new Date(mj.arome_run).getUTCHours()}h UTC, publié par Météo-France vers ${hm(mj.arome_publie)}` +
      ` → rapport calculé ${dur(ec)} après. ${ec > 75 ? "<span class='warn'>Retard : GitHub a lancé le calcul tard.</span>" : "Normal : la vérification a lieu chaque heure."}</li>`;
  } else t += `<li><b>AROME</b> indisponible pour ce rapport : tout vient d'ECMWF, moins précis sur le relief.</li>`;
  if (mj.ecmwf_utc) t += `<li><b>ECMWF</b> (au-delà d'AROME) : ${mj.ecmwf_frais ? "rechargé pour ce rapport" : `copie de ${hm(mj.ecmwf_utc)}`}. ` +
    `Il n'est rechargé que 2 fois par jour (vers 9h30 et 21h30) pour rester dans le quota gratuit d'Open-Meteo : il ne sert qu'au-delà d'AROME, où une copie de quelques heures change peu.</li>`;
  if (mj.prochaine_publication) t += `<li><b>Prochain run AROME</b> publié vers ${hm(mj.prochaine_publication)} : le rapport suit dans l'heure si GitHub lance le calcul à temps.</li>`;
  t += `<li><b>Niveau des rivières</b> : en direct dans les fiches (stations DEAL), indépendant du rapport.</li></ul>`;
  t += `<p class="xs muted">L'app relit le rapport quand tu la rouvres, et toutes les 30 min si elle reste ouverte. ${Q("modeles")}</p>`;
  openSheet(t);
}

/* ---------- Le point ---------- */
function vPoint() {
  const dd = day(), zz = Z(), av = zz.avis || {}, cf = av.confiance || {};
  let h = "";
  (D.warnings || []).slice(0, 1).forEach(w => h += `<p class="bad">${esc(w)}${D.warnings.length > 1 ? ` <span class="muted">(+${D.warnings.length - 1})</span>` : ""}</p>`);
  // Avis du jour : coup d'œil, puis lecture sur demande
  h += `<div class="card"><div class="ch"><h2>L'avis du jour</h2>` +
    (cf.niveau ? `<span class="conf" style="background:${{"élevée": "#1f9d55", "moyenne": "#f0a500", "faible": "#b3261e"}[cf.niveau]}">Confiance ${cf.niveau}</span>` : "") + `</div>`;
  const KN = {"Alizé vers 1 000 m": "Alizé (1 000 m)", "Couche nuageuse d'alizé": "Nuages d'alizé", "Mer au large": "Mer au large", "Poussières sahariennes": "Poussières"};
  h += `<div class="kv">` + (av.chiffres || []).map(c => { const k = c.label.replace(/ \(.*\)$/, "");
    const lab = KN[k] || (k.startsWith("Pluie") ? "Pluie (relief)" : k.startsWith("Instabilité") ? "Instabilité" : k);
    return `<div><div class="k">${esc(lab)}</div><div class="v">${esc(c.valeur.replace(/ \(.*\)$/, ""))}</div></div>`; }).join("") + `</div>`;
  h += `<div id="avis-more" hidden><ul class="l">` + (av.chiffres || []).map(c => `<li><b>${esc(c.label)}</b> → ${esc(c.lecture)}${Q(c.aide)}</li>`).join("") + `</ul>`;
  if ((av.lecture || []).length) h += `<p class="small"><b>Ce qu'en lirait un prévisionniste</b>${Q("alize")}</p><ul class="l">` + av.lecture.map(t => `<li>${esc(t)}</li>`).join("") + `</ul>`;
  if ((cf.lignes || []).length) h += `<p class="small"><b>Pourquoi cette confiance</b>${Q("confiance")}</p><ul class="l">` + cf.lignes.map(x => `<li>${esc(x.t)}</li>`).join("") + `</ul>`;
  h += `<p class="xs muted">Prévision : ${esc(dd.couverture)}</p></div><button class="more" data-tog="avis-more">Lire l'analyse</button></div>`;
  // À faire : le top
  h += `<div class="card"><h2>À faire ${isToday() ? "aujourd'hui" : "ce jour-là"}</h2>`;
  (zz.top || []).forEach(id => h += rowHtml(id, true));
  if (!(zz.top || []).length) h += `<p class="small muted">Rien de vraiment praticable selon les modèles.</p>`;
  h += `<button class="more" data-go="#activites">Toutes les activités →</button></div>`;
  // Pépites du jour
  const dayname = dd.title.split(" · ")[1];
  const zp = (D.pepites || []).filter(p => (p.zone || "gp") === S.zone);
  const pep = zp.filter(p => p.jour === dayname), other = zp.filter(p => p.jour !== dayname);
  h += `<div class="card"><h2>Pépites (lever, coucher)</h2>`;
  if (pep.length) pep.forEach((p, i) => h += pepHtml(p, "p" + i));
  else h += `<p class="small muted">Pas de lever ni de coucher dégagé prévu ce jour-là.${other.length ? ` Prochaine : <b>${esc(other[0].jour)}</b> · ${esc(other[0].texte)}` : ""}</p>`;
  h += `</div>`;
  // Sommets : une ligne par sommet, la barre horaire au toucher
  h += `<div class="card"><h2>Sommets heure par heure${Q("sommet")}</h2>`;
  Object.entries(dd.sommets || {}).forEach(([nom, x], k) => { if ((x.zone || "gp") !== S.zone) return;
    h += `<div class="row" data-tog="som${k}"><div class="t"><div class="n">${esc(nom)} <span class="muted xs">${x.alt || ""} m</span></div>` +
      `<div class="s">${esc(x.texte || "")}</div></div>${sunMark("🌅", x.lever)}${sunMark("🌇", x.coucher)}</div>` +
      `<div id="som${k}" hidden>${stripHtml(nom, x, k)}</div>`;
  });
  h += `</div>`;
  // Everesting
  const ev = D.everesting;
  if (S.zone === "gp" && ev && (ev.jours || []).length) {
    const st = ev.etoile, b = ev.meilleure;
    h += `<div class="card ever ${st ? "on" : ""}" data-tog="ev-more" style="cursor:pointer"><div class="t" style="flex:1"><b>${st ? "⭐" : "☆"} Everesting Soufrière</b><div class="small">` +
      (st ? `Départ ${esc(st.depart_txt)} · ${n(st.pluie, 1)} mm sur 24 h${st.source === "AROME" ? "" : " · tendance"}` :
        `Pas encore de fenêtre · la moins mauvaise : ${esc(b.depart_txt)}`) + `</div></div><span class="muted">›</span></div>`;
    h += `<div id="ev-more" hidden class="card">${evHtml(ev)}</div>`;
  }
  // Webcams : repliées, chargées au toucher
  const cams = (D.webcams || []).map((w, i) => [w, i]).filter(([w]) => !w.lat || zoneOf(w.lat) === S.zone);
  if (cams.length) {
    h += `<div class="card"><div class="ch" data-tog="cams" style="cursor:pointer"><h2>Webcams (${cams.length})</h2><span class="muted">›</span></div><div id="cams" hidden>` +
      cams.map(([w, i]) => `<div class="row" data-cam="${i}"><div class="t"><div class="n">📷 ${esc(w.titre)}</div></div></div><div id="cam${i}"></div>`).join("") + `</div></div>`;
  }
  return h;
}
function sunMark(icon, s) {
  if (!s) return "";
  return `<span class="xs" style="white-space:nowrap">${icon}${s.top ? "<b style='color:#1f9d55'>✓</b>" : "<span class='muted'>✗</span>"}</span>`;
}
function stripHtml(nom, x, k) {
  const E = D.etats || {};
  const hs = Object.keys(x.etats || {}).map(Number).sort((a, b) => a - b);
  let s = `<div class="strip">` + hs.map(hh => { const st = x.etats[hh]; const e = E[st || "none"] || ["—", "#ccc"];
    return `<span style="background:${e[1]}" data-why="${k}:${hh}">${hh}</span>`; }).join("") + `</div>`;
  s += `<div class="xs muted">` + Object.entries(E).filter(([key]) => key !== "none").map(([, e]) => `<span style="color:${e[1]}">■</span> ${esc(e[0])}`).join(" · ") + `</div>`;
  s += `<div class="small">🌅 ${esc(x.lever.heure)} : ${esc((E[x.lever.etat || "none"] || ["—"])[0].toLowerCase())} · 🌇 ${esc(x.coucher.heure)} : ${esc((E[x.coucher.etat || "none"] || ["—"])[0].toLowerCase())}</div>`;
  return s + `<div class="why" id="why${k}" hidden></div>`;
}
function pepHtml(p, key) {
  let h = `<div class="row" data-tog="${key}"><div class="t"><div class="n" style="white-space:normal">${esc(p.texte)}</div>` +
    `<div class="s">${p.fiable ? "AROME" : "tendance ECMWF, peu fiable"}${p.confiance ? " · confiance " + esc(p.confiance) : ""}</div></div><span class="muted">›</span></div><div id="${key}" hidden>`;
  (p.details || []).forEach(x => {
    h += `<p class="small"><b>${esc(x.nom)}</b> (${x.alt} m) · ${esc(x.creneau || "")}${x.source ? ` <a href="${esc(x.source)}" target="_blank" rel="noopener">fiche</a>` : ""}</p>` +
      `<ul class="l">${(x.lignes || []).map(l => `<li>${esc(l)}</li>`).join("")}</ul>` + (x.horizon ? `<p class="small">${esc(x.horizon)}</p>` : "");
  });
  return h + `<p class="xs muted">${esc(((p.details || [])[0] || {}).rappel || "")}${Q("couche")}</p></div>`;
}
function evHtml(ev) {
  let h = `<p class="small">${ev.allers_retours} allers-retours Bains Jaunes ↔ sommet (${ev.dplus_ar} m chacun). Meilleure fenêtre de 24 h par jour de départ.${Q("everesting")}</p>`;
  ev.jours.forEach(w => {
    h += `<div class="row" style="cursor:default"><div class="t"><div class="n">${w.etoile ? "⭐ " : ""}${esc(w.depart_txt)}</div>` +
      `<div class="s" style="white-space:normal">${n(w.pluie, 1)} mm · ${w.heures_moderees} h ≥ 2,5 mm/h · orage ${w.orage ? "oui" : "non"} · rafales ${n(w.rafales)} km/h · nuit ${n(w.tmin)} °C · nuage ${w.nuage_h} h · ` +
      `${w.scenarios === null ? "—" : w.scenarios + " % des scénarios secs"} · ${esc(w.source)}</div></div></div>`;
  });
  return h + `<p class="xs muted">⭐ : pas d'orage, ≤ ${ev.seuils.pluie} mm sur 24 h, aucune heure ≥ 2,5 mm/h, rafales &lt; ${ev.seuils.rafales} km/h, ≥ ${ev.seuils.scenarios} % des scénarios secs (seuils de l'outil). Au-delà de ~2 jours : tendance, à confirmer la veille.</p>`;
}

/* ---------- Activités : une seule liste ---------- */
/* ---------- Rivières : niveau mesuré (stations DEAL, Hub'Eau) ---------- */
const LIVE = {};
function stOf(sp) {
  const p = sp && sp.station; if (!p || !D.stations) return null;
  const st = D.stations[p.code]; if (!st) return null;
  const m = Object.assign({}, st, LIVE[p.code] || {}, {lien: p.lien});
  if (m.ok && m.t) { m.age_h = (Date.now() - Date.parse(m.t)) / 3.6e6; Object.assign(m, classifyJS(m)); }  // l'âge compte au moment où tu regardes
  return m;
}
function classifyJS(s) {  // mêmes règles que meteo/hydro.py (seuils envoyés dans data.json)
  const R = D.hydro || {stale_h: 3, rise30: 50}, fresh = s.age_h !== undefined && s.age_h <= R.stale_h;
  const etat = s.p90 == null ? "historique trop court" : s.h >= s.p90 ? "haute" : s.h >= s.p75 ? "un peu haute" : "habituelle";
  const tend = s.d30 != null && s.d30 >= R.rise30 ? "monte vite" : s.d60 != null && s.d60 >= 20 ? "monte" : s.d60 != null && s.d60 <= -20 ? "baisse" : "stable";
  return {etat, tendance: tend, alerte: fresh && (etat === "haute" || tend === "monte vite"), fraiche: fresh};
}
function liveFetch(code) {  // dernière heure de mesures, en direct ; si le navigateur bloque, on garde le rapport
  const u = `https://hubeau.eaufrance.fr/api/v2/hydrometrie/observations_tr?code_entite=${code}&grandeur_hydro=H&size=30&sort=desc&fields=date_obs,resultat_obs`;
  return fetch(u).then(r => r.json()).then(js => {
    const a = (js.data || []).filter(x => x.resultat_obs != null).map(x => [Date.parse(x.date_obs), x.resultat_obs]);
    if (!a.length) return;
    const [t, h] = a[0], near = m => { const c = a.find(x => Math.abs(x[0] - (t - m * 60000)) <= 12 * 60000); return c ? h - c[1] : null; };
    const st = Object.assign({}, D.stations[code], {h, t: new Date(t).toISOString(), age_h: (Date.now() - t) / 3.6e6, d30: near(30), d60: near(60), live: true});
    LIVE[code] = Object.assign({h: st.h, t: st.t, age_h: st.age_h, d30: st.d30, d60: st.d60, live: true}, classifyJS(st));
  }).catch(() => {});
}
function ago(h) { return h < 1 ? `il y a ${Math.max(1, Math.round(h * 60))} min` : h < 48 ? `il y a ${Math.round(h)} h` : `il y a ${Math.round(h / 24)} j`; }
function sparkline(st) {
  const v = st.serie48 || [], ok = v.filter(x => x != null);
  if (ok.length < 3) return "";
  const lo = Math.min(...ok, st.p50 ?? Infinity) * 0.95, hi = Math.max(...ok, st.p90 ?? -Infinity) * 1.05, W = 300, H = 56;
  const X = i => (i / (v.length - 1)) * W, Y = x => H - ((x - lo) / (hi - lo || 1)) * H;
  let path = "", pen = false;
  v.forEach((x, i) => { if (x == null) { pen = false; return; } path += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(x).toFixed(1)}`; pen = true; });
  const line = (y, c, t) => y == null ? "" : `<line x1="0" x2="${W}" y1="${Y(y).toFixed(1)}" y2="${Y(y).toFixed(1)}" stroke="${c}" stroke-dasharray="4 3" stroke-width="1"/><text x="${W - 2}" y="${(Y(y) - 2).toFixed(1)}" font-size="9" text-anchor="end" fill="${c}">${t}</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-label="Hauteur d'eau sur 48 h">${line(st.p50, "var(--muted)", "habituel")}${line(st.p90, "#b06000", "haut")}<path d="${path}" fill="none" stroke="var(--acc)" stroke-width="2"/></svg>`;
}
function rivBlock(sp) {
  const st = stOf(sp);
  if (!st) return "";
  const head = `<b>Rivière maintenant</b><div class="xs muted">Mesure DEAL : ${esc(st.riviere)}, station ${esc(st.nom)} · ${esc(st.lien)}</div>`;
  if (!st.ok) return `<div class="riv" id="riv-now">${head}<div class="small muted">La station ne transmet pas de mesure en ce moment.</div></div>`;
  const cm = x => x == null ? "—" : n(x / 10, 0) + " cm";
  const ETAT = {"habituelle": "Niveau habituel", "un peu haute": "Niveau un peu haut", "haute": "Niveau haut", "historique trop court": "Historique trop court pour comparer"};
  const tend = st.tendance && st.tendance !== "stable" ? `, ${st.tendance}${st.d60 != null ? ` (${st.d60 >= 0 ? "+" : ""}${n(st.d60 / 10, 0)} cm en 1 h)` : ""}` : st.tendance ? ", stable" : "";
  let h = `<div class="riv" id="riv-now">${head}`;
  if (st.alerte) h += `<div class="alert">Déconseillé maintenant : rivière ${st.etat === "haute" ? "haute" : "qui monte vite"}. Sur place, eau boueuse et feuilles qui flottent = crue qui arrive.</div>`;
  h += `<div>${esc(ETAT[st.etat] || st.etat)}${tend}. Hauteur à la station ${cm(st.h)} (habituel ${cm(st.p50)}, haut à partir de ${cm(st.p90)}).</div>`;
  h += sparkline(st);
  h += `<div class="xs muted">${st.fraiche ? "" : "⚠ Mesure ancienne : la station n'a rien transmis depuis. "}Mesure ${ago(st.age_h)}${st.live ? " (en direct)" : " (au moment du rapport)"} · courbe des 48 dernières heures · « habituel » et « haut » = 50 % et 90 % des mesures du dernier mois · <a href="${esc(st.fiche)}" target="_blank" rel="noopener">fiche de la station</a> ${Q("riviere")}</div>`;
  if (/voisine/.test(st.lien)) h += `<div class="xs muted">Station sur une rivière voisine : elle indique l'état du versant, pas une mesure de cette rivière.</div>`;
  return h + `</div>`;
}
function rowHtml(id, single, off) {
  const sp = SP[id], r = sc(id);
  if (!sp) return "";
  const star = sp.liste === "moi" && S.src === "all" ? `<span class="star" title="Ta liste">★</span> ` : "";
  const when = r.start ? `${r.start} → ${r.end}${r.passe ? " (passé)" : ""}` : "";
  const why = (r.reasons || [])[0] || "";
  const st = isToday() ? stOf(sp) : null;
  const tagRiv = st && st.alerte ? `<span class="tag hot">${st.etat === "haute" ? "rivière haute" : "monte vite"}</span> ` : "";
  let right = badge(r);
  const cmp = S.cmp && !single;
  if (cmp) right = `<span class="cmp">` + D.days.map(dd => badge((dd.scores || {})[id], true)).join("") + `</span>`;
  return `<div class="row${off ? " off" : ""}" data-id="${esc(id)}">${cmp ? "" : right}<div class="t"><div class="n">${star}${esc(sp.nom)}</div>` +
    `<div class="s">${tagRiv}${esc([when, why, sp.ile].filter(Boolean).join(" · "))}</div></div>${cmp ? right : ""}</div>`;
}
function vActivites() {
  const inZone = D.spots.filter(s => (s.zone || "gp") === S.zone);
  const iles = [...new Set(inZone.map(s => s.ile).filter(Boolean))].sort((a, b) => (a === "Mer") - (b === "Mer") || a.localeCompare(b));
  let h = `<div class="chips" id="f-cat">` + [["all", "Toutes"], ...Object.entries(CATS)].map(([k, v]) => `<button class="chip ${S.cat === k ? "on" : ""}" data-cat="${k}">${v}</button>`).join("") + `</div>`;
  h += `<div class="chips" id="f-ile">` + [["all", "Toutes les îles"], ...iles.map(x => [x, x])].map(([k, v]) => `<button class="chip ${S.ile === k ? "on" : ""}" data-ile="${esc(k)}">${esc(v)}</button>`).join("") +
    `<button class="chip ${S.cmp ? "on" : ""}" data-cmp="1">Comparer 3 jours</button></div>`;
  if (S.ile !== "all" && !iles.includes(S.ile)) S.ile = "all";
  h += `<div class="chips" id="f-src">` + [["all", "Tout"], ["moi", "★ Ma liste"], ["parc", "Parc national"]].map(([k, v]) =>
    `<button class="chip ${S.src === k ? "on" : ""}" data-src="${k}">${v}</button>`).join("") + `</div>`;
  h += `<input class="search" id="q" type="search" placeholder="Rechercher une activité…" value="${esc(S.q)}" autocomplete="off">`;
  return h + `<div id="act-list">${actList(inZone)}</div>`;
}
function norm(x) { return String(x || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
function actList(inZone) {
  inZone = inZone || D.spots.filter(s => (s.zone || "gp") === S.zone);
  const q = norm(S.q).trim();
  const list = inZone.filter(s => (S.cat === "all" || s.cat === S.cat) && (S.ile === "all" || s.ile === S.ile)
      && (S.src === "all" || (s.liste || "moi") === S.src) && (!q || norm(s.nom + " " + (s.secteur || "")).includes(q)))
    .map(s => ({s, r: sc(s.id)})).sort((a, b) => (b.r.label === "Non" ? -1 : b.r.score ?? -1) - (a.r.label === "Non" ? -1 : a.r.score ?? -1));
  if (!list.length) return `<div class="card"><p class="small muted">Aucune activité avec ces filtres.</p></div>`;
  const good = list.filter(x => x.r.label !== "Non" && (x.r.score ?? 0) >= 35), bad = list.filter(x => !good.includes(x));
  let h = `<div class="card">${good.map(x => rowHtml(x.s.id)).join("")}`;
  if (bad.length) h += `<p class="xs muted" style="margin:10px 0 0">À éviter ou déconseillé ce jour-là (${bad.length}) :</p>` + bad.map(x => rowHtml(x.s.id, false, true)).join("");
  return h + `</div>`;
}

/* ---------- Fiche d'une activité ---------- */
const nowGP = () => new Date(new Date().toLocaleString("en-US", {timeZone: "America/Guadeloupe"})).getHours();
const win = r => { const st = parseInt(r.start); return [st, r.dur || (parseInt(r.end) - st)]; };
function hourInfo(sp, x) {
  const b = x.brut || {}, L = [`pluie ${n(b.pluie, 1)} mm/h${b.proba ? ` (risque ${b.proba} %)` : ""}`];
  if (["mer", "surf", "kite"].includes(sp.cat)) {
    if (sp.cat === "surf") L.push(`houle ${n(b.houle, 1)} m · ${n(b.periode)} s · de ${dirName(b.dir)}`); else L.push(`creux ${n(b.creux, 1)} m`);
    L.push(`vent ${n(b.vent)} km/h (${b.vent === null || b.vent === undefined ? "—" : Math.round(b.vent / 1.852)} nœuds)`);
    if (b.rel) L.push(`vent ${b.rel} (de ${dirName(b.dirv)})`);
    if (sp.cat === "kite" && b.proba_grain) L.push(`averse dans ${b.proba_grain} % des scénarios`);
  }
  if (b.amont !== undefined && b.amont !== null) L.push(`bassin ${n(b.amont, 1)} mm/h (10 % des scénarios les plus pluvieux)`);
  L.push(`rafales ${n(b.rafales)} km/h`);
  if (b.t2m !== undefined && b.t2m !== null) L.push(`${n(b.t2m)} °C`);
  if (b.orage) L.push("orage possible");
  const E = D.etats || {};
  (b.points_hauts || []).forEach(p => L.push(p.nom.split(" (")[0] + " : " + ((E[p.etat || "none"] || ["—"])[0]).toLowerCase()));
  return L;
}
function hoursTable(sp, r) {
  const d = r.detail || {}, hs = (d.jour || d.heures || []).filter(x => x.brut), [st, du] = win(r);
  if (!hs.length) return "";
  const pl = b => n(b.pluie, 1) + (b.proba ? ` (${b.proba} %)` : "");
  const C = {
    rando: [["Pluie mm/h", pl, "pluie"], ["Rafales", b => n(b.rafales), "vent"], ["Vent", b => n(b.vent), "vent"], ["°C", b => n(b.t2m), "chaleur"], ["Nuages bas", b => n(b.nuages_bas) + " %", "couche"]],
    riviere: [["Pluie mm/h", pl, "pluie"], ["Bassin mm/h", b => n(b.amont, 1), "riviere"], ["Rafales", b => n(b.rafales), "vent"], ["°C", b => n(b.t2m), "chaleur"]],
    mer: [["Creux m", b => n(b.creux, 1), "mer"], ["Vent", b => n(b.vent), "vent"], ["Rafales", b => n(b.rafales), "vent"], ["Pluie", pl, "pluie"]],
    surf: [["Houle m", b => n(b.houle, 1), "houle"], ["Période s", b => n(b.periode), "houle"], ["Direction", b => dirName(b.dir), "houle"], ["Vent", b => n(b.vent), "vent"], ["Vent / spot", b => b.rel ? `${b.rel} (${dirName(b.dirv)})` : "—", "houle"]],
    kite: [["Vent (nœuds)", b => n(b.vent) + (b.vent ? ` (${Math.round(b.vent / 1.852)})` : ""), "kite"], ["Rafales", b => n(b.rafales), "vent"],
      ["Rafales ÷ vent", b => b.rafales && b.vent ? n(b.rafales / b.vent, 1) : "—", "kite"], ["Vent / spot", b => b.rel ? `${b.rel} (${dirName(b.dirv)})` : "—", "kite"],
      ["Averse (scénarios)", b => b.proba_grain ? b.proba_grain + " %" : "—", "kite"], ["Pluie", pl, "pluie"]],
  };
  const E = D.etats || {};
  let c = C[sp.cat] || C.rando;
  if (sp.cat === "sommet") c = C.rando.concat([["Points hauts", b => (b.points_hauts || []).map(p => p.nom.split(" (")[0] + " : " + ((E[p.etat || "none"] || ["—"])[0]).toLowerCase()).join(", ") || "—", "sommet"]]);
  let t = `<div class="tw"><table class="hh"><tr><th>h</th><th>Note</th>` + c.map(([l, , a]) => `<th>${l}${Q(a)}</th>`).join("") + `<th>Retiré</th><th>Modèle</th></tr>`;
  hs.forEach(x => { t += `<tr class="${x.h >= st && x.h < st + du ? "inw" : ""}"><td>${x.h}h</td><td><b>${x.score}</b></td>` + c.map(([, f]) => `<td>${esc(f(x.brut))}</td>`).join("") +
    `<td>${esc(Object.entries(x.pens).map(([k, v]) => (D.pen_labels[k] || k) + " −" + v).join(", ") || "—")}</td><td class="muted">${x.brut.src === "AROME" ? "AROME" : "ECMWF"}</td></tr>`; });
  t += `</table></div><p class="xs muted">Vent et rafales en km/h. Lignes grisées : le créneau conseillé (${r.start} → ${r.end}).</p>`;
  if (sp.cat === "surf" && sp.houle) t += `<p class="small muted">Houle qui convient à ce spot : de ${dirName(sp.houle[0])} à ${dirName(sp.houle[1])}.</p>`;
  return t;
}
function fiche(id) {
  const sp = SP[id], r = sc(id), d = r.detail;
  if (!sp) return;
  S.fiche = id;
  let h = `<h2>${esc(sp.nom)}</h2><div class="ch"><div class="small muted">${esc([sp.ile, sp.secteur, CATS[sp.cat], sp.niveau].filter(Boolean).join(" · "))}</div>${badge(r)}</div>`;
  h += `<p class="small"><b>${esc(day().title)}</b>${r.start ? ` · départ ${r.start} → retour ${r.end}` : ""}${r.passe ? " <span class='tag'>créneau passé</span>" : ""} <span class="muted">· ${esc(SRC[r.source] || r.source || "")}</span></p>`;
  if ((r.reasons || []).length) h += `<p class="small">${esc(r.reasons.join(" · "))}</p>`;
  if (sp.station) h += isToday() ? rivBlock(sp) : `<p class="xs muted">Niveau mesuré de la rivière : visible le jour même (onglet Aujourd'hui).</p>`;
  const off = sp.officiel;
  if (off && off.impraticable) h += `<p class="bad">⛔ Itinéraire marqué impraticable par le Parc national : fermé.</p>`;
  if (sp.acces) h += `<p class="warn">⚠ ${esc(sp.acces)}</p>`;
  if (sp.conseil) h += `<p class="small muted">${esc(sp.conseil)}</p>`;
  if (off) h += `<p class="xs muted">${sp.auto ? "Itinéraire officiel du Parc national, ajouté automatiquement : points météo pris sur la trace (moins précis que tes réglages). " : "★ Ta liste · "}` +
    `${off.impraticable ? "" : "ouvert selon le Parc national · "}` +
    `${off.difficulte ? esc(off.difficulte) + " · " : ""}${off.km ? n(off.km, 1) + " km · " : ""}${off.denivele ? off.denivele + " m D+ · " : ""}` +
    `${off.pdf ? `<a href="${esc(off.pdf)}" target="_blank" rel="noopener">fiche officielle du Parc</a>` : ""} ${Q("liste")}</p>`;
  if (sp.relief && Math.abs(sp.relief - 1) >= 0.15 && /^ECMWF/.test(r.source || "")) h += `<p class="xs muted">Pluie du modèle global corrigée du relief : ×${n(sp.relief, 1)} (appris en comparant AROME et ECMWF ces derniers jours) ${Q("modeles")}</p>`;
  if (sp.cat === "kite") h += `<p class="xs"><a href="https://www.windy.com/?radar,${sp.lat.toFixed(3)},${sp.lon.toFixed(3)},11" target="_blank" rel="noopener">Radar en direct (Windy)</a> <span class="muted">: avant de gréer, regarde si des grains arrivent au vent.</span></p>`;
  const [st, du] = win(r), past = isToday() ? nowGP() : -1;
  if ((r.departs || []).length > 1) h += `<p class="small" style="margin:10px 0 0"><b>Si je pars à…</b> <span class="xs muted">sortie de ${du} h, touche une heure</span></p><div class="strip">` +
    r.departs.map(x => `<span data-dep="${esc(id)}|${x.h}" class="${x.h === st ? "sel" : ""} ${x.h < past ? "faded" : ""}" style="background:${color(x.nogo ? 0 : x.s)}" title="${x.h}h → ${x.h + du}h · ${x.nogo ? "déconseillé" : x.s}${x.r.length ? " · " + esc(x.r.join(" · ")) : ""}">${x.h}h</span>`).join("") +
    `</div><div id="dep-info" class="why" hidden></div>`;
  const J = (d && (d.jour || d.heures)) || [];
  if (J.length) h += `<p class="small" style="margin:10px 0 0"><b>Heure par heure</b> <span class="xs muted">souligné : le créneau ${r.departs && r.departs.length > 1 ? "choisi" : "conseillé"}</span></p><div class="strip">` +
    J.map(x => `<span data-hr="${esc(id)}|${x.h}" class="${x.h >= st && x.h < st + du ? "in" : ""} ${x.h < past ? "faded" : ""}" style="background:${color(x.score)}" title="${x.h}h · ${x.score} · ${esc(hourInfo(sp, x).join(" · "))}">${x.h}</span>`).join("") +
    `</div><div id="hr-info" class="why" hidden></div>`;
  if ((r.lecture || []).length) h += `<p class="small" style="margin-bottom:0"><b>Les chiffres et ce qu'ils veulent dire</b></p><ul class="l">` +
    r.lecture.map(x => typeof x === "string" ? `<li>${esc(x)}</li>` : `<li>${esc(x.t)}${Q(x.aide)}</li>`).join("") + `</ul>`;
  // Les autres jours, d'un coup d'œil
  h += `<div class="chips" style="margin-top:6px">` + D.days.map((dd, i) => { const o = (dd.scores || {})[id] || {};
    return `<button class="chip ${i === S.day ? "on" : ""}" data-fday="${i}" data-fid="${esc(id)}">${esc(dd.title.split(" · ")[0])} · ${o.label === "Non" ? "Non" : (o.score ?? "—")}</button>`; }).join("") + `</div>`;
  if (d) {
    h += `<button class="more" data-tog="fd">Tout le détail : heure par heure, calcul</button><div id="fd" hidden>` + hoursTable(sp, r);
    const pm = Object.entries(d.pens_moy || {}).map(([k, v]) => `${k} −${n(v, 1)}`).join(", ") || "aucune";
    h += `<p class="small"><b>Calcul de la note</b>${Q("score")}</p><ul class="l"><li>Chaque heure part de 100, moins des pénalités. Moyennes par heure : ${esc(pm)}.</li>` +
      `<li>Note du créneau = 0,6 × moyenne des heures (${d.moyenne}) + 0,4 × heure la plus mauvaise (${d.pire_h}h : ${d.pire}) = <b>${d.creneau}</b></li>` +
      (d.ajustements || []).map(a => `<li>${esc(a.raison)} ${a.points === null ? "→ note 0" : ": " + (a.points > 0 ? "+" : "") + n(a.points, 0)}</li>`).join("") +
      `<li>Note finale : <b>${d.final}</b></li></ul></div>`;
  }
  openSheet(h);
  if (sp.station && isToday() && D.stations) liveFetch(sp.station.code).then(() => {
    const el = document.getElementById("riv-now");
    if (el && $("#sheet").classList.contains("on")) el.outerHTML = rivBlock(sp);
  });
}
let liveDone = 0;
function liveAll() {  // une fois par 10 min : niveaux en direct pour les pastilles des listes
  if (!D.stations || Date.now() - liveDone < 600000) return;
  liveDone = Date.now();
  const codes = [...new Set(D.spots.filter(s => s.station).map(s => s.station.code))];
  Promise.all(codes.map(liveFetch)).then(() => {
    const changed = codes.some(c => LIVE[c] && !!LIVE[c].alerte !== !!(D.stations[c] || {}).alerte);
    const t = tab();
    if (!changed || $("#sheet").classList.contains("on") || !isToday() || (t !== "activites" && t !== "point")) return;
    const y = scrollY; $("#view").innerHTML = t === "activites" ? vActivites() : vPoint(); scrollTo(0, y);
  });
}
function openSheet(h) { $("#sheet-body").innerHTML = h; $("#sheet").classList.add("on"); $("#sheet .pane").scrollTop = 0; }
function closeSheet() { $("#sheet").classList.remove("on"); S.fiche = null; }

/* ---------- Carte ---------- */
function mapCat() { return S.cat === "all" ? "rando" : S.cat; }
function cellText(i) {
  const dd = G.days[S.day], h = S.h, c = G.cells[i], cat = mapCat();
  const s = dd.score[cat][h][i], R = k => dd.raw[k][h][i], p = (dd.pens[cat][h] || [])[i];
  const sc2 = {score: s, label: label(s)};
  let t = `<h2>${CATS[cat]} · ${dd.hours[h]}h</h2><div class="ch"><div class="small muted">${esc(c.ile || "En mer")} · case de ${c.kind === "mer" ? "5,5 km (vagues)" : "2,5 km (AROME)"}${c.alt !== null ? " · relief ~" + c.alt + " m" : ""}</div>${badge(sc2)}</div>`;
  const L = [];
  const pl = R("pluie"); L.push(`Pluie : ${n(pl, 1)} mm/h${R("proba") ? ` (risque d'averse ${R("proba")} %)` : ""}${Q("pluie")}`);
  if (cat === "riviere") L.push(`Pluie des 24 h avant (scénario médian) : ${n(R("pluie24"), 1)} mm · averse la plus forte de 3 h avant à l'heure (10 % des scénarios les plus pluvieux) : ${n(R("crue1h"), 1)} mm en 1 h${Q("riviere")}`);
  if (["mer", "surf", "kite"].includes(cat)) {
    L.push(`Creux : ${n(R("vagues"), 1)} m${Q("mer")}`);
    L.push(`Houle : ${n(R("houle"), 1)} m · ${n(R("periode"))} s · de ${R("dir_houle") || "—"}${Q("houle")}`);
    L.push(`Vent : ${n(R("vent"))} km/h (${R("vent") === null ? "—" : Math.round(R("vent") / 1.852)} nœuds) · rafales ${n(R("rafales"))} km/h${Q("vent")}`);
  } else {
    L.push(`Rafales : ${n(R("rafales"))} km/h · vent ${n(R("vent"))} km/h${Q("vent")}`);
    L.push(`Nuages bas : ${n(R("nuages_bas"))} %`);
    if (R("etat")) { const E = D.etats || {};
      L.push(`À l'altitude de la case : ${esc(((E[R("etat")] || [R("etat")])[0]).toLowerCase())}${R("base_nuages") !== null ? ` · couche d'alizé : base ~${R("base_nuages")} m, haut ${R("haut_nuages") === 9999 ? "sans plafond net" : "~" + R("haut_nuages") + " m"}` : ""}${Q("couche")}`); }
  }
  t += `<ul class="l">${L.map(x => `<li>${x}</li>`).join("")}</ul>`;
  t += `<p class="small muted">Note = 100${p ? " − " + Object.entries(p).map(([k, v]) => `${D.pen_labels[k] || k} ${v}`).join(" − ") : ""} = ${s ?? "—"}${Q("score")}</p>`;
  return t;
}
function initMap() {
  map = L.map("map", {zoomControl: false}).setView(ZC[S.zone].slice(0, 2), ZC[S.zone][2]);
  L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {maxZoom: 16, attribution: "© OpenStreetMap, SRTM · OpenTopoMap (CC-BY-SA)"}).addTo(map);
  G.cells.forEach((c, i) => {
    const half = (c.size || G.step || 0.025) / 2;
    const r = L.rectangle([[c.lat - half, c.lon - half], [c.lat + half, c.lon + half]], {weight: .4, color: "#fff", opacity: .5, fillOpacity: .5}).addTo(map);
    r.on("click", () => openSheet(cellText(i))); rects.push(r);
  });
  D.spots.forEach(sp => { const m = L.circleMarker([sp.lat, sp.lon], {radius: 8, weight: 2, color: "#fff", fillOpacity: 1});
    m.on("click", () => fiche(sp.id)); markers.push({m, sp}); });
  (D.webcams || []).filter(w => w.lat && w.lon).forEach(w => L.marker([w.lat, w.lon], {icon: L.divIcon({html: "📷", className: "camicon", iconSize: [22, 22]})})
    .addTo(map).on("click", () => openSheet(`<h2>${esc(w.titre)}</h2><iframe class="cam" loading="lazy" src="${esc(w.player)}"></iframe><p class="small"><a href="${esc(w.lien)}" target="_blank" rel="noopener">Ouvrir sur Windy</a></p>`)));
  const sl = $("#hour"); sl.oninput = () => { S.h = +sl.value; drawMap(); };
}
function drawMap() {
  if (!G || !map) return;
  const dd = G.days[S.day], cat = mapCat();
  if (S.h === null || S.h >= dd.hours.length) {
    const nowH = new Date(new Date().toLocaleString("en-US", {timeZone: "America/Guadeloupe"})).getHours();
    const h0 = isToday() ? Math.min(19, Math.max(5, nowH)) : 7; S.h = Math.max(0, dd.hours.indexOf(h0));
  }
  const sl = $("#hour"); sl.max = dd.hours.length - 1; sl.value = S.h;
  rects.forEach((r, i) => { const s = dd.score[cat][S.h][i], src = dd.src[S.h];
    r.setStyle({fillColor: color(s), fillOpacity: s === null ? 0 : (src === "AROME" ? .55 : .25), opacity: s === null ? 0 : .5});
    const el = r.getElement && r.getElement(); if (el) el.style.pointerEvents = s === null ? "none" : "auto"; });
  markers.forEach(({m, sp}) => { const show = sp.cat === cat; if (show && !map.hasLayer(m)) m.addTo(map); if (!show && map.hasLayer(m)) map.removeLayer(m);
    m.setStyle({fillColor: color(((D.days[S.day].scores || {})[sp.id] || {}).score)}); });
  $("#hlabel").textContent = dd.hours[S.h] + "h"; $("#hsrc").textContent = SRC[dd.src[S.h]] || "pas de donnée";
  $("#legend").textContent = `0 → 100 · ${LEG[cat]} · cases pâles = tendance ECMWF`;
  $("#mapcats").innerHTML = Object.entries(CATS).map(([k, v]) => `<button class="chip ${cat === k ? "on" : ""}" data-cat="${k}">${v}</button>`).join("");
}

/* ---------- Navigation ---------- */
function tab() { return (location.hash.slice(1).split("/")[0]) || "point"; }
function render() {
  header(); closeSheet();
  const t = tab();
  document.querySelectorAll("nav.tabs a").forEach(a => a.classList.toggle("on", a.dataset.t === t));
  const isMap = t === "carte";
  $("#mapwrap").classList.toggle("on", isMap); $("#view").hidden = isMap; document.body.classList.toggle("map", isMap);
  if (isMap) {
    const go = () => { if (!map) initMap(); drawMap(); setTimeout(() => map.invalidateSize(), 50); };
    if (G) go(); else { $("#legend").textContent = "Chargement de la carte…";
      fetch(BASE + "grid.json", {cache: "no-cache"}).then(r => r.json()).then(g => { G = g; go(); }).catch(e => $("#legend").textContent = "Carte indisponible : " + e); }
    return;
  }
  const v = $("#view");
  if (t === "activites") v.innerHTML = vActivites();
  else if (t === "comprendre") {
    v.innerHTML = `<div id="v-comprendre">` + $("#t-comprendre").innerHTML + `</div>`;
    const sec = location.hash.split("/")[1]; const el = sec && document.getElementById(sec);
    if (el) setTimeout(() => el.scrollIntoView({block: "start"}), 30); else window.scrollTo(0, 0);
  } else v.innerHTML = vPoint();
  if (isToday() && t !== "comprendre") liveAll();
}
document.addEventListener("click", e => {
  const el = e.target.closest("[data-tog],[data-id],[data-go],[data-cat],[data-ile],[data-cmp],[data-why],[data-cam],[data-fday],[data-zone],[data-dep],[data-hr],[data-src]");
  if (!el || e.target.closest("a.q")) { if (e.target.closest("a.q")) closeSheet(); return; }
  if (el.dataset.tog) { const x = document.getElementById(el.dataset.tog); if (x) { x.hidden = !x.hidden;
      if (el.classList.contains("more") && el.dataset.tog === "avis-more") el.textContent = x.hidden ? "Lire l'analyse" : "Masquer l'analyse"; } return; }
  if (el.dataset.zone) { S.zone = el.dataset.zone; save(); if (map) map.setView(ZC[S.zone].slice(0, 2), ZC[S.zone][2]); render(); return; }
  if (el.dataset.id) return fiche(el.dataset.id);
  if (el.dataset.dep) { const [sid, hh] = el.dataset.dep.split("|"), r = sc(sid), [st, du] = win(r), x = (r.departs || []).find(o => o.h === +hh);
    if (!x) return;
    el.parentElement.querySelectorAll("span").forEach(s => s.classList.toggle("sel", s === el));
    const box = document.getElementById("dep-info"); box.hidden = false;
    box.innerHTML = `<b>Départ ${x.h}h → retour ${x.h + du}h : ${x.nogo ? "déconseillé" : label(x.s) + " (" + x.s + ")"}</b>` +
      (x.r.length ? `<div>${esc(x.r.join(" · "))}</div>` : "") +
      `<div class="xs muted">${x.h === st ? "C'est le créneau conseillé." : `Créneau conseillé : ${r.start} → ${r.end} (${r.score}).`}</div>`;
    document.querySelectorAll("[data-hr]").forEach(s => { const k = +s.dataset.hr.split("|")[1]; s.classList.toggle("in", k >= x.h && k < x.h + du); });
    return; }
  if (el.dataset.hr) { const [sid, hh] = el.dataset.hr.split("|"), r = sc(sid), d = r.detail || {}, x = (d.jour || d.heures || []).find(o => o.h === +hh);
    if (!x) return;
    el.parentElement.querySelectorAll("span").forEach(s => s.classList.toggle("sel", s === el));
    const box = document.getElementById("hr-info"); box.hidden = false;
    const pen = Object.entries(x.pens || {}).map(([k, v]) => (D.pen_labels[k] || k) + " −" + v).join(", ");
    box.innerHTML = `<b>${x.h}h : ${label(x.score)} (${x.score})</b><div>${esc(hourInfo(SP[sid], x).join(" · "))}</div>` +
      `<div class="xs muted">Note = 100${pen ? " − " + esc(pen) : ""}${x.brut && x.brut.src ? " · " + (x.brut.src === "AROME" ? "AROME" : "ECMWF") : ""}</div>`;
    return; }
  if (el.dataset.go) { location.hash = el.dataset.go; return; }
  if (el.dataset.cat) { S.cat = el.dataset.cat; save(); if (tab() === "carte") drawMap(); else render(); return; }
  if (el.dataset.ile) { S.ile = el.dataset.ile; save(); render(); return; }
  if (el.dataset.src) { S.src = el.dataset.src; save(); render(); return; }
  if (el.dataset.cmp) { S.cmp = !S.cmp; save(); render(); return; }
  if (el.dataset.fday) { S.day = +el.dataset.fday; header(); if (tab() === "carte") drawMap(); else if (tab() !== "comprendre") $("#view").innerHTML = tab() === "activites" ? vActivites() : vPoint(); fiche(el.dataset.fid); return; }
  if (el.dataset.cam) { const i = +el.dataset.cam, box = document.getElementById("cam" + i), w = D.webcams[i];
    box.innerHTML = box.innerHTML ? "" : `<iframe class="cam" loading="lazy" src="${esc(w.player)}"></iframe><p class="xs"><a href="${esc(w.lien)}" target="_blank" rel="noopener">Ouvrir sur Windy</a></p>`; return; }
  if (el.dataset.why) { const [k, hh] = el.dataset.why.split(":"); const nom = Object.keys(day().sommets)[+k], x = day().sommets[nom];
    el.parentElement.querySelectorAll("span").forEach(s => s.classList.toggle("sel", s === el));
    const box = document.getElementById("why" + k); box.hidden = false;
    const E = D.etats || {}, st = x.etats[hh];
    box.innerHTML = `<b>${hh}h : ${esc((E[st || "none"] || ["—"])[0])}</b><ul>` + ((x.pourquoi || {})[hh] || []).map(l => `<li>${esc(l)}</li>`).join("") + `</ul>${Q("sommet")}`; }
});
document.addEventListener("input", e => {
  if (e.target.id !== "q") return;
  S.q = e.target.value; const box = $("#act-list"); if (box) box.innerHTML = actList();
});
$("#sheet .bg").onclick = closeSheet; $("#sheet .x").onclick = closeSheet;
document.addEventListener("keydown", e => { if (e.key === "Escape") closeSheet(); });
window.addEventListener("hashchange", render);
window.addEventListener("online", header); window.addEventListener("offline", header);

fetch(BASE + "data.json", {cache: "no-cache"}).then(r => r.json()).then(d => {
  D = d; D.spots.forEach(s => SP[s.id] = s);
  const today = new Date().toLocaleDateString("en-CA", {timeZone: "America/Guadeloupe"});
  const i = D.days.findIndex(x => x.date === today); S.day = i >= 0 ? i : 0;
  render();
}).catch(e => { $("#view").innerHTML = `<p class="bad">Données indisponibles (${esc(e)}). Sans réseau, l'app affiche le dernier rapport gardé s'il existe.</p>`; });

/* Relecture du rapport : l'app installée reste en mémoire en arrière-plan ; sans ça, elle garderait
   le rapport chargé à son ouverture. On garde l'onglet, le jour (par sa date) et la fiche ouverte. */
let lastCheck = Date.now();
function refresh() {
  if (!D || document.visibilityState !== "visible" || Date.now() - lastCheck < 60e3) return;
  lastCheck = Date.now();
  fetch(BASE + "data.json", {cache: "no-cache"}).then(r => r.json()).then(d => {
    if (!d || !d.days || d.generated_utc === D.generated_utc) { header(); return; }
    const keep = day().date, open = S.fiche;
    D = d; SP = {}; D.spots.forEach(s => SP[s.id] = s); G = null;
    const i = D.days.findIndex(x => x.date === keep);
    const today = new Date().toLocaleDateString("en-CA", {timeZone: "America/Guadeloupe"});
    S.day = i >= 0 ? i : Math.max(0, D.days.findIndex(x => x.date === today));
    render();
    if (open && SP[open]) fiche(open);
  }).catch(() => header());
}
document.addEventListener("visibilitychange", refresh);
window.addEventListener("focus", refresh);
setInterval(refresh, 30 * 60e3);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
</script>
</body></html>
"""
