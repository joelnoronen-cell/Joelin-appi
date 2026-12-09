// Shakkinuoli web: laudan etsintä ja nappuloiden tunnistus.
// Sama algoritmi kuin Python-versiossa (board_detect.py, piece_recognition.py).
"use strict";

const SQ = 64, PAD = 8, MAX_DETECT_DIM = 1600, MIN_SCORE = 2.5;
const INNER = 5, MAX_SHIFT = 3, UNSURE_RATIO = 0.45, UNSURE_ERROR = 2500;
const PIECE_SYMBOLS = ["K", "Q", "R", "B", "N", "P", "k", "q", "r", "b", "n", "p"];

// ---------------------------------------------------------------- apurit
function median(arr) {
  const a = Float64Array.from(arr).sort();
  const n = a.length;
  if (!n) return 0;
  return n % 2 ? a[(n - 1) >> 1] : (a[n / 2 - 1] + a[n / 2]) / 2;
}
const pyRound = Math.round;
function linspace(a, b, n) {
  const out = [];
  for (let i = 0; i < n; i++) out.push(n === 1 ? a : a + (b - a) * i / (n - 1));
  return out;
}
function arange(a, b, step) {
  const out = [];
  for (let v = a; v < b; v += step) out.push(v);
  return out;
}

function makeCanvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return c;
}
function ctx2d(c) { return c.getContext("2d", { willReadFrequently: true }); }

// Kuva: {w, h, d: Uint8ClampedArray RGBA}
function canvasToImg(c) {
  const d = ctx2d(c).getImageData(0, 0, c.width, c.height).data;
  return { w: c.width, h: c.height, d };
}
function grayOf(img) {
  const { w, h, d } = img;
  const g = new Float32Array(w * h);
  for (let i = 0, j = 0; i < w * h; i++, j += 4) g[i] = 0.299 * d[j] + 0.587 * d[j + 1] + 0.114 * d[j + 2];
  return g;
}

// ---------------------------------------------------------------- shakkiruutumaisuus
function checkerScore(img, x0, y0, sx, sy) {
  const { w, h, d } = img;
  if (sx < 6 || sy < 6 || x0 < -1 || y0 < -1 || x0 + 8 * sx > w + 1 || y0 + 8 * sy > h + 1) return 0;
  const pw = Math.max(1, pyRound(Math.min(sx, sy) * 0.08));
  const ins = 0.1;
  const colors = new Float32Array(64 * 3);
  const innerVar = new Float32Array(64);
  const samp = [new Float32Array(3), new Float32Array(3), new Float32Array(3), new Float32Array(3)];
  for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
    let si = 0;
    for (const fy of [ins, 1 - ins]) for (const fx of [ins, 1 - ins]) {
      let px = Math.trunc(x0 + (c + fx) * sx), py = Math.trunc(y0 + (r + fy) * sy);
      px = Math.min(Math.max(px, 0), w - pw); py = Math.min(Math.max(py, 0), h - pw);
      let s0 = 0, s1 = 0, s2 = 0;
      for (let yy = py; yy < py + pw; yy++) for (let xx = px; xx < px + pw; xx++) {
        const j = (yy * w + xx) * 4; s0 += d[j]; s1 += d[j + 1]; s2 += d[j + 2];
      }
      const n = pw * pw;
      samp[si][0] = s0 / n; samp[si][1] = s1 / n; samp[si][2] = s2 / n; si++;
    }
    const k = r * 8 + c;
    const med = [0, 1, 2].map(ch => median(samp.map(s => s[ch])));
    colors[k * 3] = med[0]; colors[k * 3 + 1] = med[1]; colors[k * 3 + 2] = med[2];
    innerVar[k] = median(samp.map(s => Math.abs(s[0] - med[0]) + Math.abs(s[1] - med[1]) + Math.abs(s[2] - med[2])));
  }
  const g0 = [], g1 = [];
  for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
    const k = r * 8 + c, col = [colors[k * 3], colors[k * 3 + 1], colors[k * 3 + 2]];
    ((r + c) % 2 ? g1 : g0).push(col);
  }
  const m0 = [0, 1, 2].map(ch => median(g0.map(v => v[ch])));
  const m1 = [0, 1, 2].map(ch => median(g1.map(v => v[ch])));
  const L1 = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
  const between = L1(m0, m1);
  const within = median(g0.map(v => L1(v, m0)).concat(g1.map(v => L1(v, m1))));
  const inner = median(innerVar);
  let agree = 0;
  for (const v of g0) if (L1(v, m0) < L1(v, m1)) agree++;
  for (const v of g1) if (L1(v, m1) < L1(v, m0)) agree++;
  agree /= 64;
  return between / (within + inner + 6) * agree * agree;
}

// ---------------------------------------------------------------- tarkennus
function altLineProfile(g, w, h, axis, lo, s) {
  // axis 1: pystyviivat (profiili x:n suhteen), axis 0: vaakaviivat (y)
  const n = axis === 1 ? w : h, other = axis === 1 ? h : w;
  const total = new Float32Array(n);
  const seg = new Float32Array(n);
  for (let k = 0; k < 8; k++) {
    let a = pyRound(lo + k * s + s * 0.15), b = pyRound(lo + (k + 1) * s - s * 0.15);
    a = Math.max(a, 0); b = Math.min(b, other);
    if (b <= a) continue;
    seg.fill(0);
    if (axis === 1) {
      for (let y = a; y < b; y++) {
        const row = y * w;
        for (let x = 1; x < w; x++) seg[x] += g[row + x] - g[row + x - 1];
      }
    } else {
      for (let y = 1; y < h; y++) {
        const row = y * w, prev = (y - 1) * w;
        let acc = 0;
        for (let x = a; x < b; x++) acc += g[row + x] - g[prev + x];
        seg[y] = acc;
      }
    }
    const sign = k % 2 === 0 ? 1 : -1, inv = 1 / Math.max(1, b - a);
    for (let i = 0; i < n; i++) total[i] += sign * seg[i] * inv;
  }
  for (let i = 0; i < n; i++) total[i] = Math.abs(total[i]);
  return total;
}

