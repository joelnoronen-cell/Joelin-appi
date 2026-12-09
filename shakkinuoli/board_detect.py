"""Shakkilaudan etsiminen kuvasta.

Toimii parhaiten digitaalisten lautojen kuvakaappauksille (chess.com, lichess):
lauta on suorassa, ruudut ovat tasavärisiä ja vuorottelevat kahta väriä.

Algoritmi:
1. Ehdokkaat:
   a) "Tasaiset alueet": etsitään kuvasta neliön muotoisia, tasavärisiä
      alueita (laudan ruudut), päätellään niistä ruudun koko ja ruudukko.
   b) Gradienttiprojektio: etsitään pystyt ja vaakasuorat viivat, joiden
      reunat vaihtavat suuntaa (vaalea->tumma->vaalea), ja niistä
      tasavälinen 9 viivan sarja.
   c) Koko kuva (ja kuva, josta on leikattu tasaväriset reunat pois).
2. Jokainen ehdokas tarkennetaan siirtelemällä ruudukkoa niin, että sisäiset
   ruutujen rajat osuvat mahdollisimman tarkasti reunoihin.
3. Ehdokkaat pisteytetään "shakkiruutumaisuudella" ja paras valitaan.

Tulos on BoardDetection, joka osaa muuntaa laudan koordinaatit alkuperäisen
kuvan pikseleiksi (nuolten piirtämistä varten).
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# Oikaistun laudan ruudun koko pikseleinä. Tunnistus tehdään aina tässä
# koossa, joten kalibrointikuvan ja analysoitavan kuvan koolla ei ole väliä.
SQ = 64
# Oikaistun laudan ympärille otettava ylimääräinen reunus (pikseleinä).
PAD = 8

# Tunnistuksessa kuva pienennetään tähän maksimikokoon nopeuden vuoksi.
MAX_DETECT_DIM = 1600
# Pienin hyväksytty pistemäärä laudalle.
MIN_SCORE = 2.5


class BoardNotFoundError(Exception):
    """Kuvasta ei löytynyt shakkilautaa."""


@dataclass
class BoardDetection:
    """Löydetty lauta alkuperäisen kuvan koordinaateissa."""

    corners: np.ndarray  # 4x2 float32: vasen ylä, oikea ylä, oikea ala, vasen ala
    warped: np.ndarray  # oikaistu lauta BGR, koko (8*SQ + 2*PAD)^2
    score: float
    method: str

    @property
    def homography(self) -> np.ndarray:
        """Matriisi, joka vie oikaistun laudan koordinaatit (0..8*SQ)
        alkuperäisen kuvan koordinaateiksi."""
        dst = self.corners.astype(np.float32)
        src = np.float32([[0, 0], [8 * SQ, 0], [8 * SQ, 8 * SQ], [0, 8 * SQ]])
        return cv2.getPerspectiveTransform(src, dst)

    def grid_to_image(self, gx: float, gy: float) -> tuple[float, float]:
        """Muuntaa ruudukkokoordinaatin (0..8, 0..8; vasen yläkulma = 0,0)
        alkuperäisen kuvan pikseleiksi."""
        pt = np.float32([[[gx * SQ, gy * SQ]]])
        out = cv2.perspectiveTransform(pt, self.homography)
        return float(out[0, 0, 0]), float(out[0, 0, 1])

    def square_center(self, row: int, col: int) -> tuple[float, float]:
        """Kuvan ruudukon ruudun (rivi ylhäältä, sarake vasemmalta) keskipiste
        alkuperäisessä kuvassa."""
        return self.grid_to_image(col + 0.5, row + 0.5)

    @property
    def square_size(self) -> float:
        """Ruudun keskimääräinen koko alkuperäisessä kuvassa (pikseleinä)."""
        c = self.corners
        w = (np.linalg.norm(c[1] - c[0]) + np.linalg.norm(c[2] - c[3])) / 2
        h = (np.linalg.norm(c[3] - c[0]) + np.linalg.norm(c[2] - c[1])) / 2
        return float((w + h) / 16)

    def square_patch(self, row: int, col: int, margin: int = 0) -> np.ndarray:
        """Ruudun kuva oikaistusta laudasta (SQ x SQ, + margin joka suuntaan)."""
        y0 = PAD + row * SQ - margin
        x0 = PAD + col * SQ - margin
        return self.warped[y0:y0 + SQ + 2 * margin, x0:x0 + SQ + 2 * margin]


# ---------------------------------------------------------------------------
# Apufunktiot
# ---------------------------------------------------------------------------

def _gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)


def warp_board(img: np.ndarray, corners: np.ndarray) -> np.ndarray:
    """Oikaisee laudan neliöksi (8*SQ + 2*PAD)."""
    size = 8 * SQ
    dst = np.float32([[PAD, PAD], [PAD + size, PAD], [PAD + size, PAD + size], [PAD, PAD + size]])
    # Kulmat ovat pikselien reunakoordinaatteja; OpenCV käyttää pikselien
    # keskipisteitä, joten molempia siirretään puoli pikseliä.
    m = cv2.getPerspectiveTransform(corners.astype(np.float32) - 0.5, dst - 0.5)
    return cv2.warpPerspective(img, m, (size + 2 * PAD, size + 2 * PAD),
                               flags=cv2.INTER_AREA if _scale_of(corners) > SQ else cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_REPLICATE)


def _scale_of(corners: np.ndarray) -> float:
    return float(np.linalg.norm(corners[1] - corners[0]) / 8)


def _rect_corners(x0: float, y0: float, sx: float, sy: float) -> np.ndarray:
    x1, y1 = x0 + 8 * sx, y0 + 8 * sy
    return np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])


def checker_score(img: np.ndarray, x0: float, y0: float, sx: float, sy: float) -> float:
    """Kuinka shakkilaudan näköinen alue on.

    Jokaisesta ruudusta otetaan väri sen kulmien läheltä (nappulat ovat
    yleensä ruudun keskellä). Hyvällä laudalla saman pariteetin ruudut ovat
    keskenään samanvärisiä ja eri pariteetin ruudut selvästi eri värisiä.
    """
    h, w = img.shape[:2]
    if sx < 6 or sy < 6 or x0 < -1 or y0 < -1 or x0 + 8 * sx > w + 1 or y0 + 8 * sy > h + 1:
        return 0.0
    lab = img if img.dtype == np.float32 else img.astype(np.float32)
    colors = np.zeros((8, 8, 3), np.float32)
    inner_var = []
    ins = 0.1
    pw = max(1, int(round(min(sx, sy) * 0.08)))
    for r in range(8):
        for c in range(8):
            samples = []
            for fy in (ins, 1 - ins):
                for fx in (ins, 1 - ins):
                    px = int(x0 + (c + fx) * sx)
                    py = int(y0 + (r + fy) * sy)
                    px = min(max(px, 0), w - pw)
                    py = min(max(py, 0), h - pw)
                    samples.append(lab[py:py + pw, px:px + pw].reshape(-1, 3).mean(axis=0))
            s = np.array(samples)
            med = np.median(s, axis=0)
            colors[r, c] = med
            inner_var.append(np.median(np.abs(s - med).sum(axis=1)))
    parity = (np.add.outer(np.arange(8), np.arange(8)) % 2).astype(bool)
    g0 = colors[~parity]
    g1 = colors[parity]
    m0 = np.median(g0, axis=0)
    m1 = np.median(g1, axis=0)
    between = float(np.abs(m0 - m1).sum())
    within = float(np.median(np.concatenate([np.abs(g0 - m0).sum(axis=1), np.abs(g1 - m1).sum(axis=1)])))
    inner = float(np.median(inner_var))
    # Ruudut, joiden väri osuu "väärään" ryhmään, kertovat väärästä ruudukosta.
    d0 = np.abs(g0 - m0).sum(axis=1) < np.abs(g0 - m1).sum(axis=1)
    d1 = np.abs(g1 - m1).sum(axis=1) < np.abs(g1 - m0).sum(axis=1)
    agree = (d0.sum() + d1.sum()) / 64.0
    return between / (within + inner + 6.0) * agree ** 2


# ---------------------------------------------------------------------------
# Tarkennus: sisäisten ruuturajojen sovitus reunoihin
# ---------------------------------------------------------------------------

def _alt_line_profile(gray: np.ndarray, axis: int, lo: float, hi: float, s_other: float) -> np.ndarray:
    """Laskee jokaiselle pystyviivalle (axis=1) tai vaakaviivalle (axis=0)
    vuorottelevan reunasumman: ruutujen rajalla reunan suunta vaihtuu joka
    ruudussa, joten summaamalla etumerkit vuorotellen saadaan suuri arvo vain
    oikeilla ruuturajoilla. Nappuloiden reunat kumoutuvat."""
    if axis == 1:
        d = np.zeros_like(gray)
        d[:, 1:] = gray[:, 1:] - gray[:, :-1]
    else:
        d = np.zeros_like(gray)
        d[1:, :] = gray[1:, :] - gray[:-1, :]
        d = d.T
    n = d.shape[1]
    total = np.zeros(n, np.float32)
    seg_sums = []
    for k in range(8):
        a = int(round(lo + k * s_other + s_other * 0.15))
        b = int(round(lo + (k + 1) * s_other - s_other * 0.15))
        a = max(a, 0)
        b = min(b, d.shape[0])
        if b <= a:
            seg_sums.append(np.zeros(n, np.float32))
            continue
        seg_sums.append(d[a:b].sum(axis=0) / max(1, b - a))
    for k in range(8):
        total += seg_sums[k] * (1 if k % 2 == 0 else -1)
    return np.abs(total)


def _best_on_grid(profile: np.ndarray, x0s: np.ndarray, ss: np.ndarray) -> tuple[float, float, float]:
    """Paras (arvo, alku, koko) annetuista vaihtoehdoista (vektoroitu)."""
    n = len(profile)
    X, S = np.meshgrid(x0s, ss, indexing="ij")
    X, S = X.ravel(), S.ravel()
    idx = np.round(X[:, None] + S[:, None] * np.arange(1, 8)[None, :]).astype(int)
    valid = (idx.min(axis=1) >= 0) & (idx.max(axis=1) < n)
    if not valid.any():
        return -1.0, float(x0s[len(x0s) // 2]), float(ss[len(ss) // 2])
    vals = np.where(valid, profile[np.clip(idx, 0, n - 1)].sum(axis=1), -1.0)
    i = int(np.argmax(vals))
    return float(vals[i]), float(X[i]), float(S[i])


def _refine_axis(profile: np.ndarray, start: float, s: float) -> tuple[float, float]:
    """Etsii parhaan (alku, ruudun koko) -parin profiilista."""
    _, x0, ss = _best_on_grid(profile, start + np.arange(-0.25 * s, 0.25 * s + 0.01, 0.5),
                              s + np.linspace(-0.04 * s, 0.04 * s, 33))
    # Hienosäätö pienin askelin
    _, x0, ss = _best_on_grid(profile, x0 + np.linspace(-0.5, 0.5, 5), ss + np.linspace(-0.6, 0.6, 13))
    return x0, ss


def refine(gray: np.ndarray, x0: float, y0: float, sx: float, sy: float) -> tuple[float, float, float, float]:
    for _ in range(3):
        px = _alt_line_profile(gray, 1, y0, y0 + 8 * sy, sy)
        x0, sx = _refine_axis(px, x0, sx)
        py = _alt_line_profile(gray, 0, x0, x0 + 8 * sx, sx)
        y0, sy = _refine_axis(py, y0, sy)
    return x0, y0, sx, sy


# ---------------------------------------------------------------------------
# Ehdokkaiden muodostus
# ---------------------------------------------------------------------------

def _candidates_flat_regions(img: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Etsii tasavärisiä neliöitä (ruutuja) ja päättelee niistä ruudukon."""
    blur = cv2.GaussianBlur(img, (3, 3), 0).astype(np.int16)
    grad = np.zeros(img.shape[:2], np.int16)
    gx = np.abs(blur[:, 1:] - blur[:, :-1]).max(axis=2)
    gy = np.abs(blur[1:, :] - blur[:-1, :]).max(axis=2)
    grad[:, 1:] = np.maximum(grad[:, 1:], gx)
    grad[:, :-1] = np.maximum(grad[:, :-1], gx)
    grad[1:, :] = np.maximum(grad[1:, :], gy)
    grad[:-1, :] = np.maximum(grad[:-1, :], gy)
    cands = []
    for thr in (6, 14, 28):
        flat = (grad <= thr).astype(np.uint8)
        n, _labels, stats, _cent = cv2.connectedComponentsWithStats(flat, connectivity=4)
        boxes = []
        for i in range(1, n):
            x, y, w, h, area = stats[i]
            if w < 10 or h < 10:
                continue
            if not (0.85 < w / h < 1.18):
                continue
            if area < 0.25 * w * h:
                continue
            boxes.append((x, y, w, h, area / (w * h)))
        if len(boxes) < 5:
            continue
        cands.extend(_grid_from_boxes(img, boxes))
    return cands


