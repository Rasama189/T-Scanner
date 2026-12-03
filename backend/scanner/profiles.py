"""Profili segnale: regole d'ingresso e d'uscita che lo scanner applica a tutti i perpetual OKX.

- ema_vwap_3m: la regola originale (incrocio EMA9/VWAP sul 3m confermato in chiusura, uscita alla chiusura oltre l'EMA9).
- trend_1h: incrocio EMA/VWAP sull'1h confermato in chiusura, solo a favore del trend (chiusura dal lato giusto
  dell'EMA lunga) e con il VWAP inclinato nella stessa direzione; uscita a stop/target in multipli di ATR(14).
  Stessa matematica del Backtest (backend/backtest/engine.py), verificata dai test.

Ogni profilo si accende e si spegne dalla dashboard (config["profiles"][id]["enabled"]).
"""
from __future__ import annotations

import math

from backend.backtest.engine import atr_series
from backend.indicators.core import crossover, crossunder, ema_series, vwap_series

H1 = 3_600_000

PROFILES = {
    "ema_vwap_3m": {"name": "EMA9/VWAP 3m", "short": "3m", "bar": "3m", "bar_ms": 180_000},
    "trend_1h": {"name": "Trend 1h", "short": "1h", "bar": "1H", "bar_ms": H1},
}

TREND_DEFAULTS = {"ema_len": 9, "sides": "both", "atr_stop": 1.5, "atr_target": 3.0, "trend_len": 200,
                  "vwap_slope": True}


def clean_profiles(patch: dict) -> dict:
    """Valida le modifiche ai profili arrivate dalla dashboard."""
    out: dict = {}
    for pid, p in (patch or {}).items():
        if pid not in PROFILES or not isinstance(p, dict):
            raise ValueError(f"Profilo sconosciuto: {pid}")
        q: dict = {}
        if "enabled" in p:
            q["enabled"] = bool(p["enabled"])
        if pid == "trend_1h":
            if "ema_len" in p:
                q["ema_len"] = max(2, min(100, int(p["ema_len"])))
            if "sides" in p:
                if p["sides"] not in ("both", "long", "short"):
                    raise ValueError("Direzione non valida")
                q["sides"] = p["sides"]
            for k in ("atr_stop", "atr_target"):
                if k in p:
                    q[k] = round(max(0.1, min(20.0, float(p[k]))), 2)
            if "trend_len" in p:
                q["trend_len"] = max(0, min(400, int(p["trend_len"])))
            if "vwap_slope" in p:
                q["vwap_slope"] = bool(p["vwap_slope"])
        out[pid] = q
    return out


def trend_params(cfg: dict) -> dict:
    return {**TREND_DEFAULTS, **{k: v for k, v in (cfg or {}).items() if k in TREND_DEFAULTS}}


def trend_signals(candles: list[list[float]], params: dict, only_last: bool = False) -> list[dict]:
    """Segnali del profilo trend_1h su candele chiuse [ts,o,h,l,c,vol] (ordine crescente).

    Come il Backtest: incrocio EMA/VWAP con chiusura oltre l'EMA, direzione ammessa, filtro trend e pendenza del VWAP
    (ultime 10 candele); stop e target dalla chiusura del segnale in multipli di ATR(14)."""
    p = trend_params(params)
    n = len(candles)
    if n < 3:
        return []
    cl = [c[4] for c in candles]
    ema = ema_series(cl, p["ema_len"])
    vw = vwap_series(candles)
    atr = atr_series(candles)
    trend = ema_series(cl, p["trend_len"]) if p["trend_len"] > 1 else None
    out = []
    for i in range(n - 1 if only_last else 1, n):
        e0, e1, v0, v1 = ema[i - 1], ema[i], vw[i - 1], vw[i]
        if any(math.isnan(x) for x in (e0, e1, v0, v1)):
            continue
        side = 1 if crossover(e0, e1, v0, v1) else -1 if crossunder(e0, e1, v0, v1) else 0
        c = cl[i]
        if not side or side * (c - e1) <= 0:
            continue
        if (p["sides"] == "long" and side == -1) or (p["sides"] == "short" and side == 1):
            continue
        if trend is not None and (math.isnan(trend[i]) or (c > trend[i]) != (side == 1)):
            continue
        if p["vwap_slope"] and (i < 10 or (vw[i] - vw[i - 10]) * side <= 0):
            continue
        a = atr[i]
        if math.isnan(a):
            continue
        out.append({"ts": int(candles[i][0]), "side": "long" if side == 1 else "short", "price": c, "ema": e1,
                    "vwap": v1, "atr": a, "stop": c - side * p["atr_stop"] * a,
                    "target": c + side * p["atr_target"] * a})
    return out


def stop_target_hit(side: str, stop: float, target: float, o: float, h: float, l: float) -> tuple[float, str] | None:
    """Controllo su una candela successiva all'ingresso, come il Backtest: conta prima lo stop (ipotesi prudente),
    un gap oltre il livello si esegue all'apertura."""
    s = 1 if side == "long" else -1
    if s * (o - stop) <= 0:
        return o, "stop (gap)"
    if s * ((l if s == 1 else h) - stop) <= 0:
        return stop, "stop"
    if s * (o - target) >= 0:
        return o, "target (gap)"
    if s * ((h if s == 1 else l) - target) >= 0:
        return target, "target"
    return None


def aggregate_hour(candles3m: list[list[float]], hour_ts: int) -> list[float] | None:
    """Candela 1h dalle venti candele 3m dell'ora (OKX le allinea a UTC allo stesso modo); None se ne manca qualcuna."""
    part = [c for c in candles3m if hour_ts <= c[0] < hour_ts + H1]
    if len(part) != 20:
        return None
    return [float(hour_ts), part[0][1], max(c[2] for c in part), min(c[3] for c in part), part[-1][4],
            sum(c[5] for c in part)]