function bestOnGrid(profile, x0s, ss) {
  const n = profile.length;
  let best = [-1, x0s[x0s.length >> 1], ss[ss.length >> 1]];
  for (const x0 of x0s) for (const s of ss) {
    let v = 0, ok = true;
    for (let k = 1; k <= 7; k++) {
      const i = pyRound(x0 + s * k);
      if (i < 0 || i >= n) { ok = false; break; }
      v += profile[i];
    }
    if (ok && v > best[0]) best = [v, x0, s];
  }
  return best;
}

function refineAxis(profile, start, s) {
  let [, x0, ss] = bestOnGrid(profile, arange(start - 0.25 * s, start + 0.25 * s + 0.01, 0.5),
    linspace(s - 0.04 * s, s + 0.04 * s, 33));
  [, x0, ss] = bestOnGrid(profile, linspace(x0 - 0.5, x0 + 0.5, 5), linspace(ss - 0.6, ss + 0.6, 13));
  return [x0, ss];
}

function refine(g, w, h, x0, y0, sx, sy) {
  for (let it = 0; it < 3; it++) {
    [x0, sx] = refineAxis(altLineProfile(g, w, h, 1, y0, sy), x0, sx);
    [y0, sy] = refineAxis(altLineProfile(g, w, h, 0, x0, sx), y0, sy);
  }
  return [x0, y0, sx, sy];
}

// ---------------------------------------------------------------- ehdokkaat
function candidatesFlat(img) {
  const { w, h, d } = img;
  // 3x3 Gauss-pehmennys
  const kw = [0.2384, 0.5232, 0.2384];
  const tmp = new Float32Array(w * h * 3), bl = new Int16Array(w * h * 3);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) for (let ch = 0; ch < 3; ch++) {
    const xl = x > 0 ? x - 1 : (w > 1 ? 1 : 0), xr = x < w - 1 ? x + 1 : (w > 1 ? w - 2 : 0);
    tmp[(y * w + x) * 3 + ch] = kw[0] * d[(y * w + xl) * 4 + ch] + kw[1] * d[(y * w + x) * 4 + ch] + kw[2] * d[(y * w + xr) * 4 + ch];
  }
  for (let y = 0; y < h; y++) {
    const yu = y > 0 ? y - 1 : (h > 1 ? 1 : 0), yd = y < h - 1 ? y + 1 : (h > 1 ? h - 2 : 0);
    for (let x = 0; x < w; x++) for (let ch = 0; ch < 3; ch++)
      bl[(y * w + x) * 3 + ch] = pyRound(kw[0] * tmp[(yu * w + x) * 3 + ch] + kw[1] * tmp[(y * w + x) * 3 + ch] + kw[2] * tmp[(yd * w + x) * 3 + ch]);
  }
  const grad = new Int16Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = y * w + x;
    if (x < w - 1) {
      let m = 0;
      for (let ch = 0; ch < 3; ch++) m = Math.max(m, Math.abs(bl[(i + 1) * 3 + ch] - bl[i * 3 + ch]));
      if (m > grad[i]) grad[i] = m;
      if (m > grad[i + 1]) grad[i + 1] = m;
    }
    if (y < h - 1) {
      let m = 0;
      for (let ch = 0; ch < 3; ch++) m = Math.max(m, Math.abs(bl[(i + w) * 3 + ch] - bl[i * 3 + ch]));
      if (m > grad[i]) grad[i] = m;
      if (m > grad[i + w]) grad[i + w] = m;
    }
  }
  const out = [];
  const labels = new Int32Array(w * h);
  const stack = new Int32Array(w * h);
  for (const thr of [6, 14, 28]) {
    labels.fill(0);
    let lab = 0;
    const boxes = [];
    for (let start = 0; start < w * h; start++) {
      if (labels[start] || grad[start] > thr) continue;
      lab++;
      let sp = 0, area = 0, minx = w, maxx = -1, miny = h, maxy = -1;
      stack[sp++] = start; labels[start] = lab;
      while (sp) {
        const p = stack[--sp], x = p % w, y = (p - x) / w;
        area++;
        if (x < minx) minx = x; if (x > maxx) maxx = x; if (y < miny) miny = y; if (y > maxy) maxy = y;
        if (x > 0 && !labels[p - 1] && grad[p - 1] <= thr) { labels[p - 1] = lab; stack[sp++] = p - 1; }
        if (x < w - 1 && !labels[p + 1] && grad[p + 1] <= thr) { labels[p + 1] = lab; stack[sp++] = p + 1; }
        if (y > 0 && !labels[p - w] && grad[p - w] <= thr) { labels[p - w] = lab; stack[sp++] = p - w; }
        if (y < h - 1 && !labels[p + w] && grad[p + w] <= thr) { labels[p + w] = lab; stack[sp++] = p + w; }
      }
      const bw = maxx - minx + 1, bh = maxy - miny + 1;
      if (bw < 10 || bh < 10) continue;
      if (!(bw / bh > 0.85 && bw / bh < 1.18)) continue;
      if (area < 0.25 * bw * bh) continue;
      boxes.push([minx, miny, bw, bh]);
    }
    if (boxes.length < 5) continue;
    out.push(...gridFromBoxes(img, boxes));
  }
  return out;
}

