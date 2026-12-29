"""L'uscita decisa dal modello: target mobile e chiusura quando restare non conviene più.

Lo stop a 2 ATR e i limiti dell'uscita di controllo restano: il modello può solo uscire prima. Stesse precedenze di
`regole.Trade`, che è la versione usata dal vivo.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
import polars as pl

from ml.giudice import esiti as E

_ORDINE = {"modello": 1, "fermo": 2, "tempo": 3, "fuori listino": 7}


class Giudizio(NamedTuple):
    primo: float            # target all'ingresso, in R
    quando: np.ndarray      # chiusure di candela a trade aperto
    residuo: np.ndarray     # guadagno atteso da lì in poi, in R
    target: np.ndarray      # target da lì in poi, in R dall'ingresso


def anticipa(g: Giudizio, p: E.Percorso, k: slice, lato: int, px: float, risk: float, controllo: tuple) -> tuple:
    """(candele dopo l'ingresso, istante, prezzo, motivo) della prima uscita fra quella di controllo e quelle del modello."""
    j, u_ts, _, motivo = controllo
    f = slice(k.start, min(k.start + j + 1, len(p.ts)))
    ts, o, fine, favore = p.ts[f], p.o[f], p.fine[f], (p.h if lato > 0 else p.l)[f]
    vale_da = np.searchsorted(ts, g.quando)
    target = px + lato * risk * np.concatenate([[g.primo], g.target])[np.searchsorted(vale_da, np.arange(len(ts)), "right")]
    prima = lambda m: int(np.argmax(m)) if m.any() else len(ts)
    chiude = vale_da[g.residuo < 0]
    jm, ja, jd = (int(chiude[0]) if len(chiude) else len(ts)), prima(lato * (o - target) >= 0), prima(lato * (favore - target) >= 0)
    ordine = _ORDINE.get(motivo, 0 if j < len(ts) and u_ts == ts[j] else 5)
    scelte = [(j, ordine, controllo)]
    if jm < len(ts):
        scelte.append((jm, 1, (jm, int(ts[jm]), float(o[jm]), "modello")))
    if ja < len(ts):
        scelte.append((ja, 4, (ja, int(ts[ja]), float(o[ja]), "target")))
    if jd < len(ts):
        scelte.append((jd, 6, (jd, int(fine[jd]), float(target[jd]), "target")))
    return min(scelte, key=lambda s: s[:2])[2]


def esiti(cand: pl.DataFrame, p: E.Percorso, funding: pl.DataFrame | None, costo_lato: float, fine_dati: int,
          giudizi: dict[int, Giudizio], **altro) -> pl.DataFrame:
    """Come `esiti.calcola`, ma il modello decide quando uscire. Servono i giudizi di ogni candidato."""
    return E.calcola(cand, p, funding, costo_lato, fine_dati, {}, anticipa=lambda i, *a: anticipa(giudizi[i], *a), **altro)[0]
