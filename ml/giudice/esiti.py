"""Com'è andata: ogni occasione seguita minuto per minuto con l'uscita di controllo, al netto di costi e funding.

Serve anche una riga per ogni chiusura della candela di riferimento a trade aperto ("tenuta"): quanto rende da lì in poi.
Il costo di uscita non entra in quel confronto, perché si paga comunque.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import polars as pl

from ml.giudice.costi import STRESS
from ml.giudice.regole import DAY, FERMO, MASSIMO, MIN, STOP_ATR

ATTESA = 5 * MIN  # oltre, l'ingresso non è più quello del segnale
HOUR = 3_600_000
ESITI = {"id": pl.Int64, "ingresso_ts": pl.Int64, "ingresso": pl.Float64, "uscita_ts": pl.Int64, "uscita": pl.Float64,
         "motivo": pl.String, "ore": pl.Float64, "r_lordo": pl.Float64, "r_costi": pl.Float64, "r_funding": pl.Float64,
         "funding_stimato": pl.Boolean, "r_netto": pl.Float64, "r_stress": pl.Float64, "mfe_r": pl.Float64, "mae_r": pl.Float64}
TENUTA = {"id": pl.Int64, "t": pl.Int64, "r_ora": pl.Float64, "mfe_r": pl.Float64, "mae_r": pl.Float64, "ore_aperto": pl.Float64,
          "ore_senza_record": pl.Float64, "r_residuo": pl.Float64, "mfe_residuo": pl.Float64}


class Percorso(NamedTuple):
    ts: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    fine: np.ndarray

    @classmethod
    def da(cls, d: pl.DataFrame) -> "Percorso":
        """Da candele con `close_ts`, o da candele 1m."""
        fine = d["close_ts"] if "close_ts" in d.columns else d["ts"] + MIN
        return cls(*(d[k].to_numpy() for k in ("ts", "o", "h", "l", "c")), fine.to_numpy())


def _segue(p: Percorso, i0: int, lato: int, atr: float, orologio: Callable | None):
    """(indice d'uscita o None, ts, prezzo, motivo, miglior prezzo e suo istante prima di ogni candela, fetta usata)."""
    t0, px = int(p.ts[i0]), p.o[i0]
    k = slice(i0, int(np.searchsorted(p.ts, t0 + MASSIMO)) + 1)
    ts, o, fine = p.ts[k], p.o[k], p.fine[k]
    contro, favore = (p.l[k], p.h[k]) if lato > 0 else (p.h[k], p.l[k])
    stop = px - lato * STOP_ATR * atr
    f = lato * favore
    prima = np.maximum.accumulate(np.concatenate([[lato * px], f]))[:-1]  # record prima della candela j
    nuovo = np.where(f > prima, np.arange(len(f)), -1)
    ultimo = np.concatenate([[-1], np.maximum.accumulate(nuovo)[:-1]])
    record_ts = np.where(ultimo >= 0, fine[ultimo], t0)
    oro = orologio or (lambda x: x)
    esce = lambda m: int(np.argmax(m)) if m.any() else len(m)
    j_stop = esce(lato * (np.minimum(lato * o, lato * contro) * lato - stop) <= 0)
    j_fermo = esce(oro(ts) - oro(record_ts) >= FERMO)
    j_tempo = esce(ts - t0 >= MASSIMO)
    j = min(j_stop, j_fermo, j_tempo)
    if j == len(ts):
        u = (None, None, None, None)
    elif j == j_stop and lato * (o[j] - stop) <= 0:
        u = (j, int(ts[j]), o[j], "stop")
    elif j == j_fermo:
        u = (j, int(ts[j]), o[j], "fermo")
    elif j == j_tempo:
        u = (j, int(ts[j]), o[j], "tempo")
    else:
        u = (j, int(fine[j]), stop, "stop")
    return (*u, prima * lato, record_ts, k)


def controllo(p: Percorso, i0: int, lato: int, atr: float, orologio: Callable | None = None):
    """Uscita di controllo: (candele dopo l'ingresso, istante, prezzo, motivo). Come `regole.Trade`, ma tutto insieme."""
    return _segue(p, i0, lato, atr, orologio)[:4]


class _Funding:
    """Funding pagato (negativo) o incassato fra due istanti, in unità di prezzo per un lato lungo 1."""

    def __init__(self, f: pl.DataFrame | None, p: Percorso, stima_giorno: float):
        vuoto = f is None or f.is_empty()
        self.ts = np.array([], np.int64) if vuoto else f.sort("ts")["ts"].to_numpy()
        self.stima = stima_giorno
        j = np.clip(np.searchsorted(p.fine, self.ts, "right") - 1, 0, None)  # ultimo prezzo noto al pagamento
        self.cum = np.concatenate([[0.0], np.cumsum(np.array([]) if vuoto else f.sort("ts")["rate"].to_numpy() * p.c[j])])

    def fino(self, t):
        return self.cum[np.searchsorted(self.ts, t, "right")]

    def coperto(self, a: int, b: int) -> bool:
        i, j = np.searchsorted(self.ts, [a, b], "right")
        punti = self.ts[max(i - 1, 0):j]
        return i > 0 and bool(np.all(np.diff(np.append(punti, b)) <= DAY)) and a - punti[0] <= DAY


def calcola(cand: pl.DataFrame, p: Percorso, funding: pl.DataFrame | None, costo_lato: float, fine_dati: int,
            chiusure: dict[str, np.ndarray], orologio: Callable | None = None, attesa: int = ATTESA,
            continuo: bool = True, stima_giorno: float = 0.0, anticipa: Callable | None = None) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Esito di ogni candidato (`id, t, lato, rif, atr`) e righe di tenuta. Chi non ha un ingresso valido o è ancora aperto
    a fine dati non compare. `continuo`: lo strumento tratta sempre, un'interruzione di oltre un giorno è un'uscita dal
    listino. `chiusure`: per candela di riferimento, gli istanti in cui il modello può decidere.
    `anticipa`: come il modello può uscire prima dell'uscita di controllo (vedi `uscita`)."""
    if not len(p.ts):
        return pl.DataFrame(schema=ESITI), pl.DataFrame(schema=TENUTA)
    fermate = np.flatnonzero(np.diff(p.ts) > DAY) + 1 if continuo else np.array([], np.int64)
    pagato = _Funding(funding, p, stima_giorno)
    oro = orologio or (lambda x: x)
    out, tenute = [], {k: [] for k in TENUTA}
    for id_, t, lato, rif, atr in cand.select("id", "t", "lato", "rif", "atr").iter_rows():
        i0 = int(np.searchsorted(p.ts, t))
        if i0 >= len(p.ts) or p.ts[i0] - t > attesa or not (atr is not None and atr > 0):
            continue
        v = np.searchsorted(fermate, i0, "right")
        q = Percorso(*(x[:fermate[v]] for x in p)) if v < len(fermate) else p
        j, u_ts, u_px, motivo, record, record_ts, k = _segue(q, i0, lato, atr, orologio)
        px, t0, risk = float(p.o[i0]), int(p.ts[i0]), STOP_ATR * atr
        if j is None:
            if q.fine[-1] >= fine_dati - HOUR:
                continue  # ancora aperto
            j, u_ts, u_px, motivo = len(record), int(q.fine[-1]), float(q.c[-1]), "fuori listino"
        if anticipa:
            j, u_ts, u_px, motivo = anticipa(id_, q, k, lato, px, risk, (j, u_ts, u_px, motivo))
        contro = (q.l if lato > 0 else q.h)[k][:j]
        favore = (q.h if lato > 0 else q.l)[k][:j]
        R = lambda x: lato * (x - px) / risk
        reale = pagato.coperto(t0, u_ts)
        fino = pagato.fino if reale else lambda x: pagato.stima * px * (x - t0) / DAY
        r_f = -lato * float(fino(u_ts) - fino(t0)) / risk
        lordo, costo = float(R(u_px)), -costo_lato * (px + u_px) / risk
        best = np.maximum.accumulate(np.concatenate([[0.0], R(favore)]))
        worst = np.minimum.accumulate(np.concatenate([[0.0], R(contro)]))
        out.append((id_, t0, px, u_ts, float(u_px), motivo, (u_ts - t0) / HOUR, lordo, costo, r_f, not reale, lordo + costo + r_f,
                    lordo + STRESS * costo + (STRESS if r_f < 0 else 1) * r_f, max(float(best[-1]), lordo), min(float(worst[-1]), lordo)))
        ct = chiusure.get(rif)
        if ct is None or not len(ct):
            continue
        ct = ct[np.searchsorted(ct, t0, "right"):np.searchsorted(ct, u_ts)]
        jj = np.searchsorted(q.ts[k], ct)
        ok = jj < j
        ct, jj = ct[ok], jj[ok]
        if not len(ct):
            continue
        ora = R(q.o[k][jj])
        futuro = np.maximum.accumulate(R(favore)[::-1])[::-1]
        residuo_f = -lato * (fino(u_ts) - fino(ct)) / risk
        righe = (np.full(len(ct), id_), ct, ora, best[jj], worst[jj], (ct - t0) / HOUR, (oro(ct) - oro(record_ts[jj])) / HOUR,
                 lordo - ora + residuo_f, np.maximum(futuro[jj], ora))
        for nome, val in zip(TENUTA, righe):
            tenute[nome].append(val)
    ten = pl.DataFrame({n: np.concatenate(v) for n, v in tenute.items()}, schema=TENUTA) if tenute["id"] else pl.DataFrame(schema=TENUTA)
    return pl.DataFrame(out, schema=ESITI, orient="row"), ten