function gridFromBoxes(img, boxes) {
  const ws = boxes.map(b => b[2]);
  const uniq = [...new Set(ws.map(v => Math.round(v)))].sort((a, b) => a - b);
  let bestSize = null, bestCount = 0;
  for (const v of uniq) {
    const tol = Math.max(2, 0.06 * v);
    const cnt = ws.filter(x => Math.abs(x - v) <= tol).length;
    if (cnt > bestCount || (cnt === bestCount && bestSize !== null && v > bestSize)) { bestSize = v; bestCount = cnt; }
  }
  if (bestCount < 5) return [];
  const sel = boxes.filter(b => Math.abs(b[2] - bestSize) <= Math.max(2, 0.06 * bestSize) &&
    Math.abs(b[3] - bestSize) <= Math.max(2, 0.08 * bestSize));
  const cx = sel.map(b => b[0] + b[2] / 2), cy = sel.map(b => b[1] + b[3] / 2);
  const pitch = estimatePitch(cx.concat(cy), bestSize);
  const xs = axisOptions(cx, pitch), ys = axisOptions(cy, pitch);
  const scored = [];
  for (const x0 of xs) for (const y0 of ys) {
    const sc = checkerScore(img, x0, y0, pitch, pitch);
    if (sc > 0) scored.push([sc, x0, y0]);
  }
  scored.sort((a, b) => b[0] - a[0]);
  return scored.slice(0, 3).map(([, x0, y0]) => [x0, y0, pitch, pitch]);
}

function estimatePitch(centers, size) {
  const c = centers.slice().sort((a, b) => a - b);
  const diffs = [];
  for (let i = 0; i < c.length; i++) for (let j = i + 1; j < Math.min(c.length, i + 40); j++) {
    const dd = c[j] - c[i], k = Math.round(dd / (size + 1));
    if (k >= 1 && k <= 7 && Math.abs(dd - k * (size + 1)) < 0.25 * size) diffs.push(dd / k);
  }
  return diffs.length ? median(diffs) : size + 1;
}

function axisOptions(centers, pitch) {
  const ref = Math.min(...centers);
  const idx = centers.map(c => Math.round((c - ref) / pitch));
  const phase = median(centers.map((c, i) => c - idx[i] * pitch));
  let lo = Math.min(...idx), hi = Math.max(...idx);
  if (hi - lo > 7) {
    const counts = new Array(hi - lo + 1).fill(0);
    for (const i of idx) counts[i - lo]++;
    let bestStart = 0, bestSum = -1;
    for (let s = 0; s < hi - lo - 6; s++) {
      let sum = 0;
      for (let t = s; t < Math.min(s + 8, counts.length); t++) sum += counts[t];
      if (sum > bestSum) { bestSum = sum; bestStart = s; }
    }
    lo = lo + bestStart; hi = lo + 7;
  }
  const opts = [];
  for (let start = hi - 7; start <= lo; start++) opts.push(phase + start * pitch - pitch / 2);
  return opts;
}

function apFromPeaks(p) {
  const n = p.length;
  if (n < 40) return [];
  const thr = median(p.length > 0 ? percentileArr(p, 90) : [0]);
  let peaks = [];
  for (let i = 1; i < n - 1; i++) if (p[i] >= p[i - 1] && p[i] >= p[i + 1] && p[i] >= thr && p[i] > 0) peaks.push(i);
  peaks.sort((a, b) => p[b] - p[a]);
  peaks = peaks.slice(0, 40);
  if (peaks.length < 2) return [];
  let pmax = 0;
  for (let i = 0; i < n; i++) if (p[i] > pmax) pmax = p[i];
  const hyps = [];
  for (const I of peaks) for (const J of peaks) {
    if (!(I < J)) continue;
    for (let k = 1; k < 8; k++) {
      const s = (J - I) / k;
      if (s < 8) continue;
      for (let sk = 0; sk <= 8 - k; sk++) {
        const x0 = I - sk * s;
        if (x0 < -1 || x0 + 8 * s > n) continue;
        let sum = 0, mn = Infinity;
        for (let m = 1; m <= 7; m++) {
          const i = Math.min(n - 1, Math.max(0, Math.round(x0 + s * m)));
          const v = Math.min(p[i], pmax); sum += v; if (v < mn) mn = v;
        }
        hyps.push([sum + 2 * mn, x0, s]);
      }
    }
  }
  hyps.sort((a, b) => b[0] - a[0]);
  const out = [];
  for (const [, x0, s] of hyps.slice(0, 2000)) {
    if (out.every(o => Math.abs(x0 - o[0]) > 3 || Math.abs(s - o[1]) > 2)) out.push([x0, s]);
    if (out.length >= 3) break;
  }
  return out;
}
function percentileArr(p, q) {
  const a = Float64Array.from(p).sort();
  const pos = (a.length - 1) * q / 100, lo = Math.floor(pos), hi = Math.ceil(pos);
  return [a[lo] + (a[hi] - a[lo]) * (pos - lo)];
}

function candidatesProjection(img, g) {
  const { w, h } = img;
  const px = new Float64Array(w), nx = new Float64Array(w), py = new Float64Array(h), ny = new Float64Array(h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = y * w + x;
    if (x > 0) { const dx = g[i] - g[i - 1]; if (dx > 0) px[x] += dx; else nx[x] -= dx; }
    if (y > 0) { const dy = g[i] - g[i - w]; if (dy > 0) py[y] += dy; else ny[y] -= dy; }
  }
  const hx = Array.from(px, (v, i) => Math.sqrt(v * nx[i]));
  const hy = Array.from(py, (v, i) => Math.sqrt(v * ny[i]));
  const out = [];
  for (const [x0, sx] of apFromPeaks(hx)) for (const [y0, sy] of apFromPeaks(hy))
    if (sx / sy > 0.85 && sx / sy < 1.18) out.push([x0, y0, sx, sy]);
  return out;
}

function trimUniformBorder(g, w, h) {
  const uniformRow = (y, l, r) => { let mn = 1e9, mx = -1e9; for (let x = l; x < r; x++) { const v = g[y * w + x]; if (v < mn) mn = v; if (v > mx) mx = v; } return mx - mn < 12; };
  const uniformCol = (x, t, b) => { let mn = 1e9, mx = -1e9; for (let y = t; y < b; y++) { const v = g[y * w + x]; if (v < mn) mn = v; if (v > mx) mx = v; } return mx - mn < 12; };
  let top = 0, bottom = h, left = 0, right = w;
  while (top < bottom - 16 && uniformRow(top, left, right)) top++;
  while (bottom - 1 > top + 16 && uniformRow(bottom - 1, left, right)) bottom--;
  while (left < right - 16 && uniformCol(left, top, bottom)) left++;
  while (right - 1 > left + 16 && uniformCol(right - 1, top, bottom)) right--;
  return [left, top, right, bottom];
}

