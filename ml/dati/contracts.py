"""Valore dei contratti nel 2021-23: quanta moneta c'è in un contratto, anche per le monete poi rimosse.

Prima del 21/8/2023 i file OKX danno gli scambi solo in contratti. Il valore si legge dalle risposte originali di OKX
conservate giorno per giorno nell'archivio pubblico crypto-crawler/crypto-market-raw-data (licenza Apache 2.0).
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import httpx
import polars as pl

from ml import settings

REPO = "crypto-crawler/crypto-market-raw-data"
TREE = f"https://api.github.com/repos/{REPO}/git/trees/HEAD?recursive=1"
RAW = f"https://raw.githubusercontent.com/{REPO}/HEAD/"
STEP, UNTIL = timedelta(10), date(2023, 9, 15)  # una fotografia ogni 10 giorni; dopo il 21/8/2023 basta il file OKX
_FILE = re.compile(r"^data/(?:okex\.swap|okx\.SWAP)\.(\d{4}-\d\d-\d\d)\.json$")
SCHEMA = {"inst": pl.String, "day": pl.Date, "ct_val": pl.Float64}


def parse_snapshot(raw: bytes) -> dict[str, float]:
    """Strumento → moneta per contratto, solo perpetual USDT. Il formato è cambiato nel 2021."""
    out = {}
    for r in json.loads(raw):
        name = r.get("instId") or r.get("instrument_id") or ""
        val = r.get("ctVal") or r.get("contract_val")
        if name.endswith("-USDT-SWAP") and val:
            out[name] = float(val) * float(r.get("ctMult") or 1)
    return out


def pick(paths: list[str]) -> dict[date, str]:
    days = sorted((date.fromisoformat(m[1]), p) for p in paths if (m := _FILE.match(p)))
    out: dict[date, str] = {}
    last = None
    for d, p in days:
        if d <= UNTIL and (last is None or d - last >= STEP):
            out[d], last = p, d
    return out


def refresh(client: httpx.Client, root: Path = settings.DATA) -> pl.DataFrame:
    tree = client.get(TREE).raise_for_status().json()
    if tree["truncated"]:
        raise ValueError("elenco dell'archivio incompleto")
    rows = []
    for d, p in pick([t["path"] for t in tree["tree"]]).items():
        rows += [(k, d, v) for k, v in parse_snapshot(client.get(RAW + p).raise_for_status().content).items()]
    df = pl.DataFrame(rows, schema=SCHEMA, orient="row").sort("inst", "day")
    root.mkdir(parents=True, exist_ok=True)
    df.write_parquet(root / "contratti.parquet")
    return df


def load(root: Path = settings.DATA) -> pl.DataFrame:
    return pl.read_parquet(root / "contratti.parquet")
