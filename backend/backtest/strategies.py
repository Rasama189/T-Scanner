"""Libreria di strategie costruite sugli indicatori dello scanner (EMA, VWAP di sessione, ATR, volume relativo,
pendenza del VWAP, allineamento multi-timeframe, massimi/minimi recenti).

Ogni strategia guarda solo candele chiuse e, sulla candela i, risponde con (lato, stop, target) oppure None:
l'ingresso è alla chiusura della candela i, lo stop e il target sono prezzi fissi (target None = solo stop).
La stessa funzione serve il Backtest (backend/backtest/engine.py, ingresso = id della strategia, uscita "levels")
e i profili segnale dello scanner (backend/scanner/profiles.py): stessi segnali sullo storico e dal vivo.

Strategie:
- vwap_pullback: nel trend (chiusura sopra l'EMA lunga, VWAP in salita, EMA9 sopra il VWAP) il prezzo torna a
  toccare il VWAP e chiude di nuovo sopra con una candela verde (speculare per gli short). Stop sotto il minimo
  della candela di ritorno, target a N volte il rischio.
- breakout: chiusura oltre il massimo (minimo) delle ultime N candele con volume relativo alto, opzionalmente dopo
  una compressione del range. Stop a k×ATR, target in R (o stop mobile dal Backtest).
- vwap_revert: il prezzo si allontana dal VWAP di più di k×ATR e la candela chiude di nuovo verso il VWAP:
  ritorno alla media. Target al VWAP della candela del segnale, stop oltre l'estremo.
- ema_ribbon: incrocio EMA veloce / EMA media con entrambe dal lato giusto dell'EMA lenta (ventaglio ordinato).
- orb: opening range breakout della sessione (apertura di New York 9:30, di Londra 8:00 o mezzanotte UTC):
  massimo e minimo delle prime N candele, primo breakout in chiusura entro una finestra di ore, dal lato giusto del
  VWAP. Stop al lato opposto del range (o a metà), target in R.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from backend.indicators.core import DAY_MS, crossover, crossunder, ema_series, session_start, vwap_series

H1 = 3_600_000
MIN_SESSION_MS = 2 * H1  # il VWAP di sessione ha senso solo dopo qualche ora dalla mezzanotte UTC

STRATEGIES: dict[str, dict] = {
    "vwap_pullback": {
        "name": "Pullback al VWAP",
        "defaults": {"trend_len": 200, "touch_atr": 0.0, "stop_atr": 0.3, "r_target": 2.0},
    },
    "breakout": {
        "name": "Breakout di range",
        "defaults": {"lookback": 20, "squeeze": 0.0, "stop_atr": 1.5, "r_target": 2.0},
    },
    "vwap_revert": {
        "name": "Ritorno al VWAP",
        "defaults": {"band_atr": 2.0, "stop_atr": 0.5, "min_rr": 1.0},
    },
    "ema_ribbon": {
        "name": "Ventaglio EMA",
        "defaults": {"fast": 9, "mid": 21, "slow": 50, "stop_atr": 1.5, "r_target": 2.0},
    },
    "orb": {
        "name": "Opening range breakout",
        "defaults": {"session": "us", "or_bars": 2, "window_h": 3.0, "stop_mode": "range", "r_target": 1.5,
                     "vwap_filter": True},
    },
}
SESSIONS = ("us", "london", "utc")
STOP_MODES = ("range", "mid")

# limiti dei parametri numerici: (minimo, massimo, intero)
LIMITS = {
    "trend_len": (0, 1000, True), "touch_atr": (-2.0, 2.0, False), "stop_atr": (0.0, 10.0, False),
    "r_target": (0.2, 20.0, False), "lookback": (2, 500, True), "squeeze": (0.0, 50.0, False),
    "band_atr": (0.1, 20.0, False), "min_rr": (0.0, 20.0, False), "fast": (2, 200, True), "mid": (3, 400, True),
    "slow": (4, 1000, True), "or_bars": (1, 48, True), "window_h": (0.25, 24.0, False),
}


def clean(sid: str, sp: dict | None) -> dict:
    """Parametri della strategia: default + valori ammessi (errore se la strategia o un valore non vanno)."""
    if sid not in STRATEGIES:
        raise ValueError(f"Strategia sconosciuta: {sid}")
    out = dict(STRATEGIES[sid]["defaults"])
    for k, v in (sp or {}).items():
        if k not in out:
            continue
        if k == "session":
            if v not in SESSIONS:
                raise ValueError("Sessione non valida")
            out[k] = v
        elif k == "stop_mode":
            if v not in STOP_MODES:
                raise ValueError("Stop non valido")
            out[k] = v
        elif k == "vwap_filter":
            out[k] = bool(v)
        else:
            lo, hi, is_int = LIMITS[k]
            x = max(lo, min(hi, float(v)))
            out[k] = int(round(x)) if is_int else round(x, 4)
    if sid == "ema_ribbon" and not (out["fast"] < out["mid"] < out["slow"]):
        raise ValueError("Le EMA del ventaglio devono essere veloce < media < lenta")
    return out


def warm_bars(sid: str, sp: dict) -> int:
    """Candele di storia che servono prima del primo segnale valido."""
    return max(int(sp.get("trend_len") or 0), int(sp.get("slow") or 0), int(sp.get("lookback") or 0), 30) + 20


# ------------------------------------------------------------------ orari di apertura delle sessioni
def _nth_sunday(year: int, month: int, n: int) -> datetime:
    d = datetime(year, month, 1, tzinfo=timezone.utc)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_sunday(year: int, month: int) -> datetime:
    d = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=timezone.utc) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def session_open(day_ms: int, session: str) -> int:
    """Apertura della sessione nel giorno UTC che inizia a day_ms (ora legale USA ed europea comprese)."""
    if session == "utc":
        return day_ms
    d = datetime.fromtimestamp(day_ms / 1000, tz=timezone.utc)
    if session == "us":  # 9:30 New York: UTC-4 dalla 2ª domenica di marzo alla 1ª di novembre, altrimenti UTC-5
        dst = _nth_sunday(d.year, 3, 2) <= d < _nth_sunday(d.year, 11, 1)
        return day_ms + int((13.5 if dst else 14.5) * H1)
    # 8:00 Londra: UTC+1 dall'ultima domenica di marzo all'ultima di ottobre
    dst = _last_sunday(d.year, 3) <= d < _last_sunday(d.year, 10)
    return day_ms + (7 if dst else 8) * H1


# ------------------------------------------------------------------ indicatori e segnali
def atr_series(candles: list[list[float]], n: int = 14) -> list[float]:
    """ta.atr di TradingView (RMA del true range); copia locale per non importare il motore (import circolare)."""
    out, tr, a = [], [], math.nan
    for i, (_, _, h, l, _, _) in enumerate(candles):
        t = h - l if i == 0 else max(h - l, abs(h - candles[i - 1][4]), abs(l - candles[i - 1][4]))
        tr.append(t)
        if i < n - 1:
            out.append(math.nan)
            continue
        a = sum(tr[-n:]) / n if math.isnan(a) else (a * (n - 1) + t) / n
        out.append(a)
    return out


def prepare(sid: str, candles: list[list[float]], sp: dict, bar_ms: int) -> dict:
    """Serie che servono alla strategia, calcolate una volta sola per tutte le candele."""
    cl = [c[4] for c in candles]
    ctx = {"sid": sid, "sp": sp, "c": candles, "cl": cl, "atr": atr_series(candles), "vw": vwap_series(candles),
           "bar_ms": bar_ms}
    if sid == "vwap_pullback":
        ctx["ema9"] = ema_series(cl, 9)
        ctx["trend"] = ema_series(cl, sp["trend_len"]) if sp["trend_len"] > 1 else None
    elif sid == "ema_ribbon":
        ctx["f"], ctx["m"], ctx["s"] = (ema_series(cl, sp[k]) for k in ("fast", "mid", "slow"))
    elif sid == "breakout":
        lb = sp["lookback"]
        hh, ll = [math.nan] * len(candles), [math.nan] * len(candles)
        # massimo/minimo delle lb candele prima di i (finestra scorrevole semplice: lb è piccolo)
        for i in range(lb, len(candles)):
            win = candles[i - lb:i]
            hh[i] = max(x[2] for x in win)
            ll[i] = min(x[3] for x in win)
        ctx["hh"], ctx["ll"] = hh, ll
    elif sid == "orb":
        ctx["orb"] = _orb_levels(candles, sp, bar_ms)
    return ctx


def _orb_levels(candles: list[list[float]], sp: dict, bar_ms: int) -> list:
    """Per ogni candela: (massimo, minimo) del range d'apertura se la candela è nella finestra dei breakout e nessun
    breakout in chiusura è ancora avvenuto in quella sessione; altrimenti None."""
    n = len(candles)
    out: list = [None] * n
    or_ms = sp["or_bars"] * bar_ms
    win_ms = int(sp["window_h"] * H1)
    day = None
    hi = lo = math.nan
    o_ts = 0
    done = True
    for i, c in enumerate(candles):
        ts = int(c[0])
        d = session_start(ts)
        if sp["session"] != "utc" and ts < session_open(d, sp["session"]):
            d -= DAY_MS  # prima dell'apertura di oggi: vale ancora la sessione di ieri (finestra già chiusa)
        if d != day:
            day, o_ts = d, session_open(d, sp["session"])
            hi, lo, done = -math.inf, math.inf, False
        if done or ts < o_ts:
            continue
        if ts < o_ts + or_ms:  # candela del range d'apertura
            hi, lo = max(hi, c[2]), min(lo, c[3])
            continue
        if ts >= o_ts + or_ms + win_ms or not math.isfinite(hi):
            done = True
            continue
        out[i] = (hi, lo)
        if c[4] > hi or c[4] < lo:
            done = True  # solo il primo breakout della sessione
    return out


def signal_at(ctx: dict, i: int) -> tuple[int, float, float | None] | None:
    """Segnale sulla candela chiusa i: (lato +1/-1, stop, target) oppure None."""
    sid, sp, cs, cl, atr, vw = ctx["sid"], ctx["sp"], ctx["c"], ctx["cl"], ctx["atr"], ctx["vw"]
    if i < 2:
        return None
    a = atr[i]
    if math.isnan(a) or a <= 0:
        return None
    ts, o, h, l, c, _ = cs[i]
    if sid == "vwap_pullback":
        tr, e9 = ctx["trend"], ctx["ema9"][i]
        if i < 10 or ts - session_start(int(ts)) < MIN_SESSION_MS or math.isnan(e9):
            return None
        if tr is not None and math.isnan(tr[i]):
            return None
        for side in (1, -1):
            if tr is not None and side * (c - tr[i]) <= 0:
                continue
            if side * (vw[i] - vw[i - 10]) <= 0 or side * (e9 - vw[i]) <= 0:
                continue
            touch = l <= vw[i] + sp["touch_atr"] * a if side == 1 else h >= vw[i] - sp["touch_atr"] * a
            if not touch or side * (c - vw[i]) <= 0 or side * (c - o) <= 0:
                continue
            stop = (l if side == 1 else h) - side * sp["stop_atr"] * a
            risk = side * (c - stop)
            if risk <= 0:
                return None
            return side, stop, c + side * sp["r_target"] * risk
        return None
    if sid == "breakout":
        hh, ll = ctx["hh"], ctx["ll"]
        if math.isnan(hh[i]) or math.isnan(hh[i - 1]):
            return None
        if sp["squeeze"] > 0 and (hh[i] - ll[i]) > sp["squeeze"] * atr[i - 1]:
            return None
        side = 1 if c > hh[i] and cl[i - 1] <= hh[i - 1] else -1 if c < ll[i] and cl[i - 1] >= ll[i - 1] else 0
        if not side:
            return None
        stop = c - side * sp["stop_atr"] * a
        return side, stop, c + side * sp["r_target"] * sp["stop_atr"] * a
    if sid == "vwap_revert":
        if ts - session_start(int(ts)) < MIN_SESSION_MS:
            return None
        band = sp["band_atr"] * a
        for side in (1, -1):
            ext = l if side == 1 else h
            if side * (vw[i] - ext) < band or side * (c - o) <= 0 or side * (vw[i] - c) <= 0:
                continue
            stop = ext - side * sp["stop_atr"] * a
            risk, reward = side * (c - stop), side * (vw[i] - c)
            if risk <= 0 or reward < sp["min_rr"] * risk:
                return None
            return side, stop, vw[i]
        return None
    if sid == "ema_ribbon":
        f, m, s = ctx["f"], ctx["m"], ctx["s"]
        if any(math.isnan(x) for x in (f[i - 1], m[i - 1], s[i])):
            return None
        side = 1 if crossover(f[i - 1], f[i], m[i - 1], m[i]) else -1 if crossunder(f[i - 1], f[i], m[i - 1], m[i]) else 0
        if not side or side * (c - s[i]) <= 0 or side * (m[i] - s[i]) <= 0:
            return None
        stop = c - side * sp["stop_atr"] * a
        return side, stop, c + side * sp["r_target"] * sp["stop_atr"] * a
    if sid == "orb":
        lv = ctx["orb"][i]
        if lv is None:
            return None
        hi, lo = lv
        side = 1 if c > hi else -1 if c < lo else 0
        if not side or (sp["vwap_filter"] and side * (c - vw[i]) <= 0):
            return None
        stop = (lo if side == 1 else hi) if sp["stop_mode"] == "range" else (hi + lo) / 2
        risk = side * (c - stop)
        if risk <= 0:
            return None
        return side, stop, c + side * sp["r_target"] * risk
    return None


def signals(sid: str, candles: list[list[float]], sp: dict, bar_ms: int, only_last: bool = False) -> list[dict]:
    """Tutti i segnali (o solo quello dell'ultima candela chiusa) di una strategia su candele [ts,o,h,l,c,vol]."""
    sp = clean(sid, sp)
    n = len(candles)
    if n < 3:
        return []
    ctx = prepare(sid, candles, sp, bar_ms)
    out = []
    for i in range(n - 1 if only_last else 2, n):
        s = signal_at(ctx, i)
        if s:
            side, stop, target = s
            out.append({"ts": int(candles[i][0]), "side": "long" if side == 1 else "short", "price": candles[i][4],
                        "stop": stop, "target": target, "atr": ctx["atr"][i], "vwap": ctx["vw"][i]})
    return out
