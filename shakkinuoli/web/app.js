// Shakkinuoli web: käyttöliittymä, Stockfish ja nuolet.
"use strict";
{
const V = window.Vision;
const $ = id => document.getElementById(id);
const NAMES = { K: "Valkea kuningas", Q: "Valkea kuningatar", R: "Valkea torni", B: "Valkea lähetti", N: "Valkea ratsu", P: "Valkea sotilas",
  k: "Musta kuningas", q: "Musta kuningatar", r: "Musta torni", b: "Musta lähetti", n: "Musta ratsu", p: "Musta sotilas" };
const COLORS = ["#2fbf4a", "#3a8ee8", "#f2a024"];
const STORE_KEY = "shakkinuoli.kalibroinnit.v1";

const state = {
  src: null, det: null, grid: empty(), unsure: emptyB(), turn: "w", flipped: false,
  lines: [], resultBlob: null, busy: false, profiles: [], icons: {},
};
function empty() { return Array.from({ length: 8 }, () => Array(8).fill(null)); }
function emptyB() { return Array.from({ length: 8 }, () => Array(8).fill(false)); }

// ------------------------------------------------------------ tallennus (paikallinen)
function loadStore() { try { return JSON.parse(localStorage.getItem(STORE_KEY) || "[]"); } catch (e) { return []; } }
function saveStore(list) { try { localStorage.setItem(STORE_KEY, JSON.stringify(list)); return true; } catch (e) { return false; } }
function pref(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { return null; } }

async function decodePng(url) {
  const im = new Image();
  im.src = url;
  await im.decode();
  const c = V.makeCanvas(V.SQ, V.SQ), x = V.ctx2d(c);
  x.drawImage(im, 0, 0, V.SQ, V.SQ);
  return x.getImageData(0, 0, V.SQ, V.SQ).data;
}
async function profileFromStored(p) {
  const templates = [];
  for (const it of p.items) templates.push(V.templateFromRGBA(await decodePng(it.png), it.sym, it.source));
  return { name: p.name, created: p.created, builtin: !!p.builtin, templates };
}
function profileToStored(p) {
  const items = p.templates.map(t => {
    const c = V.makeCanvas(V.SQ, V.SQ), x = V.ctx2d(c);
    x.putImageData(new ImageData(V.templateToRGBA(t), V.SQ, V.SQ), 0, 0);
    return { sym: t.sym, source: t.source, png: c.toDataURL("image/png") };
  });
  return { name: p.name, created: p.created, items };
}
async function loadProfiles() {
  const out = [await profileFromStored(window.DEFAULT_PROFILE)];
  for (const p of loadStore()) { try { out.push(await profileFromStored(p)); } catch (e) { /* rikkinäinen tallenne ohitetaan */ } }
  state.profiles = out;
  for (const it of window.DEFAULT_PROFILE.items) if (!state.icons[it.sym]) state.icons[it.sym] = it.png;
}

// ------------------------------------------------------------ tila / viestit
function status(text, err = false) { const s = $("status"); s.textContent = text; s.classList.toggle("err", err); }
function progress(f) {
  const p = $("prog");
  if (f === null) { p.style.display = "none"; return; }
  p.style.display = "block"; p.firstElementChild.style.width = Math.round(f * 100) + "%";
}
const tick = () => new Promise(r => setTimeout(r, 30));
function setBusy(b) { state.busy = b; updateAnalyseBtn(); }
function updateAnalyseBtn() {
  const any = state.grid.some(r => r.some(Boolean));
  $("analyse").disabled = state.busy || !any;
}

// ------------------------------------------------------------ kuvan syöttö
async function fileToCanvas(blob) {
  let bmp;
  try { bmp = await createImageBitmap(blob); }
  catch (e) {
    const url = URL.createObjectURL(blob), im = new Image();
    im.src = url; await im.decode(); bmp = im;
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const w = bmp.width, h = bmp.height;
  const c = V.makeCanvas(w, h), x = V.ctx2d(c);
  x.fillStyle = "#fff"; x.fillRect(0, 0, w, h);
  x.drawImage(bmp, 0, 0);
  return c;
}

async function loadImage(blob) {
  if (state.busy) { status("Odota hetki – edellinen työ on kesken."); return; }
  if (!blob || !/^image\//.test(blob.type || "image/")) { status("Tiedosto ei ole kuva.", true); return; }
  setBusy(true);
  try {
    status("Luetaan kuvaa …"); progress(0.1); await tick();
    const c = await fileToCanvas(blob);
    state.src = c; state.det = null; state.lines = []; state.resultBlob = null;
    showImage(c); clearMoves();
    $("calCurrent").disabled = false;
    status("Etsitään lautaa …"); progress(0.3); await tick();
    let det;
    try { det = V.detectBoard(c); }
    catch (e) {
      if (e instanceof V.BoardNotFound) { status(e.message, true); progress(null); return; }
      throw e;
    }
    state.det = det;
    showImage(c, outlineOnly);
    status("Tunnistetaan nappuloita …"); progress(0.6); await tick();
    const rec = V.recognize(det, state.profiles);
    state.grid = rec.grid; state.unsure = rec.unsure;
    state.flipped = V.guessFlipped(rec.grid);
    const turn = V.guessTurn(rec.grid, state.flipped, rec.highlighted);
    if (turn) state.turn = turn;
    const nU = rec.unsure.flat().filter(Boolean).length;
    let msg = `Lauta löytyi (kalibrointi: ${rec.profile}).`;
    msg += turn ? ` Arvattu vuoro: ${turn === "w" ? "valkea" : "musta"}.` : " Tarkista vuoro.";
    if (nU) msg += ` ${nU} epävarmaa ruutua – tarkista oranssit.`;
    msg += " Paina sitten Analysoi.";
    status(msg);
    positionChanged(false);
    warmEngine();
  } catch (e) {
    console.error(e); status("Virhe: " + (e && e.message || e), true);
  } finally { progress(null); setBusy(false); }
}

function outlineOnly(ctx) {
  const d = state.det;
  ctx.lineWidth = Math.max(2, d.squareSize * 0.04);
  ctx.strokeStyle = "rgba(255,170,0,0.95)";
  ctx.strokeRect(d.x0, d.y0, d.bw, d.bh);
}

function showImage(c, draw) {
  const out = V.makeCanvas(c.width, c.height), x = out.getContext("2d");
  x.drawImage(c, 0, 0);
  if (draw) draw(x);
  $("stage").classList.add("has");
  out.toBlob(b => {
    state.resultBlob = state.lines.length ? b : null;
    const img = $("out");
    if (img.dataset.url) URL.revokeObjectURL(img.dataset.url);
    const url = URL.createObjectURL(b);
    img.dataset.url = url; img.src = url;
    $("save").disabled = $("copy").disabled = !state.resultBlob;
  }, "image/png");
}

$("file").addEventListener("change", e => { const f = e.target.files[0]; e.target.value = ""; if (f) loadImage(f); });
const drop = $("drop");
["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => { const f = e.dataTransfer.files[0]; if (f) loadImage(f); });
document.addEventListener("dragover", e => e.preventDefault());
document.addEventListener("drop", e => { e.preventDefault(); const f = e.dataTransfer && e.dataTransfer.files[0]; if (f) loadImage(f); });
document.addEventListener("paste", e => {
  const items = e.clipboardData ? [...e.clipboardData.items] : [];
  const it = items.find(i => i.kind === "file" && i.type.startsWith("image/"));
  if (it) { e.preventDefault(); loadImage(it.getAsFile()); $("paste").textContent = ""; return; }
  if (e.target === $("paste")) { e.preventDefault(); status("Leikepöydällä ei ole kuvaa. Ota kuvakaappaus ja kopioi se ensin.", true); }
});
$("paste").addEventListener("input", () => {
  // Safari voi liittää kuvan <img>-elementtinä
  const im = $("paste").querySelector("img");
  if (im && im.src) fetch(im.src).then(r => r.blob()).then(loadImage).catch(() => status("Kuvaa ei voitu lukea.", true));
  $("paste").textContent = "";
});

// ------------------------------------------------------------ 2D-lauta
function renderMini() {
  const m = $("mini");
  const files = "abcdefgh";
  let html = "";
  for (let r = 0; r < 8; r++) {
    html += `<div class="co">${state.flipped ? r + 1 : 8 - r}</div>`;
    for (let c = 0; c < 8; c++) {
      const s = state.grid[r][c];
      const [f, rk] = V.gridToSquare(r, c, state.flipped);
      const label = `${V.sqName(f, rk)}: ${s ? NAMES[s] : "tyhjä"}`;
      html += `<button type="button" class="sq ${(r + c) % 2 ? "d" : "l"}${state.unsure[r][c] ? " u" : ""}" data-r="${r}" data-c="${c}" aria-label="${label}">${s && state.icons[s] ? `<img alt="" src="${state.icons[s]}">` : ""}</button>`;
    }
  }
  html += `<div></div>`;
  for (let c = 0; c < 8; c++) html += `<div class="co">${state.flipped ? files[7 - c] : files[c]}</div>`;
  // nuolet
  let svg = `<svg viewBox="0 0 8 8" aria-hidden="true"><defs>${COLORS.map((col, i) => `<marker id="mh${i}" viewBox="0 0 4 4" refX="2.2" refY="2" markerWidth="${i ? 3.2 : 2.6}" markerHeight="${i ? 3.2 : 2.6}" orient="auto"><path d="M0 0 L4 2 L0 4z" fill="${col}"/></marker>`).join("")}</defs>`;
  for (let i = state.lines.length - 1; i >= 0; i--) {
    const mv = state.lines[i].uci;
    const [r0, c0] = V.squareToGrid(...V.parseSq(mv.slice(0, 2)), state.flipped);
    const [r1, c1] = V.squareToGrid(...V.parseSq(mv.slice(2, 4)), state.flipped);
    svg += `<line x1="${c0 + .5}" y1="${r0 + .5}" x2="${c1 + .5 - (c1 - c0) * 0.08}" y2="${r1 + .5 - (r1 - r0) * 0.08}" stroke="${COLORS[i]}" stroke-width="${i ? .1 : .17}" stroke-linecap="round" opacity="${i ? .8 : .95}" marker-end="url(#mh${i})"/>`;
  }
  m.innerHTML = html + svg + "</svg>";
}
$("mini").addEventListener("click", e => {
  const b = e.target.closest(".sq");
  if (!b) return;
  openPicker(+b.dataset.r, +b.dataset.c);
});

let pickAt = null;
function openPicker(r, c) {
  pickAt = [r, c];
  const [f, rk] = V.gridToSquare(r, c, state.flipped);
  $("pickTitle").textContent = `Ruutu ${V.sqName(f, rk)}`;
  $("pick").innerHTML = V.PIECE_SYMBOLS.map(s => `<button type="button" data-s="${s}" aria-label="${NAMES[s]}">${state.icons[s] ? `<img alt="" src="${state.icons[s]}">` : s}</button>`).join("");
  $("pickSheet").classList.add("open");
  $("pick").querySelector("button").focus();
}
function closePicker() { $("pickSheet").classList.remove("open"); pickAt = null; }
$("pick").addEventListener("click", e => { const b = e.target.closest("button"); if (b && pickAt) setSquare(pickAt, b.dataset.s); });
$("pickEmpty").addEventListener("click", () => pickAt && setSquare(pickAt, null));
$("pickClose").addEventListener("click", closePicker);
$("pickSheet").addEventListener("click", e => { if (e.target === $("pickSheet")) closePicker(); });
function setSquare([r, c], s) {
  state.grid[r][c] = s; state.unsure[r][c] = false;
  closePicker(); positionChanged(true);
}

// ------------------------------------------------------------ asema
function board() { return V.boardFromGrid(state.grid, state.flipped); }
function fen() { return V.toFen(board(), state.turn); }
function positionChanged(clear) {
  if (clear && state.lines.length) {
    state.lines = []; clearMoves();
    if (state.src) showImage(state.src, state.det ? outlineOnly : null);
    status("Asema muuttui – paina Analysoi uudelleen.");
  }
  $("tw").setAttribute("aria-pressed", state.turn === "w");
  $("tb").setAttribute("aria-pressed", state.turn === "b");
  $("flip").checked = state.flipped;
  const b = board();
  $("fen").value = V.toFen(b, state.turn);
  const cs = V.castling(b);
  $("castle").textContent = `Linnoitusoikeudet: ${cs === "-" ? "ei" : cs} (päätelty kuninkaista ja torneista)`;
  $("warn").textContent = V.validate(b, state.turn).map(p => "⚠ " + p).join("\n");
  renderMini(); updateAnalyseBtn();
}
$("tw").addEventListener("click", () => { state.turn = "w"; positionChanged(true); });
$("tb").addEventListener("click", () => { state.turn = "b"; positionChanged(true); });
$("flip").addEventListener("change", e => { state.flipped = e.target.checked; positionChanged(true); });
$("fen").addEventListener("keydown", e => {
  if (e.key !== "Enter") return;
  e.preventDefault();
  try {
    const { board: b, turn } = V.fromFen($("fen").value);
    state.grid = V.gridFromBoard(b, state.flipped); state.unsure = emptyB(); state.turn = turn;
    positionChanged(true);
  } catch (err) { status("Virheellinen FEN: " + err.message, true); }
});
$("copyFen").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("fen").value); status("FEN kopioitu."); }
  catch (e) { $("fen").select(); status("Kopioi FEN kentästä käsin."); }
});
const depthEl = $("depth");
depthEl.value = pref("shakkinuoli.syvyys") || 18;
const showDepth = () => { $("depthOut").textContent = depthEl.value; };
depthEl.addEventListener("input", () => { showDepth(); pref("shakkinuoli.syvyys", depthEl.value); });
showDepth();

