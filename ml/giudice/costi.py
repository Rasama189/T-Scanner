"""Costi di un trade: commissione, metà dello spread e slittamento per ogni lato."""
from __future__ import annotations

import statistics

STRESS = 1.5


def lato(spread_pct: float, cfg: dict) -> float:
    """Costo di un lato come frazione del prezzo."""
    return (cfg["taker_pct_lato"] + spread_pct / 2 + cfg["slittamento_pct_lato"]) / 100


def spread(mediane: dict[str, dict], classi: dict[str, str]) -> tuple[dict[str, float], dict[str, float]]:
    """Spread per asset dagli X-Perp e, per chi non ne ha uno, il 75° percentile della sua classe: prudente."""
    per_asset = {k.split("-")[0]: v["spread_pct"] for k, v in mediane.items()}
    gruppi: dict[str, list[float]] = {}
    for b, s in per_asset.items():
        gruppi.setdefault(classi.get(b, "crypto"), []).append(s)
    return per_asset, {c: statistics.quantiles(v, n=4, method="inclusive")[2] if len(v) > 1 else v[0] for c, v in gruppi.items()}
