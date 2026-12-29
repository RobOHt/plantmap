"""Checks an insight has to pass before it is published: safe HTML, and every number re-run on the data."""

from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser

from .data import PlantError

MAX_HTML = 40_000
COLOURS = ("--ink", "--dim", "--line", "--panel", "--data", "--alarm", "--warn", "--ok")
BANNED_TAGS = {"script", "iframe", "object", "embed", "link", "meta", "base", "form", "input", "button", "textarea", "select", "img", "video", "audio", "source"}
CHART = re.compile(r"\{\{\s*chart:(\d+)\s*\}\}")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


class _Reader(HTMLParser):
    """Collects the visible text and anything that isn't allowed."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.problems: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in BANNED_TAGS:
            self.problems.append(f"<{tag}> isn't allowed")
        for name, value in attrs:
            value = value or ""
            if name.startswith("on"):
                self.problems.append(f"the {name} attribute isn't allowed")
            if name in ("href", "src", "xlink:href", "action") and not value.startswith("#"):
                self.problems.append(f"{name}='{value[:40]}' isn't allowed, the page can't load or link to anything")
            if name == "style":
                self._css(value)
        if tag in ("style", "svg"):
            self.hidden += 1
        self.text.append(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "svg") and self.hidden:
            self.hidden -= 1
        self.text.append(" ")

    def handle_data(self, data):
        if self.hidden:
            self._css(data)
        else:
            self.text.append(data)

    def _css(self, css: str) -> None:
        if re.search(r"@import|url\(|expression\(", css, re.I):
            self.problems.append("CSS can't load anything")
        if re.search(r"#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(", css, re.I):
            self.problems.append(f"use the colour variables ({', '.join(COLOURS)}) so the page works in light and dark")


def read_html(html: str) -> str:
    """Return the visible text, or raise with everything that has to change."""
    if len(html) > MAX_HTML:
        raise PlantError(f"The page is {len(html):,} characters. Keep it under {MAX_HTML:,}.")
    r = _Reader()
    r.feed(html)
    r.close()
    if r.problems:
        raise PlantError("Please fix the page: " + "; ".join(dict.fromkeys(r.problems)) + ".")
    return " ".join("".join(r.text).split())


DATE_FORMATS = ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%d %B", "%d %b", "%B %d", "%b %d", "%B %Y", "%b %Y")


def _as_date(text: str) -> tuple[datetime, str] | None:
    for f in DATE_FORMATS:
        try:
            # A leap year, so 29 February can be read without a year.
            has_year = "%Y" in f
            return (datetime.strptime(text if has_year else f"{text} 2024", f if has_year else f"{f} %Y"), f)
        except ValueError:
            continue
    return None


def agrees(says: str, found) -> bool:
    """Does the text match the value in the data, at the precision the text uses?"""
    if found is None:
        return False
    says = says.strip()
    # "5 March 2026, 00:16" is a date and a clock time in one.
    both = re.fullmatch(r"(.*[A-Za-z0-9]),?\s+(\d{1,2}:\d{2}(?::\d{2})?)", says)
    if both and _as_date(both[1]):
        return agrees(both[1], found) and agrees(both[2], found)
    date = _as_date(says)
    if date:
        try:
            real = datetime.fromisoformat(str(found))
        except ValueError:
            return False
        said, fmt = date
        parts = [(said.month, real.month)]
        if "%d" in fmt:
            parts.append((said.day, real.day))
        if "%Y" in fmt:
            parts.append((said.year, real.year))
        return all(a == b for a, b in parts)
    clock = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", says)
    if clock:
        m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", str(found))
        return bool(m) and [int(x) for x in clock.groups() if x] == [int(x) for x in m.groups() if x][: sum(1 for x in clock.groups() if x)]
    m = NUMBER.search(says)
    if not m:
        return says.lower() == str(found).strip().lower()
    said = m.group().replace(",", "")
    decimals = len(said.split(".")[1]) if "." in said else 0
    try:
        value = abs(float(found))
    except (TypeError, ValueError):
        return False
    # Accept normal rounding, and 1,500,000 for 1,516,948 only if the text gives a round number of the same size.
    return abs(value - float(said)) <= 0.5 * 10**-decimals + 1e-9


def unchecked_numbers(text: str, covered: list[str]) -> list[str]:
    """Numbers in the visible text that no check and no name accounts for."""
    left = CHART.sub(" ", text)
    for piece in sorted({c.strip() for c in covered if c.strip()}, key=len, reverse=True):
        left = re.sub(rf"(?<![\d.,]){re.escape(piece)}(?!\d)", " ", left)
    return list(dict.fromkeys(NUMBER.findall(left)))
