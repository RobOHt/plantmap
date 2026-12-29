"""Does the map help? Solve the same cases several times with and without it.

    uv run python scripts/compare_map.py OUT_FOLDER CASES_FOLDER_AFTER_REVIEW [runs with map] [runs without]
"""

import json
import shutil
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run_claude import run

out, start = Path(sys.argv[1]), Path(sys.argv[2])
n_with, n_without = int(sys.argv[3]), int(sys.argv[4])


def one(job: tuple[str, bool, int]) -> dict:
    case, use_map, i = job
    name = f"{case}-{'map' if use_map else 'nomap'}-{i}"
    folder = out / name
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(start / case, folder / "cases" / case)
    r = run(case, "investigate", "claude-opus-5-6", folder / "events.jsonl", folder / "cases", use_map)
    con = sqlite3.connect(folder / "cases" / case / "map.db")
    row = con.execute("SELECT title, verdict, html FROM insight").fetchone()
    r |= {"name": name, "use_map": use_map, "title": row and row[0], "verdict": row and row[1], "html": row and row[2]}
    (folder / "result.json").write_text(json.dumps(r, indent=1, ensure_ascii=False))
    print(name, r["ok"], r["seconds"], "s", r["calls"], "calls $", r["cost_usd"], "|", r["title"], flush=True)
    return r


jobs = [(c, True, i) for i in range(n_with) for c in ("lathe", "compressor", "heating")] + [(c, False, i) for i in range(n_without) for c in ("lathe", "compressor", "heating")]
with ThreadPoolExecutor(5) as pool:
    results = list(pool.map(one, jobs))
print("total $", round(sum(r["cost_usd"] for r in results), 2))
