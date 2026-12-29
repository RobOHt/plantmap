"""Clicks through the built page in a real browser. Not part of the normal test run.

    uv run --with playwright python tests/browser_check.py [folder for screenshots]
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGE = (Path(__file__).resolve().parents[1] / "dist" / "plantmap.html").as_uri()
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CASES = ["lathe", "compressor", "heating", "water", "well"]
SIZES = {"wide": (2560, 1300), "small-laptop": (1280, 720), "laptop": (1440, 900), "desktop": (1920, 1080), "tablet": (820, 1180), "phone": (390, 844)}


def check(name: str, ok: bool, extra: str = "") -> None:
    print("ok  " if ok else "FAIL", name, extra)
    if not ok:
        check.failed = True


check.failed = False

with sync_playwright() as p:
    # Safari's engine, the stricter one. Any installed copy will do.
    installed = sorted(Path.home().glob("Library/Caches/ms-playwright/webkit-*/pw_run.sh"))
    b = p.webkit.launch(headless=True, executable_path=str(installed[-1]) if installed else None)
    for size, (w, h) in SIZES.items():
        ctx = b.new_context(viewport={"width": w, "height": h}, color_scheme="dark" if size in ("desktop", "phone") else "light", device_scale_factor=2 if size == "phone" else 1)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        for case in CASES:
            page.goto(f"{PAGE}#{case}")
            page.reload()
            page.wait_for_selector("#work[aria-busy=false]")
            page.wait_for_timeout(150)
            wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
            check(f"{size} {case}: no sideways scroll", wide <= 0, str(wide) if wide > 0 else "")
            tab = page.evaluate("(() => { const b = document.querySelector('#cases').getBoundingClientRect(), t = document.querySelector('#cases [aria-current]').getBoundingClientRect(); return t.left >= b.left - 1 && t.right <= b.right + 1 })()")
            check(f"{size} {case}: the open case is in sight", tab)
            src = page.evaluate("(() => { const b = document.querySelector('.from'), r = b.getBoundingClientRect(); return [b.querySelectorAll('p a').length, r.top < innerHeight, b.querySelector('p').innerText] })()")
            check(f"{size} {case}: the source of the problem is named", src[0] >= 1 and "](" not in src[2] and (src[1] or size in ("tablet", "phone")), "" if src[0] else src[2])
            if size not in ("tablet", "phone"):
                used = page.evaluate("(() => { const s = document.querySelector('#sheet'), b = s.getBoundingClientRect(); return (Math.max(...[...s.children].map(c => c.getBoundingClientRect().bottom)) - b.top) / b.height })()")
                check(f"{size} {case}: the right side isn't mostly empty", used > 0.55, f"{used:.0%} used")
            spill = page.evaluate("(() => { const b = document.querySelector('#block').getBoundingClientRect(); return [...document.querySelectorAll('#block div, #block i')].filter(d => d.getBoundingClientRect().right > b.right + 1).length })()")
            check(f"{size} {case}: the title block fits", not spill)
            # Names on the map must not run into each other.
            clash = page.evaluate("""() => { const t = [...document.querySelectorAll('#draw .node')].map(n => [n.dataset.thing, [...n.querySelectorAll('text:not(.code), .sym')].map(x => x.getBoundingClientRect())]); const bad = [];
                for (let i = 0; i < t.length; i++) for (let j = i + 1; j < t.length; j++) for (const a of t[i][1]) for (const b of t[j][1]) if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1) bad.push(t[i][0] + ' and ' + t[j][0]); return [...new Set(bad)] }""")
            check(f"{size} {case}: map labels don't overlap", not clash, str(clash) if clash else "")
            if OUT:
                page.screenshot(path=str(OUT / f"{size}-{case}.png"), full_page=size in ("tablet", "phone"))
        check(f"{size}: no errors on the page", not errors, str(errors[:3]) if errors else "")
        ctx.close()

    ctx = b.new_context(viewport={"width": 1440, "height": 900}, color_scheme="light")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(PAGE)
    page.wait_for_selector("#work[aria-busy=false]")
    page.wait_for_timeout(300)
    page.locator("#brand").click()
    check("how it works opens", page.locator("#about").is_visible())
    if OUT:
        page.screenshot(path=str(OUT / "flow-about.png"))
    page.keyboard.press("Escape")
    check("and closes", page.locator("#about").is_hidden())
    frame = page.frame_locator("#page")
    check("the insight page shows its title", "Stop A" in frame.locator("h1").inner_text())
    check("the insight fits without its own scroll bar", page.evaluate("(() => { const f = document.getElementById('page'); return f.contentDocument.documentElement.scrollHeight <= f.clientHeight + 1 })()"))
    box = page.locator("#lanes").bounding_box()
    before = page.locator("#when").inner_text()
    page.mouse.click(box["x"] + box["width"] * 0.4, box["y"] + 40)
    after = page.locator("#when").inner_text()
    check("clicking the strip chart moves the time", before != after, f"{before} -> {after}")
    page.keyboard.press("ArrowRight")
    check("arrow keys move the time", page.locator("#when").inner_text() != after)
    page.locator("#play").click()
    page.wait_for_timeout(700)
    check("replay runs", page.locator("#play").inner_text() == "Stop")
    page.locator("#play").click()
    page.locator('#draw [data-link="9"] .grab').click(force=True)
    check("a link on the map opens its proof", page.locator("#card-9 .proof").count() >= 2)
    page.locator("#card-9 .src").first.click()
    seen = page.evaluate("(() => { const r = document.querySelector('#raw').getBoundingClientRect(), a = document.querySelector('#raw .aim').getBoundingClientRect(); return a.top >= r.top && a.bottom <= r.bottom })()")
    check("a proof opens the raw file at its line", "19" in page.locator("#raw .aim i").inner_text() and seen)
    if OUT:
        page.screenshot(path=str(OUT / "flow-link.png"))
    page.locator('#draw [data-thing="charge_valve"] .ring').click()
    check("a thing on the map shows what it is", "Hyd_Valve_P_Up" in page.locator("#face").inner_text())
    if OUT:
        page.screenshot(path=str(OUT / "flow-thing.png"))
    page.keyboard.press("Escape")
    check("escape closes it", page.locator("#face").is_hidden())
    page.locator('[data-tab="insight"]').click()
    page.locator('[data-grow="side"]').click()
    page.wait_for_timeout(300)
    if OUT:
        page.screenshot(path=str(OUT / "flow-big.png"))
    check("no text spills out of the title block", page.evaluate("[...document.querySelectorAll('#block div')].every(d => d.scrollWidth <= d.clientWidth + 1)"))
    page.locator('[data-grow="side"]').click()
    page.locator('[data-truth]').click()
    page.wait_for_timeout(700)
    check("the answers come into view", page.locator("#truth").is_visible())
    if OUT:
        page.screenshot(path=str(OUT / "flow-truth.png"))
    page.locator('[data-tab="log"]').click()
    if OUT:
        page.screenshot(path=str(OUT / "flow-log.png"))
    page.locator("#theme").click()
    check("the theme button works", page.evaluate("document.documentElement.dataset.theme") == "dark")
    page.locator('[data-case="water"]').click()
    page.wait_for_selector("#work[aria-busy=false]")
    check("an open case says so", "Not solved yet" in page.locator("#sheet").inner_text())
    page.locator('[data-tab="links"]').click()
    check("the whole map is there", page.locator("#draw .link").count() == page.locator(".card").count() == 14)
    words = page.locator("body").inner_text().lower()
    check("nothing asks for an approval", not [w for w in ("approve", "reject", "review") if w in words])
    if OUT:
        page.screenshot(path=str(OUT / "flow-open.png"))
    check("no errors while clicking", not errors, str(errors[:3]) if errors else "")
    b.close()
sys.exit(1 if check.failed else 0)
