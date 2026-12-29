"""Le regole di un trade, una candela alla volta. È lo stesso oggetto per lo storico e per i conti paper.

- Stop a 2 ATR della candela di riferimento: può solo avvicinarsi.
- Uscita di controllo: 48 ore senza un nuovo miglior prezzo, massimo 10 giorni.
- Se stop e target cadono nella stessa candela, conta lo stop. Se la candela apre già oltre, si paga l'apertura.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import NamedTuple

import numpy as np

MIN, DAY = 60_000, 86_400_000
STOP_ATR = 2.0
FERMO = 48 * 3_600_000
MASSIMO = 10 * DAY
_SABATO = 2 * DAY  # 3 gennaio 1970


def senza_fine_settimana(ts):
    """Orologio che si ferma sabato e domenica (UTC), per gli asset di borsa. Accetta un istante o un array."""
    dal = ts - _SABATO
    return ts - (dal // (7 * DAY) * 2 * DAY + np.minimum(dal % (7 * DAY), 2 * DAY))


class Uscita(NamedTuple):
    ts: int
    prezzo: float
    motivo: str  # stop, target, modello, fermo, tempo


class Trade:
    def __init__(self, lato: int, t0: int, prezzo: float, atr: float, orologio: Callable | None = None):
        if not (atr > 0 and math.isfinite(atr)):
            raise ValueError(f"ATR non valido: {atr}")
        self.lato, self.t0, self.prezzo, self.rischio = lato, t0, prezzo, STOP_ATR * atr
        self.stop, self.target = prezzo - lato * self.rischio, None
        self.orologio = orologio or (lambda t: t)
        self.record, self.record_ts, self.peggiore, self._chiudi = prezzo, t0, prezzo, False

    def r(self, prezzo: float) -> float:
        return self.lato * (prezzo - self.prezzo) / self.rischio

    @property
    def mfe_r(self) -> float:
        return self.r(self.record)

    @property
    def mae_r(self) -> float:
        return self.r(self.peggiore)

    def decidi(self, target: float | None = None, stop: float | None = None, chiudi: bool = False) -> None:
        """Decisioni del modello a candela chiusa: valgono dalla candela successiva."""
        if target is not None:
            self.target = target
        if stop is not None and self.lato * (stop - self.stop) > 0:
            self.stop = stop
        self._chiudi = self._chiudi or chiudi

    def candela(self, ts: int, o: float, h: float, l: float, c: float, fine: int | None = None) -> Uscita | None:
        fine, s = fine or ts + MIN, self.lato
        contro, favore = (l, h) if s > 0 else (h, l)
        u = None
        if s * (o - self.stop) <= 0:
            u = Uscita(ts, o, "stop")
        elif self._chiudi:
            u = Uscita(ts, o, "modello")
        elif self.orologio(ts) - self.orologio(self.record_ts) >= FERMO:
            u = Uscita(ts, o, "fermo")
        elif ts - self.t0 >= MASSIMO:
            u = Uscita(ts, o, "tempo")
        elif self.target is not None and s * (o - self.target) >= 0:
            u = Uscita(ts, o, "target")
        elif s * (contro - self.stop) <= 0:
            u = Uscita(fine, self.stop, "stop")
        elif self.target is not None and s * (favore - self.target) >= 0:
            u = Uscita(fine, self.target, "target")
        if u:
            if s * (u.prezzo - self.peggiore) < 0:
                self.peggiore = u.prezzo
            if s * (u.prezzo - self.record) > 0:
                self.record = u.prezzo
            return u
        if s * (contro - self.peggiore) < 0:
            self.peggiore = contro
        if s * (favore - self.record) > 0:
            self.record, self.record_ts = favore, fine
        return None