def _grid_from_boxes(img: np.ndarray, boxes) -> list[tuple[float, float, float, float]]:
    ws = np.array([b[2] for b in boxes], np.float32)
    # Yleisin koko (ruutujen koko)
    best_size, best_count = None, 0
    for w in np.unique(np.round(ws)):
        cnt = int(np.sum(np.abs(ws - w) <= max(2.0, 0.06 * w)))
        if cnt > best_count or (cnt == best_count and best_size is not None and w > best_size):
            best_size, best_count = float(w), cnt
    if best_count < 5:
        return []
    sel = [b for b in boxes if abs(b[2] - best_size) <= max(2.0, 0.06 * best_size)
           and abs(b[3] - best_size) <= max(2.0, 0.08 * best_size)]
    cx = np.array([b[0] + b[2] / 2 for b in sel])
    cy = np.array([b[1] + b[3] / 2 for b in sel])
    # Ruudun koko + raja (1–2 px) ~ ruutujen välinen etäisyys
    pitch = _estimate_pitch(np.concatenate([cx, cy]), best_size)
    out = []
    xs = _axis_options(cx, pitch)
    ys = _axis_options(cy, pitch)
    h, w = img.shape[:2]
    scored = []
    for x0 in xs:
        for y0 in ys:
            sc = checker_score(img, x0, y0, pitch, pitch)
            if sc > 0:
                scored.append((sc, x0, y0))
    scored.sort(reverse=True)
    for sc, x0, y0 in scored[:3]:
        out.append((x0, y0, pitch, pitch))
    return out


