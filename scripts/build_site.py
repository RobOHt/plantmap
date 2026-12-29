"""Build the dashboard from the recorded cases.

dist/index.html + dist/data/*.json   for hosting
dist/plantmap.html                   one file with everything inside, opens without a server
"""

from __future__ import annotations

import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from plantmap.export import export

ROOT = Path(__file__).resolve().parents[1]
SITE, DIST = ROOT / "site", ROOT / "dist"
ORDER = ["lathe", "compressor", "heating", "water", "well"]


def fonts() -> str:
    face = "@font-face{{font-family:'{}';font-weight:{};font-display:swap;src:url(data:font/woff2;base64,{}) format('woff2')}}"
    files = [("Plantmap DIN", 400, "din-400"), ("Plantmap DIN", 600, "din-600"), ("Plantmap DIN", 800, "din-800"), ("B612 Mono", 400, "b612-mono")]
    return "\n".join(face.format(n, w, base64.b64encode((SITE / "fonts" / f"{f}.woff2").read_bytes()).decode()) for n, w, f in files)


def inline(text: str) -> str:
    """JSON that can sit inside a script element."""
    return text.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def main() -> None:
    (DIST / "data").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        data = dict(zip(ORDER, pool.map(export, ORDER)))
    index = [{"id": c, "name": data[c]["name"], "state": data[c]["state"]} for c in ORDER]
    text = {c: json.dumps(d, ensure_ascii=False, separators=(",", ":")) for c, d in data.items()}
    page = (SITE / "index.html").read_text()
    css, js = (SITE / "style.css").read_text(), (SITE / "app.js").read_text()
    page = page.replace("<!--FONTS-->", f'<style id="fonts">{fonts()}</style>').replace('<link rel="stylesheet" href="style.css">', f"<style>{css}</style>")
    head = f"<script>window.PLANTMAP_INDEX={inline(json.dumps(index))}</script>"
    code = f"<script>{js}</script>"
    (DIST / "index.html").write_text(page.replace("<!--DATA-->", head).replace('<script src="app.js"></script>', code))
    for c, t in text.items():
        (DIST / "data" / f"{c}.json").write_text(t)
    everything = head + "<script>window.PLANTMAP={" + ",".join(f'"{c}":{inline(t)}' for c, t in text.items()) + "}</script>"
    (DIST / "plantmap.html").write_text(page.replace("<!--DATA-->", everything).replace('<script src="app.js"></script>', code))
    for p in sorted(DIST.rglob("*.*")):
        print(f"{p.relative_to(DIST)}  {p.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    sys.exit(main())
