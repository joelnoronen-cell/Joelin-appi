"""Stockfish-analyysi python-chessin kautta + Stockfishin automaattinen lataus."""
from __future__ import annotations

import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass

import chess
import chess.engine

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STOCKFISH_DIR = os.path.join(APP_DIR, "stockfish")
IS_WINDOWS = sys.platform.startswith("win")

# Varalinkit, jos GitHubin API ei vastaa (tunnettu toimiva versio).
FALLBACK_VERSION = "sf_17.1"
_GH = "https://github.com/official-stockfish/Stockfish/releases"


class EngineNotFoundError(Exception):
    pass


# ---------------------------------------------------------------------------
# Stockfishin etsiminen
# ---------------------------------------------------------------------------

def _is_executable(path: str) -> bool:
    return os.path.isfile(path) and (IS_WINDOWS or os.access(path, os.X_OK))


def find_stockfish(configured: str | None = None) -> str | None:
    """Etsii Stockfishin: asetukset -> stockfish/-kansio -> PATH."""
    if configured and _is_executable(configured):
        return configured
    if os.path.isdir(STOCKFISH_DIR):
        found = []
        for root, _dirs, files in os.walk(STOCKFISH_DIR):
            for fn in files:
                low = fn.lower()
                if not low.startswith("stockfish"):
                    continue
                if IS_WINDOWS and not low.endswith(".exe"):
                    continue
                if not IS_WINDOWS and "." in low:
                    continue
                p = os.path.join(root, fn)
                if _is_executable(p):
                    found.append(p)
        if found:
            # Suositaan ladattua (merkitty tiedostoon) tai lyhintä polkua
            found.sort(key=len)
            return found[0]
    for name in ("stockfish", "stockfish.exe"):
        p = shutil.which(name)
        if p:
            return p
    for p in ("/usr/games/stockfish", "/usr/local/bin/stockfish", "/opt/homebrew/bin/stockfish"):
        if _is_executable(p):
            return p
    return None


# ---------------------------------------------------------------------------
# Lataus
# ---------------------------------------------------------------------------

def _asset_candidates() -> list[str]:
    """Paketin nimet parhaasta yleisimpään (AVX2 on nopea, x86-64 toimii kaikkialla)."""
    machine = platform.machine().lower()
    if IS_WINDOWS:
        if "arm" in machine or "aarch64" in machine:
            return ["windows-armv8", "windows-x86-64"]
        return ["windows-x86-64-avx2", "windows-x86-64-sse41-popcnt", "windows-x86-64"]
    if sys.platform == "darwin":
        return ["macos-m1-apple-silicon", "macos-x86-64"]
    if "aarch64" in machine or "arm" in machine:
        return ["android-armv8"]
    return ["ubuntu-x86-64-avx2", "ubuntu-x86-64-sse41-popcnt", "ubuntu-x86-64"]


