"""Profili segnale: regole d'ingresso e d'uscita che lo scanner applica a tutti i perpetual OKX.

- ema_vwap_3m: la regola originale (incrocio EMA9/VWAP sul 3m confermato in chiusura, uscita alla chiusura oltre l'EMA9).
- trend_1h: incrocio EMA/VWAP sull'1h confermato in chiusura, solo a favore del trend (chiusura dal lato giusto
  dell'EMA lunga) e con il VWAP inclinato nella stessa direzione. Uscita predefinita: stop mobile "chandelier"
  (stop iniziale a trail_atr × ATR(14) dall'ingresso, poi a trail_atr × ATR dal massimo/minimo raggiunto, aggiornato a
  ogni chiusura dell'ora e mai a sfavore); in alternativa stop/target fissi in multipli di ATR (exit="atr").
  Nel confronto su 18 perpetual × 400 giorni di candele 1h il chandelier 2×ATR ha dato il profit factor più stabile
  (positivo in entrambe le metà del periodo) e il drawdown più basso; il vecchio 1,5/3 perdeva nella prima metà.
  Stessa matematica del Backtest (backend/backtest/engine.py), verificata dai test.

- soldiers_15m: Three White Soldiers (long) / Three Black Crows (short) sulle candele da 15 minuti, con volume relativo
  minimo; uscita a stop oltre l'estremo delle tre candele e target a N volte il rischio. La combinazione migliore del
  Backtest su un anno di BTC (corpo ≥ 0,6 ATR, ombra contraria ≤ 50%, target 2R, volume ≥ 1,5×).

Ogni profilo si accende e si spegne dalla dashboard (config["profiles"][id]["enabled"]).
"""
from __future__ import annotations

import math

from backend.backtest.engine import Params, atr_series, rvol_series, soldiers_side
from backend.indicators.core import crossover, crossunder, ema_series, vwap_series

H1 = 3_600_000
M15 = 900_000

PROFILES = {
    "ema_vwap_3m": {"name": "EMA9/VWAP 3m", "short": "3m", "bar": "3m", "bar_ms": 180_000},
    "trend_1h": {"name": "Trend 1h", "short": "1h", "bar": "1H", "bar_ms": H1},
    "soldiers_15m": {"name": "3 soldati/corvi 15m", "short": "15m", "bar": "15m", "bar_ms": M15},
}
# profili con stop (e target) da controllare a ogni candela 3m dopo l'ingresso
LEVEL_PROFILES = ("trend_1h", "soldiers_15m")

SOLDIERS_DEFAULTS = {"sides": "both", "body_atr": 0.6, "wick_max": 0.5, "context": "none", "r_target": 2.0,
                     "rvol_min": 1.5}

TREND_EXITS = ("trail", "atr")
TREND_DEFAULTS = {"ema_len": 9, "sides": "both", "exit": "trail", "trail_atr": 2.0, "atr_stop": 1.5, "atr_target": 3.0,
                  "trend_len": 200, "vwap_slope": True}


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
            if "exit" in p:
                if p["exit"] not in TREND_EXITS:
                    raise ValueError("Uscita non valida")
                q["exit"] = p["exit"]
            if "trail_atr" in p:
                q["trail_atr"] = round(max(0.5, min(10.0, float(p["trail_atr"]))), 2)
            for k in ("atr_stop", "atr_target"):
                if k in p:
                    q[k] = round(max(0.1, min(20.0, float(p[k]))), 2)
            if "trend_len" in p:
                q["trend_len"] = max(0, min(400, int(p["trend_len"])))
            if "vwap_slope" in p:
                q["vwap_slope"] = bool(p["vwap_slope"])
        if pid == "soldiers_15m":
            if "sides" in p:
                if p["sides"] not in ("both", "long", "short"):
                    raise ValueError("Direzione non valida")
                q["sides"] = p["sides"]
            if "context" in p:
                if p["context"] not in ("none", "pullback"):
                    raise ValueError("Contesto non valido")
                q["context"] = p["context"]
            if "body_atr" in p:
                q["body_atr"] = round(max(0.0, min(5.0, float(p["body_atr"]))), 2)
            if "wick_max" in p:
                q["wick_max"] = round(max(0.0, min(1.0, float(p["wick_max"]))), 2)
            if "r_target" in p:
                q["r_target"] = round(max(0.2, min(20.0, float(p["r_target"]))), 2)
            if "rvol_min" in p:
                q["rvol_min"] = round(max(0.0, min(20.0, float(p["rvol_min"]))), 2)
        out[pid] = q
    return out


def trend_params(cfg: dict) -> dict:
    return {**TREND_DEFAULTS, **{k: v for k, v in (cfg or {}).items() if k in TREND_DEFAULTS}}


