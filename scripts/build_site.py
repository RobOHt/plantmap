"""Build the dashboard from the recorded cases.

dist/index.html + dist/data/*.json   for hosting
dist/plantmap.html                   one file with everything inside, opens without a server
dist/live/                           the version for claude.ai, where Claude can solve a case in the page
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


RECORDED = "Claude’s runs were recorded, so nothing here is live."
LIVE = "Three cases come with a recorded solution. Press Unsolve to take it down, and Start solving to have Claude work on a case live, with your own Claude account."

SEARCH = "read what the AI found, checked against the real answer."


def live(page: str, css: str, head: str, code: str, text: dict[str, str]) -> None:
    """The same dashboard plus live/solve.js. It only works inside claude.ai, so it isn't part of the hosted page."""
    out = DIST / "live"
    (out / "data").mkdir(parents=True, exist_ok=True)
    assert RECORDED in page and SEARCH in page and f"<style>{css}</style>" in page
    page = page.replace(RECORDED, LIVE).replace(SEARCH, f"{SEARCH} Claude can solve a case live, step by step.").replace(f"<style>{css}</style>", f"<style>{css}\n{(ROOT / 'live' / 'solve.css').read_text()}</style>")
    solve = f"<script>{(ROOT / 'live' / 'solve.js').read_text()}</script>"
    (out / "index.html").write_text(page.replace("<!--DATA-->", head + solve).replace('<script src="app.js"></script>', code))
    for c, t in text.items():
        (out / "data" / f"{c}.json").write_text(t)
    (out / "data" / "truth.json").write_text((ROOT / "live" / "truth.json").read_text())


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
    live(page, css, head, code, text)
    for p in sorted(DIST.rglob("*.*")):
        print(f"{p.relative_to(DIST)}  {p.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    sys.exit(main())
