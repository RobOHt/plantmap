# Plantmap

**Live demo:** <https://roboht.github.io/plantmap/>

An MCP server for finding out why a machine failed. Claude gets a problem, the raw files and a map of what the plant's signals mean. It solves the problem and publishes what it found.

The dashboard shows five cases. Three are solved. Two are at the start, with the problem, the files and the map in place.

## How it works

1. **It starts with a problem**, such as "The lathe stopped twice on the same oil pressure alarm. Is oil leaking, or is a sensor wrong?"
2. **The map is already there.** It lists the things that matter for the problem (a pump, a sensor, an alarm) and how they connect. At a real plant, its own people would have made it.
3. **Claude solves the problem** with the map and the recordings, and publishes a page inside the dashboard.

In this demo Claude made the maps beforehand, from the same raw files, to stand in for the plant's own.

## What keeps it honest

| Rule | How the server enforces it |
|---|---|
| Every link on the map has proof | A quote has to be in the file, at a line the server finds itself. A data proof is a query that the server runs. |
| Every number in the finding is right | Claude sends a query with each number and date. The server runs them all and refuses the page if one is off, or if a number has no query. |
| Charts show the real recording | Claude picks the signals and the time. The server draws the lines. |
| Nothing at the plant changes | The database opens read-only, and only `SELECT` runs. |
| A finding can't harm the dashboard | No scripts, links or outside files are allowed in the page, and it is shown in a locked frame. |

In the compressor case the server refused the page twice before every date matched the log.

## The five cases

| Case | Where the problem comes from | What was taken out before Claude saw it |
|---|---|---|
| Lathe | Fault tests 8 and 9 from [causRCA](https://zenodo.org/records/15876410) (Apache 2.0), a test set for finding out why machines fail | Fault labels, the experts' map |
| Compressor | Real failures from [MetroPT-3](https://archive.ics.uci.edu/dataset/791/metropt+3+dataset) (CC BY 4.0). IBM's [AssetOpsBench](https://huggingface.co/datasets/ibm-research/AssetOpsBench) asks about the same compressor in questions 1001 to 1015. | The failure list. All dates were moved by 312 weeks, so a model can't rely on its memory of this dataset. |
| Heating | Customer complaints 1, 49 and 67 from [PreDist](https://zenodo.org/records/19496480) (CC BY 4.0), a dataset for spotting heating faults early | The technicians' notes, and everything after the complaint |
| Water | The [GECCO 2018](https://zenodo.org/records/3884398) contest (CC BY 4.0) on finding changes in drinking water, also proposed as [Terminal-Bench Science no. 3160](https://github.com/harbor-framework/terminal-bench-science/pull/3160) | The column that marks events |
| Oil well | One recording from Petrobras's [3W Dataset](https://github.com/petrobras/3W) (CC BY 4.0), for spotting trouble in offshore wells | The label columns |

The questions themselves were written for this demo. The yellow box in the dashboard quotes each source's own purpose next to them.

The two lathe stops come from the machine's real controller connected to a simulated machine. Some events in the water data are simulated. The rest was recorded on real equipment.

## Results

Claude Opus 5.6, one recorded run per case, compared with answers it never saw.

| Case | Right | Checked against |
|---|---|---|
| Lathe | 2 of 2 causes | The dataset's fault labels |
| Compressor | All 4 known leaks, each start within 23 minutes. It also found 6 periods that look the same but aren't on the list. | The train company's failure list |
| Heating | 2 of 3 causes, 3 of 3 start times. At station 7 it had the right day but blamed the pump. It was a valve. | The technicians' notes |

**The map did not make Claude more accurate.** I ran each solved case three times with the map and three times without it, and the findings were about the same. Every run blamed the pump at station 7, and two of the runs without the map also named valves. That may be because the stand-in maps were made from the same files Claude could read anyway. A map from the plant's own people could hold things that are in no file, but this demo doesn't test that. The runs are in `runs/compare/`.

## Run it

```bash
uv sync
uv run python scripts/download.py                      # about 240 MB of public data
uv run python scripts/prepare_cases.py                 # needs pdftotext (brew install poppler)
claude mcp add plantmap -- uv run --directory "$PWD" plantmap serve lathe
```

Then ask Claude Code to use the `investigate` prompt. The map is in `cases/lathe/map.db`. To make a stand-in map for a new case, use the `map_the_plant` prompt first and accept it with `uv run plantmap review <case>`.

```bash
uv run python scripts/build_site.py                    # writes dist/plantmap.html, one file that opens without a server
uv run pytest                                          # the server, the checks and the charts
uv run --with playwright python tests/browser_check.py # clicks through the page in a browser
```

`build_site.py` also writes `dist/live/`, a version that only works as an artifact on claude.ai. There a case can be solved live in the page, through the viewer's own Claude account. That run is simpler than the recorded ones: Claude gets the signals as averages over short slices of time instead of asking the server, and nobody checks its numbers. A second Claude then marks the finding against the real answer. The code is in `live/`, and `tests/live_check.py` tests it with recorded replies.

## Limits

- The dashboard replays recorded runs. It isn't connected to a live plant, and there is no live OPC UA source yet.
- The maps are stand-ins made by Claude. Those of the solved cases were checked with the datasets' own papers and notes, not by a plant engineer.
- The place of each symbol on the map is set by hand in `layout/`.

## Earlier demo

[PlantProof](https://roboht.github.io/plant-proof/) ([code](https://github.com/RobOHt/plant-proof)) came first. It shows the same idea on two made-up plants, with fixed rules and no AI inside.

## Credits

The code is under the MIT License. Data: the authors of the five datasets above, under their own licenses. Fonts: a renamed subset of D-DIN (Datto Inc.) and D-DIN-PRO (CyberFei), and B612 Mono (The B612 Project Authors), all under the SIL Open Font License 1.1. License texts are in `licenses/`.
