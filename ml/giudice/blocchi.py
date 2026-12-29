"""Come si divide il tempo: allenamento, calibrazione, prova, e gli ultimi mesi sigillati.

Le date sono fissate prima di vedere qualunque risultato e non si toccano. Un trade sta in una parte solo se si apre
almeno 11 giorni prima della successiva e si è chiuso prima che inizi.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple

import polars as pl

DAY = 86_400_000
SCARTO = 11 * DAY


def _ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)


def _mesi(d: date, n: int) -> date:
    return date(d.year + (d.month - 1 + n) // 12, (d.month - 1 + n) % 12 + 1, 1)


# classe: (inizio, mesi del primo allenamento, sigillo). "altri" inizia con lo storico orario di Yahoo
_PIANO = {"crypto": (date(2021, 12, 1), 18, date(2026, 6, 28)), "altri": (date(2024, 2, 1), 12, date(2026, 9, 28))}
SIGILLO = {k: _ms(v[2]) for k, v in _PIANO.items()}


class Blocco(NamedTuple):
    allena: tuple[int, int]
    calibra: tuple[int, int]
    prova: tuple[int, int]
    sigillo: int


def schema(classe: str) -> list[Blocco]:
    """Prove di 3 mesi una dopo l'altra, ognuna preceduta da 2 mesi di calibrazione. L'ultima si ferma al sigillo."""
    inizio, mesi, sigillo = _PIANO[classe]
    out, prova = [], _mesi(inizio, mesi + 2)
    while prova + timedelta(30) <= sigillo:
        cal, fine = _mesi(prova, -2), min(_mesi(prova, 3), sigillo)
        out.append(Blocco((_ms(inizio), _ms(cal)), (_ms(cal), _ms(prova)), (_ms(prova), _ms(fine)), _ms(sigillo)))
        prova = _mesi(prova, 3)
    return out


def dividi(d: pl.DataFrame, b: Blocco) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Righe con `t` e `uscita_ts`. L'allenamento prende tutto il passato, anche prima dell'inizio del piano."""
    t, u = pl.col("t"), pl.col("uscita_ts")
    prima = lambda limite: (t <= limite - SCARTO) & (u < limite)
    return (d.filter(prima(b.calibra[0])), d.filter((t >= b.calibra[0]) & prima(b.prova[0])),
            d.filter((t >= b.prova[0]) & (t < b.prova[1]) & (u < b.sigillo)))
