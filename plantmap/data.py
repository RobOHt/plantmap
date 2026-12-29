"""Read-only access to a case: its raw files, its data tables, and the signals inside them."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

HOME = Path(os.environ.get("PLANTMAP_HOME", Path.home() / ".cache" / "plantmap"))
ROOT = Path(__file__).resolve().parents[1]
CASES = Path(os.environ.get("PLANTMAP_CASES", ROOT / "cases"))

ROW_LIMIT = 200
TIME_LIMIT = 12.0


class PlantError(Exception):
    """Something the caller can fix. The message is shown to Claude as is."""


@dataclass(frozen=True)
class Recording:
    """A table with a time axis. `wide` has one column per signal, `long` has one row per change."""

    name: str
    table: str
    time: str
    layout: str
    tag_column: str | None
    value_column: str | None
    unit: str


def _only_reads(action: int, a: str | None, b: str | None, _db: str | None, _trigger: str | None) -> int:
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    if action == sqlite3.SQLITE_FUNCTION and (b or "").lower() == "load_extension":
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


class Case:
    """One problem at one plant."""

    def __init__(self, case_id: str):
        self.id = case_id
        self.info = json.loads((CASES / case_id / "case.json").read_text())
        self.files_dir = HOME / "cases" / case_id / "files"
        self._db = HOME / "cases" / case_id / "data.db"
        if not self._db.exists():
            raise PlantError(f"No data for case '{case_id}'. Run scripts/prepare_cases.py first.")
        self.recordings = [Recording(**r) for r in self.query("SELECT * FROM recordings")["records"]]

    # --- tables -----------------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(f"file:{self._db}?mode=ro", uri=True)
        con.set_authorizer(_only_reads)
        stop = time.monotonic() + TIME_LIMIT
        con.set_progress_handler(lambda: time.monotonic() > stop, 20_000)
        return con

    def query(self, sql: str, params: tuple = (), limit: int | None = ROW_LIMIT) -> dict:
        """Run one SELECT. The database is opened read-only and every other statement is refused."""
        con = self._connect()
        try:
            cur = con.execute(sql, params)
            if cur.description is None:
                raise PlantError("Only SELECT works here. The plant data is read-only.")
            rows = cur.fetchmany(limit + 1) if limit else cur.fetchall()
        except sqlite3.DatabaseError as e:
            text = str(e)
            if "interrupted" in text:
                raise PlantError(f"Stopped after {TIME_LIMIT:.0f} seconds. Narrow the time range or group first.") from e
            if "not authorized" in text or "prohibited" in text:
                raise PlantError("Only SELECT works here. The plant data is read-only.") from e
            raise PlantError(f"SQL error: {text}") from e
        finally:
            con.close()
        names = [c[0] for c in cur.description]
        cut = limit is not None and len(rows) > limit
        rows = rows[:limit] if cut else rows
        return {"columns": names, "rows": [list(r) for r in rows], "records": [dict(zip(names, r)) for r in rows], "cut": cut}

    def tables(self) -> list[dict]:
        out = []
        names = [r[0] for r in self.query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY rowid")["rows"]]
        for name in names:
            if name == "recordings":
                continue
            head = self.query(f'SELECT * FROM "{name}" LIMIT 2')
            count = self.query(f'SELECT COUNT(*) FROM "{name}"')["rows"][0][0]
            out.append({"table": name, "rows": count, "columns": head["columns"], "first_rows": head["rows"]})
        return out

    # --- raw files --------------------------------------------------------------------------

    def file_names(self) -> list[str]:
        return sorted(p.name for p in self.files_dir.iterdir() if p.is_file())

    def path(self, name: str) -> Path:
        if name not in self.file_names():
            raise PlantError(f"No file called '{name}'. The files are: {', '.join(self.file_names())}")
        return self.files_dir / name

    def lines(self, name: str, start: int = 1, count: int = 60) -> list[tuple[int, str]]:
        out = []
        with self.path(name).open(encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                if i >= start + count:
                    break
                if i >= start:
                    out.append((i, line.rstrip("\r\n")[:600]))
        return out

    def find_quote(self, name: str, quote: str) -> int | None:
        """Line where the quote starts, or None. Line breaks and repeated spaces don't matter."""
        want = " ".join(quote.split()).lower()
        if len(want) < 6:
            return None
        window: list[tuple[int, str]] = []
        with self.path(name).open(encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                window.append((i, " ".join(line.split()).lower()))
                window = window[-6:]
                if want in " ".join(t for _, t in window if t):
                    for k in range(len(window) - 1, -1, -1):
                        if want in " ".join(t for _, t in window[k:] if t):
                            return window[k][0]
                if i > 20_000:
                    break
        return None

    # --- signals ----------------------------------------------------------------------------

    def recording(self, name: str) -> Recording:
        for r in self.recordings:
            if r.name == name:
                return r
        raise PlantError(f"No recording called '{name}'. The recordings are: {', '.join(r.name for r in self.recordings)}")

    def tags(self, rec: Recording) -> list[str]:
        if rec.layout == "long":
            return [r[0] for r in self.query(f'SELECT DISTINCT "{rec.tag_column}" FROM "{rec.table}" ORDER BY 1', limit=None)["rows"]]
        return [c for c in self.query(f'SELECT * FROM "{rec.table}" LIMIT 1')["columns"] if c != rec.time]

    def where_recorded(self, tag: str) -> list[str]:
        return [r.name for r in self.recordings if tag in self.tags(r)]

    def series(self, rec: Recording, tag: str, start=None, end=None) -> list[tuple]:
        """All (time, value) pairs of one signal. In a long table the last value before `start` is kept."""
        if tag not in self.tags(rec):
            raise PlantError(f"'{tag}' isn't recorded in {rec.name}.")
        t = f'"{rec.time}"'
        value, where, params = (f'"{rec.value_column}"', f'"{rec.tag_column}" = ?', [tag]) if rec.layout == "long" else (f'"{tag}"', "1", [])
        clause = where
        if start is not None:
            clause += f" AND {t} >= ?"
            params.append(start)
        if end is not None:
            clause += f" AND {t} <= ?"
            params.append(end)
        rows = [tuple(r) for r in self.query(f'SELECT {t}, {value} FROM "{rec.table}" WHERE {clause} ORDER BY {t}', tuple(params), limit=None)["rows"]]
        if start is not None and rec.layout == "long" and (not rows or rows[0][0] > start):
            before = self.query(f'SELECT {value} FROM "{rec.table}" WHERE {where} AND {t} < ? ORDER BY {t} DESC LIMIT 1', (tag, start))["rows"]
            if before:
                rows.insert(0, (start, before[0][0]))
        return [(a, number(b)) for a, b in rows]


def number(v):
    """Recordings store switches as True and False. Charts need 1 and 0."""
    if isinstance(v, str):
        low = v.strip().lower()
        if low in ("true", "false"):
            return 1.0 if low == "true" else 0.0
        try:
            return float(v)
        except ValueError:
            return None
    return None if v is None else float(v)
