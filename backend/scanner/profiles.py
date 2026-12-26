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

from backend.backtest import strategies as lib
from backend.backtest.engine import BAR_MS, Params, atr_series, build_filter, rvol_series, soldiers_side, trail_target
from backend.indicators.core import DAY_MS, crossover, crossunder, ema_series, vwap_series
from backend.scanner.triple_rsi import TRSI_PROFILES

H1 = 3_600_000
M15 = 900_000

PROFILES = {
    "ema_vwap_3m": {"name": "EMA9/VWAP 3m", "short": "3m", "bar": "3m", "bar_ms": 180_000},
    "trend_1h": {"name": "Trend 1h", "short": "1h", "bar": "1H", "bar_ms": H1},
    "soldiers_15m": {"name": "3 soldati/corvi 15m", "short": "15m", "bar": "15m", "bar_ms": M15},
}
# Profili della libreria di strategie (backend/backtest/strategies.py): regole e parametri scelti con la griglia del
# Backtest su 10 perpetual × 400 giorni (selezione sui primi 240, verifica sugli ultimi), commissioni taker incluse.
# "params" sono i filtri comuni del Backtest (volume relativo, trend, allineamento...), "sp" quelli della strategia.
# Si accendono e spengono dalla dashboard; si può scegliere la direzione. "robust" = ha retto la verifica.
LIB_PROFILES: dict[str, dict] = {
    # ORB sull'apertura di New York: range dei primi 30 minuti (2 candele 15m dalle 9:30 NY, ora legale compresa),
    # primo breakout in chiusura entro 2 ore, dal lato giusto del VWAP, volume >= 1,5x; stop al lato opposto del
    # range, target 2R. Selezione PF 1,22 (888 trade), verifica PF 1,23 (502 trade, 8/10 strumenti in utile, MC 97%).
    # Tutte le varianti vicine (finestra 2/4 h, con/senza VWAP, 2R/3R) reggono; Londra e mezzanotte UTC no.
    "orb_ny_15m": {"name": "ORB New York 15m", "short": "ORB 15m", "bar": "15m", "strategy": "orb", "exit": "levels",
                   "params": {"rvol_min": 1.5},
                   "sp": {"session": "us", "or_bars": 2, "window_h": 2.0, "stop_mode": "range", "r_target": 2.0,
                          "vwap_filter": True}, "robust": True},
    # Ritorno al VWAP solo a favore del trend (EMA200): eccesso oltre 2 ATR dal VWAP e candela che gira verso il VWAP.
    # Selezione PF 1,19 (236), verifica PF 1,16 (147, 7/10, MC 77%); senza filtro trend non regge. Campione piccolo.
    "revert_1h": {"name": "Ritorno al VWAP 1h", "short": "Ritorno 1h", "bar": "1H", "strategy": "vwap_revert",
                  "exit": "levels", "params": {"trend_len": 200},
                  "sp": {"band_atr": 2.0, "stop_atr": 0.5, "min_rr": 1.0}, "robust": True},
    # AlphaTrend (KivancOzbilgic) sul 4h, long e short, solo dal lato giusto dell'EMA200, moltiplicatore 1,0 e periodo 42;
    # uscita con stop mobile a 4 ATR (aggiornato a ogni chiusura delle 4 ore). Test su tutte le crypto OKX dal
    # dicembre 2024 (selezione fino al 2025Q4): PF 1,35 -> 1,30 in verifica, 7 trimestri su 8 in utile, varianti vicine
    # (moltiplicatore 0,5-1,5) uguali. Solo le 100 crypto più scambiate (slittamento e funding pesano sulle piccole);
    # le azioni OKX nel test non reggevano.
    # Target a 8 ATR (2 volte il rischio) dal 2026-12-26, lo stop mobile resta: su 169 crypto 2022-2026, costi 0,10% per
    # lato, guadagno medio +0,068 R contro +0,069 senza target (PF 1,19 / 1,16) e uguale in ogni periodo; lo tocca il 14%
    # dei trade. Più vicino peggiora (2 ATR +0,013 R, 4 ATR +0,043, 6 ATR +0,058), più lontano non cambia niente.
    "alphatrend_4h": {"name": "AlphaTrend 4h", "short": "AT 4h", "bar": "4H", "strategy": "alphatrend", "exit": "trail",
                      "params": {"trend_len": 200, "trail_atr": 4.0, "trail_target": 8.0}, "universe": "crypto_top100", "robust": True,
                      "sp": {"mult": 1.0, "period": 42, "exit_mode": "reverse", "delay": 0}},
    # Tolti il 2026-12-03 perché non reggevano o doppiavano l'ORB (restano provabili nel Backtest): Ventaglio EMA 1h
    # (PF 1,07/1,13), Breakout 1h (1,13/0,87), Pullback VWAP 1h (0,95/0,88), Initial balance NY (1,13/1,16, quasi
    # uguale all'ORB NY), Big trades 1h (1,18/1,34 su 3 coppie, solo order flow registrato), Divergenza CVD (0,68/0,34),
    # Assorbimento (1,03/0,54), Rientro value area (0,89/0,37).
}
for _pid, _d in LIB_PROFILES.items():
    PROFILES[_pid] = {"name": _d["name"], "short": _d["short"], "bar": _d["bar"], "bar_ms": BAR_MS[_d["bar"]],
                      "strategy": _d["strategy"]}

