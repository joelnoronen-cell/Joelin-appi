"""Käyttöliittymä (CustomTkinter, tumma teema)."""
from __future__ import annotations

import io
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
import urllib.request
from tkinter import filedialog, messagebox

import chess
import customtkinter as ctk
import cv2
import numpy as np
from PIL import Image, ImageGrab, ImageTk

import arrows
import engine as eng
import piece_recognition as pr
from board_detect import BoardNotFoundError, detect_board

try:  # raahaa ja pudota -tuki (valinnainen)
    from tkinterdnd2 import DND_FILES, DND_TEXT, TkinterDnD
    HAS_DND = True
except Exception:  # pragma: no cover
    HAS_DND = False

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
DEFAULT_PROFILE = "lichess_oletus"

LIGHT_SQ = "#e9d4b0"
DARK_SQ = "#b08763"
UNSURE_COLOR = "#ff8c1a"
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff")


# ---------------------------------------------------------------------------
# Apufunktiot
# ---------------------------------------------------------------------------

def load_config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def read_image_file(path: str) -> np.ndarray:
    """Lukee kuvan (toimii myös ääkkösiä sisältävillä poluilla Windowsissa)."""
    data = np.fromfile(path, np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:  # esim. GIF/WebP joita OpenCV ei osaa -> Pillow
        img = pil_to_bgr(Image.open(path))
    return img


def pil_to_bgr(im: Image.Image) -> np.ndarray:
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)


def bgr_to_pil(img: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))


def grab_clipboard_image() -> np.ndarray | None:
    """Kuva leikepöydältä (kuvakaappaus tai kopioitu kuvatiedosto)."""
    try:
        data = ImageGrab.grabclipboard()
    except Exception:
        data = None
    if isinstance(data, Image.Image):
        return pil_to_bgr(data)
    if isinstance(data, list):
        for p in data:
            if isinstance(p, str) and p.lower().endswith(IMAGE_EXTS) and os.path.isfile(p):
                return read_image_file(p)
    return None


def copy_image_to_clipboard(img_bgr: np.ndarray) -> None:
    """Kopioi kuvan leikepöydälle (Windows: CF_DIB)."""
    pil = bgr_to_pil(img_bgr)
    if sys.platform.startswith("win"):
        _copy_windows(pil)
        return
    buf = io.BytesIO()
    pil.save(buf, "PNG")
    for cmd in (["wl-copy", "--type", "image/png"], ["xclip", "-selection", "clipboard", "-t", "image/png", "-i"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, input=buf.getvalue(), check=True)
            return
    raise RuntimeError("Kuvan kopiointi leikepöydälle ei ole tuettu tällä järjestelmällä.")


def _copy_windows(pil: Image.Image) -> None:
    import ctypes
    from ctypes import wintypes

    out = io.BytesIO()
    pil.convert("RGB").save(out, "BMP")
    data = out.getvalue()[14:]  # BITMAPFILEHEADER pois -> DIB

    CF_DIB = 8
    GMEM_MOVEABLE = 0x0002
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.restype = wintypes.BOOL

    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        raise RuntimeError("Muistin varaus epäonnistui.")
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    kernel32.GlobalUnlock(h)
    for _ in range(20):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        kernel32.GlobalFree(h)
        raise RuntimeError("Leikepöytä on toisen ohjelman käytössä.")
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_DIB, h):
            kernel32.GlobalFree(h)
            raise RuntimeError("Leikepöydälle kopiointi epäonnistui.")
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------------------
# Pääikkuna
# ---------------------------------------------------------------------------

_Bases = (ctk.CTk, TkinterDnD.DnDWrapper) if HAS_DND else (ctk.CTk,)