def _estimate_pitch(centers: np.ndarray, size: float) -> float:
    """Arvioi ruutujen välisen etäisyyden keskipisteiden eroista."""
    c = np.sort(centers)
    diffs = []
    for i in range(len(c)):
        for j in range(i + 1, min(len(c), i + 40)):
            d = c[j] - c[i]
            k = round(d / (size + 1))
            if 1 <= k <= 7 and abs(d - k * (size + 1)) < 0.25 * size:
                diffs.append(d / k)
    if not diffs:
        return size + 1
    return float(np.median(diffs))


def _axis_options(centers: np.ndarray, pitch: float) -> list[float]:
    """Mahdolliset laudan alkukohdat yhdellä akselilla."""
    ref = centers.min()
    idx = np.round((centers - ref) / pitch).astype(int)
    # Sovitetaan vaihe kaikkien ruutujen perusteella
    phase = float(np.median(centers - idx * pitch))  # = ensimmäisen sarakkeen keskikohta
    lo, hi = idx.min(), idx.max()
    # Jos löytyi yli 8 saraketta (esim. muita neliöitä kuvassa), valitaan tihein 8 sarakkeen ikkuna
    if hi - lo > 7:
        counts = np.bincount(idx - lo)
        best_start = max(range(0, hi - lo - 6), key=lambda s: counts[s:s + 8].sum())
        lo = lo + best_start
        hi = lo + 7
    opts = []
    for start in range(hi - 7, lo + 1):
        opts.append(phase + start * pitch - pitch / 2)
    return opts


