"""Download the public data the five cases are made from, about 240 MB, into ~/.cache/plantmap/raw."""

from __future__ import annotations

import io
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from plantmap.data import HOME

RAW = HOME / "raw"
ZENODO = "https://zenodo.org/api/records/{}/files/{}/content"
FILES = {
    "lathe.zip": ZENODO.format(15876410, "dataset_causRCA.zip"),
    "metropt3.zip": "https://archive.ics.uci.edu/static/public/791/metropt+3+dataset.zip",
    "gecco.csv": ZENODO.format(3884398, "1_gecco2018_water_quality.csv"),
    "rules.pdf": ZENODO.format(3884398, "3_Rules_GECCO_Industrial_Challenge_2018.pdf"),
    "WELL-00003_20141122190000.parquet": "https://raw.githubusercontent.com/petrobras/3W/main/dataset/2/WELL-00003_20141122190000.parquet",
    "dataset.ini": "https://raw.githubusercontent.com/petrobras/3W/main/dataset/dataset.ini",
}
# The heating archive is 267 MB and only these files are needed, so they are read out of it from a distance.
HEATING = ZENODO.format(19496480, "predist_dataset.zip")
HEATING_FILES = {
    "README.md": "README.md",
    "manufacturer 1/faults.csv": "faults.csv",
    "manufacturer 1/disturbances.csv": "disturbances.csv",
    "manufacturer 1/feature_descriptions.csv": "feature_descriptions.csv",
    "manufacturer 1/configuration_types.csv": "configuration_types.csv",
    "manufacturer 1/operational_data/substation_7.csv": "m1_7.csv",
    "manufacturer 1/operational_data/substation_10.csv": "m1_10.csv",
    "manufacturer 1/operational_data/substation_18.csv": "m1_18.csv",
}


def fetch(url: str, headers: dict | None = None, tries: int = 5) -> bytes:
    """The data sites can be slow, so ask again a few times before giving up."""
    for n in range(1, tries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=60) as r:
                return r.read()
        except OSError as e:
            if n == tries:
                raise
            print(f"{e}, trying again ({n} of {tries - 1})", flush=True)
            time.sleep(3 * n)
    raise AssertionError


class Remote(io.RawIOBase):
    """A file on a web server that can be read in pieces."""

    def __init__(self, url: str):
        self.url, self.at = url, 0
        # Asking for one byte also tells the full size, as in "bytes 0-0/266814500".
        for n in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=0-0"}), timeout=60) as r:
                    self.size = int(r.headers["Content-Range"].split("/")[1])
                return
            except OSError:
                if n == 4:
                    raise
                time.sleep(3 * (n + 1))

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.at

    def seek(self, offset: int, whence: int = 0) -> int:
        self.at = offset + (0, self.at, self.size)[whence]
        return self.at

    def readinto(self, buffer) -> int:
        n = min(len(buffer), self.size - self.at)
        if n <= 0:
            return 0
        data = fetch(self.url, {"Range": f"bytes={self.at}-{self.at + n - 1}"})
        buffer[: len(data)] = data
        self.at += len(data)
        return len(data)


def save(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    part.rename(path)
    print(f"{path.name}  {len(data) / 1e6:.1f} MB", flush=True)


def whole(name: str, url: str) -> None:
    if not (RAW / name).exists():
        save(RAW / name, fetch(url))


def from_archive(member: str, name: str) -> None:
    if not (RAW / "heat" / name).exists():
        with zipfile.ZipFile(io.BufferedReader(Remote(HEATING), 1 << 20)) as z:
            save(RAW / "heat" / name, z.read(member))


if __name__ == "__main__":
    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(whole, n, u) for n, u in FILES.items()] + [pool.submit(from_archive, m, n) for m, n in HEATING_FILES.items()]
        for j in jobs:
            j.result()