// ------------------------------------------------------------ Stockfish
class Engine {
  constructor() {
    this.listeners = new Set();
    this.failed = null;
    this.w = new Worker("stockfish-18-lite-single.js");
    this.w.onmessage = e => { const t = String(e.data); for (const l of t.split("\n")) for (const f of [...this.listeners]) f(l.trim()); };
    this.w.onerror = e => { this.failed = e.message || "Stockfishin lataus epäonnistui."; for (const f of [...this.listeners]) f(null); };
    this.ready = this.init();
  }
  send(cmd) { this.w.postMessage(cmd); }
  waitFor(pred, ms) {
    return new Promise((res, rej) => {
      const t = setTimeout(() => { this.listeners.delete(fn); rej(new Error("Stockfish ei vastannut ajoissa.")); }, ms);
      const fn = l => {
        if (l === null) { clearTimeout(t); this.listeners.delete(fn); rej(new Error(this.failed)); return; }
        if (pred(l)) { clearTimeout(t); this.listeners.delete(fn); res(l); }
      };
      this.listeners.add(fn);
    });
  }
  async init() {
    const ok = this.waitFor(l => l === "uciok", 90000);
    this.send("uci");
    await ok;
    this.send("setoption name MultiPV value 3");
    this.send("setoption name Hash value 32");
    const rd = this.waitFor(l => l === "readyok", 60000);
    this.send("isready");
    await rd;
  }
  async analyse(fenStr, depth, onDepth) {
    await this.ready;
    const infos = {};
    const turnSign = fenStr.split(" ")[1] === "b" ? -1 : 1;
    const onInfo = l => {
      if (!l || !l.startsWith("info ") || !/ pv /.test(l) || / (upper|lower)bound /.test(l)) return;
      const d = +(/ depth (\d+)/.exec(l) || [])[1], k = +((/ multipv (\d+)/.exec(l) || [0, 1])[1]);
      const sc = / score (cp|mate) (-?\d+)/.exec(l), pv = / pv (.+)$/.exec(l);
      if (!sc || !pv) return;
      infos[k] = { depth: d, kind: sc[1], val: +sc[2] * turnSign, pv: pv[1].split(" ") };
      if (k === 1 && onDepth) onDepth(d);
    };
    this.listeners.add(onInfo);
    try {
      const done = this.waitFor(l => l.startsWith("bestmove"), 10 * 60000);
      this.send("ucinewgame");
      this.send("position fen " + fenStr);
      this.send("go depth " + depth);
      await done;
    } finally { this.listeners.delete(onInfo); }
    return Object.keys(infos).sort((a, b) => a - b).map(k => infos[k]);
  }
}
let engine = null;
function getEngine() {
  if (!engine || engine.failed) engine = new Engine();
  return engine;
}
function warmEngine() { try { getEngine().ready.catch(() => {}); } catch (e) { /* näytetään analyysissä */ } }

