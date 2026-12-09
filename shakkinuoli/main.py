"""Shakkinuoli – käynnistys.

Aja:  python main.py   (tai tuplaklikkaa kaynnista.bat)
"""
import os
import sys
import time
import traceback

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)


def _log_error(text: str) -> None:
    try:
        with open(os.path.join(APP_DIR, "virheloki.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except Exception:
        pass


def _show_error(title: str, text: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, text)
        root.destroy()
    except Exception:
        print(f"{title}: {text}", file=sys.stderr)


def main() -> None:
    if sys.version_info < (3, 11):
        _show_error("Väärä Python-versio",
                    f"Shakkinuoli tarvitsee Python 3.11:n tai uudemman (nyt {sys.version.split()[0]}).")
        return
    if sys.platform.startswith("win"):
        try:  # terävä grafiikka skaalatuilla näytöillä
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    try:
        from gui import App
    except ImportError as e:
        _log_error(traceback.format_exc())
        _show_error("Kirjasto puuttuu",
                    f"{e}\n\nAsenna kirjastot komennolla:\n  pip install -r requirements.txt\n"
                    "tai käynnistä ohjelma tiedostosta kaynnista.bat.")
        return
    app = App()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):  # kuva komentoriviltä / "Avaa ohjelmalla"
        app.after(300, lambda: app._load_path(sys.argv[1]))
    app.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        tb = traceback.format_exc()
        _log_error(tb)
        _show_error("Shakkinuoli kaatui", tb[-2000:])
