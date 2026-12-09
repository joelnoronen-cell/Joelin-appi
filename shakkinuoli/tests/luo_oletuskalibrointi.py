"""Luo valmiin kalibroinnin templates/lichess_oletus python-chessin SVG-nappuloista.

python-chessin SVG-nappulat ovat samaa "cburnett"-settiä, joka on lichessin
oletus, joten tällä kalibroinnilla lichess-kuvakaappaukset toimivat heti.

Aja projektin juuresta:  python tests/luo_oletuskalibrointi.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import chess  # noqa: E402

import piece_recognition as pr  # noqa: E402
from board_detect import detect_board  # noqa: E402
from testikuvat import render_board  # noqa: E402

if __name__ == "__main__":
    img = render_board(chess.Board(), 512, "ruskea", coords="none")
    det = detect_board(img)
    prof, flipped = pr.calibrate(det, "lichess_oletus", flipped=False)
    prof.meta["created"] = "valmis oletus (lichess cburnett)"
    path = pr.save_profile(prof)
    rec = pr.recognize_with_profile(det, prof)
    ok = pr.build_board(rec.grid, False, chess.WHITE).board_fen() == chess.Board().board_fen()
    print(f"Tallennettu {len(prof.templates)} mallikuvaa kansioon {path}. Tarkistus: {'OK' if ok else 'VIRHE'}")
