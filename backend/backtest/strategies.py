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
    # --- strategie sull'order flow e sui profili (servono le colonne di order flow per A, B, C e per la conferma
    # del delta in E: candele [ts,o,h,l,c,vol, acquisti, vendite, big buy, big sell] in valuta base)
    "cvd_divergence": {
        "name": "Divergenza di CVD",
        "defaults": {"k": 3, "band_sd": 1.0, "stop_atr": 0.3, "min_rr": 1.0},
        "orderflow": True,
    },
    "absorption": {
        "name": "Assorbimento",
        "defaults": {"vol_mult": 1.8, "range_mult": 0.8, "delta_frac": 0.15, "level": "none", "level_atr": 0.5,
                     "stop_atr": 0.2, "r_target": 2.0},
        "orderflow": True,
    },
    "big_trades": {
        "name": "Big trades",
        "defaults": {"net_mult": 0.3, "close_pos": 0.6, "vwap_filter": True, "stop_atr": 1.5, "r_target": 2.0},
        "orderflow": True,
    },
    "va_reentry": {
        "name": "Rientro nella value area",
        "defaults": {"va_pct": 70, "hold_bars": 2, "window_h": 8.0, "stop_atr": 0.3, "min_rr": 1.0},
    },
    "ib_breakout": {
        "name": "Rottura dell'initial balance",
        "defaults": {"session": "us", "ib_min": 60, "window_h": 3.0, "delta_confirm": False, "vwap_filter": True,
                     "stop_mode": "mid", "r_target": 1.5},
    },
    # AlphaTrend (KivancOzbilgic, TradingView): linea che sale solo con MFI(hlc3) >= 50 (o RSI >= 50 senza volumi) e
    # scende solo sotto, a mult x ATR (media semplice del true range) dal minimo/massimo. BUY quando la linea supera il suo
    # valore di 2 candele prima, SELL quando scende sotto, alternati (filtro barssince dell'originale). Uscita al segnale
    # opposto (stop and reverse) oppure alla chiusura oltre la linea; stop iniziale sulla linea.
    "alphatrend": {
        "name": "AlphaTrend",
        "defaults": {"mult": 0.2, "period": 28, "novolume": False, "exit_mode": "touch", "delay": 0},
    },
}
ORDERFLOW_COLS = 10  # candela con order flow: 6 colonne OHLCV + acquisti, vendite, big buy, big sell
LEVELS = ("none", "prevday")
SESSIONS = ("us", "london", "utc")
STOP_MODES = ("range", "mid")

