"""Nappuloiden tunnistus mallikuvilla (template matching) ja FEN-muodostus.

Kalibrointi
-----------
Kalibrointikuvassa on aloitusasema. Jokaisesta nappulasta otetaan mallikuva
sekä vaalealta että tummalta ruudulta. Kuningas ja kuningatar ovat
aloitusasemassa vain yhdellä ruutuvärillä, joten mallista erotetaan
läpinäkyvyysmaski (alpha) ja nappula voidaan "piirtää" millä tahansa
taustavärillä. Mallit tallennetaan RGBA-PNG-kuvina kansioon
templates/<profiilin nimi>/.

Tunnistus
---------
Jokaisen ruudun taustaväri arvioidaan ruudun reunoilta (toimii myös
korostetuilla ruuduilla, esim. viimeisen siirron keltainen korostus).
Jokainen malli piirretään tälle taustalle ja verrataan ruutuun pienillä
siirtymillä (cv2.matchTemplate). Pienin virhe voittaa; tyhjä ruutu on oma
vaihtoehtonsa.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field

import chess
import cv2
import numpy as np

from board_detect import SQ, BoardDetection

APP_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(APP_DIR, "templates")

PIECE_SYMBOLS = ["K", "Q", "R", "B", "N", "P", "k", "q", "r", "b", "n", "p"]
SYMBOL_NAMES = {
    "K": "Valkea kuningas", "Q": "Valkea kuningatar", "R": "Valkea torni",
    "B": "Valkea lähetti", "N": "Valkea ratsu", "P": "Valkea sotilas",
    "k": "Musta kuningas", "q": "Musta kuningatar", "r": "Musta torni",
    "b": "Musta lähetti", "n": "Musta ratsu", "p": "Musta sotilas",
}

# Vertailussa käytetään ruudun sisäosaa (reunoilla on koordinaattikirjaimia
# ja korostusten reunuksia).
INNER = 5
# Sallittu siirtymä (pikseleinä) mallin ja ruudun välillä.
MAX_SHIFT = 3
# Tätä suurempi virhesuhde (paras / toiseksi paras) => epävarma tunnistus.
UNSURE_RATIO = 0.45
# Tätä suurempi virhe (MSE) nappulalle => epävarma (todennäköisesti eri nappulasetti kuin kalibroinnissa).
UNSURE_ERROR = 2500


def _file_name(sym: str) -> str:
    return ("w" if sym.isupper() else "b") + sym.upper()


def _sym_from_file(prefix: str) -> str:
    color, p = prefix[0], prefix[1]
    return p.upper() if color == "w" else p.lower()


# ---------------------------------------------------------------------------
# Mallit
# ---------------------------------------------------------------------------

@dataclass
class Template:
    symbol: str
    alpha: np.ndarray  # SQ x SQ float32 0..1
    color: np.ndarray  # SQ x SQ x 3 float32 (BGR), nappulan väri
    source: str = ""  # esim. "light" / "dark"

    def render(self, bg: np.ndarray) -> np.ndarray:
        a = self.alpha[:, :, None]
        return self.color * a + bg.reshape(1, 1, 3) * (1 - a)

    def to_rgba(self) -> np.ndarray:
        bgra = np.dstack([np.clip(self.color, 0, 255), self.alpha * 255]).astype(np.uint8)
        return bgra


@dataclass
class Profile:
    name: str
    templates: list[Template]
    meta: dict = field(default_factory=dict)

    def by_symbol(self) -> dict[str, list[Template]]:
        out: dict[str, list[Template]] = {}
        for t in self.templates:
            out.setdefault(t.symbol, []).append(t)
        return out


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """Täyttää suljettujen ääriviivojen sisäosat (valkoisten nappuloiden
    täyte on lähes ruudun värinen, mutta kuuluu silti nappulaan)."""
    h, w = mask.shape
    m = (mask > 0).astype(np.uint8) * 255
    padded = np.zeros((h + 2, w + 2), np.uint8)
    padded[1:-1, 1:-1] = m
    flood = padded.copy()
    ffmask = np.zeros((h + 4, w + 4), np.uint8)
    cv2.floodFill(flood, ffmask, (0, 0), 128)
    inside = (flood == 0)[1:-1, 1:-1]
    return (m > 0) | inside


def estimate_background(patch: np.ndarray) -> np.ndarray:
    """Ruudun taustaväri reunojen pikseleistä (mediaani)."""
    b = 3
    ring = np.concatenate([
        patch[:b, :].reshape(-1, 3), patch[-b:, :].reshape(-1, 3),
        patch[:, :b].reshape(-1, 3), patch[:, -b:].reshape(-1, 3)])
    return np.median(ring.astype(np.float32), axis=0)


def make_template(patch: np.ndarray, symbol: str, source: str) -> Template:
    """Erottaa nappulan ruudun kuvasta: alpha-maski + väri."""
    p = patch.astype(np.float32)
    bg = estimate_background(patch)
    dist = np.linalg.norm(p - bg.reshape(1, 1, 3), axis=2)
    soft = np.clip((dist - 8.0) / 45.0, 0, 1)
    hard = dist > 28
    filled = _fill_holes(hard)
    alpha = np.maximum(soft, filled.astype(np.float32))
    # Poistetaan reunoilta "nappulaa", joka on oikeasti koordinaattikirjain tms.
    edge = 2
    alpha[:edge, :] = 0
    alpha[-edge:, :] = 0
    alpha[:, :edge] = 0
    alpha[:, -edge:] = 0
    a = alpha[:, :, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        color = np.where(a > 0.15, (p - (1 - a) * bg.reshape(1, 1, 3)) / np.maximum(a, 1e-3), p)
    color = np.clip(color, 0, 255).astype(np.float32)
    return Template(symbol, alpha.astype(np.float32), color, source)


def list_profiles() -> list[str]:
    if not os.path.isdir(TEMPLATE_DIR):
        return []
    out = []
    for name in sorted(os.listdir(TEMPLATE_DIR)):
        if os.path.isfile(os.path.join(TEMPLATE_DIR, name, "meta.json")):
            out.append(name)
    return out


def load_profile(name: str) -> Profile:
    d = os.path.join(TEMPLATE_DIR, name)
    with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    templates = []
    for fn in sorted(os.listdir(d)):
        m = re.match(r"^([wb][KQRBNP])_(\w+)\.png$", fn)
        if not m:
            continue
        img = cv2.imdecode(np.fromfile(os.path.join(d, fn), np.uint8), cv2.IMREAD_UNCHANGED)
        if img is None or img.ndim != 3 or img.shape[2] != 4:
            continue
        if img.shape[0] != SQ:
            img = cv2.resize(img, (SQ, SQ), interpolation=cv2.INTER_AREA)
        templates.append(Template(_sym_from_file(m.group(1)), img[:, :, 3].astype(np.float32) / 255,
                                  img[:, :, :3].astype(np.float32), m.group(2)))
    return Profile(name, templates, meta)


def load_all_profiles() -> list[Profile]:
    out = []
    for name in list_profiles():
        try:
            p = load_profile(name)
            if len({t.symbol for t in p.templates}) == 12:
                out.append(p)
        except Exception:
            continue
    return out


def save_profile(profile: Profile) -> str:
    d = os.path.join(TEMPLATE_DIR, profile.name)
    os.makedirs(d, exist_ok=True)
    for fn in os.listdir(d):
        if fn.endswith(".png"):
            os.remove(os.path.join(d, fn))
    counts: dict[str, int] = {}
    for t in profile.templates:
        key = f"{_file_name(t.symbol)}_{t.source}"
        counts[key] = counts.get(key, 0) + 1
        suffix = "" if counts[key] == 1 else str(counts[key])
        ok, buf = cv2.imencode(".png", t.to_rgba())
        buf.tofile(os.path.join(d, f"{key}{suffix}.png"))
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(profile.meta, f, ensure_ascii=False, indent=2)
    return d


def delete_profile(name: str) -> None:
    import shutil
    d = os.path.join(TEMPLATE_DIR, name)
    if os.path.isdir(d):
        shutil.rmtree(d)


def piece_icon(symbol: str, size: int) -> np.ndarray | None:
    """BGRA-kuvake 2D-lautaa varten (ensimmäisestä saatavilla olevasta profiilista)."""
    for prof in load_all_profiles():
        ts = prof.by_symbol().get(symbol)
        if ts:
            img = ts[0].to_rgba()
            return cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
    return None


# ---------------------------------------------------------------------------
# Kuvan ruudukko <-> shakkiruudut
# ---------------------------------------------------------------------------

def grid_to_square(row: int, col: int, flipped: bool) -> int:
    """Kuvan ruudukon (rivi ylhäältä, sarake vasemmalta) shakkiruutu."""
    if flipped:
        return chess.square(7 - col, row)
    return chess.square(col, 7 - row)


def square_to_grid(sq: int, flipped: bool) -> tuple[int, int]:
    f, r = chess.square_file(sq), chess.square_rank(sq)
    if flipped:
        return r, 7 - f
    return 7 - r, f


# ---------------------------------------------------------------------------
# Kalibrointi
# ---------------------------------------------------------------------------

class CalibrationError(Exception):
    pass


def _occupancy(det: BoardDetection) -> np.ndarray:
    """Kuinka paljon ruudussa on "jotain" taustan lisäksi (0..1)."""
    occ = np.zeros((8, 8), np.float32)
    for r in range(8):
        for c in range(8):
            p = det.square_patch(r, c).astype(np.float32)
            bg = estimate_background(det.square_patch(r, c))
            inner = p[8:-8, 8:-8]
            d = np.linalg.norm(inner - bg.reshape(1, 1, 3), axis=2)
            occ[r, c] = float((d > 30).mean())
    return occ


def _piece_brightness(det: BoardDetection, rows: list[int]) -> float:
    vals = []
    for r in rows:
        for c in range(8):
            patch = det.square_patch(r, c)
            bg = estimate_background(patch)
            p = patch.astype(np.float32)
            d = np.linalg.norm(p - bg.reshape(1, 1, 3), axis=2)
            mask = _fill_holes(d > 30)
            if mask.sum() > 20:
                vals.append(float(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)[mask].mean()))
    return float(np.mean(vals)) if vals else 0.0


def calibrate(det: BoardDetection, name: str, flipped: bool | None = None) -> tuple[Profile, bool]:
    """Luo mallit aloitusaseman kuvasta. Palauttaa (profiili, oliko käännetty)."""
    occ = _occupancy(det)
    pieces_rows = occ[[0, 1, 6, 7]].mean()
    empty_rows = occ[2:6].mean()
    if pieces_rows < 0.08 or empty_rows > 0.05 or occ[[0, 1, 6, 7]].min() < 0.02:
        raise CalibrationError(
            "Kuva ei näytä aloitusasemalta: rivien 1, 2, 7 ja 8 pitää olla täynnä "
            "nappuloita ja keskirivien tyhjiä. Ota kuvakaappaus aloitusasemasta "
            "ilman siirtokorostuksia.")
    if flipped is None:
        top = _piece_brightness(det, [0, 1])
        bottom = _piece_brightness(det, [6, 7])
        flipped = top > bottom  # valkeat (vaaleat) nappulat ylhäällä => käännetty

    start = chess.Board()
    per_key: dict[tuple[str, str], int] = {}
    templates: list[Template] = []
    for r in range(8):
        for c in range(8):
            sq = grid_to_square(r, c, flipped)
            piece = start.piece_at(sq)
            if piece is None:
                continue
            sym = piece.symbol()
            source = "light" if (r + c) % 2 == 0 else "dark"
            key = (sym, source)
            # Sotilaista riittää kaksi kummallekin ruutuvärille.
            if per_key.get(key, 0) >= 2:
                continue
            per_key[key] = per_key.get(key, 0) + 1
            templates.append(make_template(det.square_patch(r, c), sym, source))

    light_bg = np.median([estimate_background(det.square_patch(r, c))
                          for r in range(2, 6) for c in range(8) if (r + c) % 2 == 0], axis=0)
    dark_bg = np.median([estimate_background(det.square_patch(r, c))
                         for r in range(2, 6) for c in range(8) if (r + c) % 2 == 1], axis=0)
    meta = {
        "name": name,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "light_square_bgr": [float(x) for x in light_bg],
        "dark_square_bgr": [float(x) for x in dark_bg],
        "calibration_flipped": bool(flipped),
    }
    return Profile(name, templates, meta), flipped


# ---------------------------------------------------------------------------
# Tunnistus
# ---------------------------------------------------------------------------

@dataclass
class Recognition:
    grid: list[list[str | None]]  # [rivi][sarake] kuvan suunnassa; None = tyhjä
    unsure: list[list[bool]]
    errors: np.ndarray  # parhaan vaihtoehdon virhe ruuduittain
    profile: str
    highlighted: list[tuple[int, int]]  # ruudut, joiden tausta poikkeaa (viimeisen siirron korostus)
    ratios: np.ndarray  # paras / toiseksi paras virhe ruuduittain (lähellä 1 = epävarma)


def _square_scores(patch_padded: np.ndarray, templates: list[Template], bg: np.ndarray) -> list[float]:
    """Virhe (MSE) jokaiselle mallille. patch_padded = ruutu + MAX_SHIFT reunus."""
    obs = patch_padded.astype(np.float32)
    out = []
    for t in templates:
        rend = t.render(bg)[INNER:SQ - INNER, INNER:SQ - INNER]
        # Siirtymä MAX_SHIFT + INNER vastaa kohdistettua mallia
        sub = obs[INNER:obs.shape[0] - INNER, INNER:obs.shape[1] - INNER]
        res = cv2.matchTemplate(sub, rend, cv2.TM_SQDIFF)
        out.append(float(res.min()) / rend.size)
    return out


def _empty_score(patch: np.ndarray, bg: np.ndarray) -> float:
    p = patch.astype(np.float32)[INNER:SQ - INNER, INNER:SQ - INNER]
    return float(((p - bg.reshape(1, 1, 3)) ** 2).mean())


def _degrade(t: Template, size: int) -> Template:
    """Pehmentää mallin vastaamaan pientä kuvaa (ruutu `size` px alkuperäisessä)."""
    a = t.alpha
    pre = t.color * a[:, :, None]
    a2 = cv2.resize(cv2.resize(a, (size, size), interpolation=cv2.INTER_AREA), (SQ, SQ),
                    interpolation=cv2.INTER_LINEAR)
    pre2 = cv2.resize(cv2.resize(pre, (size, size), interpolation=cv2.INTER_AREA), (SQ, SQ),
                      interpolation=cv2.INTER_LINEAR)
    color = np.where(a2[:, :, None] > 1e-3, pre2 / np.maximum(a2[:, :, None], 1e-3), t.color)
    return Template(t.symbol, a2.astype(np.float32), np.clip(color, 0, 255).astype(np.float32), t.source)


def _prepared(det: BoardDetection, profile: Profile) -> dict[str, list[Template]]:
    by_sym = profile.by_symbol()
    size = int(round(det.square_size))
    if size < SQ * 0.85:
        by_sym = {k: [_degrade(t, max(8, size)) for t in v] for k, v in by_sym.items()}
    return by_sym


def _profile_fit(det: BoardDetection, profile: Profile, squares: list[tuple[int, int]]) -> float:
    """Kuinka hyvin profiili sopii (pienempi = parempi), vain osalle ruuduista."""
    by_sym = _prepared(det, profile)
    total = 0.0
    for r, c in squares:
        patch = det.square_patch(r, c)
        padded = det.square_patch(r, c, margin=MAX_SHIFT)
        bg = estimate_background(patch)
        total += min(min(_square_scores(padded, ts, bg)) for ts in by_sym.values())
    return total


def recognize_with_profile(det: BoardDetection, profile: Profile) -> Recognition:
    by_sym = _prepared(det, profile)
    grid: list[list[str | None]] = [[None] * 8 for _ in range(8)]
    unsure = [[False] * 8 for _ in range(8)]
    errors = np.zeros((8, 8), np.float32)
    ratios = np.zeros((8, 8), np.float32)
    bgs = np.zeros((8, 8, 3), np.float32)
    for r in range(8):
        for c in range(8):
            patch = det.square_patch(r, c)
            padded = det.square_patch(r, c, margin=MAX_SHIFT)
            bg = estimate_background(patch)
            bgs[r, c] = bg
            cand: dict[str | None, float] = {None: _empty_score(patch, bg)}
            for sym, ts in by_sym.items():
                cand[sym] = min(_square_scores(padded, ts, bg))
            ranked = sorted(cand.items(), key=lambda kv: kv[1])
            (best, e1), (_, e2) = ranked[0], ranked[1]
            grid[r][c] = best
            errors[r, c] = e1
            ratios[r, c] = e1 / e2 if e2 > 0 else 1.0
            # Epävarma, jos kaksi vaihtoehtoa ovat lähes yhtä hyviä
            # tai paraskin vastaa huonosti.
            if e2 > 0 and (e1 / e2 > UNSURE_RATIO or (best is not None and e1 > UNSURE_ERROR)):
                unsure[r][c] = True
    return Recognition(grid, unsure, errors, profile.name, _find_highlights(bgs), ratios)


def _find_highlights(bgs: np.ndarray) -> list[tuple[int, int]]:
    parity = (np.add.outer(np.arange(8), np.arange(8)) % 2).astype(bool)
    out = []
    for par in (False, True):
        cols = bgs[parity == par]
        med = np.median(cols, axis=0)
        for r in range(8):
            for c in range(8):
                if parity[r, c] == par and np.abs(bgs[r, c] - med).sum() > 40:
                    out.append((r, c))
    return out


def recognize(det: BoardDetection, profiles: list[Profile] | None = None) -> Recognition:
    """Tunnistaa nappulat kaikilla profiileilla ja valitsee parhaiten sopivan."""
    if profiles is None:
        profiles = load_all_profiles()
    if not profiles:
        raise CalibrationError("Kalibrointeja ei ole. Paina 'Kalibroi' ja anna kuva aloitusasemasta.")
    if len(profiles) == 1:
        return recognize_with_profile(det, profiles[0])
    # Valitaan profiili nopeasti niiden ruutujen perusteella, joissa on jotain,
    # ja tunnistetaan koko lauta vain parhaalla.
    occ = []
    for r in range(8):
        for c in range(8):
            patch = det.square_patch(r, c)
            occ.append((_empty_score(patch, estimate_background(patch)), (r, c)))
    occ.sort(reverse=True)
    squares = [rc for _, rc in occ[:12]]
    fits = sorted(((_profile_fit(det, p, squares), i) for i, p in enumerate(profiles)))
    # Jos kaksi parasta ovat lähellä toisiaan, ratkaistaan koko laudalla.
    contenders = [profiles[i] for f, i in fits if f <= fits[0][0] * 1.15][:2]
    best = None
    for p in contenders:
        rec = recognize_with_profile(det, p)
        total = float(rec.errors.sum())
        if best is None or total < best[0]:
            best = (total, rec)
    return best[1]


# ---------------------------------------------------------------------------
# Asema / FEN
# ---------------------------------------------------------------------------

def guess_flipped(grid: list[list[str | None]]) -> bool:
    """Arvaa onko lauta käännetty (musta alhaalla) nappuloiden sijainnista."""
    score = 0.0  # > 0 => valkea alhaalla
    weights = {"P": 2.0, "K": 3.0, "Q": 0.5, "R": 1.0, "B": 0.5, "N": 0.5}
    for r in range(8):
        for c in range(8):
            s = grid[r][c]
            if not s:
                continue
            w = weights[s.upper()]
            pos = (r - 3.5)  # positiivinen = alaosassa
            score += w * pos if s.isupper() else -w * pos
    return score < 0


def guess_turn(grid: list[list[str | None]], flipped: bool, highlighted: list[tuple[int, int]]) -> bool | None:
    """Arvaa vuoron: shakissa oleva kuningas tai viimeisen siirron korostus.
    Palauttaa chess.WHITE / chess.BLACK tai None jos ei tiedetä."""
    board = build_board(grid, flipped, chess.WHITE)
    for color in (chess.WHITE, chess.BLACK):
        k = board.king(color)
        if k is not None and board.is_attacked_by(not color, k):
            return color
    if 1 <= len(highlighted) <= 4:
        occupied = [grid[r][c] for (r, c) in highlighted if grid[r][c]]
        colors = {s.isupper() for s in occupied}
        if len(colors) == 1:
            moved_white = colors.pop()
            return chess.BLACK if moved_white else chess.WHITE
    return None


def build_board(grid: list[list[str | None]], flipped: bool, turn: bool) -> chess.Board:
    board = chess.Board(None)
    for r in range(8):
        for c in range(8):
            s = grid[r][c]
            if s:
                board.set_piece_at(grid_to_square(r, c, flipped), chess.Piece.from_symbol(s))
    board.turn = turn
    board.castling_rights = infer_castling(board)
    return board


def infer_castling(board: chess.Board) -> int:
    """Linnoitusoikeudet kuninkaiden ja tornien paikoista."""
    rights = 0
    W, B = chess.WHITE, chess.BLACK
    if board.piece_at(chess.E1) == chess.Piece(chess.KING, W):
        if board.piece_at(chess.H1) == chess.Piece(chess.ROOK, W):
            rights |= chess.BB_H1
        if board.piece_at(chess.A1) == chess.Piece(chess.ROOK, W):
            rights |= chess.BB_A1
    if board.piece_at(chess.E8) == chess.Piece(chess.KING, B):
        if board.piece_at(chess.H8) == chess.Piece(chess.ROOK, B):
            rights |= chess.BB_H8
        if board.piece_at(chess.A8) == chess.Piece(chess.ROOK, B):
            rights |= chess.BB_A8
    return rights


def board_to_grid(board: chess.Board, flipped: bool) -> list[list[str | None]]:
    grid: list[list[str | None]] = [[None] * 8 for _ in range(8)]
    for sq, piece in board.piece_map().items():
        r, c = square_to_grid(sq, flipped)
        grid[r][c] = piece.symbol()
    return grid


def validate(board: chess.Board) -> list[str]:
    """Palauttaa listan ongelmista suomeksi (tyhjä = kunnossa).

    Tarkistukset tehdään itse, jotta ne toimivat python-chessin 1.x- ja
    2.x-versioilla (tilalippujen nimet ovat muuttuneet).
    """
    problems = []
    names = {chess.WHITE: "Valkea", chess.BLACK: "Musta"}
    for color in (chess.WHITE, chess.BLACK):
        kings = len(board.pieces(chess.KING, color))
        if kings == 0:
            problems.append(f"{names[color]}lta puuttuu kuningas.")
        elif kings > 1:
            problems.append(f"{names[color]}lla on {kings} kuningasta.")
        if len(board.pieces(chess.PAWN, color)) > 8:
            problems.append(f"{names[color]}lla on yli 8 sotilasta.")
        if bin(board.occupied_co[color]).count("1") > 16:
            problems.append(f"{names[color]}lla on yli 16 nappulaa.")
    if board.pawns & (chess.BB_RANK_1 | chess.BB_RANK_8):
        problems.append("Sotilas on 1. tai 8. rivillä – tarkista asema.")
    if not problems:
        k = board.king(not board.turn)
        if k is not None and board.is_attacked_by(board.turn, k):
            problems.append("Vuorossa olematon puoli on shakissa – onko vuoro oikein?")
        elif len(board.checkers()) > 2:
            problems.append("Kolme shakkaavaa nappulaa on mahdotonta – tarkista asema.")
    if not problems and not board.is_valid():
        problems.append("Asema ei ole laillinen – tarkista nappulat ja vuoro.")
    return problems