function scoreText(l) {
  if (l.kind === "mate") {
    if (l.val === 0) return "Matti";
    return `Matti ${Math.abs(l.val)} (${l.val > 0 ? "valkea" : "musta"})`;
  }
  const v = l.val / 100;
  return (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2);
}
function toSan(fenStr, uciMoves) {
  const g = new Chess(fenStr), out = [];
  for (const u of uciMoves) {
    const m = g.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] || "q" });
    if (!m) break;
    out.push(m.san);
  }
  return out;
}

$("analyse").addEventListener("click", analyse);
async function analyse() {
  if (state.busy) return;
  const b = board(), f = fen();
  const problems = V.validate(b, state.turn);
  if (problems.length) { status("Korjaa asema ensin: " + problems.join(" "), true); return; }
  const g = new Chess(f);
  if (g.in_checkmate()) { status("Asema on jo matti – siirtoja ei ole.", true); return; }
  if (g.in_stalemate()) { status("Asema on patti – laillisia siirtoja ei ole.", true); return; }
  const depth = +depthEl.value;
  setBusy(true);
  try {
    const e = getEngine();
    status(e.failed ? "Käynnistetään Stockfish …" : "Ladataan Stockfish (7 Mt, vain ensimmäisellä kerralla) …");
    progress(0.05);
    await e.ready;
    status(`Analysoidaan syvyyteen ${depth} …`);
    const raw = await e.analyse(f, depth, d => { progress(Math.min(1, d / depth)); status(`Analysoidaan … syvyys ${d}/${depth}`); });
    state.lines = raw.filter(l => l.pv.length).slice(0, 3).map(l => {
      const san = toSan(f, l.pv.slice(0, 7));
      return { uci: l.pv[0], san: san[0] || l.pv[0], pv: san, score: scoreText(l), depth: l.depth };
    });
    showMoves();
    if (state.det && state.src) showImage(state.src, drawAllArrows);
    renderMini();
    status(state.lines.length ? `Paras siirto: ${state.lines[0].san} (${state.lines[0].score}), syvyys ${state.lines[0].depth}.` : "Moottori ei palauttanut siirtoja.");
    if (state.det) $("stage").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  } catch (err) {
    console.error(err);
    engine = null;
    status("Analyysi epäonnistui: " + (err && err.message || err), true);
  } finally { progress(null); setBusy(false); }
}

