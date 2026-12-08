"""Contesto 4h: in che regime è lo strumento sulle candele da 4 ore, con le regole della variante di AlphaTrend 4h
che ha retto il test (EMA200 e AlphaTrend con moltiplicatore 1,0 e periodo 42).

Per ogni candela 4h chiusa:
  +1 rialzo   chiusura sopra l'EMA200 e AlphaTrend girato al rialzo
  -1 ribasso  chiusura sotto l'EMA200 e AlphaTrend girato al ribasso
   0 misto    i due non concordano
  None        storia insufficiente (meno di 200 candele, o AlphaTrend non ha ancora preso un verso)

Il verso di AlphaTrend è quello dell'ultimo incrocio della linea con se stessa di 2 candele prima (lo stesso incrocio
da cui nascono BUY e SELL). Si usano gli incroci e non i soli BUY/SELL filtrati dello script: in un trend lungo senza
inversioni lo script non dà segnali, ma il verso della linea è chiaro lo stesso.

Lo stato di una candela vale dalla sua chiusura alla chiusura della successiva: su un grafico più corto o su un
segnale non si guarda mai una candela 4h ancora aperta."""
from __future__ import annotations

import math
from bisect import bisect_right

from backend.backtest.strategies import alphatrend
from backend.indicators.core import ema_series

H4 = 14_400_000
# parametri fissi, quelli della variante che ha retto il test (vedi sopra): non seguono più il profilo AlphaTrend 4h,
# che dal 2026-12-08 manda i segnali dell'indicatore con i parametri di Leo (0,1 e 11) e senza EMA200
EMA_LEN = 200
AT_MULT = 1.0
AT_PERIOD = 42
# candele 4h ferme da più di così (download fallito, strumento sospeso): meglio nessun contesto che uno vecchio.
# Tre giorni coprono il fine settimana dei perpetual sulle azioni.
STALE_MS = 3 * 86_400_000


def states(h4: list[list[float]]) -> list[int | None]:
    """Stato del contesto per ogni candela 4h chiusa [ts,o,h,l,c,vol] (ordine crescente)."""
    if not h4:
        return []
    ema = ema_series([c[4] for c in h4], EMA_LEN)
    at, _ = alphatrend(h4, AT_MULT, AT_PERIOD)
    out: list[int | None] = []
    at_dir = 0
    for i, c in enumerate(h4):
        if i >= 3:
            if at[i] > at[i - 2] and at[i - 1] <= at[i - 3]:
                at_dir = 1
            elif at[i] < at[i - 2] and at[i - 1] >= at[i - 3]:
                at_dir = -1
        if math.isnan(ema[i]) or not at_dir:
            out.append(None)
            continue
        trend = 1 if c[4] > ema[i] else -1
        out.append(trend if trend == at_dir else 0)
    return out


def state_at(h4: list[list[float]], st: list[int | None], ts: int) -> int | None:
    """Contesto valido all'istante ts: lo stato dell'ultima candela 4h già chiusa in quel momento."""
    i = bisect_right([c[0] + H4 for c in h4], ts) - 1
    if i < 0 or ts - (h4[i][0] + H4) > STALE_MS:
        return None
    return st[i]


def segments(h4: list[list[float]], st: list[int | None]) -> list[list]:
    """Tratti [da quando (ms), stato] per la fascia del grafico: stati uguali di fila uniti in un tratto solo."""
    out: list[list] = []
    for c, s in zip(h4, st):
        if not out or out[-1][1] != s:
            out.append([int(c[0]) + H4, s])
    return out


def relation(state: int | None, side: str) -> str | None:
    """Il contesto rispetto alla direzione di un'operazione: "pro", "contro", "misto" (None se non c'è)."""
    if state is None:
        return None
    if state == 0:
        return "misto"
    return "pro" if state == (1 if side == "long" else -1) else "contro"
