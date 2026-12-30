"""Clicks through the claude.ai version (dist/live) with a stand-in for claude.ai. The replies are real ones, recorded earlier.

    uv run --with playwright python tests/live_check.py [folder for screenshots]
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE, OUT = ROOT / "dist" / "live", Path(sys.argv[1]) if len(sys.argv) > 1 else None
MARKS = {p.stem: p.read_text() for p in (ROOT / "tests" / "live_replies").glob("*.marks")}
PROBLEMS = {p.stem: json.loads(p.read_text())["problem"] for p in (SITE / "data").glob("*.json") if p.stem != "truth"}
REPLIES = {p.stem: p.read_text() for p in (ROOT / "tests" / "live_replies").glob("*.txt")}
TYPES = {".html": "text/html", ".json": "application/json"}

# What the page can see of claude.ai: use("sample"), use("db") and use("user"). The store survives a reload.
CLAUDE = """
(() => { const REPLIES = %s, MARKS = %s, PROBLEMS = %s, mode = localStorage.mode || '', wait = (ms, s) => new Promise((ok, no) => { const t = setTimeout(ok, ms); s?.addEventListener('abort', () => { clearTimeout(t); no({ code: 'cancelled', message: '' }) }) });
const store = () => JSON.parse(localStorage.store || '{}'); window.asked = [];
const sample = async (input, o) => { window.asked.push({ input, o: { ...o, onText: !!o.onText } }); await wait(localStorage.mode === 'slow' ? 3500 : 500, o.signal); if (mode === 'refuse') throw { code: 'not_granted', message: '' };
  const id = Object.keys(REPLIES).find(k => input.includes('THE PROBLEM\\n' + PROBLEMS[k]));
  if (input.startsWith('Mark the work')) { if (localStorage.mode === 'unmarked') throw { code: 'upstream_error', message: '' }; const text = localStorage.mode === 'oddmarks' ? '{"rows":[]}' : MARKS[id]; return { text, truncated: false } }
  const all = mode === 'broken' ? REPLIES[id].slice(0, 700) : mode === 'nasty' ? JSON.stringify({ look: '<img src=x onerror=boom()>' }) + '\\n' + JSON.stringify({ insight: { title: '<script>boom()</script>', answer: '<b>x</b>', findings: [{ name: '<i>n</i>', tone: '"><img src=x onerror=boom()>', text: '<img src=x onerror=boom()>', chart: { recording: 99, from: 'x', signals: ['nope'] } }, { name: 'odd chart', text: 'ok', chart: { recording: 1, from: '2014-11-22 22:00', to: '2014-11-22 21:00', signals: ['P-TPT', 7], mark: { time: 'later', label: '<b>' } } }] } }) : REPLIES[id];
  for (let i = 200; i < all.length; i += 200) { await wait(15, o.signal); o.onText({ text: all.slice(0, i), delta: '' }) } o.onText({ text: all, delta: '' }); return { text: all, truncated: false } };
// On claude.ai, what the store hands out is frozen.
const freeze = o => { if (o && typeof o === 'object') { Object.values(o).forEach(freeze); Object.freeze(o) } return o };
const snap = (docs, cache) => ({ docs, metadata: { fromCache: cache } });
const db = { collection: path => ({ onSnapshot(next) { setTimeout(() => next(snap([], true)), 5); setTimeout(() => next(snap(Object.entries(store()).filter(([k]) => k.startsWith(path + '/')).map(([k, v]) => ({ id: k.split('/').at(-1), exists: true, data: () => freeze(v) })), false)), 60) }, doc: id => ({ async set(v) { const s = store(); s[path + '/' + id] = v; localStorage.store = JSON.stringify(s) } }) }) };
window.claude = { use: async n => mode === 'outside' ? null : ({ sample, db: mode === 'nostore' ? null : db, user: { id: async () => 'me' } })[n] ?? null } })()
"""


def check(name: str, ok: bool, extra: str = "") -> None:
    print("ok  " if ok else "FAIL", name, extra if not ok else "", flush=True)
    check.failed |= not ok


check.failed = False


def serve(route) -> None:
    path = SITE / (route.request.url.split("plantmap.test/")[1].split("#")[0].split("?")[0] or "index.html")
    route.fulfill(path=path, content_type=TYPES[path.suffix]) if path.exists() else route.fulfill(status=404)


def start(b, size=(1440, 900), scheme="light", mode="", **more):
    ctx = b.new_context(viewport={"width": size[0], "height": size[1]}, color_scheme=scheme, **more)
    ctx.route("**/*", serve)
    ctx.add_init_script(f"if (!localStorage.mode) localStorage.mode = '{mode}'; window.boom = () => {{ window.hacked = true }}")
    ctx.add_init_script(CLAUDE % (json.dumps(REPLIES), json.dumps(MARKS), json.dumps(PROBLEMS)))
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    return page


def go(page, case):
    page.goto(f"https://plantmap.test/#{case}")
    page.wait_for_selector("#work[aria-busy=false]")
    page.wait_for_timeout(200)


def shot(page, name, full=False):
    if OUT:
        page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)


tab = lambda page, case: page.locator(f'[data-case="{case}"] span').inner_text()
do = lambda page, what: page.locator(f'[data-do="{what}"]')
solved = lambda page: page.wait_for_selector('[data-do="unsolve"]', timeout=40000)


def whole_way(b) -> None:
    page = start(b)
    go(page, "well")
    check("an open case offers to start", do(page, "solve").is_visible() and tab(page, "well") == "Not solved yet")
    check("there is nothing older to show", do(page, "old").count() == 0)
    shot(page, "1-open")
    do(page, "solve").click()
    page.wait_for_selector(".big-steps .busy")
    check("the tab says it is being solved", tab(page, "well") == "Solving now")
    page.wait_for_function("document.querySelectorAll('.big-steps ul li').length > 3")
    shot(page, "2-looking")
    check("the map follows Claude", page.locator("#draw .node.pick").count() == 1 and page.locator("#face").is_hidden())
    page.wait_for_function("document.querySelectorAll('.big-steps li.done').length >= 2")
    page.wait_for_timeout(1500)
    shot(page, "3-testing")
    solved(page)
    page.wait_for_timeout(500)
    check("then it counts as solved", tab(page, "well") == "Solved")
    f = page.frame_locator("#page")
    check("the finding is on the page, with charts", "inside the well" in f.locator("h1").inner_text() and f.locator("figure.chart path").count() >= 4)
    check("the answer is marked", "Right. Checked against the experts" in page.locator(".verdict").inner_text() and "Where the flow stopped: right" in page.locator("#truth").inner_text())
    check("a mark sits at the top of its chart", f.locator(".mark em").first.evaluate("e => e.getBoundingClientRect().bottom <= e.closest('.lanes').querySelector('.lane').getBoundingClientRect().top + 4"))
    check("the signals carry its marks", page.locator("#lanes .mk").count() >= 1)
    shot(page, "4-solved")
    sent = page.evaluate("window.asked[0]")
    check("the marking is a second question", "THE REAL ANSWER" in page.evaluate("window.asked[1].input") and "THE REAL ANSWER" not in sent["input"])
    check("the answer never goes to the Claude that solves it", not [w for w in ("spurious", "Petrobras", "3W", "closed by itself. ") if w in sent["input"]] and sent["o"]["modelTier"] == "complex")
    page.locator('[data-tab="log"]').click()
    check("the log keeps the steps", page.locator(".big-steps ul li").count() >= 8)
    page.reload()
    page.wait_for_selector('[data-do="unsolve"]')
    check("it is still solved and marked after a reload", tab(page, "well") == "Solved" and page.locator(".verdict").count() == 1)
    do(page, "unsolve").click()
    page.wait_for_timeout(300)
    check("unsolve takes it back", tab(page, "well") == "Not solved yet" and page.locator("#lanes .mk").count() == 0 and page.locator("#page").count() == 0)
    shot(page, "5-unsolved")
    do(page, "old").click()
    solved(page)
    check("a previous solution comes back", tab(page, "well") == "Solved")
    do(page, "unsolve").click()
    do(page, "solve").click()
    page.wait_for_selector(".big-steps .busy")
    do(page, "stop").click()
    page.wait_for_selector('[data-do="solve"]')
    check("stop goes back to not solved", tab(page, "well") == "Not solved yet" and page.locator(".oops").count() == 0)
    check("no errors on the page", not page.errors, str(page.errors[:3]))


def recorded(b) -> None:
    page = start(b, (1920, 1080), "dark")
    go(page, "heating")
    check("a recorded case starts out solved", tab(page, "heating") == "Solved" and page.locator(".verdict").count() == 1)
    do(page, "unsolve").click()
    page.wait_for_timeout(300)
    check("its answer and marks are gone while open", page.locator("#lanes .mk").count() == 0 and "2 of 3" not in page.locator("body").inner_text())
    do(page, "solve").click()
    page.wait_for_timeout(2500)
    page.locator('[data-case="water"]').click()
    page.wait_for_timeout(400)
    check("another case opens while it works", tab(page, "heating") == "Solving now" and "Not solved yet" in page.locator("#sheet").inner_text())
    do(page, "solve").click()
    page.wait_for_function("document.querySelectorAll('[data-case] .lamp.ok').length === 4", timeout=40000)
    solved(page)
    check("two cases can run at once", tab(page, "heating") == "Solved" and tab(page, "water") == "Solved")
    page.wait_for_timeout(500)
    shot(page, "6-water-dark")
    page.locator('[data-case="heating"]').click()
    solved(page)
    page.wait_for_timeout(500)
    shot(page, "7-heating-dark")
    check("the live run gets its own marks", "2 of 3 causes right" in page.locator(".verdict").inner_text() and "night mode" in page.locator("#truth").inner_text() and "second Claude" in page.locator("#truth").inner_text())
    page.locator('[data-case="water"]').click()
    solved(page)
    words = page.locator("#truth").inner_text()
    check("a long list of marks reads well", "5 of 11 points right" in page.locator(".verdict").inner_text() and "14 September: not found" in words and "24 to 27 September: wrong" in words)
    page.locator("[data-truth]").click()
    page.wait_for_timeout(700)
    shot(page, "6-water-marks")
    page.locator('[data-case="heating"]').click()
    solved(page)
    do(page, "unsolve").click()
    page.locator(".past summary").click()
    shot(page, "8-previous")
    check("both older runs can be picked", do(page, "old").count() == 2)
    page.get_by_text("Recorded run", exact=True).click()
    solved(page)
    check("the recorded one comes back whole", page.locator(".verdict").count() == 1)
    check("no errors on the page", not page.errors, str(page.errors[:3]))


def trouble(b) -> None:
    for mode, words in {"refuse": "allowed", "broken": "incomplete", "outside": "claude.ai"}.items():
        page = start(b, mode=mode)
        go(page, "well")
        do(page, "solve").click()
        page.wait_for_selector(".oops", timeout=30000)
        check(f"{mode}: says what went wrong", words in page.locator(".oops").inner_text() and do(page, "solve").is_visible() and tab(page, "well") == "Not solved yet")
    for mode in ("unmarked", "oddmarks"):
        page = start(b, mode=mode)
        go(page, "well")
        do(page, "solve").click()
        solved(page)
        check(f"{mode}: the finding stands without marks", page.locator(".verdict:not(.plain)").count() == 0 and "Not checked yet" in page.locator("#strip").inner_text())
        do(page, "mark").click()
        page.wait_for_function("document.querySelector('#strip').innerText.includes('Checking')")
        page.wait_for_function("document.querySelector('#strip').innerText.includes('Try again')")
        asked = page.evaluate("window.asked.length")
        page.wait_for_timeout(1200)
        check(f"{mode}: a failed check says so, and isn't repeated by itself", page.evaluate("window.asked.length") == asked == 3)
        page.evaluate("localStorage.mode = 'fine'")
        do(page, "mark").click()
        page.wait_for_selector(".verdict:not(.plain)")
        check(f"{mode}: and then it can be marked", do(page, "mark").count() == 0 and not page.errors)
    # A run from before the marking existed: it gets its marks by itself.
    page.evaluate("(() => { const s = JSON.parse(localStorage.store); for (const v of Object.values(s)) for (const r of v.runs) delete r.marks; localStorage.store = JSON.stringify(s); localStorage.mode = 'slow' })()")
    page.reload()
    page.wait_for_selector("#strip:has-text('0:02')")
    shot(page, "10-checking")
    check("a clock shows that the check is running", ":" in page.locator("#check-clock").inner_text())
    page.wait_for_selector(".verdict:not(.plain)")
    check("an older run is marked by itself", "Right." in page.locator(".verdict").inner_text() and "Where the flow stopped: right" in page.locator("#truth").inner_text() and page.locator("#strip").count() == 0)
    page.wait_for_timeout(300)
    page.reload()
    page.wait_for_selector(".verdict:not(.plain)")
    page.wait_for_timeout(800)
    check("and only once", page.evaluate("window.asked.length") == 0)
    check("the marks are saved", all(r.get("marks") for v in json.loads(page.evaluate("localStorage.store")).values() for r in v["runs"]))
    page = start(b, mode="nostore")
    go(page, "lathe")
    do(page, "unsolve").click()
    page.wait_for_timeout(300)
    check("without a store it still works, and says so", "until you close" in page.locator("#sheet").inner_text())
    page = start(b, mode="nasty")
    go(page, "well")
    do(page, "solve").click()
    solved(page)
    page.wait_for_timeout(500)
    check("code in a reply stays plain text", not page.evaluate("window.hacked") and "<script>" in page.frame_locator("#page").locator("h1").inner_text())
    check("nonsense doesn't break the page", not page.errors, str(page.errors[:3]))


def phone(b) -> None:
    page = start(b, (390, 844), "dark", device_scale_factor=2)
    go(page, "lathe")
    do(page, "unsolve").click()
    do(page, "solve").click()
    page.wait_for_function("document.querySelectorAll('.big-steps ul li').length > 5", timeout=20000)
    shot(page, "9-phone-steps")
    solved(page)
    page.wait_for_timeout(500)
    shot(page, "9-phone-solved", True)
    wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    check("phone: no sideways scroll", wide <= 0, str(wide))
    go(page, "compressor")
    do(page, "unsolve").click()
    do(page, "solve").click()
    solved(page)
    check("phone: the compressor works too", tab(page, "compressor") == "Solved" and not page.errors, str(page.errors[:3]))


PARTS = {"way": whole_way, "recorded": recorded, "trouble": trouble, "phone": phone}

with sync_playwright() as p:
    installed = sorted(Path.home().glob("Library/Caches/ms-playwright/webkit-*/pw_run.sh"))
    browser = p.webkit.launch(headless=True, executable_path=str(installed[-1]) if installed else None)
    for part in sys.argv[2:] or PARTS:
        PARTS[part](browser)
    browser.close()
sys.exit(1 if check.failed else 0)