def _ap_from_peaks(profile: np.ndarray) -> list[tuple[float, float]]:
    """Etsii profiilista tasavälisen 9 viivan sarjan (laudan rajat)."""
    n = len(profile)
    if n < 40:
        return []
    p = profile.astype(np.float64)
    thr = np.percentile(p, 90)
    loc = (p[1:-1] >= p[:-2]) & (p[1:-1] >= p[2:]) & (p[1:-1] >= thr) & (p[1:-1] > 0)
    peaks = np.nonzero(loc)[0] + 1
    peaks = peaks[np.argsort(-p[peaks])][:40]
    if len(peaks) < 2:
        return []
    pmax = p.max()
    # Kaikki (i, j, k, alku) -yhdistelmät kerralla
    I, J = np.meshgrid(peaks, peaks, indexing="ij")
    m = I < J
    I, J = I[m].astype(np.float64), J[m].astype(np.float64)
    hyps = []
    for k in range(1, 8):
        s = (J - I) / k
        for start_k in range(0, 8 - k + 1):
            x0 = I - start_k * s
            hyps.append(np.stack([x0, s], axis=1))
    H = np.concatenate(hyps)
    H = H[(H[:, 1] >= 8) & (H[:, 0] >= -1) & (H[:, 0] + 8 * H[:, 1] <= n)]
    if len(H) == 0:
        return []
    idx = np.clip(np.round(H[:, :1] + H[:, 1:2] * np.arange(1, 8)[None, :]).astype(int), 0, n - 1)
    vals = np.minimum(p[idx], pmax)
    score = vals.sum(axis=1) + 2 * vals.min(axis=1)
    order = np.argsort(-score)
    out: list[tuple[float, float]] = []
    for i in order[:2000]:
        x0, s = H[i]
        if all(abs(x0 - o[0]) > 3 or abs(s - o[1]) > 2 for o in out):
            out.append((float(x0), float(s)))
        if len(out) >= 3:
            break
    return out