function candidatesWhole(img, g) {
  const { w, h } = img;
  const out = [];
  for (const [l, t, r, b] of [[0, 0, w, h], trimUniformBorder(g, w, h)]) {
    const bw = r - l, bh = b - t;
    if (bw < 64 || bh < 64) continue;
    const s = Math.min(bw, bh);
    const offs = [[l, t]];
    if (bw > bh) offs.push([r - s, t], [l + Math.floor((bw - s) / 2), t]);
    else if (bh > bw) offs.push([l, b - s], [l, t + Math.floor((bh - s) / 2)]);
    for (const [x, y] of offs) out.push([x, y, s / 8, s / 8]);
  }
  return out;
}

// ---------------------------------------------------------------- laudan etsintä
class BoardNotFound extends Error {}

// Palauttaa {x0, y0, bw, bh (alkuperäisen kuvan pikseleinä), warped (Float32 RGB 528x528), score}
function detectBoard(srcCanvas) {
  const W = srcCanvas.width, H = srcCanvas.height;
  const scale = Math.max(W, H) > MAX_DETECT_DIM ? MAX_DETECT_DIM / Math.max(W, H) : 1;
  const sw = Math.max(1, Math.round(W * scale)), sh = Math.max(1, Math.round(H * scale));
  let small = srcCanvas;
  if (scale !== 1) {
    small = makeCanvas(sw, sh);
    const c = ctx2d(small);
    c.imageSmoothingEnabled = true; c.imageSmoothingQuality = "high";
    c.drawImage(srcCanvas, 0, 0, sw, sh);
  }
  const img = canvasToImg(small);
  const g = grayOf(img);

  const raw = [];
  for (const c of candidatesFlat(img)) raw.push(["ruudut", c]);
  for (const c of candidatesProjection(img, g)) raw.push(["viivat", c]);
  for (const c of candidatesWhole(img, g)) raw.push(["koko kuva", c]);

  const seen = new Set(), uniq = [];
  for (const [method, cand] of raw) {
    const key = [Math.round(cand[0] / 3), Math.round(cand[1] / 3), Math.round(cand[2]), Math.round(cand[3])].join(",");
    if (seen.has(key)) continue;
    seen.add(key);
    uniq.push([checkerScore(img, ...cand), method, cand]);
  }
  uniq.sort((a, b) => b[0] - a[0]);

  let best = null;
  for (const [, method, cand] of uniq.slice(0, 8)) {
    let ref;
    try { ref = refine(g, img.w, img.h, ...cand); } catch (e) { ref = cand; }
    for (const c of [ref, cand]) {
      const sc = checkerScore(img, ...c);
      const adj = sc * (1 + 0.02 * Math.log(Math.max(c[2], 1)));
      if (!best || adj > best[0]) best = [adj, sc, method, c];
    }
  }
  if (!best || best[1] < MIN_SCORE)
    throw new BoardNotFound("Kuvasta ei löytynyt shakkilautaa. Rajaa kuvakaappaus tiiviimmin laudan ympärille.");
  const [, sc, method, [x0, y0, sx, sy]] = best;
  const det = { x0: x0 / scale, y0: y0 / scale, bw: 8 * sx / scale, bh: 8 * sy / scale, score: sc, method };
  det.squareSize = (det.bw + det.bh) / 16;
  det.warped = warpBoard(srcCanvas, det);
  return det;
}

// Oikaisee laudan 8*SQ + 2*PAD -kokoiseksi (reunat toistetaan kuvan ulkopuolella).
function warpBoard(srcCanvas, det) {
  const N = 8 * SQ + 2 * PAD;
  const kx = det.bw / (8 * SQ), ky = det.bh / (8 * SQ);
  const sx0 = det.x0 - PAD * kx, sy0 = det.y0 - PAD * ky;
  const c = makeCanvas(N, N), cx = ctx2d(c);
  cx.imageSmoothingEnabled = true; cx.imageSmoothingQuality = "high";
  cx.drawImage(srcCanvas, sx0, sy0, N * kx, N * ky, 0, 0, N, N);
  const d = cx.getImageData(0, 0, N, N).data;
  // Kelvollinen alue (lähde kuvan sisällä); sen ulkopuolelle reunan toisto.
  const vx0 = Math.max(0, Math.ceil((0 - sx0) / kx) + 1), vy0 = Math.max(0, Math.ceil((0 - sy0) / ky) + 1);
  const vx1 = Math.min(N - 1, Math.floor((srcCanvas.width - sx0) / kx) - 2);
  const vy1 = Math.min(N - 1, Math.floor((srcCanvas.height - sy0) / ky) - 2);
  const out = new Float32Array(N * N * 3);
  for (let y = 0; y < N; y++) {
    const yy = Math.min(Math.max(y, vy0), vy1);
    for (let x = 0; x < N; x++) {
      const xx = Math.min(Math.max(x, vx0), vx1);
      const j = (yy * N + xx) * 4, o = (y * N + x) * 3;
      out[o] = d[j]; out[o + 1] = d[j + 1]; out[o + 2] = d[j + 2];
    }
  }
  return out;
}

function squarePatch(det, r, c, margin = 0) {
  const N = 8 * SQ + 2 * PAD, S = SQ + 2 * margin;
  const out = new Float32Array(S * S * 3);
  const y0 = PAD + r * SQ - margin, x0 = PAD + c * SQ - margin;
  for (let y = 0; y < S; y++) out.set(det.warped.subarray(((y0 + y) * N + x0) * 3, ((y0 + y) * N + x0 + S) * 3), y * S * 3);
  return out;
}

// Kuvan ruudukon (rivi ylhäältä, sarake vasemmalta) keskipiste alkuperäisessä kuvassa
function gridToImage(det, gx, gy) {
  return [det.x0 + gx * det.bw / 8, det.y0 + gy * det.bh / 8];
}

