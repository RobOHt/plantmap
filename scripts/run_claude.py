"""Run Claude Code on one case, with the plantmap server as its only tool, and record everything it does.

    uv run python scripts/run_claude.py lathe map
    plantmap review lathe
    uv run python scripts/run_claude.py lathe investigate

Claude has no shell and no file access here, so it can't look up the answers on this computer.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from plantmap import prompts

ROOT = Path(__file__).resolve().parents[1]


def run(case: str, phase: str, model: str, out: Path, cases_dir: Path, use_map: bool = True) -> dict:
    task = {"map": prompts.MAP, "investigate": prompts.INVESTIGATE if use_map else prompts.INVESTIGATE_NO_MAP}[phase]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC_", "AWS_"))}
    work = Path(tempfile.mkdtemp(prefix="pm", dir="/private/tmp"))
    env |= {"ENABLE_TOOL_SEARCH": "false", "CLAUDE_CODE_TMPDIR": str(work), "GIT_CONFIG_GLOBAL": "/dev/null", "MCP_TIMEOUT": "60000", "MCP_TOOL_TIMEOUT": "120000"}
    server = {
        "type": "stdio",
        "command": str(ROOT / ".venv" / "bin" / "plantmap"),
        "args": ["serve", case],
        "env": {"PLANTMAP_CASES": str(cases_dir), "PLANTMAP_NO_MAP": "0" if use_map else "1"},
    }
    cmd = [
        shutil.which("claude") or "claude", "-p", "--model", model,
        "--system-prompt", prompts.RULES,
        "--tools", "", "--allowedTools", "mcp__plantmap",
        "--strict-mcp-config", "--setting-sources", "", "--permission-mode", "dontAsk",
        "--mcp-config", json.dumps({"mcpServers": {"plantmap": server}}),
        "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--max-turns", "80",
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    begin = time.time()
    with out.open("w") as f:
        p = subprocess.run(cmd, input=task, text=True, stdout=f, stderr=subprocess.PIPE, cwd=work, env=env, timeout=1500)
    shutil.rmtree(work, ignore_errors=True)
    events = [json.loads(x) for x in out.read_text().splitlines() if x.startswith("{")]
    end = next((e for e in reversed(events) if e.get("type") == "result"), {})
    calls = [c["name"].split("__")[-1] for e in events if e.get("type") == "assistant" for c in e["message"]["content"] if c.get("type") == "tool_use"]
    models = sorted({e["message"]["model"] for e in events if e.get("type") == "assistant" and "model" in e["message"]})
    return {
        "case": case, "phase": phase, "model": model, "answered_by": models, "seconds": round(time.time() - begin), "calls": len(calls),
        "by_tool": {n: calls.count(n) for n in dict.fromkeys(calls)}, "cost_usd": round(end.get("total_cost_usd", 0), 3),
        "ok": p.returncode == 0 and not end.get("is_error", True), "last_words": (end.get("result") or p.stderr or "")[:500],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("phase", choices=["map", "investigate"])
    ap.add_argument("--model", default="claude-opus-5-6")
    ap.add_argument("--cases", default=str(ROOT / "cases"), help="folder with the case.json files and maps")
    ap.add_argument("--out", help="where to write the event log")
    a = ap.parse_args()
    out = Path(a.out) if a.out else ROOT / "runs" / a.case / f"{a.phase}.jsonl"
    r = run(a.case, a.phase, a.model, out, Path(a.cases))
    out.with_suffix(".json").write_text(json.dumps(r, indent=1))
    print(json.dumps(r))
