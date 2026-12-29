"""The MCP server. Claude can read a plant, suggest a map of it, and publish what it finds.

There is no tool to approve anything: that is a person's job, in the dashboard or with `plantmap review`.

    claude mcp add plantmap -- uv run --directory /path/to/plantmap plantmap serve lathe
"""

from __future__ import annotations

import functools
import json
import os
import time
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from . import charts, checks, prompts
from .data import Case, PlantError
from .store import Store

KINDS = Literal["sensor", "setting", "alarm", "status", "valve", "pump", "motor", "compressor", "tank", "heat exchanger", "filter", "controller", "machine", "light", "source", "pipe", "consumer"]
VERBS = Literal["feeds", "measured by", "aims for", "switches", "triggers", "confirmed by", "affects", "should match"]
VERB_HELP = """Read as: source VERB target.
feeds: oil, air, water, heat or power flows from source to target.
measured by: equipment, then the sensor that reads it.
aims for: equipment or a controller, then the setting it tries to reach.
switches: a command, alarm or controller turns the target on or off, or opens or closes it.
triggers: a reading or status makes an alarm, status or light come on.
confirmed by: a command, then the feedback that it was carried out.
affects: any other cause and effect.
should match: two signals that should read about the same."""
MAX_THINGS, MAX_LINKS = 12, 14


class Proof(BaseModel):
    kind: Literal["file", "data"]
    reads_as: str = Field(description="What this proves, in one plain sentence of at most 160 characters.", max_length=200)
    file: str | None = Field(None, description="For kind 'file': the file name.")
    quote: str | None = Field(None, description="For kind 'file': the exact words in that file. The server looks them up.")
    sql: str | None = Field(None, description="For kind 'data': one SELECT that returns the proof in at most 5 rows. The server runs it.")


class Thing(BaseModel):
    id: str = Field(description="Short id, lowercase with underscores, such as oil_pressure.", pattern=r"^[a-z][a-z0-9_]{1,30}$")
    name: str = Field(description="Plain name for the map, at most 18 characters, such as 'Oil pressure'. No signal codes.", max_length=20)
    kind: KINDS
    tag: str | None = Field(None, description="The exact signal name in the recordings. Leave out for equipment that has no signal of its own.")
    unit: str | None = Field(None, description="Unit, only if a file gives it.")
    what: str = Field(description="What it is, in one plain sentence.", max_length=200)
    proof: list[Proof] = Field(description="Where you found it, usually one quote.", min_length=1, max_length=3)


class Link(BaseModel):
    source: str = Field(description="Id of the thing it starts from.")
    verb: VERBS = Field(description=VERB_HELP)
    target: str = Field(description="Id of the thing it leads to.")
    claim: str = Field(description="The link as one plain sentence, such as 'Low oil pressure sets off the alarm.'", max_length=160)
    proof: list[Proof] = Field(min_length=1, max_length=3)


class Mark(BaseModel):
    time: str = Field(description="Time in the same form as in the recording.")
    label: str = Field(description="At most 28 characters.", max_length=32)


class Number(BaseModel):
    says: str = Field(description="The number or date exactly as it stands in your text, such as '9,728', '21' or '23 April 2017'.")
    means: str = Field(description="What it is, in a few plain words.", max_length=120)
    sql: str = Field(description="One SELECT that returns this value in one row and one column.")