// ---------------------------------------------------------------- mallit
function estimateBackground(p, S = SQ) {
  const b = 3, vals = [[], [], []];
  const push = (x, y) => { const o = (y * S + x) * 3; vals[0].push(p[o]); vals[1].push(p[o + 1]); vals[2].push(p[o + 2]); };
  for (let y = 0; y < b; y++) for (let x = 0; x < S; x++) push(x, y);
  for (let y = S - b; y < S; y++) for (let x = 0; x < S; x++) push(x, y);
  for (let y = 0; y < S; y++) for (let x = 0; x < b; x++) push(x, y);
  for (let y = 0; y < S; y++) for (let x = S - b; x < S; x++) push(x, y);
  return vals.map(median);
}

function fillHoles(mask, S = SQ) {
  // Merkitsee ulkopuolen tulvatäytöllä reunoilta; loput = nappulaa (myös täyte)
  const outside = new Uint8Array(S * S), stack = [];
  for (let i = 0; i < S; i++) for (const p of [i, (S - 1) * S + i, i * S, i * S + S - 1])
    if (!mask[p] && !outside[p]) { outside[p] = 1; stack.push(p); }
  while (stack.length) {
    const p = stack.pop(), x = p % S, y = (p - x) / S;
    for (const q of [x > 0 ? p - 1 : -1, x < S - 1 ? p + 1 : -1, y > 0 ? p - S : -1, y < S - 1 ? p + S : -1])
      if (q >= 0 && !mask[q] && !outside[q]) { outside[q] = 1; stack.push(q); }
  }
  const out = new Uint8Array(S * S);
  for (let i = 0; i < S * S; i++) out[i] = outside[i] ? 0 : 1;
  return out;
}

function makeTemplate(p, sym, source) {
  const bg = estimateBackground(p);
  const n = SQ * SQ, dist = new Float32Array(n), hard = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const a = p[i * 3] - bg[0], b = p[i * 3 + 1] - bg[1], c = p[i * 3 + 2] - bg[2];
    dist[i] = Math.sqrt(a * a + b * b + c * c);
    hard[i] = dist[i] > 28 ? 1 : 0;
  }
  const filled = fillHoles(hard);
  const alpha = new Float32Array(n), color = new Float32Array(n * 3);
  for (let y = 0; y < SQ; y++) for (let x = 0; x < SQ; x++) {
    const i = y * SQ + x;
    let a = Math.max(Math.min(Math.max((dist[i] - 8) / 45, 0), 1), filled[i]);
    if (y < 2 || y >= SQ - 2 || x < 2 || x >= SQ - 2) a = 0;
    alpha[i] = a;
    for (let ch = 0; ch < 3; ch++) {
      const v = a > 0.15 ? (p[i * 3 + ch] - (1 - a) * bg[ch]) / Math.max(a, 1e-3) : p[i * 3 + ch];
      color[i * 3 + ch] = Math.min(255, Math.max(0, v));
    }
  }
  return { sym, source, alpha, color };
}

function templateToRGBA(t) {
  const n = SQ * SQ, out = new Uint8ClampedArray(n * 4);
  for (let i = 0; i < n; i++) {
    out[i * 4] = t.color[i * 3]; out[i * 4 + 1] = t.color[i * 3 + 1]; out[i * 4 + 2] = t.color[i * 3 + 2];
    out[i * 4 + 3] = Math.round(t.alpha[i] * 255);
  }
  return out;
}
function templateFromRGBA(d, sym, source) {
  const n = SQ * SQ, alpha = new Float32Array(n), color = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    alpha[i] = d[i * 4 + 3] / 255;
    color[i * 3] = d[i * 4]; color[i * 3 + 1] = d[i * 4 + 1]; color[i * 3 + 2] = d[i * 4 + 2];
  }
  return { sym, source, alpha, color };
}

// Pehmentää mallin vastaamaan pientä kuvaa (ruutu `size` px)
function degradeTemplate(t, size) {
  const n = SQ * SQ;
  const pre = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) {
    const a = t.alpha[i];
    pre[i * 4] = t.color[i * 3] * a; pre[i * 4 + 1] = t.color[i * 3 + 1] * a; pre[i * 4 + 2] = t.color[i * 3 + 2] * a; pre[i * 4 + 3] = a;
  }
  const small = resizeArea(pre, SQ, size, 4);
  const back = resizeLinear(small, size, SQ, 4);
  const alpha = new Float32Array(n), color = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const a = back[i * 4 + 3];
    alpha[i] = a;
    for (let ch = 0; ch < 3; ch++) color[i * 3 + ch] = a > 1e-3 ? Math.min(255, Math.max(0, back[i * 4 + ch] / a)) : t.color[i * 3 + ch];
  }
  return { sym: t.sym, source: t.source, alpha, color };
}
function resizeArea(src, S, D, C) {
  const out = new Float32Array(D * D * C), k = S / D;
  for (let y = 0; y < D; y++) for (let x = 0; x < D; x++) {
    const ya = y * k, yb = (y + 1) * k, xa = x * k, xb = (x + 1) * k;
    const acc = new Float32Array(C); let wsum = 0;
    for (let sy = Math.floor(ya); sy < Math.ceil(yb); sy++) {
      const wy = Math.min(yb, sy + 1) - Math.max(ya, sy);
      for (let sx = Math.floor(xa); sx < Math.ceil(xb); sx++) {
        const wx = Math.min(xb, sx + 1) - Math.max(xa, sx), ww = wx * wy;
        for (let ch = 0; ch < C; ch++) acc[ch] += src[(sy * S + sx) * C + ch] * ww;
        wsum += ww;
      }
    }
    for (let ch = 0; ch < C; ch++) out[(y * D + x) * C + ch] = acc[ch] / wsum;
  }
  return out;
}
function resizeLinear(src, S, D, C) {
  const out = new Float32Array(D * D * C), k = S / D;
  for (let y = 0; y < D; y++) {
    const fy = Math.min(Math.max((y + 0.5) * k - 0.5, 0), S - 1), y0 = Math.floor(fy), y1 = Math.min(y0 + 1, S - 1), ty = fy - y0;
    for (let x = 0; x < D; x++) {
      const fx = Math.min(Math.max((x + 0.5) * k - 0.5, 0), S - 1), x0 = Math.floor(fx), x1 = Math.min(x0 + 1, S - 1), tx = fx - x0;
      for (let ch = 0; ch < C; ch++) {
        const a = src[(y0 * S + x0) * C + ch] * (1 - tx) + src[(y0 * S + x1) * C + ch] * tx;
        const b = src[(y1 * S + x0) * C + ch] * (1 - tx) + src[(y1 * S + x1) * C + ch] * tx;
        out[(y * D + x) * C + ch] = a * (1 - ty) + b * ty;
      }
    }
  }
  return out;
}

