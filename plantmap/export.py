"""Everything the dashboard shows about a case, as one JSON file. The page itself needs no server."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

from . import charts
from .checks import CHART
from .data import ROOT, Case, Recording
from .store import Store

SLICES = 340
HEAD_LINES = 40


def _round(values: list[float | None], span: float) -> list[float | None]:
    digits = max(0, min(4, 2 - math.floor(math.log10(span)))) if span > 0 else 2
    out = [None if v is None else round(v, digits) for v in values]
    return [int(v) if v is not None and v == int(v) else v for v in out]


def files(case: Case, cited: dict[str, set[int]]) -> list[dict]:
    """The top of each raw file, plus every line that a proof points to."""
    out = []
    for name in case.file_names():
        path = case.path(name)
        with path.open("rb") as f:
            count = sum(1 for _ in f)
        want = {n for c in cited.get(name, ()) for n in range(c - 1, c + 3)}
        limit = 160 if count <= 160 else HEAD_LINES
        lines = []
        with path.open(encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                if i <= limit or i in want:
                    lines.append([i, line.rstrip("\r\n")[:260]])
                if i > limit and i > max(want, default=0):
                    break
        out.append({"name": name, "count": count, "bytes": path.stat().st_size, "lines": lines, "cited": sorted(cited.get(name, ()))})
    return out


def wide_view(case: Case, rec: Recording, tags: list[str], start: str | None, stop: str | None) -> dict | None:
    """Slices of equal length, each with its lowest, highest and average reading, so no peak gets lost."""
    lo, hi = case.query(f'SELECT MIN("{rec.time}"), MAX("{rec.time}") FROM "{rec.table}"')["rows"][0]
    start, stop = start or lo, stop or hi
    t0, t1 = charts.seconds(rec, start), charts.seconds(rec, stop)
    usual = 60.0
    first = case.query(f'SELECT "{rec.time}" FROM "{rec.table}" WHERE "{rec.time}" >= ? ORDER BY 1 LIMIT 40', (start,))["rows"]
    if len(first) > 2:
        gaps = sorted(charts.seconds(rec, b[0]) - charts.seconds(rec, a[0]) for a, b in zip(first, first[1:]))
        usual = max(gaps[len(gaps) // 2], 1.0)
    width = max((t1 - t0) / SLICES, usual)
    count = max(1, math.ceil((t1 - t0) / width))
    pick = ", ".join(f'MIN("{t}"), MAX("{t}"), AVG("{t}")' for t in tags)
    rows = case.query(
        f"SELECT CAST((strftime('%s', \"{rec.time}\") - {t0}) / {width} AS INT) AS slice, {pick} FROM \"{rec.table}\" "
        f'WHERE "{rec.time}" BETWEEN ? AND ? GROUP BY slice',
        (start, stop), limit=None,
    )["rows"]
    by = {r[0]: r[1:] for r in rows}
    lanes = []
    for i, tag in enumerate(tags):
        low, high, mean = ([(by[s][i * 3 + k] if s in by else None) for s in range(count)] for k in range(3))
        real = [v for v in low + high if v is not None]
        if not real:
            continue
        values = {v for v in real}
        if values <= {0.0, 1.0}:
            lanes.append({"tag": tag, "kind": "switch", "share": [None if v is None else round(v, 2) for v in mean]})
            continue
        span = max(real) - min(real)
        lane = {"tag": tag, "kind": "line", "min": min(real), "max": max(real), "mean": _round(mean, span)}
        low, high = _round(low, span), _round(high, span)
        if low != high or low != lane["mean"]:
            lane |= {"low": low, "high": high}
        lanes.append(lane)
    return {"recording": rec.name, "unit": rec.unit, "from": t0, "to": t0 + count * width, "step": width, "lanes": lanes} if lanes else None


def long_view(case: Case, rec: Recording, tags: list[str], start: str | None, stop: str | None) -> dict | None:
    lo, hi = case.query(f'SELECT MIN("{rec.time}"), MAX("{rec.time}") FROM "{rec.table}"')["rows"][0]
    a, b = float(start) if start else lo, float(stop) if stop else hi
    lanes = []
    for tag in tags:
        if tag not in case.tags(rec):
            continue
        ln = charts.lane(case, rec, tag, a, b)
        if ln["kind"] == "switch":
            lanes.append({"tag": tag, "kind": "switch", "on": ln["on"]})
        elif ln["kind"] == "step":
            lanes.append({"tag": tag, "kind": "step", "min": ln["low"], "max": ln["high"], "points": ln["points"]})
    return {"recording": rec.name, "unit": rec.unit, "from": a, "to": b, "lanes": lanes} if lanes else None


def pretty(name: str) -> str:
    words = name.replace("_", " ")
    parts = words.split()
    if len(parts) == 2 and (len(parts[1]) == 1 or parts[1].isdigit()):
        return f"{parts[0].capitalize()} {parts[1].upper()}"
    return "Whole recording" if parts[-1] == "log" else words.capitalize()


def views(case: Case, things: list[dict], chart_rows: list[dict], full_lead: list[str]) -> list[dict]:
    order = [t["tag"] for t in things if t["tag"]]
    out, seen = [], set()

    def add(label: str, rec: Recording, start, stop, marks: list[dict], lead: list[str]) -> None:
        make = long_view if rec.layout == "long" else wide_view
        have = [t for t in order if t in case.tags(rec)]
        v = make(case, rec, have, start, stop)
        if v and (key := (rec.name, round(v["from"]), round(v["to"]))) not in seen:
            seen.add(key)
            out.append({"label": label, **v, "marks": marks, "lead": lead})

    for c in chart_rows:
        rec = case.recording(c["recording"])
        marks = [{"t": charts.seconds(rec, m["time"]), "label": m["label"]} for m in json.loads(c["marks"])]
        add("close", rec, c["start"], c["stop"], marks, json.loads(c["tags"]))
    for rec in case.recordings:
        charted = [t for c in chart_rows if c["recording"] == rec.name for t in json.loads(c["tags"])]
        add(pretty(rec.name), rec, None, None, [], list(dict.fromkeys(full_lead + charted)))
    return out


def run_info(case_id: str, calls: list[dict]) -> list[dict]:
    """The recorded runs, with what Claude called and why. The second open_case starts the investigation."""
    phases, groups = ["map", "investigate"], [[], []]
    k = -1
    for c in calls:
        if c["tool"] == "open_case":
            k = min(k + 1, 1)
        groups[max(k, 0)].append({"tool": c["tool"], "note": c["note"], "ok": bool(c["ok"])})
    out = []
    for phase, steps in zip(phases, groups):
        path = ROOT / "runs" / case_id / f"{phase}.json"
        if steps and path.exists():
            r = json.loads(path.read_text())
            out.append({"phase": phase, "model": r["model"], "seconds": r["seconds"], "calls": len(steps), "steps": steps})
    return out


def export(case_id: str) -> dict:
    case, db = Case(case_id), Store(case_id)
    m = db.map()
    layout = json.loads((ROOT / "layout" / f"{case_id}.json").read_text())
    cited: dict[str, set[int]] = {}
    for owner in (*m["things"], *m["links"]):
        for p in owner["proof"]:
            if p["kind"] == "file":
                cited.setdefault(p["file"], set()).add(p["line"])

    def proof(p: dict) -> dict:
        if p["kind"] == "file":
            return {"kind": "file", "says": p["reads_as"], "file": p["file"], "line": p["line"], "quote": p["quote"]}
        return {"kind": "data", "says": p["reads_as"], "sql": p["sql"], "columns": p["result"]["columns"], "rows": p["result"]["rows"]}

    names = {t["tag"]: t for t in m["things"] if t["tag"]}
    chart_rows = db.rows("SELECT * FROM charts ORDER BY id")
    row = db.one("SELECT * FROM insight")
    insight = None
    if row:
        drawn = {c["id"]: charts.draw(charts.build(case, c, names)) for c in chart_rows}
        insight = {"title": row["title"], "verdict": row["verdict"], "numbers": json.loads(row["numbers"]),
                   "html": CHART.sub(lambda x: drawn[int(x.group(1))], row["html"])}
        chart_rows = [c for c in chart_rows if f"chart:{c['id']}" in row["html"].replace(" ", "")]
    answer_path = ROOT / "answers" / f"{case_id}.json"
    info = {k: v for k, v in case.info.items()}
    return {
        **info,
        "state": "solved" if insight else "open",
        "exported": datetime.now(UTC).strftime("%Y-%m-%d"),
        "files": files(case, cited),
        "grid": {k: layout[k] for k in ("cols", "rows", "left") if k in layout},
        "things": [{**{k: t[k] for k in ("id", "name", "kind", "tag", "unit", "what", "status")}, "at": layout["things"][t["id"]][:2], **_look(layout, t["id"]), "proof": [proof(p) for p in t["proof"]]} for t in m["things"]],
        "links": [{**{k: x[k] for k in ("id", "source", "verb", "target", "claim")}, "route": layout["links"].get(str(x["id"]), ""), "proof": [proof(p) for p in x["proof"]]} for x in m["links"] if x["status"] == "approved"],
        "views": views(case, m["things"], chart_rows, layout.get("full_lead", [])),
        "insight": insight,
        "answer": json.loads(answer_path.read_text()) if insight and answer_path.exists() else None,
        "runs": run_info(case_id, db.rows("SELECT * FROM calls ORDER BY id")),
    }


def _look(layout: dict, thing: str) -> dict:
    """How a thing is drawn: letters in the bubble, turned symbols, words for 0 and 1."""
    place = layout["things"][thing]
    out = dict(place[2]) if len(place) > 2 else {}
    if words := layout.get("words", {}).get(thing):
        out["words"] = words
    if thing in layout.get("active", {}):
        out["active"] = layout["active"][thing]
    return out


def write(case_id: str, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{case_id}.json"
    out.write_text(json.dumps(export(case_id), ensure_ascii=False, separators=(",", ":")))
    return out
