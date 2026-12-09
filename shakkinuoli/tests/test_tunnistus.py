"""Automaattiset testit: laudan löytäminen, nappuloiden tunnistus (FEN),
kääntö, vuoron arvaus, linnoitusoikeudet ja nuolten osuminen ruutuihin.

Testikuvat generoidaan python-chessin SVG-renderöinnillä (cairosvg).

Aja projektin juuresta:
    pip install -r requirements-dev.txt
    python -m pytest tests -q
tai ilman pytestiä (tulostaa yhteenvedon):
    python tests/test_tunnistus.py 100
"""
from __future__ import annotations

import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import chess  # noqa: E402
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import arrows  # noqa: E402
import piece_recognition as pr  # noqa: E402
from board_detect import BoardNotFoundError, detect_board  # noqa: E402

try:
    import cairosvg  # noqa: F401,E402
except ImportError:
    if __name__ == "__main__":
        sys.exit("Testit tarvitsevat cairosvg:n: pip install -r requirements-dev.txt")
    pytest.skip("cairosvg puuttuu", allow_module_level=True)
from testikuvat import THEMES, degrade, embed_in_screenshot, random_position, render_board  # noqa: E402

_PROFILES: list[pr.Profile] | None = None


def profiles() -> list[pr.Profile]:
    """Kalibroi jokaisen väriteeman omasta aloitusasemakuvasta (kuten käyttäjä
    tekisi Kalibroi-napilla). Osa kalibroinneista tehdään käännetyltä laudalta."""
    global _PROFILES
    if _PROFILES is None:
        _PROFILES = []
        for i, theme in enumerate(THEMES):
            img = render_board(chess.Board(), 480, theme, flipped=(i % 2 == 1), coords="inside")
            prof, flipped = pr.calibrate(detect_board(img), theme)
            assert flipped == (i % 2 == 1), "kalibrointikuvan kääntö arvattiin väärin"
            _PROFILES.append(prof)
    return _PROFILES


def make_case(rng: random.Random):
    """Satunnainen testikuva + oikea vastaus."""
    board, last = random_position(rng)
    theme = rng.choice(list(THEMES))
    flipped = rng.random() < 0.5
    coords = rng.choice(["none", "margin", "inside"])
    size = rng.choice([320, 400, 480, 560, 640, 800])
    img = render_board(board, size, theme, flipped, last if rng.random() < 0.7 else None, coords)
    if rng.random() < 0.5:
        img, _ = embed_in_screenshot(img, rng, dark_ui=rng.random() < 0.5)
    img = degrade(img, rng, rng.choice([1, 1, 1.25, 0.8]), rng.choice([None, None, 85]))
    return img, board, flipped, last


def check_case(img, board, flipped) -> tuple[bool, bool, str]:
    det = detect_board(img)
    rec = pr.recognize(det, profiles())
    got = pr.build_board(rec.grid, flipped, board.turn)
    ok = got.board_fen() == board.board_fen()
    flip_ok = pr.guess_flipped(rec.grid) == flipped
    diff = ", ".join(f"{chess.square_name(s)}: {board.piece_at(s)}→{got.piece_at(s)}"
                     for s in chess.SQUARES if board.piece_at(s) != got.piece_at(s))
    return ok, flip_ok, diff


# ---------------------------------------------------------------------------
# pytest-testit
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(30))
def test_random_positions(seed):
    rng = random.Random(1000 + seed)
    img, board, flipped, _ = make_case(rng)
    ok, _flip_ok, diff = check_case(img, board, flipped)
    assert ok, f"FEN väärin: {diff}"


def test_flip_guess_mostly_right():
    rng = random.Random(7)
    right = 0
    n = 20
    for _ in range(n):
        board, _ = random_position(rng, plies=rng.randint(4, 30))
        flipped = rng.random() < 0.5
        right += pr.guess_flipped(pr.board_to_grid(board, flipped)) == flipped
    assert right >= n - 1


@pytest.mark.parametrize("theme", list(THEMES))
def test_start_position_every_theme(theme):
    for flipped in (False, True):
        img = render_board(chess.Board(), 512, theme, flipped, coords="inside")
        ok, flip_ok, diff = check_case(img, chess.Board(), flipped)
        assert ok, diff
        assert flip_ok