// ---------------------------------------------------------------- vertailu
const RS = SQ - 2 * INNER; // 54: verrattavan alueen koko
function renderInner(t, bg) {
  const out = new Float32Array(RS * RS * 3);
  for (let y = 0; y < RS; y++) for (let x = 0; x < RS; x++) {
    const i = (y + INNER) * SQ + x + INNER, a = t.alpha[i], o = (y * RS + x) * 3;
    out[o] = t.color[i * 3] * a + bg[0] * (1 - a);
    out[o + 1] = t.color[i * 3 + 1] * a + bg[1] * (1 - a);
    out[o + 2] = t.color[i * 3 + 2] * a + bg[2] * (1 - a);
  }
  return out;
}
// padded: (SQ + 2*MAX_SHIFT)^2 RGB. Pienin keskineliövirhe siirtymillä ±MAX_SHIFT.
function matchScore(padded, rend, stride) {
  // Siirtymä dy = dx = MAX_SHIFT vastaa kohdistettua mallia.
  const P = SQ + 2 * MAX_SHIFT;
  let best = Infinity, cnt = 0;
  for (let dy = 0; dy <= 2 * MAX_SHIFT; dy++) for (let dx = 0; dx <= 2 * MAX_SHIFT; dx++) {
    let s = 0; cnt = 0;
    for (let y = 0; y < RS; y += stride) {
      const ro = ((y + INNER + dy) * P + INNER + dx) * 3, to = y * RS * 3;
      for (let x = 0; x < RS; x += stride) {
        const a = padded[ro + x * 3] - rend[to + x * 3], b = padded[ro + x * 3 + 1] - rend[to + x * 3 + 1], c = padded[ro + x * 3 + 2] - rend[to + x * 3 + 2];
        s += a * a + b * b + c * c; cnt++;
      }
    }
    const mse = s / (cnt * 3);
    if (mse < best) best = mse;
  }
  return best;
}
function emptyScore(patch, bg) {
  let s = 0;
  for (let y = INNER; y < SQ - INNER; y++) for (let x = INNER; x < SQ - INNER; x++) {
    const o = (y * SQ + x) * 3;
    const a = patch[o] - bg[0], b = patch[o + 1] - bg[1], c = patch[o + 2] - bg[2];
    s += a * a + b * b + c * c;
  }
  return s / (RS * RS * 3);
}

function bySymbol(templates) {
  const out = {};
  for (const t of templates) (out[t.sym] = out[t.sym] || []).push(t);
  return out;
}
function prepared(det, profile) {
  let by = bySymbol(profile.templates);
  const size = Math.round(det.squareSize);
  if (size < SQ * 0.85) {
    const o = {};
    for (const k in by) o[k] = by[k].map(t => degradeTemplate(t, Math.max(8, size)));
    by = o;
  }
  return by;
}

function squareInfo(det, r, c) {
  const patch = squarePatch(det, r, c), padded = squarePatch(det, r, c, MAX_SHIFT);
  const bg = estimateBackground(patch);
  return { patch, padded, bg };
}

function classifySquare(info, by) {
  const cand = [[null, emptyScore(info.patch, info.bg)]];
  const rends = {};
  for (const sym in by) {
    rends[sym] = by[sym].map(t => renderInner(t, info.bg));
    cand.push([sym, Math.min(...rends[sym].map(rd => matchScore(info.padded, rd, 2)))]);
  }
  // Tarkka laskenta kolmelle parhaalle nappulalle
  const pieces = cand.filter(c => c[0] !== null).sort((a, b) => a[1] - b[1]).slice(0, 3);
  for (const pc of pieces) pc[1] = Math.min(...rends[pc[0]].map(rd => matchScore(info.padded, rd, 1)));
  cand.sort((a, b) => a[1] - b[1]);
  const [best, e1] = cand[0], e2 = cand[1][1];
  return { best, e1, ratio: e2 > 0 ? e1 / e2 : 1 };
}

function recognizeWithProfile(det, profile, infos) {
  const by = prepared(det, profile);
  const grid = [], unsure = [], errors = [], bgs = [];
  for (let r = 0; r < 8; r++) {
    grid.push([]); unsure.push([]); errors.push([]);
    for (let c = 0; c < 8; c++) {
      const info = infos[r * 8 + c];
      const res = classifySquare(info, by);
      grid[r].push(res.best);
      errors[r].push(res.e1);
      unsure[r].push(res.ratio > UNSURE_RATIO || (res.best !== null && res.e1 > UNSURE_ERROR));
      bgs.push(info.bg);
    }
  }
  const total = errors.flat().reduce((a, b) => a + b, 0);
  return { grid, unsure, errors, total, profile: profile.name, highlighted: findHighlights(bgs) };
}

function findHighlights(bgs) {
  const out = [];
  for (const par of [0, 1]) {
    const idx = [];
    for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) if ((r + c) % 2 === par) idx.push([r, c]);
    const med = [0, 1, 2].map(ch => median(idx.map(([r, c]) => bgs[r * 8 + c][ch])));
    for (const [r, c] of idx) {
      const b = bgs[r * 8 + c];
      if (Math.abs(b[0] - med[0]) + Math.abs(b[1] - med[1]) + Math.abs(b[2] - med[2]) > 40) out.push([r, c]);
    }
  }
  return out;
}