def _candidates_projection(img: np.ndarray) -> list[tuple[float, float, float, float]]:
    gray = _gray(img)
    dx = np.zeros_like(gray)
    dx[:, 1:] = gray[:, 1:] - gray[:, :-1]
    dy = np.zeros_like(gray)
    dy[1:, :] = gray[1:, :] - gray[:-1, :]
    hx = np.clip(dx, 0, None).sum(axis=0) * np.clip(-dx, 0, None).sum(axis=0)
    hy = np.clip(dy, 0, None).sum(axis=1) * np.clip(-dy, 0, None).sum(axis=1)
    hx = np.sqrt(hx)
    hy = np.sqrt(hy)
    xs = _ap_from_peaks(hx)
    ys = _ap_from_peaks(hy)
    out = []
    for x0, sx in xs:
        for y0, sy in ys:
            if 0.85 < sx / sy < 1.18:
                out.append((x0, y0, sx, sy))
    return out


def _trim_uniform_border(img: np.ndarray) -> tuple[int, int, int, int]:
    """Palauttaa alueen, josta on poistettu tasaväriset reunat."""
    gray = _gray(img)
    h, w = gray.shape

    def is_uniform(line):
        return float(line.max() - line.min()) < 12

    top, bottom, left, right = 0, h, 0, w
    while top < bottom - 16 and is_uniform(gray[top, left:right]):
        top += 1
    while bottom - 1 > top + 16 and is_uniform(gray[bottom - 1, left:right]):
        bottom -= 1
    while left < right - 16 and is_uniform(gray[top:bottom, left]):
        left += 1
    while right - 1 > left + 16 and is_uniform(gray[top:bottom, right - 1]):
        right -= 1
    return left, top, right, bottom


