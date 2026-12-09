"""Luo templates.js: valmis lichess-kalibrointi (templates/lichess_oletus) web-versiolle.

Aja kansiosta shakkinuoli/web:  python tee_mallit_js.py
"""
import base64
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "templates", "lichess_oletus")

items = []
for fn in sorted(os.listdir(SRC)):
    m = re.match(r"^([wb])([KQRBNP])_(\w+)\.png$", fn)
    if not m:
        continue
    sym = m.group(2) if m.group(1) == "w" else m.group(2).lower()
    src = re.sub(r"\d+$", "", m.group(3))
    with open(os.path.join(SRC, fn), "rb") as f:
        items.append({"sym": sym, "source": src,
                      "png": "data:image/png;base64," + base64.b64encode(f.read()).decode()})
data = {"name": "lichess_oletus", "created": "valmis oletus (lichess)", "builtin": True, "items": items}
with open(os.path.join(HERE, "templates.js"), "w", encoding="utf-8") as f:
    f.write("// Luotu tiedostolla tee_mallit_js.py – älä muokkaa käsin.\n")
    f.write("window.DEFAULT_PROFILE = " + json.dumps(data, separators=(",", ":")) + ";\n")
print(len(items), "mallia")