function recognize(det, profiles) {
  if (!profiles.length) throw new Error("Kalibrointeja ei ole.");
  const infos = [];
  for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) infos.push(squareInfo(det, r, c));
  if (profiles.length === 1) return recognizeWithProfile(det, profiles[0], infos);
  const occ = infos.map((inf, i) => [emptyScore(inf.patch, inf.bg), i]).sort((a, b) => b[0] - a[0]).slice(0, 12);
  const fits = profiles.map((p, pi) => {
    const by = prepared(det, p);
    let tot = 0;
    for (const [, i] of occ) {
      const inf = infos[i];
      let m = Infinity;
      for (const sym in by) for (const t of by[sym]) m = Math.min(m, matchScore(inf.padded, renderInner(t, inf.bg), 2));
      tot += m;
    }
    return [tot, pi];
  }).sort((a, b) => a[0] - b[0]);
  const contenders = fits.filter(f => f[0] <= fits[0][0] * 1.15).slice(0, 2).map(f => profiles[f[1]]);
  let best = null;
  for (const p of contenders) {
    const rec = recognizeWithProfile(det, p, infos);
    if (!best || rec.total < best.total) best = rec;
  }
  return best;
}

// ---------------------------------------------------------------- kalibrointi
function occupancy(det) {
  const occ = [];
  for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
    const p = squarePatch(det, r, c), bg = estimateBackground(p);
    let n = 0, cnt = 0;
    for (let y = 8; y < SQ - 8; y++) for (let x = 8; x < SQ - 8; x++) {
      const o = (y * SQ + x) * 3, a = p[o] - bg[0], b = p[o + 1] - bg[1], cc = p[o + 2] - bg[2];
      if (Math.sqrt(a * a + b * b + cc * cc) > 30) n++;
      cnt++;
    }
    occ.push(n / cnt);
  }
  return occ;
}
function pieceBrightness(det, rows) {
  const vals = [];
  for (const r of rows) for (let c = 0; c < 8; c++) {
    const p = squarePatch(det, r, c), bg = estimateBackground(p), m = new Uint8Array(SQ * SQ);
    for (let i = 0; i < SQ * SQ; i++) {
      const a = p[i * 3] - bg[0], b = p[i * 3 + 1] - bg[1], cc = p[i * 3 + 2] - bg[2];
      m[i] = Math.sqrt(a * a + b * b + cc * cc) > 30 ? 1 : 0;
    }
    const f = fillHoles(m);
    let s = 0, n = 0;
    for (let i = 0; i < SQ * SQ; i++) if (f[i]) { s += 0.299 * p[i * 3] + 0.587 * p[i * 3 + 1] + 0.114 * p[i * 3 + 2]; n++; }
    if (n > 20) vals.push(s / n);
  }
  return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : 0;
}

const START_FEN_BOARD = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR";
function startPieceAt(file, rank) { // rank 0 = 1. rivi
  const rows = START_FEN_BOARD.split("/");
  const row = rows[7 - rank];
  let f = 0;
  for (const ch of row) {
    if (/\d/.test(ch)) f += +ch;
    else { if (f === file) return ch; f++; }
  }
  return null;
}

function calibrate(det, name) {
  const occ = occupancy(det);
  const rowsMean = rows => { let s = 0; for (const r of rows) for (let c = 0; c < 8; c++) s += occ[r * 8 + c]; return s / (rows.length * 8); };
  let minPieces = 1;
  for (const r of [0, 1, 6, 7]) for (let c = 0; c < 8; c++) minPieces = Math.min(minPieces, occ[r * 8 + c]);
  if (rowsMean([0, 1, 6, 7]) < 0.08 || rowsMean([2, 3, 4, 5]) > 0.05 || minPieces < 0.02)
    throw new Error("Kuva ei näytä aloitusasemalta: rivien 1, 2, 7 ja 8 pitää olla täynnä nappuloita ja keskirivien tyhjiä. Ota kuvakaappaus aloitusasemasta ilman siirtokorostuksia.");
  const flipped = pieceBrightness(det, [0, 1]) > pieceBrightness(det, [6, 7]);
  const templates = [], perKey = {};
  for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
    const [file, rank] = flipped ? [7 - c, r] : [c, 7 - r];
    const sym = startPieceAt(file, rank);
    if (!sym) continue;
    const source = (r + c) % 2 === 0 ? "light" : "dark", key = sym + source;
    if ((perKey[key] || 0) >= 2) continue;
    perKey[key] = (perKey[key] || 0) + 1;
    templates.push(makeTemplate(squarePatch(det, r, c), sym, source));
  }
  return { profile: { name, templates, created: new Date().toLocaleString("fi-FI"), flipped }, flipped };
}

// ---------------------------------------------------------------- asema
function gridToSquare(r, c, flipped) { return flipped ? [7 - c, r] : [c, 7 - r]; } // [file, rank]
function squareToGrid(file, rank, flipped) { return flipped ? [rank, 7 - file] : [7 - rank, file]; }
function sqName(file, rank) { return "abcdefgh"[file] + (rank + 1); }
function parseSq(name) { return ["abcdefgh".indexOf(name[0]), +name[1] - 1]; }

function guessFlipped(grid) {
  const weights = { P: 2, K: 3, Q: 0.5, R: 1, B: 0.5, N: 0.5 };
  let score = 0;
  for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
    const s = grid[r][c];
    if (!s) continue;
    const w = weights[s.toUpperCase()], pos = r - 3.5;
    score += s === s.toUpperCase() ? w * pos : -w * pos;
  }
  return score < 0;
}

// board: 8x8 [rank][file] symbolit
function boardFromGrid(grid, flipped) {
  const b = Array.from({ length: 8 }, () => Array(8).fill(null));
  for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
    if (!grid[r][c]) continue;
    const [f, rk] = gridToSquare(r, c, flipped);
    b[rk][f] = grid[r][c];
  }
  return b;
}
function gridFromBoard(b, flipped) {
  const g = Array.from({ length: 8 }, () => Array(8).fill(null));
  for (let rk = 0; rk < 8; rk++) for (let f = 0; f < 8; f++) {
    if (!b[rk][f]) continue;
    const [r, c] = squareToGrid(f, rk, flipped);
    g[r][c] = b[rk][f];
  }
  return g;
}
const isWhite = s => s === s.toUpperCase();

