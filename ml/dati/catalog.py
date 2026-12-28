"""Catalogo degli strumenti OKX di oggi: tipo di asset, valore del contratto, lotto, data di quotazione."""
from __future__ import annotations

from pathlib import Path

import httpx
import polars as pl

from ml import settings

API = "https://www.okx.com/api/v5"
CAT = {"1": "crypto", "3": "azioni", "4": "materie"}


def parse(swap: list[dict], futures: list[dict]) -> pl.DataFrame:
    rows = []
    for d in swap + futures:
        xperp = "_XPERP" in d["instId"]
        if d.get("state") != "live" or not (xperp or d["instId"].endswith("-USDT-SWAP")):
            continue
        rows.append((d["instId"], d["instId"].split("-")[0], "xperp" if xperp else "swap",
                     CAT.get(d.get("instCategory") or "1", "altro"), float(d["ctVal"]), float(d["lotSz"]), int(d["listTime"] or 0)))
    return pl.DataFrame(rows, schema={"inst": pl.String, "base": pl.String, "kind": pl.String, "cat": pl.String,
                                      "ct_val": pl.Float64, "lot": pl.Float64, "list_ms": pl.Int64}, orient="row")


def refresh(client: httpx.Client, root: Path = settings.DATA) -> pl.DataFrame:
    def get(kind):
        r = client.get(f"{API}/public/instruments", params={"instType": kind})
        r.raise_for_status()
        js = r.json()
        if js.get("code") != "0" or not js.get("data"):
            raise RuntimeError(f"OKX instruments {kind}: {js.get('code')} {js.get('msg')}")
        return js["data"]
    df = parse(get("SWAP"), get("FUTURES"))
    root.mkdir(parents=True, exist_ok=True)
    df.write_parquet(root / "catalogo.parquet")
    return df
