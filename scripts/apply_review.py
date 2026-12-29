"""Apply a written review to a case: approve everything except what the file rejects.

    uv run python scripts/apply_review.py lathe
"""

import json
import sys
from pathlib import Path

from plantmap.store import Store

ROOT = Path(__file__).resolve().parents[1]

for case in sys.argv[1:]:
    r = json.loads((ROOT / "reviews" / f"{case}.json").read_text())
    db = Store(case)
    for t in db.rows("SELECT id FROM things WHERE status = 'suggested'"):
        db.decide("things", t["id"], "approved", r["reviewer"], "")
    for k in db.rows("SELECT id FROM links WHERE status = 'suggested'"):
        key = str(k["id"])
        db.decide("links", k["id"], "rejected" if key in r["reject"] else "approved", r["reviewer"], r["reject"].get(key, r["notes"].get(key, "")))
    for key, answer in r["answers"].items():
        db.con.execute("UPDATE questions SET answer = ? WHERE id = ?", (answer, int(key)))
    db.con.commit()
    print(case, db.rows("SELECT status, COUNT(*) AS n FROM links GROUP BY 1"))
