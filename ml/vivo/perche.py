"""Perché il giudice ha dato quel voto: quanto ha contato ogni gruppo di variabili, in R. La somma è il guadagno atteso."""
from __future__ import annotations

import numpy as np
import polars as pl

from ml.giudice.modello import Stima, matrice
from ml.vivo.parole import GRUPPI


def contributi(s: Stima, riga: pl.DataFrame) -> tuple[float, dict[str, float]]:
    """Punto di partenza e contributo di ogni variabile, già resi prudenti come la previsione."""
    x = matrice(riga, s.colonne)
    k = np.mean([a.predict(x, pred_contrib=True) for a in s.modello.alberi], axis=0)[0]
    return s.media + s.b * (float(k[-1]) - s.media), dict(zip(s.colonne, (s.b * k[:-1]).tolist()))


def motivi(s: Stima, riga: pl.DataFrame, gruppi: dict = GRUPPI) -> dict:
    base, val = contributi(s, riga)
    voci = []
    for g, (nome, parole) in gruppi.items():
        mie = [v for v in parole if v in val]
        if mie:
            top = max(mie, key=lambda v: abs(val[v]))
            voci.append({"gruppo": g, "nome": nome, "r": round(sum(val[v] for v in mie), 4), "soprattutto": parole[top]})
    return {"base": round(base, 4), "voci": sorted(voci, key=lambda v: -abs(v["r"]))}