def _http_get(url: str, progress=None, accept: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "shakkinuoli",
                                               **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        buf = io.BytesIO()
        done = 0
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            buf.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
        return buf.getvalue()


def _release_urls() -> list[tuple[str, str]]:
    """(nimi, url) -parit, uusimmasta julkaisusta jos mahdollista."""
    wanted = _asset_candidates()
    urls: list[tuple[str, str]] = []
    try:
        data = json.loads(_http_get("https://api.github.com/repos/official-stockfish/Stockfish/releases/latest",
                                    accept="application/vnd.github+json"))
        assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", [])}
        for w in wanted:
            for name, url in assets.items():
                stem = name.rsplit(".", 1)[0]
                if stem.startswith("stockfish") and stem.endswith(w) and name.endswith((".zip", ".tar")):
                    urls.append((name, url))
    except Exception:
        pass
    for w in wanted:
        ext = "zip" if IS_WINDOWS else "tar"
        name = f"stockfish-{w}.{ext}"
        urls.append((name, f"{_GH}/download/{FALLBACK_VERSION}/{name}"))
    return urls


def _extract_binary(data: bytes, name: str, dest_dir: str) -> str:
    os.makedirs(dest_dir, exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = [m for m in zf.namelist()
                       if os.path.basename(m).lower().startswith("stockfish") and m.lower().endswith(".exe")]
            if not members:
                raise RuntimeError("Paketista ei löytynyt stockfish-ohjelmaa.")
            m = min(members, key=len)
            target = os.path.join(dest_dir, os.path.basename(m))
            with zf.open(m) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    else:
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            members = [m for m in tf.getmembers()
                       if m.isfile() and os.path.basename(m.name).startswith("stockfish") and "." not in os.path.basename(m.name)]
            if not members:
                raise RuntimeError("Paketista ei löytynyt stockfish-ohjelmaa.")
            m = min(members, key=lambda x: len(x.name))
            target = os.path.join(dest_dir, os.path.basename(m.name))
            src = tf.extractfile(m)
            with open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
        os.chmod(target, os.stat(target).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return target


def _works(path: str) -> bool:
    """Toimiiko binääri tällä prosessorilla (AVX2-versio kaatuu vanhoilla)."""
    try:
        eng = chess.engine.SimpleEngine.popen_uci(path, timeout=15, **_popen_kwargs())
        try:
            eng.analyse(chess.Board(), chess.engine.Limit(depth=4))
        finally:
            eng.quit()
        return True
    except Exception:
        return False


def download_stockfish(progress=None, status=None) -> str:
    """Lataa Stockfishin kansioon stockfish/. Palauttaa exe-polun.

    progress(osuus 0..1), status(teksti) ovat valinnaisia takaisinkutsuja.
    """
    errors = []
    for name, url in _release_urls():
        try:
            if status:
                status(f"Ladataan {name} …")
            data = _http_get(url, progress)
            tmp_dir = os.path.join(STOCKFISH_DIR, "_lataus")
            if os.path.isdir(tmp_dir):
                shutil.rmtree(tmp_dir, ignore_errors=True)
            path = _extract_binary(data, name, tmp_dir)
            if status:
                status(f"Testataan {os.path.basename(path)} …")
            if not _works(path):
                errors.append(f"{name}: ei toimi tällä prosessorilla")
                shutil.rmtree(tmp_dir, ignore_errors=True)
                continue
            final = os.path.join(STOCKFISH_DIR, os.path.basename(path))
            if os.path.exists(final):
                os.remove(final)
            shutil.move(path, final)
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return final
        except Exception as e:  # verkkovirhe tms. -> seuraava vaihtoehto
            errors.append(f"{name}: {e}")
    raise EngineNotFoundError(
        "Stockfishin lataus epäonnistui:\n" + "\n".join(errors[:6]) +
        f"\n\nLataa se itse osoitteesta https://stockfishchess.org/download/ ja pura "
        f"stockfish-tiedosto (.exe) kansioon:\n{STOCKFISH_DIR}")


# ---------------------------------------------------------------------------
# Analyysi
# ---------------------------------------------------------------------------

def _popen_kwargs() -> dict:
    if IS_WINDOWS:
        # Estää mustan konsoli-ikkunan aukeamisen pythonw:llä ajettaessa
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


@dataclass
class Line:
    move: chess.Move
    san: str
    score: chess.engine.PovScore
    pv_san: list[str]
    depth: int

    def score_text(self) -> str:
        return format_score(self.score)


def format_score(score: chess.engine.PovScore) -> str:
    """Arvio valkean näkökulmasta: +1.20 / −0.35 / Matti 3 (valkea)."""
    w = score.white()
    if w.is_mate():
        m = w.mate()
        if m == 0:
            return "Matti"
        who = "valkea" if m > 0 else "musta"
        return f"Matti {abs(m)} ({who})"
    cp = w.score()
    return f"{cp / 100:+.2f}".replace("-", "−")


class Engine:
    """Pitää Stockfish-prosessin auki analyysien välillä."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._engine = chess.engine.SimpleEngine.popen_uci(path, timeout=20, **_popen_kwargs())
        opts = {}
        if "Threads" in self._engine.options:
            opts["Threads"] = max(1, (os.cpu_count() or 2) - 1)
        if "Hash" in self._engine.options:
            opts["Hash"] = 256
        try:
            self._engine.configure(opts)
        except Exception:
            pass

    @property
    def name(self) -> str:
        return self._engine.id.get("name", "Stockfish")

    def analyse(self, board: chess.Board, depth: int = 18, multipv: int = 3) -> list[Line]:
        with self._lock:
            infos = self._engine.analyse(board, chess.engine.Limit(depth=depth), multipv=multipv)
        if isinstance(infos, dict):
            infos = [infos]
        lines = []
        for info in infos:
            pv = info.get("pv")
            if not pv:
                continue
            b = board.copy()
            pv_san = []
            for mv in pv[:8]:
                if mv not in b.legal_moves:
                    break
                pv_san.append(b.san(mv))
                b.push(mv)
            lines.append(Line(pv[0], board.san(pv[0]), info["score"], pv_san, int(info.get("depth", depth))))
        return lines

    def close(self) -> None:
        try:
            self._engine.quit()
        except Exception:
            try:
                self._engine.close()
            except Exception:
                pass