def _candidates_whole(img: np.ndarray) -> list[tuple[float, float, float, float]]:
    h, w = img.shape[:2]
    out = []
    for (l, t, r, b) in [(0, 0, w, h), _trim_uniform_border(img)]:
        bw, bh = r - l, b - t
        if bw < 64 or bh < 64:
            continue
        # Jos alue ei ole neliö, kokeillaan neliötä kummastakin päästä / keskeltä.
        s = min(bw, bh)
        offs = {(l, t)}
        if bw > bh:
            offs |= {(r - s, t), (l + (bw - s) // 2, t)}
        elif bh > bw:
            offs |= {(l, b - s), (l, t + (bh - s) // 2)}
        for (x, y) in offs:
            out.append((float(x), float(y), s / 8.0, s / 8.0))
    return out


# ---------------------------------------------------------------------------
# Pääfunktio
# ---------------------------------------------------------------------------

def detect_board(img_bgr: np.ndarray) -> BoardDetection:
    """Etsii laudan kuvasta. Nostaa BoardNotFoundError, jos ei löydy."""
    if img_bgr is None or img_bgr.size == 0:
        raise BoardNotFoundError("Kuva on tyhjä.")
    if img_bgr.ndim == 2:
        img_bgr = cv2.cvtColor(img_bgr, cv2.COLOR_GRAY2BGR)
    elif img_bgr.shape[2] == 4:
        img_bgr = cv2.cvtColor(img_bgr, cv2.COLOR_BGRA2BGR)

    h, w = img_bgr.shape[:2]
    scale = 1.0
    small = img_bgr
    if max(h, w) > MAX_DETECT_DIM:
        scale = MAX_DETECT_DIM / max(h, w)
        small = cv2.resize(img_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    smallf = small.astype(np.float32)
    gray = _gray(small)

    raw: list[tuple[str, tuple[float, float, float, float]]] = []
    for c in _candidates_flat_regions(small):
        raw.append(("ruudut", c))
    for c in _candidates_projection(small):
        raw.append(("viivat", c))
    for c in _candidates_whole(small):
        raw.append(("koko kuva", c))

    # Karsitaan päällekkäiset ehdokkaat ja tarkennetaan vain lupaavimmat.
    uniq = []
    seen = set()
    for method, cand in raw:
        x0, y0, sx, sy = cand
        key = (round(x0 / 3), round(y0 / 3), round(sx), round(sy))
        if key in seen:
            continue
        seen.add(key)
        uniq.append((checker_score(smallf, *cand), method, cand))
    uniq.sort(key=lambda t: -t[0])

    best = None
    for _raw_score, method, (x0, y0, sx, sy) in uniq[:8]:
        try:
            rx0, ry0, rsx, rsy = refine(gray, x0, y0, sx, sy)
        except Exception:
            rx0, ry0, rsx, rsy = x0, y0, sx, sy
        for cand in ((rx0, ry0, rsx, rsy), (x0, y0, sx, sy)):
            sc = checker_score(smallf, *cand)
            # Suositaan suurempaa lautaa, jos pisteet ovat lähes samat
            sc_adj = sc * (1 + 0.02 * np.log(max(cand[2], 1)))
            if best is None or sc_adj > best[0]:
                best = (sc_adj, sc, method, cand)

    if best is None or best[1] < MIN_SCORE:
        raise BoardNotFoundError(
            "Kuvasta ei löytynyt shakkilautaa. Kokeile rajata kuvakaappaus "
            "tiiviimmin laudan ympärille.")

    _, sc, method, (x0, y0, sx, sy) = best
    # Takaisin alkuperäiseen kokoon. Pikselin reunakoordinaatit: pikseli i
    # kattaa välin [i, i+1), joten skaalaus on suora kerroin.
    corners = _rect_corners(x0, y0, sx, sy) / scale
    # warpPerspective käsittelee koordinaatit pikselikeskipisteinä: siirto -0.5
    warped = warp_board(img_bgr, corners)
    return BoardDetection(corners=corners, warped=warped, score=float(sc), method=method)