# limiti dei parametri numerici: (minimo, massimo, intero)
LIMITS = {
    "trend_len": (0, 1000, True), "touch_atr": (-2.0, 2.0, False), "stop_atr": (0.0, 10.0, False),
    "r_target": (0.2, 20.0, False), "lookback": (2, 500, True), "squeeze": (0.0, 50.0, False),
    "band_atr": (0.1, 20.0, False), "min_rr": (0.0, 20.0, False), "fast": (2, 200, True), "mid": (3, 400, True),
    "slow": (4, 1000, True), "or_bars": (1, 48, True), "window_h": (0.25, 24.0, False),
    "k": (1, 20, True), "band_sd": (0.0, 5.0, False), "vol_mult": (1.0, 10.0, False), "range_mult": (0.1, 3.0, False),
    "delta_frac": (0.0, 1.0, False), "level_atr": (0.0, 5.0, False), "net_mult": (0.0, 5.0, False),
    "close_pos": (0.0, 1.0, False), "va_pct": (50, 95, True), "hold_bars": (1, 12, True), "ib_min": (15, 240, True),
    "mult": (0.01, 10.0, False), "period": (2, 500, True), "delay": (0, 1, True),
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
        elif k == "exit_mode":
            if v not in ("touch", "reverse", "line"):
                raise ValueError("Uscita AlphaTrend non valida")
            out[k] = v
        elif k in ("vwap_filter", "delta_confirm", "novolume"):
            out[k] = bool(v)
        elif k == "level":
            if v not in LEVELS:
                raise ValueError("Livello non valido")
            out[k] = v
        else:
            lo, hi, is_int = LIMITS[k]
            x = max(lo, min(hi, float(v)))
            out[k] = int(round(x)) if is_int else round(x, 4)
    if sid == "ema_ribbon" and not (out["fast"] < out["mid"] < out["slow"]):
        raise ValueError("Le EMA del ventaglio devono essere veloce < media < lenta")
    return out


def warm_bars(sid: str, sp: dict) -> int:
    """Candele di storia che servono prima del primo segnale valido."""
    return max(int(sp.get("trend_len") or 0), int(sp.get("slow") or 0), int(sp.get("lookback") or 0), 30) + 20 + (
        200 if sid in ("va_reentry", "absorption") else 0)  # la sessione di ieri intera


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
    for i, (_, _, h, l, _, _) in enumerate(c[:6] for c in candles):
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
    elif sid == "alphatrend":
        ctx["at"], ctx["at_sig"] = alphatrend(candles, sp["mult"], sp["period"], sp["novolume"])
    elif sid == "ib_breakout":
        ctx["orb"] = _orb_levels(candles, {"session": sp["session"], "or_bars": max(1, sp["ib_min"] * 60_000 // bar_ms),
                                            "window_h": sp["window_h"]}, bar_ms)
    if STRATEGIES[sid].get("orderflow") or (sid == "ib_breakout" and sp.get("delta_confirm")):
        ctx["of"] = has_orderflow(candles)
        if ctx["of"]:
            ctx["delta"] = [c[6] - c[7] for c in candles]
    if sid == "cvd_divergence" and ctx.get("of"):
        ctx["cvd"] = _session_cumsum(candles, ctx["delta"])
        ctx["sd"] = vwap_sd(candles, ctx["vw"])
    if sid in ("absorption", "big_trades"):
        ctx["avg_vol"] = _rolling_mean([c[5] for c in candles], 20)
        ctx["avg_rng"] = _rolling_mean([c[2] - c[3] for c in candles], 20)
    if sid in ("va_reentry",) or (sid == "absorption" and sp["level"] == "prevday"):
        ctx["prev"] = prev_day_profiles(candles, sp.get("va_pct", 70))
    return ctx


def has_orderflow(candles: list[list[float]]) -> bool:
    return bool(candles) and len(candles[-1]) >= ORDERFLOW_COLS


def _rolling_mean(xs: list[float], n: int) -> list[float]:
    """Media delle n candele PRIMA di i (la candela i non entra nella sua media)."""
    out, s = [], 0.0
    for i, x in enumerate(xs):
        out.append(s / n if i >= n else math.nan)
        s += x
        if i >= n:
            s -= xs[i - n]
    return out


def _session_cumsum(candles, xs):
    out, run, day = [], 0.0, None
    for c, x in zip(candles, xs):
        d = session_start(int(c[0]))
        if d != day:
            day, run = d, 0.0
        run += x
        out.append(run)
    return out


def vwap_sd(candles: list[list[float]], vw: list[float]) -> list[float]:
    """Deviazione standard ponderata per volume di ohlc4 dall'inizio della sessione (come le Bande del VWAP)."""
    out, day, p2v, vv = [], None, 0.0, 0.0
    for c, w in zip(candles, vw):
        d = session_start(int(c[0]))
        if d != day:
            day, p2v, vv = d, 0.0, 0.0
        src = (c[1] + c[2] + c[3] + c[4]) / 4
        p2v += src * src * c[5]
        vv += c[5]
        out.append(math.sqrt(max(0.0, p2v / vv - w * w)) if vv > 0 else 0.0)
    return out


def session_profile(cs: list[list[float]], va_pct: float, rows: int = 80) -> tuple[float, float, float] | None:
    """Profilo di volume stimato dalle candele (volume di ogni candela distribuito sul suo range), come il grafico
    quando non c'è order flow registrato: ritorna (POC, VAH, VAL) con la value area al va_pct%."""
    if not cs:
        return None
    lo, hi = min(c[3] for c in cs), max(c[2] for c in cs)
    if hi <= lo:
        return None
    step = (hi - lo) / rows
    vol = [0.0] * rows
    for c in cs:
        a = min(rows - 1, int((c[3] - lo) / step))
        b = min(rows - 1, int((c[2] - lo) / step))
        share = c[5] / (b - a + 1)
        for k in range(a, b + 1):
            vol[k] += share
    total = sum(vol)
    if total <= 0:
        return None
    poc = max(range(rows), key=lambda k: vol[k])
    i = j = poc
    acc = vol[poc]
    while acc < total * va_pct / 100 and (i > 0 or j < rows - 1):
        up = vol[j + 1] if j < rows - 1 else -1
        dn = vol[i - 1] if i > 0 else -1
        if up >= dn:
            j += 1
            acc += vol[j]
        else:
            i -= 1
            acc += vol[i]
    return lo + (poc + 0.5) * step, lo + (j + 1) * step, lo + i * step


def prev_day_profiles(candles: list[list[float]], va_pct: float) -> list:
    """Per ogni candela: (POC, VAH, VAL, massimo, minimo) della sessione UTC precedente, None se manca."""
    by_day: dict[int, list] = {}
    for c in candles:
        by_day.setdefault(session_start(int(c[0])), []).append(c)
    prof = {}
    for d, cs in by_day.items():
        pr = session_profile(cs, va_pct)
        if pr and len(cs) >= 4:
            prof[d] = (*pr, max(c[2] for c in cs), min(c[3] for c in cs))
    return [prof.get(session_start(int(c[0])) - DAY_MS) for c in candles]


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
    ts, o, h, l, c, _ = cs[i][:6]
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
    if sid == "cvd_divergence":
        if not ctx.get("of"):
            return None
        k = sp["k"]
        j = i - k  # massimo/minimo confermato solo dopo k candele: niente sguardi al futuro
        if j < k + 1:
            return None
        cvd, sd = ctx["cvd"], ctx["sd"]
        for side in (-1, 1):  # -1: massimo più alto con CVD più basso (short); +1: minimo più basso con CVD più alto
            ext = (lambda x: x[2]) if side == -1 else (lambda x: x[3])
            better = (lambda a_, b_: a_ > b_) if side == -1 else (lambda a_, b_: a_ < b_)
            if not all(better(ext(cs[j]), ext(cs[t])) for t in range(j - k, j + k + 1) if t != j):
                continue
            # pivot precedente nella stessa sessione
            day = session_start(int(cs[j][0]))
            prev = None
            for t in range(j - 1, k - 1, -1):
                if session_start(int(cs[t][0])) != day:
                    break
                if all(better(ext(cs[t]), ext(cs[u])) for u in range(t - k, t + k + 1) if u != t and u >= 0):
                    prev = t
                    break
            if prev is None or not better(ext(cs[j]), ext(cs[prev])):
                continue
            if side * (cvd[j] - cvd[prev]) <= 0:  # short: CVD più basso al nuovo massimo; long: più alto al nuovo minimo
                continue
            if sp["band_sd"] > 0 and -side * (ext(cs[j]) - (vw[j] - side * sp["band_sd"] * sd[j])) < 0:
                continue  # il nuovo estremo deve stare oltre la banda del VWAP
            stop = ext(cs[j]) - side * sp["stop_atr"] * a
            risk, reward = side * (c - stop), side * (vw[i] - c)
            if risk <= 0 or reward < sp["min_rr"] * risk:
                return None
            return side, stop, vw[i]
        return None
    if sid == "absorption":
        if not ctx.get("of"):
            return None
        av, ar = ctx["avg_vol"][i], ctx["avg_rng"][i]
        v, rng = cs[i][5], h - l
        if math.isnan(av) or av <= 0 or v < sp["vol_mult"] * av or rng > sp["range_mult"] * ar or rng <= 0:
            return None
        dl = ctx["delta"][i]
        pos = (c - l) / rng
        # tanta vendita aggressiva ma la candela chiude nella metà alta: i venditori sono stati assorbiti (long)
        side = 1 if dl < -sp["delta_frac"] * v and pos >= 0.5 else -1 if dl > sp["delta_frac"] * v and pos <= 0.5 else 0
        if not side:
            return None
        if sp["level"] == "prevday":
            pv = ctx["prev"][i]
            if pv is None:
                return None
            ext = l if side == 1 else h
            if not any(abs(ext - lv_) <= sp["level_atr"] * a for lv_ in pv):
                return None
        stop = (l if side == 1 else h) - side * sp["stop_atr"] * a
        risk = side * (c - stop)
        if risk <= 0:
            return None
        return side, stop, c + side * sp["r_target"] * risk
    if sid == "big_trades":
        if not ctx.get("of"):
            return None
        av = ctx["avg_vol"][i]
        if math.isnan(av) or av <= 0 or h <= l:
            return None
        net = cs[i][8] - cs[i][9]
        pos = (c - l) / (h - l)
        side = 1 if net >= sp["net_mult"] * av and pos >= sp["close_pos"] else \
            -1 if net <= -sp["net_mult"] * av and pos <= 1 - sp["close_pos"] else 0
        if not side or (sp["vwap_filter"] and side * (c - vw[i]) <= 0):
            return None
        stop = c - side * sp["stop_atr"] * a
        return side, stop, c + side * sp["r_target"] * sp["stop_atr"] * a
    if sid == "va_reentry":
        pv = ctx["prev"][i]
        if pv is None:
            return None
        poc, vah, val = pv[0], pv[1], pv[2]
        day = session_start(int(ts))
        if ts - day > sp["window_h"] * H1:
            return None
        k0 = i
        while k0 > 0 and session_start(int(cs[k0 - 1][0])) == day:
            k0 -= 1
        o0 = cs[k0][1]  # apertura della sessione
        side = 1 if o0 < val else -1 if o0 > vah else 0
        if not side:
            return None
        hb = sp["hold_bars"]
        if i - hb + 1 < k0:
            return None
        inside = lambda t: val <= cs[t][4] <= vah  # noqa: E731
        if not all(inside(t) for t in range(i - hb + 1, i + 1)):
            return None
        # primo segnale della sessione: prima di queste hb candele non c'era già stata una serie dentro
        for t in range(k0 + hb - 1, i):
            if all(inside(u) for u in range(t - hb + 1, t + 1)):
                return None
        ext = min(cs[t][3] for t in range(i - hb + 1, i + 1)) if side == 1 else max(cs[t][2] for t in range(i - hb + 1, i + 1))
        stop = ext - side * sp["stop_atr"] * a
        target = vah if side == 1 else val
        risk, reward = side * (c - stop), side * (target - c)
        if risk <= 0 or reward < sp["min_rr"] * risk:
            return None
        return side, stop, target
    if sid == "alphatrend":
        side = ctx["at_sig"][i - sp["delay"]]  # delay 1 = alert "Confirmed" di TradingView: una candela dopo
        if not side:
            return None
        stop = ctx["at"][i]
        if side * (c - stop) <= 0:
            stop = c - side * a  # la linea è dal lato sbagliato (succede solo all'avvio): stop a 1 ATR
        return side, stop, None
    if sid == "ib_breakout":
        lv = ctx["orb"][i]
        if lv is None:
            return None
        hi, lo = lv
        side = 1 if c > hi else -1 if c < lo else 0
        if not side or (sp["vwap_filter"] and side * (c - vw[i]) <= 0):
            return None
        if sp["delta_confirm"] and (not ctx.get("of") or side * ctx["delta"][i] <= 0):
            return None
        stop = (lo if side == 1 else hi) if sp["stop_mode"] == "range" else (hi + lo) / 2
        risk = side * (c - stop)
        if risk <= 0:
            return None
        return side, stop, c + side * sp["r_target"] * risk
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


# ------------------------------------------------------------------ AlphaTrend
def _rsi_tv(src: list[float], n: int) -> list[float]:
    """ta.rsi di TradingView (RMA dei guadagni e delle perdite)."""
    out, up, dn = [math.nan] * len(src), math.nan, math.nan
    for i in range(1, len(src)):
        ch = src[i] - src[i - 1]
        g, l_ = max(ch, 0.0), max(-ch, 0.0)
        if i < n:
            continue
        if math.isnan(up):
            up = sum(max(src[k] - src[k - 1], 0.0) for k in range(i - n + 1, i + 1)) / n
            dn = sum(max(src[k - 1] - src[k], 0.0) for k in range(i - n + 1, i + 1)) / n
        else:
            up, dn = (up * (n - 1) + g) / n, (dn * (n - 1) + l_) / n
        out[i] = 100.0 if dn == 0 else 0.0 if up == 0 else 100 - 100 / (1 + up / dn)
    return out


def _mfi_tv(candles: list[list[float]], n: int) -> list[float]:
    """ta.mfi(hlc3, n) di TradingView: flusso di denaro positivo e negativo sommato sulle ultime n candele."""
    src = [(c[2] + c[3] + c[4]) / 3 for c in candles]
    pos, neg = [0.0] * len(src), [0.0] * len(src)
    for i in range(1, len(src)):
        ch = src[i] - src[i - 1]
        pos[i] = candles[i][5] * src[i] if ch > 0 else 0.0
        neg[i] = candles[i][5] * src[i] if ch < 0 else 0.0
    out = [math.nan] * len(src)
    up = dn = 0.0
    for i in range(1, len(src)):  # somme mobili delle ultime n candele
        up += pos[i]
        dn += neg[i]
        if i > n:
            up -= pos[i - n]
            dn -= neg[i - n]
        if i >= n:
            u, d = max(up, 0.0), max(dn, 0.0)
            out[i] = 100.0 if d <= 1e-12 * max(u, 1.0) else 0.0 if u <= 1e-12 * max(d, 1.0) else 100 - 100 / (1 + u / d)
    return out


def alphatrend(candles: list[list[float]], mult: float, period: int, novolume: bool = False) -> tuple[list[float], list[int]]:
    """Linea AlphaTrend e segnali (+1 BUY, -1 SELL, 0) per ogni candela chiusa, come lo script Pine originale."""
    n = len(candles)
    tr = [math.nan] + [max(candles[i][2] - candles[i][3], abs(candles[i][2] - candles[i - 1][4]),
                           abs(candles[i][3] - candles[i - 1][4])) for i in range(1, n)]
    atr = [math.nan] * n
    run = 0.0
    for i in range(1, n):  # ta.sma(ta.tr, period): il primo true range non esiste (somma mobile)
        run += tr[i]
        if i > period:
            run -= tr[i - period]
        if i >= period:
            atr[i] = run / period
    mom = _rsi_tv([c[4] for c in candles], period) if novolume else _mfi_tv(candles, period)
    at = [0.0] * n
    for i in range(n):
        prev = at[i - 1] if i else 0.0
        if math.isnan(atr[i]):
            at[i] = prev
            continue
        if not math.isnan(mom[i]) and mom[i] >= 50:
            at[i] = max(candles[i][3] - atr[i] * mult, prev)
        else:
            up_ = candles[i][2] + atr[i] * mult
            at[i] = prev if up_ > prev else up_
    sig = [0] * n
    last_buy = last_sell = None
    for i in range(3, n):
        buy = at[i] > at[i - 2] and at[i - 1] <= at[i - 3]
        sell = at[i] < at[i - 2] and at[i - 1] >= at[i - 3]
        # filtro dell'originale: BUY solo se dopo il BUY precedente c'è stato un SELL (e viceversa)
        if buy and last_buy is not None and last_sell is not None and last_sell >= last_buy + 2:
            sig[i] = 1
        if sell and last_sell is not None and last_buy is not None and last_buy >= last_sell + 2:
            sig[i] = -1
        if buy:
            last_buy = i
        if sell:
            last_sell = i
    return at, sig


def exit_at(ctx: dict, i: int, side: int) -> tuple[str, float] | None:
    """Uscita propria della strategia sulla candela i (uscita "strategy" del Backtest): (motivo, prezzo) oppure None.
    AlphaTrend:
    - touch (predefinita): la candela tocca le linee. Si usano le due linee all'ultima chiusura (AlphaTrend e
      AlphaTrend di 2 candele prima, note prima che la candela si muova): per un long si esce quando il minimo arriva
      alla più alta delle due, per uno short quando il massimo arriva alla più bassa; prezzo = la linea, o l'apertura
      se la candela apre già oltre;
    - reverse: al segnale opposto, in chiusura;
    - line: alla prima chiusura oltre la linea AlphaTrend."""
    if ctx["sid"] == "alphatrend":
        at, c = ctx["at"], ctx["c"][i]
        mode = ctx["sp"]["exit_mode"]
        if mode == "touch":
            if i < 3:
                return None
            lvl = max(at[i - 1], at[i - 3]) if side == 1 else min(at[i - 1], at[i - 3])
            if side * (c[1] - lvl) <= 0:
                return "AlphaTrend toccato (gap)", c[1]
            if side * ((c[3] if side == 1 else c[2]) - lvl) <= 0:
                return "AlphaTrend toccato", lvl
            return None
        if mode == "reverse":
            return ("segnale opposto", c[4]) if ctx["at_sig"][i] == -side else None
        return ("chiusura oltre AlphaTrend", c[4]) if side * (c[4] - at[i]) < 0 else None
    return None