function attacked(b, f, rk, byWhite) {
  const at = (ff, rr) => (ff >= 0 && ff < 8 && rr >= 0 && rr < 8) ? b[rr][ff] : undefined;
  const own = (s, t) => s && isWhite(s) === byWhite && s.toUpperCase() === t;
  const pr = byWhite ? rk - 1 : rk + 1;
  if (own(at(f - 1, pr), "P") || own(at(f + 1, pr), "P")) return true;
  for (const [df, dr] of [[1, 2], [2, 1], [-1, 2], [-2, 1], [1, -2], [2, -1], [-1, -2], [-2, -1]]) if (own(at(f + df, rk + dr), "N")) return true;
  for (let df = -1; df <= 1; df++) for (let dr = -1; dr <= 1; dr++) if ((df || dr) && own(at(f + df, rk + dr), "K")) return true;
  const rays = [[[1, 0], [-1, 0], [0, 1], [0, -1]], [[1, 1], [1, -1], [-1, 1], [-1, -1]]];
  for (let t = 0; t < 2; t++) for (const [df, dr] of rays[t]) {
    let ff = f + df, rr = rk + dr;
    while (ff >= 0 && ff < 8 && rr >= 0 && rr < 8) {
      const s = b[rr][ff];
      if (s) {
        if (isWhite(s) === byWhite && (s.toUpperCase() === "Q" || s.toUpperCase() === (t === 0 ? "R" : "B"))) return true;
        break;
      }
      ff += df; rr += dr;
    }
  }
  return false;
}
function findKing(b, white) {
  for (let rk = 0; rk < 8; rk++) for (let f = 0; f < 8; f++) if (b[rk][f] === (white ? "K" : "k")) return [f, rk];
  return null;
}
function inCheck(b, white) { const k = findKing(b, white); return k ? attacked(b, k[0], k[1], !white) : false; }

function guessTurn(grid, flipped, highlighted) {
  const b = boardFromGrid(grid, flipped);
  if (inCheck(b, true)) return "w";
  if (inCheck(b, false)) return "b";
  if (highlighted.length >= 1 && highlighted.length <= 4) {
    const cols = new Set(highlighted.map(([r, c]) => grid[r][c]).filter(Boolean).map(isWhite));
    if (cols.size === 1) return [...cols][0] ? "b" : "w";
  }
  return null;
}

function castling(b) {
  let s = "";
  if (b[0][4] === "K") { if (b[0][7] === "R") s += "K"; if (b[0][0] === "R") s += "Q"; }
  if (b[7][4] === "k") { if (b[7][7] === "r") s += "k"; if (b[7][0] === "r") s += "q"; }
  return s || "-";
}
function toFen(b, turn) {
  const rows = [];
  for (let rk = 7; rk >= 0; rk--) {
    let row = "", e = 0;
    for (let f = 0; f < 8; f++) {
      const s = b[rk][f];
      if (!s) e++; else { if (e) row += e; e = 0; row += s; }
    }
    if (e) row += e;
    rows.push(row);
  }
  return `${rows.join("/")} ${turn} ${castling(b)} - 0 1`;
}
function fromFen(fen) {
  const parts = fen.trim().split(/\s+/), rows = parts[0].split("/");
  if (rows.length !== 8) throw new Error("FENissä pitää olla 8 riviä.");
  const b = Array.from({ length: 8 }, () => Array(8).fill(null));
  rows.forEach((row, i) => {
    let f = 0;
    for (const ch of row) {
      if (/[1-8]/.test(ch)) f += +ch;
      else if (/[KQRBNPkqrbnp]/.test(ch)) { if (f > 7) throw new Error("Liian pitkä rivi FENissä."); b[7 - i][f++] = ch; }
      else throw new Error(`Tuntematon merkki FENissä: ${ch}`);
    }
    if (f !== 8) throw new Error("FEN-rivin pituus ei ole 8.");
  });
  return { board: b, turn: parts[1] === "b" ? "b" : "w" };
}

function validate(b, turn) {
  const problems = [], names = { true: "Valkea", false: "Musta" };
  let any = false;
  for (const white of [true, false]) {
    let kings = 0, pawns = 0, pieces = 0;
    for (let rk = 0; rk < 8; rk++) for (let f = 0; f < 8; f++) {
      const s = b[rk][f];
      if (!s) continue;
      any = true;
      if (isWhite(s) !== white) continue;
      pieces++;
      if (s.toUpperCase() === "K") kings++;
      if (s.toUpperCase() === "P") pawns++;
    }
    if (kings === 0) problems.push(`${names[white]}lta puuttuu kuningas.`);
    else if (kings > 1) problems.push(`${names[white]}lla on ${kings} kuningasta.`);
    if (pawns > 8) problems.push(`${names[white]}lla on yli 8 sotilasta.`);
    if (pieces > 16) problems.push(`${names[white]}lla on yli 16 nappulaa.`);
  }
  if (!any) return problems;
  for (const rk of [0, 7]) for (let f = 0; f < 8; f++) if (b[rk][f] && b[rk][f].toUpperCase() === "P") {
    problems.push("Sotilas on 1. tai 8. rivillä – tarkista asema.");
  }
  if (!problems.length && inCheck(b, turn !== "w"))
    problems.push("Vuorossa olematon puoli on shakissa – onko vuoro oikein?");
  return [...new Set(problems)];
}

window.Vision = {
  SQ, PAD, PIECE_SYMBOLS, BoardNotFound, detectBoard, recognize, recognizeWithProfile, squareInfo, calibrate,
  templateToRGBA, templateFromRGBA, guessFlipped, guessTurn, boardFromGrid, gridFromBoard, gridToSquare,
  squareToGrid, sqName, parseSq, toFen, fromFen, validate, castling, gridToImage, makeCanvas, ctx2d,
};
