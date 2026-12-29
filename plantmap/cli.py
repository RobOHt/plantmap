"""plantmap serve <case>    run the MCP server for one case (stdio)
plantmap review <case>   go through Claude's suggestions and approve or reject them
plantmap show <case>     print the map and what was decided"""

from __future__ import annotations

import argparse
import json
import sys

from .store import Store


def _proof(p: dict) -> str:
    if p["kind"] == "file":
        return f"      {p['reads_as']}\n        {p['file']}:{p['line']}  \"{p['quote'][:140]}\""
    rows = p["result"]["rows"]
    return f"      {p['reads_as']}\n        {p['sql'][:300]}\n        -> {json.dumps(rows, ensure_ascii=False)[:300]}"


def show(case: str) -> None:
    m = Store(case).map()
    for t in m["things"]:
        print(f"[{t['status']}] {t['id']}: {t['name']} ({t['kind']}{', ' + t['tag'] if t['tag'] else ''}{', ' + t['unit'] if t['unit'] else ''}). {t['what']}")
        for p in t["proof"]:
            print(_proof(p))
    print()
    for k in m["links"]:
        print(f"[{k['status']}] #{k['id']} {k['source']} --{k['verb']}--> {k['target']}: {k['claim']}" + (f"  // {k['review_note']}" if k["review_note"] else ""))
        for p in k["proof"]:
            print(_proof(p))
    for q in m["questions"]:
        print(f"\n? {q['question']} ({q['why']})")


def review(case: str) -> None:
    db = Store(case)
    who = input("Your name: ").strip() or "engineer"
    for table, label in (("things", "name"), ("links", "claim")):
        for row in db.map()[table]:
            if row["status"] != "suggested":
                continue
            print(f"\n{row[label]}")
            for p in row["proof"]:
                print(_proof(p))
            answer = input("Approve? [y/n/skip] ").strip().lower()
            if answer in ("y", "n"):
                db.decide(table, row["id"], "approved" if answer == "y" else "rejected", who, input("Note: ").strip())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["serve", "review", "show"])
    ap.add_argument("case")
    a = ap.parse_args()
    if a.command == "serve":
        from .server import make_server

        make_server(a.case).run()
    else:
        {"review": review, "show": show}[a.command](a.case)


if __name__ == "__main__":
    sys.exit(main())