function clearMoves() { $("movesWrap").hidden = true; $("moves").innerHTML = ""; $("save").disabled = $("copy").disabled = true; }
function showMoves() {
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  $("moves").innerHTML = state.lines.map((l, i) => `<div class="card mv${i ? "" : " best"}"><b class="bar" style="background:${COLORS[i]}"></b><div>
    <small>${i ? "Vaihtoehto " + i : "Paras siirto"}</small>
    <div class="san">${esc(l.san)} <span class="ev">${esc(l.score)}</span></div>
    <small>${esc(l.uci.slice(0, 2))} → ${esc(l.uci.slice(2, 4))}</small>
    <div class="pv">Jatko: ${esc(l.pv.slice(0, i ? 4 : 6).join(" "))}</div></div></div>`).join("");
  $("movesWrap").hidden = !state.lines.length;
}

// ------------------------------------------------------------ nuolet
function movePoints(det, uci, flipped) {
  const from = V.parseSq(uci.slice(0, 2)), to = V.parseSq(uci.slice(2, 4));
  const [r0, c0] = V.squareToGrid(...from, flipped), [r1, c1] = V.squareToGrid(...to, flipped);
  const b = board(), piece = b[from[1]][from[0]];
  const pts = [[c0 + 0.5, r0 + 0.5]];
  const dr = r1 - r0, dc = c1 - c0;
  if (piece && piece.toUpperCase() === "N" && ((Math.abs(dr) === 2 && Math.abs(dc) === 1) || (Math.abs(dr) === 1 && Math.abs(dc) === 2)))
    pts.push(Math.abs(dr) === 2 ? [c0 + 0.5, r1 + 0.5] : [c1 + 0.5, r0 + 0.5]);
  pts.push([c1 + 0.5, r1 + 0.5]);
  let [ax, ay] = pts[pts.length - 2], [bx, by] = pts[pts.length - 1], L = Math.hypot(bx - ax, by - ay);
  pts[pts.length - 1] = [bx - (bx - ax) / L * 0.12, by - (by - ay) / L * 0.12];
  [[ax, ay], [bx, by]] = [pts[0], pts[1]]; L = Math.hypot(bx - ax, by - ay);
  pts[0] = [ax + (bx - ax) / L * 0.18, ay + (by - ay) / L * 0.18];
  return pts.map(([x, y]) => V.gridToImage(det, x, y));
}
function arrowPolys(pts, width) {
  const headLen = width * 2.2, headW = width * 2.6, polys = [];
  for (let i = 0; i < pts.length - 1; i++) {
    let [x0, y0] = pts[i], [x1, y1] = pts[i + 1];
    const L = Math.hypot(x1 - x0, y1 - y0) || 1, ux = (x1 - x0) / L, uy = (y1 - y0) / L, nx = -uy, ny = ux;
    if (i === pts.length - 2) { x1 -= ux * headLen * 0.9; y1 -= uy * headLen * 0.9; }
    if (i > 0) { x0 -= ux * width / 2; y0 -= uy * width / 2; }
    const hw = width / 2;
    polys.push([[x0 + nx * hw, y0 + ny * hw], [x1 + nx * hw, y1 + ny * hw], [x1 - nx * hw, y1 - ny * hw], [x0 - nx * hw, y0 - ny * hw]]);
  }
  const [x0, y0] = pts[pts.length - 2], [x1, y1] = pts[pts.length - 1];
  const L = Math.hypot(x1 - x0, y1 - y0) || 1, ux = (x1 - x0) / L, uy = (y1 - y0) / L, nx = -uy, ny = ux;
  const bx = x1 - ux * headLen, by = y1 - uy * headLen;
  polys.push([[x1, y1], [bx + nx * headW / 2, by + ny * headW / 2], [bx - nx * headW / 2, by - ny * headW / 2]]);
  return polys;
}
function drawArrow(ctx, pts, color, opacity, width, outline) {
  const { width: W, height: H } = ctx.canvas;
  const mask = V.makeCanvas(W, H), m = mask.getContext("2d");
  const polys = arrowPolys(pts, width);
  if (outline) {
    m.fillStyle = m.strokeStyle = "#191919"; m.lineJoin = "round"; m.lineWidth = Math.max(3, width * 0.36);
    for (const p of polys) { m.beginPath(); m.moveTo(...p[0]); for (const q of p.slice(1)) m.lineTo(...q); m.closePath(); m.fill(); m.stroke(); }
    ctx.globalAlpha = 0.55; ctx.drawImage(mask, 0, 0); ctx.globalAlpha = 1;
    m.clearRect(0, 0, W, H);
  }
  m.fillStyle = color;
  for (const p of polys) { m.beginPath(); m.moveTo(...p[0]); for (const q of p.slice(1)) m.lineTo(...q); m.closePath(); m.fill(); }
  ctx.globalAlpha = opacity; ctx.drawImage(mask, 0, 0); ctx.globalAlpha = 1;
}
function drawAllArrows(ctx) {
  const d = state.det, sq = d.squareSize;
  for (let i = state.lines.length - 1; i >= 1; i--)
    drawArrow(ctx, movePoints(d, state.lines[i].uci, state.flipped), COLORS[i], 0.55, Math.max(2, 0.12 * sq), false);
  if (state.lines.length) drawArrow(ctx, movePoints(d, state.lines[0].uci, state.flipped), COLORS[0], 0.92, Math.max(3, 0.19 * sq), true);
}

