"""The workspace of a case: things, links and their proof, charts, and the published insight.

One small SQLite file per case. Claude can add to it, but only `decide` changes a status,
and no tool on the MCP server calls that.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .data import CASES

SCHEMA = """
CREATE TABLE IF NOT EXISTS things (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, tag TEXT, unit TEXT, what TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'suggested', reviewer TEXT, review_note TEXT);
CREATE TABLE IF NOT EXISTS links (
  id INTEGER PRIMARY KEY, source TEXT NOT NULL REFERENCES things(id), verb TEXT NOT NULL,
  target TEXT NOT NULL REFERENCES things(id), claim TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'suggested', reviewer TEXT, review_note TEXT,
  UNIQUE (source, verb, target));
CREATE TABLE IF NOT EXISTS proofs (
  id INTEGER PRIMARY KEY, thing_id TEXT REFERENCES things(id), link_id INTEGER REFERENCES links(id),
  kind TEXT NOT NULL CHECK (kind IN ('file', 'data')), reads_as TEXT NOT NULL,
  file TEXT, line INTEGER, quote TEXT, sql TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS questions (id INTEGER PRIMARY KEY, question TEXT NOT NULL, why TEXT NOT NULL, answer TEXT);
CREATE TABLE IF NOT EXISTS charts (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, recording TEXT NOT NULL, tags TEXT NOT NULL,
  start TEXT, stop TEXT, note TEXT, marks TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS insight (
  id INTEGER PRIMARY KEY CHECK (id = 1), title TEXT NOT NULL, verdict TEXT NOT NULL, html TEXT NOT NULL, numbers TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, at REAL NOT NULL, tool TEXT NOT NULL, note TEXT NOT NULL, ok INTEGER NOT NULL, ms INTEGER NOT NULL);
"""


class Store:
    def __init__(self, case_id: str, path: Path | None = None):
        self.path = path or CASES / case_id / "map.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The MCP library runs tools on worker threads, one at a time for a single client.
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript(SCHEMA)

    def rows(self, sql: str, params: tuple = ()) -> list[dict]:
        return [dict(r) for r in self.con.execute(sql, params)]

    def one(self, sql: str, params: tuple = ()) -> dict | None:
        r = self.con.execute(sql, params).fetchone()
        return dict(r) if r else None

    def add(self, table: str, **values) -> int:
        names = ", ".join(values)
        cur = self.con.execute(f"INSERT INTO {table} ({names}) VALUES ({', '.join('?' * len(values))})", tuple(values.values()))
        self.con.commit()
        return cur.lastrowid

    def log(self, tool: str, note: str, ok: bool, ms: int) -> None:
        self.add("calls", at=time.time(), tool=tool, note=note, ok=int(ok), ms=ms)

    # Only a person's review calls this.
    def decide(self, table: str, key, status: str, reviewer: str, note: str) -> None:
        if table not in ("things", "links") or status not in ("approved", "rejected"):
            raise ValueError((table, status))
        cur = self.con.execute(f"UPDATE {table} SET status = ?, reviewer = ?, review_note = ? WHERE id = ?", (status, reviewer, note, key))
        if cur.rowcount != 1:
            raise ValueError(f"No row {key} in {table}")
        self.con.commit()

    def map(self, only: str | None = None) -> dict:
        """Things and links with their proof. `only='approved'` gives what a person has accepted."""
        where, params = ("WHERE status = ?", (only,)) if only else ("", ())
        things = self.rows(f"SELECT * FROM things {where} ORDER BY rowid", params)
        links = self.rows(f"SELECT * FROM links {where} ORDER BY id", params)
        for t in things:
            t["proof"] = self.rows("SELECT * FROM proofs WHERE thing_id = ? ORDER BY id", (t["id"],))
        for k in links:
            k["proof"] = self.rows("SELECT * FROM proofs WHERE link_id = ? ORDER BY id", (k["id"],))
        for owner in (*things, *links):
            for p in owner["proof"]:
                p["result"] = json.loads(p["result"]) if p["result"] else None
        return {"things": things, "links": links, "questions": self.rows("SELECT * FROM questions ORDER BY id")}
