"""Turn the public datasets into five cases, each with only the files a person on site would have.

Everything that gives the answer away is taken out here, and `case.json` says what was changed.
Run scripts/download.py first. It puts the raw files in ~/.cache/plantmap/raw.

    uv run python scripts/prepare_cases.py            # all five
    uv run python scripts/prepare_cases.py lathe well # some of them
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from datetime import timedelta
from pathlib import Path

import pandas as pd

from plantmap.data import HOME

ROOT = Path(__file__).resolve().parents[1]
CACHE = HOME
RAW = CACHE / "raw"

SOURCES = {
    "lathe": "https://zenodo.org/records/15876410",
    "compressor": "https://archive.ics.uci.edu/dataset/791/metropt+3+dataset",
    "heating": "https://zenodo.org/records/19496480",
    "water": "https://zenodo.org/records/3884398",
    "well": "https://github.com/petrobras/3W",
}

# The compressor data is well known, so a model may remember when the failures were.
# Moving every date by whole weeks keeps weekdays and times of day intact.
COMPRESSOR_SHIFT = timedelta(weeks=312)


def folder(case: str) -> Path:
    out = CACHE / "cases" / case / "files"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    return out


def load(case: str, tables: dict[str, pd.DataFrame], recordings: list[dict]) -> None:
    """Write the data tables, plus a list of recordings that says how to find a signal in each."""
    db = CACHE / "cases" / case / "data.db"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    for name, frame in tables.items():
        frame.to_sql(name, con, index=False)
    for r in recordings:
        con.execute(f'CREATE INDEX "ix_{r["table"]}" ON "{r["table"]}" ("{r["time"]}")')
    pd.DataFrame(recordings).to_sql("recordings", con, index=False)
    con.commit()
    con.close()


def lathe() -> None:
    out = folder("lathe")
    z = zipfile.ZipFile(RAW / "lathe.zip")

    def member(suffix: str) -> bytes:
        name = next(n for n in z.namelist() if n.endswith(suffix) and "__MACOSX" not in n)
        return z.read(name)

    parts = {
        "signal_list.csv": "expert_graph/all_nodes.csv",
        "stop_a.csv": "exp_8/run_1/faultDataset_hydraulics_exp8_run_1.csv",
        "stop_b.csv": "exp_9/run_1/faultDataset_hydraulics_exp9_run_1.csv",
        "normal_run.csv": "real_op/dataset_real_op_28610.csv",
    }
    for name, source in parts.items():
        (out / name).write_bytes(member(source))
    # The experts' map is the answer key for the links. It stays out of the case folder.
    key = CACHE / "answers" / "lathe"
    key.mkdir(parents=True, exist_ok=True)
    (key / "expert_links.csv").write_bytes(member("expert_graph/all_edges.csv"))

    tables = {n[:-4]: pd.read_csv(out / n) for n in ("stop_a.csv", "stop_b.csv", "normal_run.csv")}
    tables["signal_list"] = pd.read_csv(out / "signal_list.csv")
    rec = [
        {"name": n, "table": n, "time": "time_s", "layout": "long", "tag_column": "node", "value_column": "value", "unit": "s"}
        for n in ("stop_a", "stop_b", "normal_run")
    ]
    load("lathe", tables, rec)


def compressor() -> None:
    out = folder("compressor")
    z = zipfile.ZipFile(RAW / "metropt3.zip")
    frame = pd.read_csv(io.BytesIO(z.read("MetroPT3(AirCompressor).csv")), dtype=str)
    frame = frame.rename(columns={frame.columns[0]: ""})
    moved = pd.to_datetime(frame["timestamp"]) + COMPRESSOR_SHIFT
    frame["timestamp"] = moved.dt.strftime("%Y-%m-%d %H:%M:%S")
    frame.to_csv(out / "compressor_log.csv", index=False, quoting=csv.QUOTE_MINIMAL)

    pdf = CACHE / "metro_description.pdf"
    pdf.write_bytes(z.read("Data Description_Metro.pdf"))
    text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    # Keep the signal descriptions. Drop the title, authors, papers and the table of failures.
    notes = text.split("Attribute Information:")[1].split("Failure Information:")[0]
    notes = notes.replace("from February to August 2020 ", "").replace("\f", "\n")
    (out / "signal_notes.txt").write_text("Signals\n" + re.sub(r"\n{3,}", "\n\n", notes).strip() + "\n")

    table = frame.drop(columns=[""]).rename(columns={"timestamp": "time"})
    for c in table.columns[1:]:
        table[c] = pd.to_numeric(table[c])
    rec = [{"name": "compressor_log", "table": "compressor_log", "time": "time", "layout": "wide", "tag_column": None, "value_column": None, "unit": "date"}]
    load("compressor", {"compressor_log": table}, rec)


# Station: first day to keep, and the minute the complaint came in. Nothing after that is kept.
HEATING_WINDOWS = {
    7: ("2017-01-01", "2017-11-26 13:15:00"),
    10: ("2014-03-01", "2014-05-04 14:44:00"),
    18: ("2019-03-01", "2019-05-04 07:19:00"),
}


def heating() -> None:
    out = folder("heating")
    raw = RAW / "heat"
    faults = pd.read_csv(raw / "faults.csv", sep=";")
    rows = []
    for station, (_, report) in HEATING_WINDOWS.items():
        f = faults[(faults["substation ID"] == station) & (faults["Report date"] == report)]
        assert len(f) == 1, station
        rows.append(f.iloc[0])
    # Only what the caller said. The technician's finding and the fault label are the answer.
    calls = pd.DataFrame(rows)[["substation ID", "Report date", "Problem EN"]]
    calls.to_csv(out / "complaints.csv", sep=";", index=False)

    visits = pd.read_csv(raw / "disturbances.csv", sep=";")
    keep = visits[visits["substation ID"].isin(HEATING_WINDOWS)]
    # Visits are logged by day, so one on the day of the complaint may be the repair itself.
    keep = keep[[r["Event start"] < HEATING_WINDOWS[r["substation ID"]][1][:10] for _, r in keep.iterrows()]]
    keep.to_csv(out / "visit_log.csv", sep=";", index=False)

    shutil.copy(raw / "feature_descriptions.csv", out / "signal_names.csv")
    types = pd.read_csv(raw / "configuration_types.csv", sep=";")
    types[types["substation ID"].isin(HEATING_WINDOWS)].to_csv(out / "station_types.csv", sep=";", index=False)

    readme = (raw / "README.md").read_text()
    names = readme.split("The column names have been standardized for both datasets. ")[1].split("### configuration_types.csv")[0]
    kinds = readme.split("The configuration type can be one of the following:")[1].split("## Anomalies")[0]
    plant = "All substations are indirectly connected to the district heating network" + readme.split("All substations are indirectly connected to the district heating network")[1].split("A list of substation")[0]
    visit = "‘Tasks’ refer to maintenance actions only" + readme.split("‘Tasks’ refer to maintenance actions only")[1].split("Disturbances can be used")[0]
    (out / "reading_guide.txt").write_text(
        f"The stations\n{plant.strip()}\n\nColumn names\n{names.strip()}\n\nStation types\n{kinds.strip()}\n\nVisit log\n{visit.strip()}\n"
    )

    tables, rec = {}, []
    for station, (start, report) in HEATING_WINDOWS.items():
        name = f"station_{station}"
        frame = pd.read_csv(raw / f"m1_{station}.csv", sep=";", dtype=str)
        frame = frame[(frame["timestamp"] >= start) & (frame["timestamp"] <= report)]
        frame.to_csv(out / f"{name}.csv", sep=";", index=False)
        frame = frame.rename(columns={"timestamp": "time"})
        for c in frame.columns[1:]:
            frame[c] = pd.to_numeric(frame[c])
        tables[name] = frame
        rec.append({"name": name, "table": name, "time": "time", "layout": "wide", "tag_column": None, "value_column": None, "unit": "date"})
    tables["visit_log"] = keep
    tables["complaints"] = calls
    load("heating", tables, rec)


def water() -> None:
    out = folder("water")
    frame = pd.read_csv(RAW / "gecco.csv", dtype=str, keep_default_na=False).drop(columns=["EVENT"])
    frame = frame.rename(columns={frame.columns[0]: ""})
    frame.to_csv(out / "water_log.csv", index=False)
    text = subprocess.run(["pdftotext", "-layout", str(RAW / "rules.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    where = text.split("For the monitoring of the water quality,")[1].split("2.2   Training- and Test-Datasets")[0]
    where = re.sub(r"\n\s+gecco 2018 industrial challenge\s+\d+", "", where)
    table = " Column name        Description" + text.split(" Column name        Description")[1].split(" EVENT ")[0]
    plain = subprocess.run(["pdftotext", str(RAW / "rules.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    kinds = "Given is the amount of" + re.sub(r"\s+", " ", plain).split("Given is the amount of")[1].split("Table 1 gives an overview")[0]
    (out / "sensor_notes.txt").write_text(
        "Where the sensors are\nFor the monitoring of the water quality," + re.sub(r"\n{2,}", "\n", where).rstrip() + "\n\nColumns\n" + table.rstrip() + "\n\nNotes\n" + kinds.strip() + "\n"
    )
    t = frame.drop(columns=[""]).rename(columns={"Time": "time"})
    for c in t.columns[1:]:
        t[c] = pd.to_numeric(t[c], errors="coerce")
    rec = [{"name": "water_log", "table": "water_log", "time": "time", "layout": "wide", "tag_column": None, "value_column": None, "unit": "date"}]
    load("water", {"water_log": t}, rec)


def well() -> None:
    out = folder("well")
    frame = pd.read_parquet(RAW / "WELL-00003_20141122190000.parquet").drop(columns=["class", "state"])
    frame = frame.reset_index()
    frame["timestamp"] = frame["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    frame.to_csv(out / "well_log.csv", index=False)
    ini = (RAW / "dataset.ini").read_text().split("[PARQUET_FILE_PROPERTIES]")[1].split("# Common properties")[0]
    lines = [x for x in ini.strip().splitlines() if x and not x.startswith(("class ", "state ", "#"))]
    (out / "signal_names.ini").write_text("[SIGNALS]\n" + "\n".join(lines) + "\n")
    rec = [{"name": "well_log", "table": "well_log", "time": "time", "layout": "wide", "tag_column": None, "value_column": None, "unit": "date"}]
    load("well", {"well_log": frame.rename(columns={"timestamp": "time"})}, rec)


CASES = {"lathe": lathe, "compressor": compressor, "heating": heating, "water": water, "well": well}

if __name__ == "__main__":
    for name in sys.argv[1:] or CASES:
        CASES[name]()
        out = CACHE / "cases" / name / "files"
        print(name, json.dumps({p.name: p.stat().st_size for p in sorted(out.iterdir())}))
