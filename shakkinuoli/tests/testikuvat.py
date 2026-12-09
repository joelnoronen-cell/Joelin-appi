"""Testikuvien generointi python-chessin SVG-renderöinnillä (cairosvg).

Tuottaa "kuvakaappauksia", jotka muistuttavat digitaalisia lautoja:
eri värit, koot, käännetty lauta, viimeisen siirron korostus, koordinaatit
ruutujen sisällä (kuten chess.com) tai laudan reunuksessa, laudan upotus
isompaan "näyttökuvaan" sekä JPEG-pakkaus ja skaalaus.

Vaatii: pip install cairosvg   (Windowsilla lisäksi Cairo-kirjasto, katso README)
"""
from __future__ import annotations

import io
import random

import chess
import chess.svg
import cv2
import numpy as np

THEMES = {
    "ruskea": {"square light": "#f0d9b5", "square dark": "#b58863",
               "square light lastmove": "#cdd26a", "square dark lastmove": "#aaa23a"},
    "vihrea": {"square light": "#eeeed2", "square dark": "#769656",
               "square light lastmove": "#f6f669", "square dark lastmove": "#baca2b"},
    "sininen": {"square light": "#dee3e6", "square dark": "#8ca2ad",
                "square light lastmove": "#c3d887", "square dark lastmove": "#92b166"},
    "harmaa": {"square light": "#e0e0e0", "square dark": "#9a9a9a",
               "square light lastmove": "#f5e27a", "square dark lastmove": "#c9b44a"},
}


def svg_to_bgr(svg: str, size: int) -> np.ndarray:
    import cairosvg
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=size, output_height=size)
    arr = np.frombuffer(png, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3].astype(np.float32) * alpha + 255 * (1 - alpha)).astype(np.uint8)
    return img


def render_board(board: chess.Board, size: int = 480, theme: str = "ruskea", flipped: bool = False,
                 lastmove: chess.Move | None = None, coords: str = "none") -> np.ndarray:
    """coords: "none", "margin" (reunus kuten python-chess) tai "inside" (chess.com-tyyli)."""
    colors = dict(THEMES[theme])
    check = board.king(board.turn) if board.is_check() else None
    svg = chess.svg.board(board, size=size, orientation=chess.BLACK if flipped else chess.WHITE,
                          lastmove=lastmove, check=check, coordinates=(coords == "margin"),
                          colors=colors)
    img = svg_to_bgr(svg, size)
    if coords == "inside":
        img = _draw_inside_coords(img, flipped, colors)
    return img


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (b, g, r)


def _draw_inside_coords(img: np.ndarray, flipped: bool, colors: dict) -> np.ndarray:
    img = img.copy()
    s = img.shape[0] / 8
    light, dark = _hex(colors["square light"]), _hex(colors["square dark"])
    files = "abcdefgh"
    fs = s / 160
    for i in range(8):
        # tiedostot alariville oikeaan alakulmaan, rivinumerot vasempaan sarakkeeseen ylös
        f = files[7 - i] if flipped else files[i]
        r = str(i + 1) if flipped else str(8 - i)
        col = light if ((7 + i) % 2 == 1) else dark  # vastakkainen väri
        cv2.putText(img, f, (int((i + 1) * s - s * 0.22), int(8 * s - s * 0.08)),
                    cv2.FONT_HERSHEY_SIMPLEX, fs * 2.2, light if (7 + i) % 2 else dark, max(1, int(fs * 4)), cv2.LINE_AA)
        cv2.putText(img, r, (int(s * 0.06), int(i * s + s * 0.25)),
                    cv2.FONT_HERSHEY_SIMPLEX, fs * 2.2, light if i % 2 else dark, max(1, int(fs * 4)), cv2.LINE_AA)
    return img


def embed_in_screenshot(board_img: np.ndarray, rng: random.Random, dark_ui: bool = True) -> tuple[np.ndarray, tuple[int, int]]:
    """Upottaa laudan isompaan, sotkuiseen "selainikkunaan". Palauttaa kuvan
    ja laudan vasemman yläkulman."""
    bh, bw = board_img.shape[:2]
    W = bw + rng.randint(200, 700)
    H = bh + rng.randint(120, 400)
    bg = (39, 37, 34) if dark_ui else (245, 245, 245)
    canvas = np.full((H, W, 3), bg, np.uint8)
    # yläpalkki
    cv2.rectangle(canvas, (0, 0), (W, 40), (60, 60, 60) if dark_ui else (220, 220, 220), -1)
    for i in range(6):
        cv2.rectangle(canvas, (10 + i * 110, 8), (100 + i * 110, 32), (90, 90, 90), -1)
        cv2.putText(canvas, f"Tab {i}", (20 + i * 110, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 230, 230), 1)
    x = rng.randint(10, W - bw - 10)
    y = rng.randint(50, H - bh - 10)
    canvas[y:y + bh, x:x + bw] = board_img
    # pelaajien nimipalkit laudan ylä- ja alapuolelle
    tc = (230, 230, 230) if dark_ui else (30, 30, 30)
    if y > 75:
        cv2.putText(canvas, "Vastustaja (1500)", (x + 5, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, tc, 1, cv2.LINE_AA)
    if y + bh + 30 < H:
        cv2.putText(canvas, "Minä (1480)", (x + 5, y + bh + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, tc, 1, cv2.LINE_AA)
    # sivupaneeli tekstiä ja nappeja
    px = x + bw + 20
    if px + 120 < W:
        for i in range(10):
            cv2.putText(canvas, f"{i + 1}. e4 e5 Nf3", (px, y + 30 + i * 28), cv2.FONT_HERSHEY_SIMPLEX, 0.5, tc, 1, cv2.LINE_AA)
        cv2.rectangle(canvas, (px, y + bh - 50), (min(W - 5, px + 160), y + bh - 10), (80, 140, 80), -1)
    return canvas, (x, y)


def degrade(img: np.ndarray, rng: random.Random, scale: float | None = None, jpeg: int | None = None) -> np.ndarray:
    if scale and abs(scale - 1) > 1e-3:
        img = cv2.resize(img, None, fx=scale, fy=scale,
                         interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    if jpeg:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, jpeg])
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    return img


def random_position(rng: random.Random, plies: int | None = None) -> tuple[chess.Board, chess.Move | None]:
    """Satunnainen, mutta laillinen asema satunnaisilla siirroilla."""
    board = chess.Board()
    n = plies if plies is not None else rng.randint(6, 70)
    last = None
    for _ in range(n):
        moves = list(board.legal_moves)
        if not moves:
            break
        # suositaan lyöntejä, jotta asemat harvenevat
        caps = [m for m in moves if board.is_capture(m)]
        m = rng.choice(caps) if caps and rng.random() < 0.5 else rng.choice(moves)
        board.push(m)
        last = m
    return board, last