# Triple RSI sul giornaliero (backend/scanner/triple_rsi.py): crypto e azioni
for _pid, _d in TRSI_PROFILES.items():
    PROFILES[_pid] = {"name": _d["name"], "short": _d["short"], "bar": "1D", "bar_ms": DAY_MS}

# profili con stop (e target) da controllare a ogni candela 3m dopo l'ingresso
LEVEL_PROFILES = ("trend_1h", "soldiers_15m") + tuple(LIB_PROFILES) + tuple(TRSI_PROFILES)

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
        if pid in LIB_PROFILES and "sides" in p:
            if p["sides"] not in ("both", "long", "short"):
                raise ValueError("Direzione non valida")
            q["sides"] = p["sides"]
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
# profili della libreria con lo stop mobile: si sposta anche se il segnale ha un target
TRAIL_PROFILES = tuple(pid for pid, d in LIB_PROFILES.items() if d.get("exit") == "trail")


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


# ------------------------------------------------------------------ profili della libreria di strategie
def lib_params(pid: str, cfg: dict | None = None) -> Params:
    """Parametri del Backtest equivalenti al profilo (stessa strategia, stessi filtri, stessa uscita)."""
    d = LIB_PROFILES[pid]
    sides = (cfg or {}).get("sides", d.get("params", {}).get("sides", "both"))
    return Params.from_dict({**d.get("params", {}), "bar": d["bar"], "entry": d["strategy"], "exit": d.get("exit", "levels"),
                             "sp": dict(d.get("sp", {})), "sides": sides})


def lib_signals(pid: str, candles: list[list[float]], cfg: dict | None = None, only_last: bool = False) -> list[dict]:
    """Segnali di un profilo della libreria su candele chiuse, con le regole del Backtest: segnale della strategia,
    direzione ammessa, filtri comuni (build_filter) e livelli d'uscita (della strategia, ATR fissi o stop mobile)."""
    p = lib_params(pid, cfg)
    bar_ms = BAR_MS[p.bar]
    n = len(candles)
    if n < 3:
        return []
    ctx = lib.prepare(p.entry, candles, p.sp, bar_ms)
    blocked = build_filter(candles, p, bar_ms, ctx["vw"], ctx["atr"])
    out = []
    for i in range(n - 1 if only_last else 2, n):
        s = lib.signal_at(ctx, i)
        if not s:
            continue
        side, stop, target = s
        if (p.sides == "long" and side == -1) or (p.sides == "short" and side == 1) or blocked(i, side):
            continue
        c, a = candles[i][4], ctx["atr"][i]
        if p.exit == "trail":
            stop, target = c - side * p.trail_atr * a, trail_target(c, side, a, p.trail_target)
        elif p.exit == "atr":
            stop, target = c - side * p.atr_stop * a, c + side * p.atr_target * a
        out.append({"ts": int(candles[i][0]), "side": "long" if side == 1 else "short", "price": c, "stop": stop,
                    "target": target, "atr": a, "vwap": ctx["vw"][i]})
    return out


def with_orderflow(candles: list[list[float]], flow: dict[int, list[float]], ct_val: float) -> list[list[float]]:
    """Candele OKX (volume in contratti) → candele del Backtest con order flow: volume in valuta base e colonne
    [acquisti, vendite, big buy, big sell] dai trade registrati (zero dove non c'è registrazione)."""
    out = []
    for c in candles:
        f = flow.get(int(c[0]), (0.0, 0.0, 0.0, 0.0))
        out.append([c[0], c[1], c[2], c[3], c[4], c[5] * ct_val, *f])
    return out
