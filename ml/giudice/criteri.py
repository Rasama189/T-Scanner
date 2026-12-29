"""I 7 criteri della sezione 7 del progetto, bloccati il 28 dicembre 2026. Vanno superati tutti."""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
import polars as pl

SETTIMANA = 7 * 86_400_000
FIDUCIA = 0.983
RIPETIZIONI = 10_000


class Criterio(NamedTuple):
    numero: int
    nome: str
    passa: bool
    valore: dict[str, float]


def intervallo(r: np.ndarray, t: np.ndarray, fiducia: float, n: int = RIPETIZIONI, seme: int = 1) -> tuple[float, float]:
    """Intervallo della media ripescando settimane intere: i trade di una stessa settimana non sono indipendenti."""
    _, w = np.unique(np.asarray(t) // SETTIMANA, return_inverse=True)
    somma, quanti = np.bincount(w, np.asarray(r, float)), np.bincount(w)
    g, medie = np.random.default_rng(seme), []
    for _ in range(0, n, 1000):
        i = g.integers(0, len(somma), (1000, len(somma)))
        medie.append(somma[i].sum(1) / quanti[i].sum(1))
    a, b = np.quantile(np.concatenate(medie), [(1 - fiducia) / 2, (1 + fiducia) / 2])
    return float(a), float(b)


def valuta(presi: pl.DataFrame, blocchi: int, tutti: float, senza_giudice: float, casuali: np.ndarray) -> list[Criterio]:
    """`presi`: trade con `id, asset, blocco, t, r_netto, r_stress, prob`. `tutti`: media di ogni segnale di prova.
    `senza_giudice`: media dello stesso conto senza giudice. `casuali`: medie delle simulazioni con ingressi a caso."""
    nomi = ["Rendimento medio netto sopra zero, con certezza del 98,3%", "Positivo in almeno il 60% dei blocchi", "Positivo con costi × 1,5",
            "Meglio del 95% degli ingressi casuali", "Meglio di prendere tutti i segnali", "Probabilità dichiarata entro 5 punti dalla realtà",
            "Almeno 300 trade, nessun asset oltre il 30% del profitto, non negativo senza i 5 migliori"]
    if presi.is_empty():
        return [Criterio(k + 1, n, False, {"trade": 0.0}) for k, n in enumerate(nomi)]
    r = presi["r_netto"]
    m = float(r.mean())
    basso, alto = intervallo(r.to_numpy(), presi["t"].to_numpy(), FIDUCIA)
    positivi = presi.group_by("blocco").agg(pl.col("r_netto").mean()).filter(pl.col("r_netto") > 0).height / blocchi
    stress, battuti = float(presi["r_stress"].mean()), float((np.asarray(casuali) < m).mean()) if len(casuali) else 0.0
    dichiarata, reale = float(presi["prob"].mean()), float((r > 0).mean())
    totale, migliore = float(r.sum()), float(presi.group_by("asset").agg(pl.col("r_netto").sum())["r_netto"].max())
    quota = migliore / totale if totale > 0 else float("inf")
    resto = float(r.sort(descending=True)[5:].sum())
    v = [(basso > 0, {"media": m, "basso": basso, "alto": alto}), (positivi >= 0.6, {"quota": positivi}), (stress > 0, {"media": stress}),
         (battuti > 0.95, {"battuti": battuti, "media_casuali": float(np.mean(casuali)) if len(casuali) else float("nan")}),
         (m > max(tutti, senza_giudice), {"media": m, "tutti": tutti, "senza_giudice": senza_giudice}),
         (abs(dichiarata - reale) <= 0.05, {"dichiarata": dichiarata, "reale": reale}),
         (presi.height >= 300 and quota <= 0.3 and resto >= 0, {"trade": float(presi.height), "quota_asset": quota, "senza_migliori": resto})]
    return [Criterio(k + 1, n, bool(p), x) for k, (n, (p, x)) in enumerate(zip(nomi, v))]