def trend_signals(candles: list[list[float]], params: dict, only_last: bool = False) -> list[dict]:
    """Segnali del profilo trend_1h su candele chiuse [ts,o,h,l,c,vol] (ordine crescente).

    Come il Backtest: incrocio EMA/VWAP con chiusura oltre l'EMA, direzione ammessa, filtro trend e pendenza del VWAP
    (ultime 10 candele). Con l'uscita "trail" lo stop iniziale è a trail_atr × ATR(14) dalla chiusura del segnale e
    non c'è target (lo stop poi si sposta, vedi trail_stop); con "atr" stop e target fissi in multipli di ATR(14)."""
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
        if p["exit"] == "trail":
            stop, target = c - side * p["trail_atr"] * a, None
        else:
            stop, target = c - side * p["atr_stop"] * a, c + side * p["atr_target"] * a
        out.append({"ts": int(candles[i][0]), "side": "long" if side == 1 else "short", "price": c, "ema": e1,
                    "vwap": v1, "atr": a, "stop": stop, "target": target})
    return out


def stop_target_hit(side: str, stop: float, target: float | None, o: float, h: float, l: float,
                    stop_label: str = "stop") -> tuple[float, str] | None:
    """Controllo su una candela successiva all'ingresso, come il Backtest: conta prima lo stop (ipotesi prudente),
    un gap oltre il livello si esegue all'apertura. Senza target (stop mobile) conta solo lo stop."""
    s = 1 if side == "long" else -1
    if s * (o - stop) <= 0:
        return o, f"{stop_label} (gap)"
    if s * ((l if s == 1 else h) - stop) <= 0:
        return stop, stop_label
    if target is None:
        return None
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


TRAIL_LABEL = "stop mobile"


def trail_stop(candles: list[list[float]], side: str, entry_px: float, stop: float, mult: float, from_ts: int) -> float:
    """Stop mobile "chandelier" dopo le candele 1h chiuse con inizio >= from_ts (quelle dopo l'ingresso).

    Per ogni candela: estremo favorevole raggiunto (dal prezzo d'ingresso in poi) meno mult × ATR(14) di quella candela;
    lo stop si sposta solo a favore. È idempotente: ricalcolarlo con lo stop già aggiornato dà lo stesso valore.
    Stessa regola dell'uscita "trail" del Backtest."""
    s = 1 if side == "long" else -1
    atr = atr_series(candles)
    ext = entry_px
    for i, c in enumerate(candles):
        if c[0] < from_ts:
            continue
        ext = max(ext, c[2]) if s == 1 else min(ext, c[3])
        if math.isnan(atr[i]):
            continue
        ns = ext - s * mult * atr[i]
        if s * (ns - stop) > 0:
            stop = ns
    return stop


# ------------------------------------------------------------------ profilo 3 soldati / 3 corvi 15m
def soldiers_params(cfg: dict) -> dict:
    return {**SOLDIERS_DEFAULTS, **{k: v for k, v in (cfg or {}).items() if k in SOLDIERS_DEFAULTS}}


def aggregate_15m(candles3m: list[list[float]]) -> list[list[float]]:
    """Candele 15m complete dalle 3m (cinque per candela, allineate a UTC come quelle di OKX)."""
    groups: dict[int, list[list[float]]] = {}
    for c in candles3m:
        groups.setdefault(int(c[0]) // M15 * M15, []).append(c)
    out = []
    for k in sorted(groups):
        g = groups[k]
        if len(g) == 5:
            out.append([float(k), g[0][1], max(x[2] for x in g), min(x[3] for x in g), g[-1][4], sum(x[5] for x in g)])
    return out


def soldiers_signals(candles: list[list[float]], params: dict, only_last: bool = False) -> list[dict]:
    """Segnali del profilo soldiers_15m su candele chiuse, con le regole del Backtest (ingresso "soldiers",
    filtro volume relativo, uscita "pattern"): stop oltre l'estremo delle tre candele, target a r_target volte il rischio."""
    sp = soldiers_params(params)
    p = Params(bar="15m", entry="soldiers", exit="pattern", sides=sp["sides"], body_atr=sp["body_atr"],
               wick_max=sp["wick_max"], context=sp["context"], r_target=sp["r_target"], rvol_min=sp["rvol_min"])
    n = len(candles)
    if n < 4:
        return []
    atr = atr_series(candles)
    rvol = rvol_series(candles) if p.rvol_min > 0 else None
    out = []
    for i in range(n - 1 if only_last else 3, n):
        side = soldiers_side(candles, atr, i, p)
        if not side or (p.sides == "long" and side == -1) or (p.sides == "short" and side == 1):
            continue
        if rvol is not None and not (rvol[i] >= p.rvol_min):
            continue
        c = candles[i][4]
        ext = min(x[3] for x in candles[i - 2:i + 1]) if side == 1 else max(x[2] for x in candles[i - 2:i + 1])
        risk = side * (c - ext)
        if risk <= 0:
            continue
        out.append({"ts": int(candles[i][0]), "side": "long" if side == 1 else "short", "price": c,
                    "stop": ext, "target": c + side * p.r_target * risk, "atr": atr[i - 3]})
    return out