class App(*_Bases):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")
        super().__init__()
        self.dnd_ok = False
        if HAS_DND:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.dnd_ok = True
            except Exception:
                self.dnd_ok = False

        self.title("Shakkinuoli – paras siirto kuvasta")
        self.geometry("1360x860")
        self.minsize(1050, 700)

        self.cfg = load_config()
        self._ui_queue: queue.Queue = queue.Queue()
        self._busy = False

        # Tila
        self.image_bgr: np.ndarray | None = None
        self.display_bgr: np.ndarray | None = None
        self.result_bgr: np.ndarray | None = None
        self.det = None
        self.grid: list[list[str | None]] = [[None] * 8 for _ in range(8)]
        self.unsure = [[False] * 8 for _ in range(8)]
        self.lines: list[eng.Line] = []
        self.engine: eng.Engine | None = None
        self._icons: dict[tuple[str, int], ImageTk.PhotoImage] = {}
        self._photo = None

        self.flipped_var = tk.BooleanVar(value=False)
        self.turn_var = tk.StringVar(value="Valkea")
        self.depth_var = tk.IntVar(value=int(self.cfg.get("depth", 18)))

        self._build_ui()
        self._bind_keys()
        self.after(50, self._process_ui_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._redraw_mini_board()
        self._update_fen()
        self.after(200, self._first_run_hint)

    # ------------------------------------------------------------------ UI
    def _scale(self) -> float:
        try:
            return float(ctk.ScalingTracker.get_window_scaling(self))
        except Exception:
            return 1.0

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Työkalurivi
        bar = ctk.CTkFrame(self, corner_radius=0)
        bar.grid(row=0, column=0, sticky="ew")
        b = dict(height=34)
        ctk.CTkButton(bar, text="Avaa kuva…", command=self.open_file, **b).pack(side="left", padx=(10, 4), pady=8)
        ctk.CTkButton(bar, text="Liitä (Ctrl+V)", command=self.paste_image, **b).pack(side="left", padx=4)
        ctk.CTkButton(bar, text="Kalibroi…", command=self.open_calibration, fg_color="#5a5a5a",
                      hover_color="#6c6c6c", **b).pack(side="left", padx=4)
        self.copy_btn = ctk.CTkButton(bar, text="Kopioi kuva leikepöydälle", command=self.copy_result,
                                      state="disabled", **b)
        self.copy_btn.pack(side="right", padx=(4, 10))
        self.save_btn = ctk.CTkButton(bar, text="Tallenna kuva…", command=self.save_result, state="disabled", **b)
        self.save_btn.pack(side="right", padx=4)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=10, pady=(8, 0))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # Kuva-alue
        img_frame = ctk.CTkFrame(body)
        img_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.canvas = tk.Canvas(img_frame, bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=6, pady=6)
        self.canvas.bind("<Configure>", lambda e: self._schedule_render())
        if self.dnd_ok:
            for w in (self.canvas, img_frame):
                w.drop_target_register(DND_FILES, DND_TEXT)
                w.dnd_bind("<<Drop>>", self._on_drop)

        # Sivupaneeli
        side = ctk.CTkScrollableFrame(body, width=int(380), corner_radius=8)
        side.grid(row=0, column=1, rowspan=3, sticky="ns")
        self.side = side

        ctk.CTkLabel(side, text="Tunnistettu asema", font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w", pady=(4, 2))
        ctk.CTkLabel(side, text="Klikkaa ruutua korjataksesi nappulan.\nOranssi reunus = epävarma tunnistus.",
                     justify="left", text_color="#aaaaaa").pack(anchor="w")

        sc = self._scale()
        self.msq = int(round(40 * sc))
        self.mmargin = int(round(18 * sc))
        size = 8 * self.msq + self.mmargin
        self.mini = tk.Canvas(side, width=size, height=size, bg="#2b2b2b", highlightthickness=0)
        self.mini.pack(pady=8)
        self.mini.bind("<Button-1>", self._on_mini_click)
        self.mini.bind("<Button-3>", self._on_mini_right_click)

        row = ctk.CTkFrame(side, fg_color="transparent")
        row.pack(fill="x", pady=(2, 4))
        ctk.CTkLabel(row, text="Vuorossa:").pack(side="left")
        self.turn_btn = ctk.CTkSegmentedButton(row, values=["Valkea", "Musta"], variable=self.turn_var,
                                               command=lambda v: self._position_changed())
        self.turn_btn.pack(side="left", padx=8)

        self.flip_cb = ctk.CTkCheckBox(side, text="Lauta käännetty (musta alhaalla)", variable=self.flipped_var,
                                       command=self._position_changed)
        self.flip_cb.pack(anchor="w", pady=4)

        self.castle_label = ctk.CTkLabel(side, text="Linnoitusoikeudet: –", text_color="#aaaaaa")
        self.castle_label.pack(anchor="w")

        fen_row = ctk.CTkFrame(side, fg_color="transparent")
        fen_row.pack(fill="x", pady=(4, 2))
        self.fen_entry = ctk.CTkEntry(fen_row, font=ctk.CTkFont(family="Consolas", size=11))
        self.fen_entry.pack(side="left", fill="x", expand=True)
        self.fen_entry.bind("<Return>", lambda e: self._apply_fen())
        ctk.CTkButton(fen_row, text="Kopioi", width=60, command=self._copy_fen).pack(side="left", padx=(6, 0))
        ctk.CTkLabel(side, text="FEN-kenttää voi myös muokata (Enter).", text_color="#888888",
                     font=ctk.CTkFont(size=11), height=16).pack(anchor="w")

        self.warn_label = ctk.CTkLabel(side, text="", text_color="#ff6b6b", justify="left", wraplength=380)
        self.warn_label.pack(anchor="w", pady=(4, 0))

        drow = ctk.CTkFrame(side, fg_color="transparent")
        drow.pack(fill="x", pady=(8, 0))
        self.depth_label = ctk.CTkLabel(drow, text=f"Syvyys: {self.depth_var.get()}")
        self.depth_label.pack(side="left")
        self.depth_slider = ctk.CTkSlider(side, from_=6, to=30, number_of_steps=24, variable=self.depth_var,
                                          command=self._on_depth)
        self.depth_slider.pack(fill="x", pady=(2, 8))

        self.analyse_btn = ctk.CTkButton(side, text="Analysoi (F5)", height=42,
                                         font=ctk.CTkFont(size=15, weight="bold"), command=self.analyse,
                                         state="disabled")
        self.analyse_btn.pack(fill="x", pady=(4, 10))

        # Tulokset kuvan alla: paras siirto + 2 vaihtoehtoa vierekkäin
        res = ctk.CTkFrame(body, fg_color="transparent")
        res.grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=(8, 0))
        self.result_rows = []
        colors = [arrows.BEST_HEX] + arrows.ALT_HEX
        for i in range(3):
            res.grid_columnconfigure(i, weight=3 if i == 0 else 2, uniform="res")
            fr = ctk.CTkFrame(res, fg_color="#333333", corner_radius=8)
            fr.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
            dot = ctk.CTkLabel(fr, text="", width=8, height=46, fg_color=colors[i], corner_radius=3)
            dot.pack(side="left", padx=(8, 10), pady=8)
            txt = ctk.CTkFrame(fr, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True, pady=4)
            title = "Paras siirto" if i == 0 else f"Vaihtoehto {i}"
            ctk.CTkLabel(txt, text=title, anchor="w", text_color="#9a9a9a", height=16,
                         font=ctk.CTkFont(size=11)).pack(anchor="w")
            main = ctk.CTkLabel(txt, text="–", anchor="w", height=24,
                                font=ctk.CTkFont(size=17 if i == 0 else 14, weight="bold"))
            main.pack(anchor="w")
            pv = ctk.CTkLabel(txt, text="", anchor="w", text_color="#9a9a9a", font=ctk.CTkFont(size=11),
                              justify="left", height=16)
            pv.pack(anchor="w")
            self.result_rows.append((fr, main, pv))
        ctk.CTkLabel(body, text="Arviot valkean näkökulmasta (+ = valkea paremmin, − = musta paremmin).",
                     text_color="#888888", font=ctk.CTkFont(size=11), height=18).grid(
            row=2, column=0, sticky="w", pady=(2, 0))

        # Tilarivi
        status = ctk.CTkFrame(self, corner_radius=0, height=30)
        status.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.status_label = ctk.CTkLabel(status, text="Valmis.", anchor="w")
        self.status_label.pack(side="left", padx=10, fill="x", expand=True)
        self.progress = ctk.CTkProgressBar(status, width=180)
        self.progress.set(0)

    def _bind_keys(self):
        self.bind_all("<Control-v>", self._on_ctrl_v)
        self.bind_all("<Control-V>", self._on_ctrl_v)
        self.bind_all("<Control-o>", lambda e: self.open_file())
        self.bind_all("<Control-s>", lambda e: self.save_result())
        self.bind_all("<Control-Shift-C>", lambda e: self.copy_result())
        self.bind_all("<F5>", lambda e: self.analyse())

    def _first_run_hint(self):
        if not pr.list_profiles():
            self.set_status("Kalibrointeja ei löytynyt – paina 'Kalibroi…' ja anna kuva aloitusasemasta.")
        else:
            drop = "raahaa kuva ikkunaan, " if self.dnd_ok else ""
            self.set_status(f"Avaa kuva: {drop}liitä Ctrl+V:llä tai valitse tiedosto.")
        self._render_image()

    # ------------------------------------------------------------ apurit
    def set_status(self, text: str, progress: float | None = None):
        self.status_label.configure(text=text)
        if progress is None:
            self.progress.pack_forget()
        else:
            if not self.progress.winfo_ismapped():
                self.progress.pack(side="right", padx=10)
            self.progress.set(max(0.0, min(1.0, progress)))

    def ui(self, fn, *args):
        """Ajaa funktion pääsäikeessä (turvallinen kutsua taustasäikeestä)."""
        self._ui_queue.put((fn, args))

    def _process_ui_queue(self):
        try:
            while True:
                fn, args = self._ui_queue.get_nowait()
                try:
                    fn(*args)
                except Exception:
                    self.report_callback_exception(*sys.exc_info())
        except queue.Empty:
            pass
        self.after(40, self._process_ui_queue)

    def run_bg(self, work, done, fail=None):
        def worker():
            try:
                res = work()
            except Exception as e:  # noqa: BLE001
                tb = traceback.format_exc()
                self.ui(fail or self._bg_error, e, tb)
                return
            self.ui(done, res)
        threading.Thread(target=worker, daemon=True).start()

    def _bg_error(self, e, tb):
        self._set_busy(False)
        self.set_status(f"Virhe: {e}")
        messagebox.showerror("Virhe", f"{e}\n\n{tb[-1500:]}")

    def report_callback_exception(self, exc, val, tb):  # Tk-virheet näkyviin
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            with open(os.path.join(APP_DIR, "virheloki.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        except Exception:
            pass
        messagebox.showerror("Odottamaton virhe", text[-2000:])

    def _set_busy(self, busy: bool):
        self._busy = busy
        self._update_analyse_state()

    def _update_analyse_state(self):
        try:
            occupied = bool(self.current_board().occupied)
        except Exception:
            occupied = False
        self.analyse_btn.configure(state="normal" if occupied and not self._busy else "disabled")

    # ------------------------------------------------------------ kuvan syöttö
    def _on_ctrl_v(self, event):
        if isinstance(event.widget, (tk.Entry, tk.Text)):
            return None  # normaali tekstin liittäminen kenttään
        self.paste_image()
        return "break"

    def paste_image(self):
        img = grab_clipboard_image()
        if img is None:
            messagebox.showinfo("Leikepöytä", "Leikepöydällä ei ole kuvaa.\n\nOta kuvakaappaus "
                                "(esim. Win+Shift+S) ja paina sitten Ctrl+V.")
            return
        self.load_image(img, "leikepöydältä")

    def open_file(self):
        path = filedialog.askopenfilename(
            title="Valitse shakkilaudan kuva",
            filetypes=[("Kuvat", "*.png *.jpg *.jpeg *.bmp *.webp *.gif *.tif *.tiff"), ("Kaikki", "*.*")])
        if path:
            self._load_path(path)

    def _load_path(self, path: str):
        try:
            if path.lower().startswith(("http://", "https://")):
                req = urllib.request.Request(path, headers={"User-Agent": "Mozilla/5.0"})
                data = urllib.request.urlopen(req, timeout=20).read()
                img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    img = pil_to_bgr(Image.open(io.BytesIO(data)))
            else:
                img = read_image_file(path)
        except Exception as e:
            messagebox.showerror("Kuvan avaus", f"Kuvaa ei voitu avata:\n{path}\n\n{e}")
            return
        self.load_image(img, os.path.basename(path))

    def _on_drop(self, event):
        items = self.tk.splitlist(event.data)
        for it in items:
            it = it.strip()
            if it.lower().startswith(("http://", "https://")) or os.path.isfile(it):
                self._load_path(it)
                return
        messagebox.showinfo("Raahaus", "Pudotettu kohde ei ole kuvatiedosto.")

    def load_image(self, img: np.ndarray, source: str):
        if self._busy:
            self.set_status("Odota hetki – edellinen työ on vielä kesken.")
            return
        self.image_bgr = img
        self.result_bgr = None
        self.det = None
        self.lines = []
        self.display_bgr = img
        self._clear_results()
        self._render_image()
        self._set_busy(True)
        self.set_status(f"Etsitään lautaa ({source}) …", 0.1)

        def work():
            det = detect_board(img)
            rec = None
            err = None
            try:
                rec = pr.recognize(det)
            except pr.CalibrationError as e:
                err = str(e)
            return det, rec, err

        def fail(e, tb):
            self._set_busy(False)
            self.det = None
            if isinstance(e, BoardNotFoundError):
                self.set_status(str(e))
                messagebox.showwarning("Lautaa ei löytynyt", str(e))
            else:
                self._bg_error(e, tb)

        self.run_bg(work, self._on_recognized, fail)

    def _on_recognized(self, res):
        det, rec, err = res
        self.det = det
        self.display_bgr = arrows.draw_board_outline(self.image_bgr, det)
        self._set_busy(False)
        if rec is None:
            self.grid = [[None] * 8 for _ in range(8)]
            self.unsure = [[False] * 8 for _ in range(8)]
            self.set_status(err or "Tunnistus epäonnistui.")
            messagebox.showinfo("Kalibrointi puuttuu", err)
        else:
            self.grid = rec.grid
            self.unsure = rec.unsure
            flipped = pr.guess_flipped(rec.grid)
            self.flipped_var.set(flipped)
            turn = pr.guess_turn(rec.grid, flipped, rec.highlighted)
            n_unsure = sum(map(sum, rec.unsure))
            msg = f"Lauta löytyi (kalibrointi: {rec.profile})."
            if turn is None:
                msg += " Vuoroa ei voitu päätellä – tarkista 'Vuorossa'."
            else:
                self.turn_var.set("Valkea" if turn == chess.WHITE else "Musta")
                msg += f" Arvattu vuoro: {'valkea' if turn == chess.WHITE else 'musta'}."
            if n_unsure:
                msg += f" {n_unsure} epävarmaa ruutua – tarkista oranssit."
            msg += " Tarkista asema ja paina Analysoi."
            self.set_status(msg)
        self._render_image()
        self._position_changed(clear=False)

    # ------------------------------------------------------------ kuvan näyttö
    def _schedule_render(self):
        if getattr(self, "_render_job", None):
            self.after_cancel(self._render_job)
        self._render_job = self.after(60, self._render_image)

    def _render_image(self):
        self._render_job = None
        c = self.canvas
        c.delete("all")
        cw, ch = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        img = self.result_bgr if self.result_bgr is not None else self.display_bgr
        if img is None:
            msg = ("Raahaa shakkilaudan kuva tähän,\nliitä kuvakaappaus Ctrl+V:llä\ntai valitse 'Avaa kuva…'"
                   if self.dnd_ok else
                   "Liitä kuvakaappaus Ctrl+V:llä\ntai valitse 'Avaa kuva…'")
            c.create_text(cw / 2, ch / 2, text=msg, fill="#8a8a8a", font=("Segoe UI", 16), justify="center")
            c.create_rectangle(20, 20, cw - 20, ch - 20, outline="#444444", dash=(6, 4), width=2)
            return
        h, w = img.shape[:2]
        s = min(cw / w, ch / h)
        nw, nh = max(1, int(w * s)), max(1, int(h * s))
        pil = bgr_to_pil(img).resize((nw, nh), Image.LANCZOS if s < 1 else Image.BICUBIC)
        self._photo = ImageTk.PhotoImage(pil)
        c.create_image(cw / 2, ch / 2, image=self._photo, anchor="center")

    # ------------------------------------------------------------ 2D-lauta
    def _icon(self, sym: str, size: int):
        key = (sym, size)
        if key not in self._icons:
            arr = None
            if not hasattr(self, "_icon_set"):
                try:
                    self._icon_set = pr.load_profile(DEFAULT_PROFILE).by_symbol()
                except Exception:
                    self._icon_set = {}
            ts = self._icon_set.get(sym)
            if ts:
                arr = cv2.resize(ts[0].to_rgba(), (size, size), interpolation=cv2.INTER_AREA)
            if arr is None:
                arr = pr.piece_icon(sym, size)
            if arr is None:
                self._icons[key] = None
            else:
                rgba = cv2.cvtColor(arr, cv2.COLOR_BGRA2RGBA)
                self._icons[key] = ImageTk.PhotoImage(Image.fromarray(rgba))
        return self._icons[key]

    def _redraw_mini_board(self):
        c = self.mini
        c.delete("all")
        q, m = self.msq, self.mmargin
        flipped = self.flipped_var.get()
        files = "abcdefgh"
        for r in range(8):
            for col in range(8):
                x0, y0 = m + col * q, r * q
                color = LIGHT_SQ if (r + col) % 2 == 0 else DARK_SQ
                c.create_rectangle(x0, y0, x0 + q, y0 + q, fill=color, outline="")
                sym = self.grid[r][col]
                if sym:
                    icon = self._icon(sym, int(q * 0.92))
                    if icon is not None:
                        c.create_image(x0 + q / 2, y0 + q / 2, image=icon)
                    else:
                        c.create_text(x0 + q / 2, y0 + q / 2, text=sym, font=("Segoe UI", int(q * 0.45), "bold"),
                                      fill="white" if sym.isupper() else "black")
                if self.unsure[r][col]:
                    c.create_rectangle(x0 + 2, y0 + 2, x0 + q - 2, y0 + q - 2, outline=UNSURE_COLOR, width=3)
        fnt = ("Segoe UI", max(8, int(q * 0.24)))
        for i in range(8):
            rank = str(i + 1) if flipped else str(8 - i)
            f = files[7 - i] if flipped else files[i]
            c.create_text(m / 2, i * q + q / 2, text=rank, fill="#bbbbbb", font=fnt)
            c.create_text(m + i * q + q / 2, 8 * q + m / 2, text=f, fill="#bbbbbb", font=fnt)
        # Analyysin nuolet myös pienelle laudalle
        if self.lines:
            colors = [arrows.BEST_HEX] + arrows.ALT_HEX
            for i in range(len(self.lines) - 1, -1, -1):
                mv = self.lines[i].move
                r0, c0 = pr.square_to_grid(mv.from_square, flipped)
                r1, c1 = pr.square_to_grid(mv.to_square, flipped)
                c.create_line(m + c0 * q + q / 2, r0 * q + q / 2, m + c1 * q + q / 2, r1 * q + q / 2,
                              fill=colors[i], width=max(2, int(q * (0.16 if i == 0 else 0.09))),
                              arrow=tk.LAST, arrowshape=(q * 0.4, q * 0.45, q * 0.2), capstyle="round")

    def _mini_cell(self, event) -> tuple[int, int] | None:
        col = int((event.x - self.mmargin) // self.msq)
        row = int(event.y // self.msq)
        if 0 <= row < 8 and 0 <= col < 8:
            return row, col
        return None

    def _on_mini_click(self, event):
        cell = self._mini_cell(event)
        if cell is None:
            return
        r, c = cell
        menu = tk.Menu(self, tearoff=0, bg="#2b2b2b", fg="white", activebackground="#1f6aa5",
                       font=("Segoe UI", 11))
        sq = chess.square_name(pr.grid_to_square(r, c, self.flipped_var.get()))
        menu.add_command(label=f"Ruutu {sq}", state="disabled")
        menu.add_separator()
        menu.add_command(label="Tyhjä ruutu", command=lambda: self._set_square(r, c, None))
        for sym in pr.PIECE_SYMBOLS:
            icon = self._icon(sym, 22)
            kw = {"image": icon, "compound": "left"} if icon is not None else {}
            menu.add_command(label="  " + pr.SYMBOL_NAMES[sym], command=lambda s=sym: self._set_square(r, c, s), **kw)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _on_mini_right_click(self, event):
        cell = self._mini_cell(event)
        if cell:
            self._set_square(*cell, None)

    def _set_square(self, r: int, c: int, sym: str | None):
        self.grid[r][c] = sym
        self.unsure[r][c] = False
        self._position_changed()

    # ------------------------------------------------------------ asema / FEN
    def current_board(self) -> chess.Board:
        turn = chess.WHITE if self.turn_var.get() == "Valkea" else chess.BLACK
        return pr.build_board(self.grid, self.flipped_var.get(), turn)

    def _position_changed(self, clear: bool = True):
        if clear:
            if self.lines:
                self.set_status("Asema muuttui – paina Analysoi uudelleen.")
            self.lines = []
            self.result_bgr = None
            self._clear_results()
            self._render_image()
        self._redraw_mini_board()
        self._update_fen()

    def _update_fen(self):
        board = self.current_board()
        self.fen_entry.delete(0, "end")
        self.fen_entry.insert(0, board.fen())
        cf = board.castling_xfen()
        self.castle_label.configure(text=f"Linnoitusoikeudet: {cf if cf != '-' else 'ei'}  (päätelty kuninkaista ja torneista)")
        problems = pr.validate(board) if board.occupied else []
        self.warn_label.configure(text="\n".join("⚠ " + p for p in problems))
        self._update_analyse_state()

    def _apply_fen(self):
        text = self.fen_entry.get().strip()
        try:
            board = chess.Board(text) if len(text.split()) > 1 else chess.Board(text + " w - - 0 1")
        except ValueError as e:
            messagebox.showerror("FEN", f"Virheellinen FEN:\n{e}")
            return
        self.grid = pr.board_to_grid(board, self.flipped_var.get())
        self.unsure = [[False] * 8 for _ in range(8)]
        self.turn_var.set("Valkea" if board.turn == chess.WHITE else "Musta")
        self._position_changed()

    def _copy_fen(self):
        self.clipboard_clear()
        self.clipboard_append(self.fen_entry.get())
        self.set_status("FEN kopioitu leikepöydälle.")

    # ------------------------------------------------------------ analyysi
    def _on_depth(self, value):
        d = int(round(float(value)))
        self.depth_label.configure(text=f"Syvyys: {d}")
        self.cfg["depth"] = d
        save_config(self.cfg)

    def _clear_results(self):
        for _fr, main, pv in self.result_rows:
            main.configure(text="–")
            pv.configure(text="")
        self.save_btn.configure(state="disabled")
        self.copy_btn.configure(state="disabled")

    def analyse(self):
        if self._busy:
            return
        board = self.current_board()
        if not board.occupied:
            return
        problems = pr.validate(board)
        if problems:
            messagebox.showwarning("Asema ei kelpaa", "Korjaa asema ennen analyysiä:\n\n" + "\n".join(problems))
            return
        if board.is_checkmate():
            messagebox.showinfo("Matti", "Asema on jo matti – siirtoja ei ole.")
            return
        if board.is_stalemate():
            messagebox.showinfo("Patti", "Asema on patti – laillisia siirtoja ei ole.")
            return
        if self.engine is None:
            path = eng.find_stockfish(self.cfg.get("stockfish_path"))
            if path is None:
                self._ask_download(lambda: self.analyse())
                return
            self._start_engine(path, then=self.analyse)
            return
        depth = int(self.depth_var.get())
        self._set_busy(True)
        self.set_status(f"Analysoidaan syvyyteen {depth} …", 0.5)
        self.run_bg(lambda: self.engine.analyse(board, depth, 3), lambda lines: self._on_analysis(board, lines),
                    self._engine_failed)

    def _engine_failed(self, e, tb):
        try:
            if self.engine:
                self.engine.close()
        except Exception:
            pass
        self.engine = None
        self._bg_error(e, tb)

    def _start_engine(self, path: str, then=None):
        self._set_busy(True)
        self.set_status("Käynnistetään Stockfish …", 0.2)

        def done(e):
            self.engine = e
            self.cfg["stockfish_path"] = path
            save_config(self.cfg)
            self._set_busy(False)
            self.set_status(f"{e.name} valmiina.")
            if then:
                then()

        self.run_bg(lambda: eng.Engine(path), done)

    def _ask_download(self, then):
        ok = messagebox.askyesno(
            "Stockfish puuttuu",
            "Stockfish-shakkimoottoria ei löytynyt.\n\nLadataanko se nyt automaattisesti "
            "(n. 50–80 Mt, github.com/official-stockfish)?\n\n"
            f"Voit myös ladata sen itse osoitteesta stockfishchess.org ja laittaa .exe-tiedoston kansioon:\n"
            f"{eng.STOCKFISH_DIR}")
        if not ok:
            os.makedirs(eng.STOCKFISH_DIR, exist_ok=True)
            self.set_status(f"Laita stockfish.exe kansioon {eng.STOCKFISH_DIR} ja paina Analysoi uudelleen.")
            return
        self._set_busy(True)
        os.makedirs(eng.STOCKFISH_DIR, exist_ok=True)

        def work():
            return eng.download_stockfish(
                progress=lambda f: self.ui(self.set_status, "Ladataan Stockfishia …", f),
                status=lambda t: self.ui(self.set_status, t, 0.0))

        def done(path):
            self._set_busy(False)
            self.set_status(f"Stockfish ladattu: {path}")
            self._start_engine(path, then=then)

        def fail(e, tb):
            self._set_busy(False)
            self.set_status("Stockfishin lataus epäonnistui.")
            messagebox.showerror("Lataus epäonnistui", str(e))

        self.run_bg(work, done, fail)

    def _on_analysis(self, board: chess.Board, lines: list[eng.Line]):
        self._set_busy(False)
        self.lines = lines
        for i, (_fr, main, pv) in enumerate(self.result_rows):
            if i < len(lines):
                ln = lines[i]
                frm = chess.square_name(ln.move.from_square)
                to = chess.square_name(ln.move.to_square)
                main.configure(text=f"{ln.san}  ({frm}→{to})   {ln.score_text()}")
                pv.configure(text="Jatko: " + " ".join(ln.pv_san[:6 if i == 0 else 4]))
            else:
                main.configure(text="–")
                pv.configure(text="")
        if self.det is not None and self.image_bgr is not None and lines:
            self.result_bgr = arrows.draw_arrows(self.image_bgr, self.det, [ln.move for ln in lines],
                                                 self.flipped_var.get(), board)
            self.save_btn.configure(state="normal")
            self.copy_btn.configure(state="normal")
        self._render_image()
        self._redraw_mini_board()
        if lines:
            self.set_status(f"Paras siirto: {lines[0].san} ({lines[0].score_text()}), syvyys {lines[0].depth}.")
        else:
            self.set_status("Moottori ei palauttanut siirtoja.")

    # ------------------------------------------------------------ tallennus
    def save_result(self):
        if self.result_bgr is None:
            return
        path = filedialog.asksaveasfilename(title="Tallenna kuva", defaultextension=".png",
                                            initialfile="paras_siirto.png",
                                            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg")])
        if not path:
            return
        ext = os.path.splitext(path)[1].lower() or ".png"
        ok, buf = cv2.imencode(ext if ext in (".png", ".jpg", ".jpeg", ".bmp") else ".png", self.result_bgr)
        if ok:
            buf.tofile(path)
            self.set_status(f"Tallennettu: {path}")
        else:
            messagebox.showerror("Tallennus", "Kuvan tallennus epäonnistui.")

    def copy_result(self):
        if self.result_bgr is None:
            return
        try:
            copy_image_to_clipboard(self.result_bgr)
            self.set_status("Kuva kopioitu leikepöydälle.")
        except Exception as e:
            messagebox.showerror("Kopiointi", str(e))

    # ------------------------------------------------------------ kalibrointi
    def open_calibration(self):
        CalibrationDialog(self)

    def calibration_done(self):
        self._icons.clear()
        self.__dict__.pop("_icon_set", None)
        if self.image_bgr is not None:
            self.load_image(self.image_bgr, "uudelleentunnistus")
        else:
            self._redraw_mini_board()

    def _on_close(self):
        if self.engine:
            self.engine.close()
        self.destroy()


# ---------------------------------------------------------------------------
# Kalibrointi-ikkuna
# ---------------------------------------------------------------------------

class CalibrationDialog(ctk.CTkToplevel):
    def __init__(self, app: App):
        super().__init__(app)
        self.app = app
        self.title("Kalibrointi")
        self.geometry("560x560")
        self.transient(app)
        self.after(100, self.lift)

        ctk.CTkLabel(self, text="Kalibrointi", font=ctk.CTkFont(size=18, weight="bold")).pack(anchor="w", padx=16, pady=(14, 4))
        ctk.CTkLabel(self, justify="left", wraplength=520, text=(
            "Anna kuva ALOITUSASEMASTA samalta sivustolta ja samalla lauta- ja nappulateemalla, "
            "jota käytät (esim. chess.com tai lichess). Ohjelma tallentaa jokaisen nappulan mallikuvan "
            "sekä vaalealta että tummalta ruudulta.\n\n"
            "Vinkki: aloita uusi peli tai analyysilauta, ota kuvakaappaus (Win+Shift+S) ilman "
            "siirtokorostuksia ja valitse 'Liitä leikepöydältä'.")).pack(anchor="w", padx=16)

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(12, 4))
        ctk.CTkLabel(row, text="Kalibroinnin nimi:").pack(side="left")
        self.name_entry = ctk.CTkEntry(row, width=220)
        self.name_entry.insert(0, self._suggest_name())
        self.name_entry.pack(side="left", padx=8)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=8)
        ctk.CTkButton(btns, text="Liitä leikepöydältä", command=self.from_clipboard).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btns, text="Valitse tiedosto…", command=self.from_file).pack(side="left", padx=6)
        self.cur_btn = ctk.CTkButton(btns, text="Nykyinen kuva", command=self.from_current,
                                     state="normal" if app.image_bgr is not None else "disabled")
        self.cur_btn.pack(side="left", padx=6)

        self.info = ctk.CTkLabel(self, text="", justify="left", wraplength=520)
        self.info.pack(anchor="w", padx=16, pady=4)

        ctk.CTkLabel(self, text="Tallennetut kalibroinnit (tunnistus valitsee parhaiten sopivan):",
                     font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=16, pady=(10, 2))
        self.list_frame = ctk.CTkScrollableFrame(self, height=170)
        self.list_frame.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self._refresh_list()

    def _suggest_name(self) -> str:
        existing = set(pr.list_profiles())
        for n in ["chesscom", "oma", "oma2", "oma3", "oma4"]:
            if n not in existing:
                return n
        return f"oma_{int(time.time())}"

    def _refresh_list(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        names = pr.list_profiles()
        if not names:
            ctk.CTkLabel(self.list_frame, text="(ei kalibrointeja)", text_color="#888888").pack(anchor="w")
        for n in names:
            fr = ctk.CTkFrame(self.list_frame, fg_color="transparent")
            fr.pack(fill="x", pady=2)
            try:
                created = pr.load_profile(n).meta.get("created", "")
            except Exception:
                created = "?"
            ctk.CTkLabel(fr, text=f"{n}   {created}").pack(side="left")
            ctk.CTkButton(fr, text="Poista", width=70, fg_color="#8a3030", hover_color="#a33",
                          command=lambda name=n: self._delete(name)).pack(side="right")

    def _delete(self, name: str):
        if messagebox.askyesno("Poista", f"Poistetaanko kalibrointi '{name}'?", parent=self):
            pr.delete_profile(name)
            self._refresh_list()
            self.app._icons.clear()
            self.app.__dict__.pop("_icon_set", None)

    def from_clipboard(self):
        img = grab_clipboard_image()
        if img is None:
            messagebox.showinfo("Leikepöytä", "Leikepöydällä ei ole kuvaa.", parent=self)
            return
        self._calibrate(img)

    def from_file(self):
        path = filedialog.askopenfilename(parent=self, title="Kuva aloitusasemasta",
                                          filetypes=[("Kuvat", "*.png *.jpg *.jpeg *.bmp *.webp"), ("Kaikki", "*.*")])
        if path:
            self._calibrate(read_image_file(path))

    def from_current(self):
        if self.app.image_bgr is not None:
            self._calibrate(self.app.image_bgr)

    def _calibrate(self, img: np.ndarray):
        name = "".join(ch for ch in self.name_entry.get().strip() if ch.isalnum() or ch in "-_") or "oma"
        if name in pr.list_profiles() and not messagebox.askyesno(
                "Korvaa", f"Kalibrointi '{name}' on jo olemassa. Korvataanko?", parent=self):
            return
        self.info.configure(text="Kalibroidaan …", text_color="#dddddd")

        def work():
            det = detect_board(img)
            prof, flipped = pr.calibrate(det, name)
            # Tarkistus: tunnistaako uusi kalibrointi oman kuvansa aloitusasemaksi?
            rec = pr.recognize_with_profile(det, prof)
            board = pr.build_board(rec.grid, flipped, chess.WHITE)
            ok = board.board_fen() == chess.Board().board_fen()
            pr.save_profile(prof)
            return prof, flipped, ok

        def done(res):
            prof, flipped, ok = res
            txt = (f"Kalibrointi '{prof.name}' tallennettu ({len(prof.templates)} mallikuvaa). "
                   f"Lauta {'oli käännetty (musta alhaalla)' if flipped else 'oli normaalisti (valkea alhaalla)'}.")
            if ok:
                self.info.configure(text="✔ " + txt, text_color="#6fdc6f")
            else:
                self.info.configure(text="⚠ " + txt + " Tarkistus ei kuitenkaan tunnistanut aloitusasemaa "
                                    "täydellisesti – kokeile tarkempaa kuvaa.", text_color="#ffb347")
            self._refresh_list()
            self.app.calibration_done()

        def fail(e, tb):
            self.info.configure(text=f"✖ {e}", text_color="#ff6b6b")

        self.app.run_bg(work, done, fail)
