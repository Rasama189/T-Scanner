"""Indicatori calcolati come TradingView.

- EMA: ta.ema, alpha = 2/(len+1), inizializzata con la SMA delle prime `len` barre (come pine_ema).
- VWAP: ancorato alla sessione giornaliera 00:00 UTC, sorgente ohlc4.
- crossover / crossunder: ta.crossover(a, b) = a > b and a[1] <= b[1].
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

DAY_MS = 86_400_000


def session_start(ts_ms: int) -> int:
    return ts_ms - (ts_ms % DAY_MS)


def ema_series(values: list[float], length: int = 9) -> list[float]:
    out: list[float] = []
    alpha = 2.0 / (length + 1)
    prev = math.nan
    for i, v in enumerate(values):
        if i < length - 1:
            out.append(math.nan)
            continue
        if math.isnan(prev):
            prev = sum(values[i - length + 1 : i + 1]) / length
        else:
            prev = alpha * v + (1 - alpha) * prev
        out.append(prev)
    return out


def vwap_series(candles: list[list[float]]) -> list[float]:
    """candles: [ts, o, h, l, c, vol]. VWAP di sessione su ohlc4."""
    out: list[float] = []
    cur_sess = None
    pv = 0.0
    vv = 0.0
    for ts, o, h, l, c, vol in (x[:6] for x in candles):
        s = session_start(int(ts))
        if s != cur_sess:
            cur_sess, pv, vv = s, 0.0, 0.0
        src = (o + h + l + c) / 4.0
        pv += src * vol
        vv += vol
        out.append(pv / vv if vv > 0 else src)
    return out


def crossover(a_prev: float, a: float, b_prev: float, b: float) -> bool:
    return a > b and a_prev <= b_prev


def crossunder(a_prev: float, a: float, b_prev: float, b: float) -> bool:
    return a < b and a_prev >= b_prev


@dataclass
class IndicatorState:
    """Stato incrementale di EMA9 e VWAP di sessione per uno strumento (solo candele chiuse)."""

    length: int = 9
    candles: list[list[float]] = field(default_factory=list)  # [ts,o,h,l,c,vol]
    ema: list[float] = field(default_factory=list)
    vwap: list[float] = field(default_factory=list)
    _sess: int | None = None
    _pv: float = 0.0
    _vv: float = 0.0
    max_keep: int = 1200

    @classmethod
    def from_history(cls, candles: list[list[float]], length: int = 9) -> "IndicatorState":
        st = cls(length=length)
        for c in candles:
            st.push(c)
        return st

    def push(self, c: list[float]) -> None:
        ts, o, h, l, cl, vol = c
        if self.candles and ts <= self.candles[-1][0]:
            return  # già presente
        self.candles.append([float(ts), o, h, l, cl, vol])
        # EMA
        n = len(self.candles)
        alpha = 2.0 / (self.length + 1)
        if n < self.length:
            self.ema.append(math.nan)
        elif n == self.length or math.isnan(self.ema[-1]):
            self.ema.append(sum(x[4] for x in self.candles[-self.length :]) / self.length)
        else:
            self.ema.append(alpha * cl + (1 - alpha) * self.ema[-1])
        # VWAP
        s = session_start(int(ts))
        if s != self._sess:
            self._sess, self._pv, self._vv = s, 0.0, 0.0
        src = (o + h + l + cl) / 4.0
        self._pv += src * vol
        self._vv += vol
        self.vwap.append(self._pv / self._vv if self._vv > 0 else src)
        if len(self.candles) > self.max_keep:
            cut = len(self.candles) - self.max_keep
            del self.candles[:cut], self.ema[:cut], self.vwap[:cut]

    @property
    def last_ts(self) -> int | None:
        return int(self.candles[-1][0]) if self.candles else None

    def evaluate_entry(self) -> dict | None:
        """Valuta le regole d'ingresso sull'ultima candela chiusa.

        Ritorna {'side': 'long'|'short', 'confirmed': bool} se c'è un incrocio, altrimenti None.
        """
        if len(self.candles) < 2:
            return None
        e0, e1 = self.ema[-2], self.ema[-1]
        v0, v1 = self.vwap[-2], self.vwap[-1]
        if any(math.isnan(x) for x in (e0, e1, v0, v1)):
            return None
        close = self.candles[-1][4]
        if crossover(e0, e1, v0, v1):
            return {"side": "long", "confirmed": close > e1}
        if crossunder(e0, e1, v0, v1):
            return {"side": "short", "confirmed": close < e1}
        return None

    def exit_triggered(self, side: str, entry_ts: int) -> bool:
        """Uscita: una candela successiva all'ingresso chiude oltre l'EMA9."""
        if not self.candles or self.candles[-1][0] <= entry_ts:
            return False
        close, ema = self.candles[-1][4], self.ema[-1]
        if math.isnan(ema):
            return False
        return close < ema if side == "long" else close > ema


def evaluate_series(candles: list[list[float]], length: int = 9) -> list[dict]:
    """Ricalcola tutti i segnali su una serie storica (grafico, replay, test)."""
    ema = ema_series([c[4] for c in candles], length)
    vw = vwap_series(candles)
    out = []
    for i in range(1, len(candles)):
        if any(math.isnan(x) for x in (ema[i - 1], ema[i])):
            continue
        close = candles[i][4]
        if crossover(ema[i - 1], ema[i], vw[i - 1], vw[i]):
            out.append({"ts": int(candles[i][0]), "side": "long", "confirmed": close > ema[i], "price": close})
        elif crossunder(ema[i - 1], ema[i], vw[i - 1], vw[i]):
            out.append({"ts": int(candles[i][0]), "side": "short", "confirmed": close < ema[i], "price": close})
    return out
