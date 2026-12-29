"""Turn recorded signals into chart data, and draw them for the insight page.

The AI picks what to show. The lines themselves always come from the recording.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from html import escape

from .data import Case, Recording

POINTS = 700


def seconds(rec: Recording, t) -> float:
    """Seconds on the recording's own clock. Dates count as UTC, so summer time can't move anything."""
    return float(t) if rec.unit == "s" else datetime.fromisoformat(str(t)).replace(tzinfo=UTC).timestamp()


def is_switch(values: list[float]) -> bool:
    return bool(values) and set(values) <= {0.0, 1.0}


def thin(points: list[tuple[float, float | None]], limit: int = POINTS) -> list[tuple[float, float | None]]:
    """Fewer points, but never lose a peak: each slice keeps its lowest and its highest reading."""
    if len(points) <= limit:
        return points
    size = len(points) / (limit / 2)
    out: list[tuple[float, float | None]] = []
    i = 0.0
    while int(i) < len(points):
        part = points[int(i) : max(int(i) + 1, int(i + size))]
        real = [p for p in part if p[1] is not None]
        if not real:
            out.append(part[0])
        else:
            low, high = min(real, key=lambda p: p[1]), max(real, key=lambda p: p[1])
            out += sorted({low, high})
            if len(real) < len(part) / 2:
                out.append((part[-1][0], None))
        i += size
    return out


def lane(case: Case, rec: Recording, tag: str, start=None, end=None) -> dict:
    """One signal, ready to draw: a line, or the spans in which a switch was on."""
    raw = [(seconds(rec, t), v) for t, v in case.series(rec, tag, start, end)]
    values = [v for _, v in raw if v is not None]
    if not values:
        return {"tag": tag, "kind": "empty"}
    if is_switch(values):
        return {"tag": tag, "kind": "switch", "on": spans(raw, seconds(rec, end) if end is not None else None)}
    # A long gap in a log is a gap, not a straight line.
    if rec.layout == "wide" and len(raw) > 3:
        steps = sorted(b[0] - a[0] for a, b in zip(raw, raw[1:]))
        usual = steps[len(steps) // 2]
        gapped: list[tuple[float, float | None]] = [raw[0]]
        for a, b in zip(raw, raw[1:]):
            if b[0] - a[0] > max(usual * 20, 1):
                gapped.append((a[0] + usual, None))
            gapped.append(b)
        raw = gapped
    pts = thin(raw)
    return {
        "tag": tag,
        "kind": "step" if rec.layout == "long" else "line",
        "points": [[round(t, 2), None if v is None else round(v, 4)] for t, v in pts],
        "low": min(values),
        "high": max(values),
    }


def spans(raw: list[tuple[float, float | None]], end: float | None) -> list[list[float]]:
    out: list[list[float]] = []
    for i, (t, v) in enumerate(raw):
        after = raw[i + 1][0] if i + 1 < len(raw) else (end if end is not None else t)
        if v == 1.0:
            if out and abs(out[-1][1] - t) < 1e-6:
                out[-1][1] = after
            else:
                out.append([t, after])
    # Very short gaps can't be seen, so join them and keep the file small.
    if len(out) > 400:
        gap = (out[-1][1] - out[0][0]) / 1500
        joined = [out[0]]
        for a, b in out[1:]:
            if a - joined[-1][1] <= gap:
                joined[-1][1] = b
            else:
                joined.append([a, b])
        out = joined
    return [[round(a, 2), round(b, 2)] for a, b in out]


def build(case: Case, chart: dict, names: dict[str, dict]) -> dict:
    """The full data of one chart. `names` maps a tag to its thing on the map."""
    rec = case.recording(chart["recording"])
    tags = json.loads(chart["tags"]) if isinstance(chart["tags"], str) else chart["tags"]
    start, stop = chart["start"], chart["stop"]
    if rec.unit == "s":
        start, stop = (None if x in (None, "") else float(x) for x in (start, stop))
    lanes = []
    for tag in tags:
        ln = lane(case, rec, tag, start or None, stop or None)
        ln["name"] = names.get(tag, {}).get("name", tag)
        ln["unit"] = names.get(tag, {}).get("unit") or ""
        lanes.append(ln)
    times = [t for ln in lanes for t, _ in ln.get("points", [])] + [x for ln in lanes for s in ln.get("on", []) for x in s]
    t0 = seconds(rec, start) if start not in (None, "") else min(times)
    t1 = seconds(rec, stop) if stop not in (None, "") else max(times)
    marks = json.loads(chart["marks"]) if isinstance(chart["marks"], str) else chart["marks"]
    return {
        "id": chart["id"], "title": chart["title"], "note": chart["note"] or "", "recording": rec.name, "unit": rec.unit,
        "from": t0, "to": t1, "lanes": lanes,
        "marks": [{"t": seconds(rec, m["time"]), "label": m["label"]} for m in marks],
    }


def _num(v: float) -> str:
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v - round(v)) < 0.05:
        return f"{round(v)}"  # an int, so a reading of -0.02 doesn't become "-0"
    return f"{v:.1f}"


def ticks(unit: str, a: float, b: float, want: int = 4) -> list[tuple[float, str]]:
    span = b - a
    if unit == "s":
        steps = [1, 2, 5, 10, 20, 30, 50, 60, 100, 120, 200, 300, 600, 1200, 1800, 3600]
        size = next((s for s in steps if span / s <= want), steps[-1])
        first = -(-a // size) * size
        out = []
        while first <= b:
            out.append((first, f"{first:.0f} s"))
            first += size
        return out
    hour, day = 3600, 86400
    steps = [600, 1800, hour, 2 * hour, 3 * hour, 6 * hour, 12 * hour, day, 2 * day, 3 * day, 7 * day, 14 * day, 30 * day, 61 * day, 91 * day]
    size = next((s for s in steps if span / s <= want), steps[-1])
    d = datetime.fromtimestamp(a, UTC)
    out = []
    if size >= 30 * day:
        months = {30 * day: 1, 61 * day: 2, 91 * day: 3}[size]
        y, m = d.year, d.month
        while True:
            m += 1
            if m > 12:
                y, m = y + 1, 1
            t = datetime(y, m, 1, tzinfo=UTC)
            if t.timestamp() > b:
                return out
            if (m - 1) % months == 0:
                out.append((t.timestamp(), t.strftime("%b %Y") if m == 1 or not out else t.strftime("%b")))
    midnight = datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()
    t = midnight + -(-(a - midnight) // size) * size
    while t <= b:
        x = datetime.fromtimestamp(t, UTC)
        out.append((t, f"{x.day} {x.strftime('%b')}" if x.hour == x.minute == 0 else x.strftime("%H:%M")))
        t += size
    return out


def draw(chart: dict) -> str:
    """HTML for a chart. Shapes stretch with the pane, text stays the same size, and no script is needed."""
    a, b = chart["from"], chart["to"]
    span = (b - a) or 1

    def x(t: float) -> float:
        return round(max(0.0, min(1.0, (t - a) / span)) * 1000, 1)

    out = [f'<figure class="chart"><figcaption><b>{escape(chart["title"])}</b>']
    if chart["note"]:
        out.append(f"<span>{escape(chart['note'])}</span>")
    # Each label gets its own row, so they can't overlap on a narrow screen.
    out.append(f'</figcaption><div class="lanes" style="padding-top:{20 * len(chart["marks"]) + 4}px">')
    for i, m in enumerate(chart["marks"]):
        side = " left" if (m["t"] - a) / span > 0.5 else ""
        out.append(f'<i class="mark{side}" style="left:{x(m["t"]) / 10}%;top:{20 * i}px"><em>{escape(m["label"])}</em></i>')
    for ln in chart["lanes"]:
        unit = f" <small>{escape(ln['unit'])}</small>" if ln["unit"] else ""
        out.append(f'<div class="lane {ln["kind"]}"><div class="name">{escape(ln["name"])}{unit}</div>')
        if ln["kind"] == "switch":
            bars = "".join(f'<rect x="{x(s)}" width="{max(x(e) - x(s), 1.2):.1f}" height="10"/>' for s, e in ln["on"] if e > a and s < b)
            out.append(f'<svg viewBox="0 0 1000 10" preserveAspectRatio="none" aria-hidden="true">{bars}</svg>')
        elif ln["kind"] != "empty":
            low, high = min(0.0, ln["low"]) if ln["low"] < 0.35 * ln["high"] else ln["low"], ln["high"]
            pad = (high - low) * 0.06 or 1
            top, bottom = high + pad, low - (pad if low else 0)

            def y(v: float) -> float:
                return round((top - v) / (top - bottom) * 100, 2)

            d, pen, last = [], False, None
            for t, v in ln["points"]:
                if v is None:
                    pen = False
                    continue
                if not pen:
                    d.append(f"M{x(t)} {y(v)}")
                elif ln["kind"] == "step":
                    d.append(f"H{x(t)}V{y(v)}")
                else:
                    d.append(f"L{x(t)} {y(v)}")
                pen, last = True, v
            if ln["kind"] == "step" and last is not None:
                d.append("H1000")
            out.append(
                f'<div class="plot"><svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true"><path d="{"".join(d)}"/></svg>'
                f'<i class="hi" style="top:{y(ln["high"])}%">{_num(ln["high"])}</i><i class="lo" style="top:{y(ln["low"])}%">{_num(ln["low"])}</i></div>'
            )
        out.append("</div>")
    out.append('</div><div class="axis">')
    for t, label in ticks(chart["unit"], a, b):
        # Labels near an edge lean inwards.
        shift = "0" if x(t) < 40 else "-100%" if x(t) > 960 else "-50%"
        out.append(f'<span style="left:{x(t) / 10}%;transform:translateX({shift})">{label}</span>')
    out.append("</div></figure>")
    return "".join(out)