def make_server(case_id: str, store: Store | None = None, use_map: bool | None = None) -> MCPServer:
    # Without a map Claude gets the same files and data, but no map to work from. That is the comparison run.
    use_map = os.environ.get("PLANTMAP_NO_MAP") != "1" if use_map is None else use_map
    case = Case(case_id)
    db = store or Store(case_id)
    server = MCPServer("plantmap", instructions="Tools for one problem at one plant. Start with open_case.")

    def tool(fn):
        """Register a tool, turn known problems into clear messages, and keep the run log."""
        if not use_map and fn.__name__ in ("suggest_things", "suggest_links", "withdraw", "ask_person"):
            return fn

        @functools.wraps(fn)
        def run(*args, **kwargs):
            begin = time.monotonic()
            note, ok = [fn.__name__], True
            try:
                result, note[0] = fn(*args, **kwargs)
                return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
            except PlantError as e:
                ok, note[0] = False, str(e)[:400]
                raise ToolError(str(e)) from e
            finally:
                db.log(fn.__name__, note[0], ok, round((time.monotonic() - begin) * 1000))

        return server.tool(structured_output=False)(run)

    def verify(p: Proof) -> dict:
        if p.kind == "file":
            if not p.file or not p.quote:
                raise PlantError("A file proof needs `file` and `quote`.")
            line = case.find_quote(p.file, p.quote)
            if line is None:
                raise PlantError(f"'{p.quote[:80]}' isn't in {p.file}. Copy the exact words.")
            return {"kind": "file", "reads_as": p.reads_as, "file": p.file, "line": line, "quote": p.quote}
        if not p.sql:
            raise PlantError("A data proof needs `sql`.")
        found = case.query(p.sql, limit=5)
        if not found["rows"]:
            raise PlantError(f"This proof returned no rows: {p.sql[:120]}")
        return {"kind": "data", "reads_as": p.reads_as, "sql": p.sql, "result": json.dumps({"columns": found["columns"], "rows": found["rows"], "cut": found["cut"]}, default=str)}

    def waiting() -> int:
        if not use_map:
            return 0
        return db.one("SELECT (SELECT COUNT(*) FROM things WHERE status='suggested') + (SELECT COUNT(*) FROM links WHERE status='suggested') AS n")["n"]

    @tool
    def open_case() -> str:
        """The problem to solve, the files and tables you can read, and the map so far. Call this first."""
        m = db.map()
        lines = {n: sum(1 for _ in case.path(n).open("rb")) for n in case.file_names()}
        return {
            "problem": case.info["problem"],
            "background": case.info["story"],
            "find_out": case.info["find_out"],
            "about_the_data": case.info["real"].split(" The two stops")[0] if case_id == "lathe" else None,
            "files": [{"name": n, "lines": c} for n, c in lines.items()],
            "tables_for_query": case.tables(),
            "recordings": [{"name": r.name, "time_column": r.time, "time_in": "seconds from the start" if r.unit == "s" else "local date and time as text", "layout": r.layout} for r in case.recordings],
        } | ({} if not use_map else {
            "map": {
                "things": [{k: t[k] for k in ("id", "name", "kind", "tag", "unit", "what", "status", "review_note")} for t in m["things"]],
                "links": [{k: x[k] for k in ("id", "source", "verb", "target", "claim", "status", "review_note")} for x in m["links"]],
                "questions": m["questions"],
            },
        }), "Opened the case"

    @tool
    def read_file(
        name: str,
        start_line: Annotated[int, Field(ge=1)] = 1,
        lines: Annotated[int, Field(ge=1, le=300)] = 100,
    ) -> str:
        """Read a raw file as text, with line numbers. For big recordings use query instead."""
        got = case.lines(name, start_line, lines)
        if not got:
            raise PlantError(f"{name} has no line {start_line}.")
        return "\n".join(f"{i}: {t}" for i, t in got), f"Read {name}, lines {got[0][0]} to {got[-1][0]}"

    @tool
    def query(
        why: Annotated[str, Field(description="What you want to find out, in plain words, at most 90 characters. The engineer reads this.", max_length=140)],
        sql: str,
    ) -> str:
        """Run one SQLite SELECT on the plant's tables. Read-only, at most 200 rows, 12 seconds. Quote column names that contain dots or dashes."""
        r = case.query(sql)
        out = {"columns": r["columns"], "rows": r["rows"]}
        if r["cut"]:
            out["note"] = "Only the first 200 rows. Group or narrow it down for the rest."
        return out, why

    @tool
    def suggest_things(things: Annotated[list[Thing], Field(min_length=1, max_length=MAX_THINGS)]) -> str:
        """Suggest equipment and signals for the map. The server looks up every proof first. An engineer decides later."""
        added, problems = [], []
        for t in things:
            try:
                if db.one("SELECT id FROM things WHERE id = ?", (t.id,)):
                    raise PlantError("already on the map")
                if db.one("SELECT COUNT(*) AS n FROM things WHERE status <> 'rejected'")["n"] >= MAX_THINGS:
                    raise PlantError(f"the map is full, {MAX_THINGS} things at most")
                if t.tag and not case.where_recorded(t.tag):
                    raise PlantError(f"no signal called '{t.tag}' in any recording")
                proof = [verify(p) for p in t.proof]
                db.add("things", id=t.id, name=t.name, kind=t.kind, tag=t.tag, unit=t.unit, what=t.what)
                for p in proof:
                    db.add("proofs", thing_id=t.id, **p)
                added.append(t.name)
            except PlantError as e:
                problems.append({"id": t.id, "problem": str(e)})
        return {"added": added, "not_added": problems}, f"Suggested {len(added)} things: {', '.join(added)}" if added else "Suggested things, none passed the checks"

    @tool
    def suggest_links(links: Annotated[list[Link], Field(min_length=1, max_length=MAX_LINKS)]) -> str:
        """Suggest how things on the map are connected. The server looks up every proof first. An engineer decides later."""
        added, problems = [], []
        for k in links:
            label = f"{k.source} {k.verb} {k.target}"
            try:
                ends = [db.one("SELECT name, status FROM things WHERE id = ?", (x,)) for x in (k.source, k.target)]
                if None in ends or k.source == k.target:
                    raise PlantError("both ends must be two different things on the map")
                if db.one("SELECT id FROM links WHERE source=? AND verb=? AND target=?", (k.source, k.verb, k.target)):
                    raise PlantError("already on the map")
                if db.one("SELECT COUNT(*) AS n FROM links WHERE status <> 'rejected'")["n"] >= MAX_LINKS:
                    raise PlantError(f"the map is full, {MAX_LINKS} links at most")
                proof = [verify(p) for p in k.proof]
                key = db.add("links", source=k.source, verb=k.verb, target=k.target, claim=k.claim)
                for p in proof:
                    db.add("proofs", link_id=key, **p)
                added.append({"id": key, "link": label})
            except PlantError as e:
                problems.append({"link": label, "problem": str(e)})
        return {"added": added, "not_added": problems}, f"Suggested {len(added)} links" + (f", {len(problems)} failed the check" if problems else "")

    @tool
    def withdraw(what: Literal["thing", "link"], id: str, why: Annotated[str, Field(max_length=140)]) -> str:
        """Take back one of your own suggestions that nobody has reviewed yet."""
        table = "things" if what == "thing" else "links"
        row = db.one(f"SELECT * FROM {table} WHERE id = ?", (id,))
        if not row or row["status"] != "suggested":
            raise PlantError("There is no open suggestion with that id.")
        if what == "thing" and db.one("SELECT id FROM links WHERE source = ? OR target = ?", (id, id)):
            raise PlantError("Withdraw its links first.")
        db.con.execute(f"DELETE FROM proofs WHERE {what}_id = ?", (id,))
        db.con.execute(f"DELETE FROM {table} WHERE id = ?", (id,))
        db.con.commit()
        return "Withdrawn.", f"Took back a suggestion: {why}"

    @tool
    def ask_person(question: Annotated[str, Field(max_length=160)], why: Annotated[str, Field(description="What depends on the answer.", max_length=160)]) -> str:
        """Ask the people on site something that no file and no data can answer."""
        if db.one("SELECT COUNT(*) AS n FROM questions")["n"] >= 2:
            raise PlantError("Two questions are already open. Keep to those.")
        db.add("questions", question=question, why=why)
        return "Noted. Nobody will answer during this run, so carry on without it.", f"Asked the site: {question}"

    @tool
    def add_chart(
        title: Annotated[str, Field(description="What the chart shows, as a short sentence.", max_length=80)],
        recording: str,
        tags: Annotated[list[str], Field(description="Signals to show, from top to bottom. They have to be on the approved map.", min_length=1, max_length=5)],
        start: Annotated[str | None, Field(description="Start time as in the recording. Leave out for the whole recording.")] = None,
        end: str | None = None,
        note: Annotated[str, Field(description="One short line under the title.", max_length=120)] = "",
        marks: Annotated[list[Mark], Field(description="Moments to point at.", max_length=5)] = [],
    ) -> str:
        """Add a chart to the dashboard. The server draws it from the recording. Returns its id and what each line does."""
        if waiting():
            raise PlantError(f"A person still has to review {waiting()} suggestions on the map.")
        rec = case.recording(recording)
        known = {t["tag"]: t for t in db.map("approved")["things"] if t["tag"]}
        for tag in tags if use_map else []:
            if tag not in known:
                raise PlantError(f"'{tag}' isn't on the approved map. These are: {', '.join(known)}")
        row = {"id": 0, "title": title, "note": note, "recording": recording, "tags": tags, "start": start, "stop": end, "marks": [m.model_dump() for m in marks]}
        try:
            built = charts.build(case, row, known)
        except (ValueError, TypeError) as e:
            raise PlantError(f"Check the times, they should look like the ones in the recording. ({e})") from e
        if any(not built["from"] <= m["t"] <= built["to"] for m in built["marks"]):
            raise PlantError("A mark lies outside the chart.")
        key = db.add("charts", title=title, recording=recording, tags=json.dumps(tags), start=start, stop=end, note=note, marks=json.dumps(row["marks"]))
        seen = []
        for ln in built["lanes"]:
            if ln["kind"] == "switch":
                seen.append({"signal": ln["name"], "on_for_seconds": round(sum(e - s for s, e in ln["on"])), "times_on": len(ln["on"])})
            elif ln["kind"] == "empty":
                seen.append({"signal": ln["name"], "problem": "no readings in this window"})
            else:
                real = [v for _, v in ln["points"] if v is not None]
                seen.append({"signal": ln["name"], "first": real[0], "lowest": ln["low"], "highest": ln["high"], "last": real[-1]})
        return {"chart": key, "put_it_in_the_page_with": f"{{{{chart:{key}}}}}", "it_shows": seen}, f"Drew a chart: {title}"

    @tool
    def publish_insight(
        title: Annotated[str, Field(description="The answer to the problem in one short sentence.", max_length=90)],
        verdict: Annotated[str, Field(description="The answer in at most 6 words, for the case list.", max_length=48)],
        html: str,
        numbers: Annotated[list[Number], Field(description="Every number and date in your text, each with a query that gives it.")],
        names: Annotated[list[str], Field(description="Names in your text that contain a number but aren't a measurement, such as 'station 7' or 'stop A'.")] = [],
    ) -> str:
        """Publish your finding as a page inside the dashboard. It replaces an earlier one.

        `html` is the body of the page, without the title. It is shown in a pane 380 to 900 px wide, in light and dark.
        h2, h3, p, ul, ol, table and strong are already styled. <div class="cols"> puts its children side by side and stacks them when it is narrow.
        <div class="card bad">, <div class="card good"> and <div class="card careful"> make boxes for one finding each.
        You may add a <style> block and inline SVG. For colour use only var(--ink), var(--dim), var(--line), var(--panel), var(--data), var(--alarm), var(--warn), var(--ok).
        No scripts, links, forms or outside files. Put a chart in with {{chart:ID}}: the server draws it from the recording.
        The server runs the query behind every number again and refuses the page if one doesn't match, or if a number has no query.
        """
        if waiting():
            raise PlantError(f"A person still has to review {waiting()} suggestions on the map.")
        text = checks.read_html(html)
        wanted = [int(i) for i in checks.CHART.findall(html)]
        have = {r["id"] for r in db.rows("SELECT id FROM charts")}
        if missing := [i for i in wanted if i not in have]:
            raise PlantError(f"There is no chart {missing}. Make it with add_chart first.")
        if not wanted:
            raise PlantError("Show at least one chart, with {{chart:ID}}.")
        results, wrong = [], []
        everything = f"{title} {verdict} {text}"
        for n in numbers:
            got = case.query(n.sql, limit=2)
            value = got["rows"][0][0] if len(got["rows"]) == 1 and len(got["columns"]) == 1 else None
            if value is None:
                wrong.append(f"'{n.says}' ({n.means}): the query has to return exactly one value")
            elif not checks.agrees(n.says, value):
                wrong.append(f"'{n.says}' ({n.means}): the data says {value}")
            elif n.says not in everything:
                wrong.append(f"'{n.says}' isn't in your text")
            results.append({"says": n.says, "means": n.means, "sql": n.sql, "found": value})
        loose = checks.unchecked_numbers(everything, [n.says for n in numbers] + names)
        if loose:
            wrong.append(f"no query for these numbers in your text: {', '.join(loose)}. Add each one to `numbers`, or to `names` if it is part of a name")
        words = len(text.split())
        if words > 230:
            wrong.append(f"the text has {words} words, cut it to 170")
        if wrong:
            raise PlantError("Not published. " + "; ".join(wrong) + ".")
        db.con.execute("DELETE FROM insight")
        db.add("insight", id=1, title=title, verdict=verdict, html=html, numbers=json.dumps(results, ensure_ascii=False, default=str))
        return f"Published. {len(results)} numbers were run again and match.", f"Published the insight, {len(results)} numbers re-checked"

    @server.prompt(title="Map the plant")
    def map_the_plant() -> str:
        """Build the map of signals for this case."""
        return prompts.MAP

    @server.prompt(title="Investigate")
    def investigate() -> str:
        """Solve the problem with the approved map."""
        return prompts.INVESTIGATE

    return server