def test_turn_from_last_move_highlight():
    board = chess.Board()
    board.push_san("e4")
    img = render_board(board, 480, "vihrea", False, board.peek())
    rec = pr.recognize(detect_board(img), profiles())
    assert pr.guess_turn(rec.grid, False, rec.highlighted) == chess.BLACK
    board.push_san("c5")
    img = render_board(board, 480, "ruskea", True, board.peek())
    rec = pr.recognize(detect_board(img), profiles())
    assert pr.guess_turn(rec.grid, True, rec.highlighted) == chess.WHITE


def test_castling_inference():
    b = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w - - 0 1")
    grid = pr.board_to_grid(b, False)
    assert pr.build_board(grid, False, chess.WHITE).castling_xfen() == "KQkq"
    b = chess.Board("r3k1r1/8/8/8/8/8/8/R4K1R w - - 0 1")
    grid = pr.board_to_grid(b, True)
    assert pr.build_board(grid, True, chess.WHITE).castling_xfen() == "q"


def test_validate_messages():
    assert pr.validate(chess.Board()) == []
    assert pr.validate(chess.Board("8/8/8/8/8/8/8/4K3 w - - 0 1"))  # musta kuningas puuttuu
    # Musta on shakissa, mutta vuoro on valkealla => todennäköisesti vuoro väärin
    b = chess.Board("4k3/4R3/8/8/8/8/8/4K3 w - - 0 1")
    assert any("shakissa" in p for p in pr.validate(b))


def test_no_board():
    img = np.full((400, 600, 3), 200, np.uint8)
    cv2.putText(img, "ei lautaa", (50, 200), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 3)
    with pytest.raises(BoardNotFoundError):
        detect_board(img)


@pytest.mark.parametrize("flipped", [False, True])
def test_arrow_hits_right_squares(flipped):
    """Paras siirto e2–e4: nuolen pitää kulkea e2:n ja e4:n kautta oikeassa kuvassa."""
    rng = random.Random(3)
    board = chess.Board()
    img = render_board(board, 480, "ruskea", flipped, coords="inside")
    img, (ox, oy) = embed_in_screenshot(img, rng)
    det = detect_board(img)
    move = chess.Move.from_uci("e2e4")
    out = arrows.draw_arrows(img, det, [move], flipped, board)
    sq = 480 / 8

    def center(square):
        r, c = pr.square_to_grid(square, flipped)
        return int(ox + (c + 0.5) * sq), int(oy + (r + 0.5) * sq)

    def greenish(p):
        b, g, r = (int(v) for v in p)
        return g > 150 and g > r + 60 and g > b + 60

    # e3:n keskikohta on nuolen varrella
    x, y = center(chess.E3)
    assert greenish(out[y, x])
    # nuolen kärki on e4:ssä (vähän ennen keskustaa)
    x4, y4 = center(chess.E4)
    x3, y3 = center(chess.E3)
    px, py = int(x4 + (x3 - x4) * 0.35), int(y4 + (y3 - y4) * 0.35)
    assert greenish(out[py, px])
    # d4 ja e5 eivät ole vihreitä
    for s in (chess.D4, chess.E5, chess.E6):
        x, y = center(s)
        assert not greenish(out[y, x])


# ---------------------------------------------------------------------------
# Käsin ajettava yhteenveto
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import time
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    rng = random.Random(42)
    profiles()
    ok_n = flip_n = 0
    t0 = time.time()
    for i in range(n):
        img, board, flipped, _ = make_case(rng)
        try:
            ok, flip_ok, diff = check_case(img, board, flipped)
        except BoardNotFoundError as e:
            ok, flip_ok, diff = False, False, str(e)
        ok_n += ok
        flip_n += flip_ok
        if not ok:
            print(f"#{i}: VÄÄRIN  {diff}")
    dt = time.time() - t0
    print(f"FEN oikein {ok_n}/{n}, kääntö arvattu oikein {flip_n}/{n}, {dt / n:.2f} s/kuva")