// ------------------------------------------------------------ tallennus / kopiointi
let downloads = null;
if (window.claude && typeof window.claude.use === "function")
  window.claude.use("downloads").then(d => { downloads = d; }).catch(() => {});
$("save").addEventListener("click", async () => {
  if (!state.resultBlob) return;
  if (downloads) {
    try { await downloads.save({ filename: "paras_siirto.png", data: state.resultBlob }); status("Kuva tallennettu."); }
    catch (e) {
      if (e && e.code === "declined") return;
      status("Tallennus ei onnistunut täällä – paina kuvaa pitkään ja valitse Tallenna kuva.", true);
    }
    return;
  }
  status("Paina kuvaa pitkään ja valitse Tallenna kuva (tai Lisää kuviin).");
});
$("copy").addEventListener("click", async () => {
  if (!state.resultBlob) return;
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": state.resultBlob })]);
    status("Kuva kopioitu leikepöydälle.");
  } catch (e) { status("Kopiointi estettiin – paina kuvaa pitkään ja valitse Kopioi.", true); }
});

// ------------------------------------------------------------ kalibrointi
function renderCalList() {
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  $("calList").innerHTML = state.profiles.map((p, i) => `<div><span>${esc(p.name)}<br><small>${esc(p.created || "")}</small></span>${p.builtin ? "<small>valmis</small>" : `<button type="button" data-i="${i}">Poista</button>`}</div>`).join("");
}
$("calBtn").addEventListener("click", () => { renderCalList(); $("calSheet").classList.add("open"); });
$("calClose").addEventListener("click", () => $("calSheet").classList.remove("open"));
$("calSheet").addEventListener("click", e => { if (e.target === $("calSheet")) $("calSheet").classList.remove("open"); });
$("calList").addEventListener("click", e => {
  const b = e.target.closest("button[data-i]");
  if (!b) return;
  const p = state.profiles[+b.dataset.i];
  if (b.dataset.confirm !== "1") { b.dataset.confirm = "1"; b.textContent = "Varmasti?"; return; }
  saveStore(loadStore().filter(s => s.name !== p.name));
  state.profiles.splice(+b.dataset.i, 1);
  renderCalList();
});
$("calFile").addEventListener("change", async e => {
  const f = e.target.files[0]; e.target.value = "";
  if (f) calibrateFrom(await fileToCanvas(f));
});
$("calCurrent").addEventListener("click", () => state.src && calibrateFrom(state.src));
async function calibrateFrom(c) {
  const name = ($("calName").value || "oma").replace(/[^\p{L}\p{N}_-]/gu, "").slice(0, 30) || "oma";
  const info = $("calInfo");
  info.textContent = "Kalibroidaan …"; await tick();
  try {
    const det = V.detectBoard(c);
    const { profile, flipped } = V.calibrate(det, name);
    const infos = [];
    for (let r = 0; r < 8; r++) for (let cc = 0; cc < 8; cc++) infos.push(V.squareInfo(det, r, cc));
    const rec = V.recognizeWithProfile(det, profile, infos);
    const ok = V.toFen(V.boardFromGrid(rec.grid, flipped), "w").split(" ")[0] === "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR";
    const stored = loadStore().filter(s => s.name !== name);
    stored.push(profileToStored(profile));
    const saved = saveStore(stored);
    state.profiles = state.profiles.filter(p => p.name !== name || p.builtin);
    state.profiles.push(profile);
    info.textContent = `${ok ? "✔" : "⚠"} Kalibrointi "${name}" valmis (${profile.templates.length} mallikuvaa, lauta ${flipped ? "käännetty" : "normaalisti"}).` +
      (ok ? "" : " Tarkistus ei tunnistanut aloitusasemaa täydellisesti – kokeile tarkempaa kuvaa.") +
      (saved ? "" : " Selain ei salli tallennusta, joten kalibrointi on käytössä vain tämän käynnin ajan.");
    renderCalList();
    if (state.src && state.src !== c) { $("calSheet").classList.remove("open"); loadImageFromCanvas(state.src); }
  } catch (err) { info.textContent = "✖ " + (err && err.message || err); }
}
function loadImageFromCanvas(c) { c.toBlob(b => loadImage(b), "image/png"); }

// ------------------------------------------------------------ käynnistys
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { closePicker(); $("calSheet").classList.remove("open"); }
});
loadProfiles().then(() => { positionChanged(false); status("Valitse tai liitä kuva aloittaaksesi."); })
  .catch(e => status("Mallien lataus epäonnistui: " + e.message, true));
positionChanged(false);

// Testejä varten
window.__shakkinuoli = { state, loadImage, analyse, fen };
}
