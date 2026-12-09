"""Nuolten piirtäminen alkuperäiseen kuvaan."""
from __future__ import annotations

import math

import chess
import cv2
import numpy as np

from board_detect import BoardDetection
from piece_recognition import square_to_grid

# (B, G, R), peittävyys, paksuus ruudun koon osuutena
BEST_STYLE = ((60, 200, 40), 0.92, 0.19)
ALT_STYLES = [
    ((235, 140, 40), 0.55, 0.12),  # sininen
    ((30, 160, 245), 0.55, 0.12),  # oranssi
]
# Samat värit käyttöliittymää varten (heksana)
BEST_HEX = "#28c83c"
ALT_HEX = ["#288ceb", "#f5a01e"]


def _arrow_polygons(pts: list[tuple[float, float]], width: float, head_len: float, head_w: float):
    """Palauttaa polygonit (varsi + kärki) murtoviivalle pts."""
    polys = []
    # varret (kaikki osuudet; viimeinen lyhennetään kärjen kohdalta)
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy) or 1.0
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux
        if i == len(pts) - 2:
            x1, y1 = x1 - ux * head_len * 0.9, y1 - uy * head_len * 0.9
        # jatketaan alkupäätä puolella leveydellä kulman kohdalla, jotta mutka on ehjä
        if i > 0:
            x0, y0 = x0 - ux * width / 2, y0 - uy * width / 2
        hw = width / 2
        polys.append(np.array([
            [x0 + nx * hw, y0 + ny * hw], [x1 + nx * hw, y1 + ny * hw],
            [x1 - nx * hw, y1 - ny * hw], [x0 - nx * hw, y0 - ny * hw]]))
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy) or 1.0
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    bx, by = x1 - ux * head_len, y1 - uy * head_len
    polys.append(np.array([[x1, y1], [bx + nx * head_w / 2, by + ny * head_w / 2],
                           [bx - nx * head_w / 2, by - ny * head_w / 2]]))
    return polys


def move_points(det: BoardDetection, move: chess.Move, flipped: bool, board: chess.Board | None = None):
    """Nuolen murtoviiva alkuperäisen kuvan koordinaateissa.

    Ratsun siirto piirretään L-muotoisena (kuten lichess). Lähtöpiste on
    ruudun keskellä, kärki hieman ennen kohderuudun keskustaa.
    """
    r0, c0 = square_to_grid(move.from_square, flipped)
    r1, c1 = square_to_grid(move.to_square, flipped)
    gpts = [(c0 + 0.5, r0 + 0.5)]
    is_knight = board is not None and board.piece_type_at(move.from_square) == chess.KNIGHT
    dr, dc = r1 - r0, c1 - c0
    if is_knight and {abs(dr), abs(dc)} == {1, 2}:
        # ensin pitkä suunta, sitten lyhyt
        if abs(dr) == 2:
            gpts.append((c0 + 0.5, r1 + 0.5))
        else:
            gpts.append((c1 + 0.5, r0 + 0.5))
    gpts.append((c1 + 0.5, r1 + 0.5))
    # lyhennetään kärkeä vähän ja aloitetaan hiukan keskeltä eteenpäin
    (ax, ay), (bx, by) = gpts[-2], gpts[-1]
    L = math.hypot(bx - ax, by - ay)
    gpts[-1] = (bx - (bx - ax) / L * 0.12, by - (by - ay) / L * 0.12)
    (ax, ay), (bx, by) = gpts[0], gpts[1]
    L = math.hypot(bx - ax, by - ay)
    gpts[0] = (ax + (bx - ax) / L * 0.18, ay + (by - ay) / L * 0.18)
    return [det.grid_to_image(x, y) for (x, y) in gpts]


def _draw_one(img: np.ndarray, pts, color, opacity: float, width: float, outline: bool) -> None:
    h, w = img.shape[:2]
    head_len = width * 2.2
    head_w = width * 2.6
    mask = np.zeros((h, w), np.uint8)
    shift = 4  # alipikselitarkkuus
    for poly in _arrow_polygons(pts, width, head_len, head_w):
        cv2.fillPoly(mask, [np.round(poly * (1 << shift)).astype(np.int32)], 255, cv2.LINE_AA, shift)
    if outline:
        k = max(3, int(round(width * 0.18)) * 2 + 1)
        ring = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        ring = cv2.GaussianBlur(ring, (3, 3), 0)
        a = (ring.astype(np.float32) / 255 * 0.55)[:, :, None]
        img[:] = (img.astype(np.float32) * (1 - a) + np.float32((25, 25, 25)) * a).astype(np.uint8)
    a = (mask.astype(np.float32) / 255 * opacity)[:, :, None]
    img[:] = (img.astype(np.float32) * (1 - a) + np.float32(color) * a).astype(np.uint8)


def draw_arrows(img_bgr: np.ndarray, det: BoardDetection, moves: list[chess.Move], flipped: bool,
                board: chess.Board | None = None) -> np.ndarray:
    """Piirtää nuolet: moves[0] = paras (vihreä), loput ohuempina ja läpikuultavina."""
    out = img_bgr.copy()
    if out.ndim == 2:
        out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
    elif out.shape[2] == 4:
        out = cv2.cvtColor(out, cv2.COLOR_BGRA2BGR)
    sq = det.square_size
    # Vaihtoehdot ensin, jotta paras jää päällimmäiseksi.
    for i in range(len(moves) - 1, 0, -1):
        color, op, wf = ALT_STYLES[(i - 1) % len(ALT_STYLES)]
        _draw_one(out, move_points(det, moves[i], flipped, board), color, op, max(2.0, wf * sq), False)
    if moves:
        color, op, wf = BEST_STYLE
        _draw_one(out, move_points(det, moves[0], flipped, board), color, op, max(3.0, wf * sq), True)
    return out


def draw_board_outline(img_bgr: np.ndarray, det: BoardDetection) -> np.ndarray:
    """Ohut kehys löydetyn laudan ympärille (näyttää mitä tunnistettiin)."""
    out = img_bgr.copy()
    pts = np.round(det.corners).astype(np.int32).reshape(-1, 1, 2)
    t = max(2, int(det.square_size * 0.04))
    cv2.polylines(out, [pts], True, (0, 200, 255), t, cv2.LINE_AA)
    return out
