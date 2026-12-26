"""Backtest delle regole dello scanner su candele storiche.

Stessa matematica dello scanner (backend/indicators/core.py): EMA alla TradingView, VWAP di sessione UTC su ohlc4,
incrocio EMA/VWAP con conferma in chiusura. Esecuzione:
- ingresso al prezzo di chiusura della candela del segnale (taker);
- una posizione per strumento: i segnali arrivati con la posizione aperta vengono ignorati;
- uscite: chiusura oltre l'EMA (regola attuale), chiusura oltre il VWAP, stop/target in multipli di ATR
  (se nella stessa candela vengono toccati entrambi conta lo stop: ipotesi prudente; un gap oltre lo stop si
  esegue all'apertura), oppure stop mobile "chandelier" (trail): stop iniziale a trail_atr × ATR dall'ingresso,
  poi a ogni chiusura trail_atr × ATR dall'estremo favorevole raggiunto, mai a sfavore (uscita del profilo Trend 1h),
  con un target fisso facoltativo a trail_target × ATR (profilo AlphaTrend 4h);
- commissione applicata su ingresso e uscita; niente slippage né funding;
- leva (x1–x10, margine isolato): rendimenti in % del margine = movimento del prezzo × leva; se il prezzo tocca il
  prezzo di liquidazione (movimento contrario di 1/leva meno il margine di mantenimento) il margine è perso (−100%).
  Uno stop più vicino della liquidazione scatta prima; un gap oltre la liquidazione perde comunque solo il margine.
Questo modulo è puro (nessuna rete, nessun database): riceve candele [ts, o, h, l, c, vol] in ordine crescente.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, fields

from backend.backtest import strategies as lib
from backend.indicators.core import crossover, crossunder, ema_series, vwap_series

BAR_MS = {"3m": 180_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000, "1H": 3_600_000, "4H": 14_400_000}
EXITS = ("ema", "vwap", "atr", "pattern", "trail", "levels", "strategy")
ENTRIES = ("ema_vwap", "soldiers") + tuple(lib.STRATEGIES)
CONTEXTS = ("none", "pullback")
SIDES = ("both", "long", "short")
MTF = ("off", "15m", "1H", "both", "4H")
EXIT_REASON = {"ema": "chiusura oltre EMA", "vwap": "chiusura oltre VWAP"}


@dataclass
class Params:
    bar: str = "3m"
    ema_len: int = 9
    confirm: bool = True  # chiusura oltre l'EMA sulla candela dell'incrocio (come lo scanner)
    sides: str = "both"
    exit: str = "ema"
    atr_stop: float = 1.5
    atr_target: float = 3.0
    trail_atr: float = 2.0  # uscita "trail": distanza dello stop mobile in multipli di ATR(14)
    trail_target: float = 0.0  # uscita "trail": target fisso in multipli di ATR(14) dall'ingresso (0 = nessuno)
    max_bars: int = 0  # uscita a tempo dopo N candele (0 = no)
    fee_pct: float = 0.05  # per lato, in percentuale
    # filtri (0 / False / None = spento)
    rvol_min: float = 0.0  # volume della candela / media delle 20 precedenti
    trend_len: int = 0  # chiusura dal lato giusto dell'EMA(trend_len)
    vwap_slope: bool = False  # VWAP in salita per i long, in discesa per gli short (ultime 10 candele)
    atr_min_pct: float = 0.0  # ATR(14) in % del prezzo almeno questo valore
    hour_from: int | None = None  # fascia oraria UTC dell'ingresso [from, to)
    hour_to: int | None = None
    mtf: str = "off"  # allineamento richiesto sui timeframe superiori (chiusura ed EMA9 dal lato giusto del VWAP)
    leverage: float = 1.0  # x1–x10, margine isolato
    margin_pct: float = 100.0  # quota del capitale impegnata come margine in ogni trade (è il massimo che si può perdere)
    mmr_pct: float = 0.5  # margine di mantenimento in % del nozionale (OKX, primo scaglione: circa 0,4–0,5%)
    # ingresso: incrocio EMA/VWAP (scanner) oppure Three White Soldiers / Three Black Crows
    entry: str = "ema_vwap"
    body_atr: float = 0.5  # corpo minimo di ognuna delle tre candele, in multipli di ATR(14)
    wick_max: float = 0.35  # ombra contro la direzione al massimo questa quota del range della candela
    context: str = "none"  # "pullback": solo dopo un movimento contrario (chiusura prima del pattern vs 10 candele prima)
    r_target: float = 2.0  # uscita "pattern": stop oltre l'estremo delle tre candele, target a N volte il rischio
    # ingressi della libreria di strategie (backend/backtest/strategies.py): parametri propri della strategia;
    # con l'uscita "levels" valgono lo stop e il target che la strategia indica sulla candela del segnale
    sp: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict | None) -> "Params":
        names = {f.name for f in fields(cls)}
        p = cls(**{k: v for k, v in (d or {}).items() if k in names})
        if p.bar not in BAR_MS:
            raise ValueError(f"Timeframe non supportato: {p.bar}")
        if p.exit not in EXITS:
            raise ValueError(f"Uscita non valida: {p.exit}")
        if p.sides not in SIDES:
            raise ValueError(f"Direzione non valida: {p.sides}")
        if p.mtf not in MTF:
            raise ValueError(f"Filtro multi-timeframe non valido: {p.mtf}")
        if p.entry not in ENTRIES:
            raise ValueError(f"Ingresso non valido: {p.entry}")
        if p.context not in CONTEXTS:
            raise ValueError(f"Contesto non valido: {p.context}")
        if p.entry in lib.STRATEGIES:
            p.sp = lib.clean(p.entry, p.sp if isinstance(p.sp, dict) else {})
        elif p.exit in ("levels", "strategy"):
            raise ValueError("Le uscite della strategia valgono solo per le strategie della libreria")
        else:
            p.sp = {}
        p.body_atr = max(0.0, min(5.0, float(p.body_atr)))
        p.wick_max = max(0.0, min(1.0, float(p.wick_max)))
        p.r_target = max(0.2, min(20.0, float(p.r_target)))
        p.ema_len = max(2, min(200, int(p.ema_len)))
        p.trend_len = max(0, min(1000, int(p.trend_len or 0)))
        p.max_bars = max(0, int(p.max_bars or 0))
        p.fee_pct = max(0.0, float(p.fee_pct))
        p.atr_stop, p.atr_target = max(0.1, float(p.atr_stop)), max(0.1, float(p.atr_target))
        p.trail_atr = max(0.1, min(20.0, float(p.trail_atr)))
        p.trail_target = max(0.0, min(100.0, float(p.trail_target or 0)))
        p.rvol_min, p.atr_min_pct = max(0.0, float(p.rvol_min or 0)), max(0.0, float(p.atr_min_pct or 0))
        p.leverage = max(1.0, min(10.0, float(p.leverage or 1)))
        p.mmr_pct = max(0.0, min(5.0, float(p.mmr_pct)))
        p.margin_pct = max(0.1, min(100.0, float(p.margin_pct or 100)))
        for k in ("hour_from", "hour_to"):
            v = getattr(p, k)
            setattr(p, k, None if v in (None, "") else int(v) % 24)
        return p

    def to_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ serie di supporto
def aggregate(candles: list[list[float]], bar_ms: int) -> list[list[float]]:
    """Raggruppa candele più piccole in candele da `bar_ms`, allineate a UTC (es. 3m → 15m, 1H, 4H). Le colonne oltre
    la sesta (order flow: acquisti, vendite, big buy, big sell) si sommano."""
    out: list[list[float]] = []
    for row in candles:
        ts, o, h, l, c, v = row[:6]
        k = int(ts) // bar_ms * bar_ms
        if out and out[-1][0] == k:
            b = out[-1]
            b[2], b[3], b[4], b[5] = max(b[2], h), min(b[3], l), c, b[5] + v
            for j in range(6, len(row)):  # colonne di order flow (acquisti, vendite, big trades): si sommano
                b[j] += row[j]
        else:
            out.append([k, o, h, l, c, v, *row[6:]])
    return out


def atr_series(candles: list[list[float]], n: int = 14) -> list[float]:
    """ta.atr di TradingView: RMA del true range, inizializzata con la media delle prime n barre."""
    out, tr = [], []
    a = math.nan
    for i, (_, _, h, l, _, _) in enumerate(c[:6] for c in candles):
        t = h - l if i == 0 else max(h - l, abs(h - candles[i - 1][4]), abs(l - candles[i - 1][4]))
        tr.append(t)
        if i < n - 1:
            out.append(math.nan)
            continue
        a = sum(tr[-n:]) / n if math.isnan(a) else (a * (n - 1) + t) / n
        out.append(a)
    return out


def trail_target(price: float, side: int, atr: float, mult: float) -> float | None:
    """Target fisso dell'uscita "trail" a mult × ATR dal prezzo; None se spento o se per uno short finirebbe sotto zero."""
    t = price + side * mult * atr
    return t if mult and t > 0 else None


def rvol_series(candles: list[list[float]], n: int = 20) -> list[float]:
    out, s = [], 0.0
    for i, c in enumerate(candles):
        if i >= n:
            avg = s / n
            out.append(c[5] / avg if avg > 0 else math.nan)
            s -= candles[i - n][5]
        else:
            out.append(math.nan)
        s += c[5]
    return out


def htf_alignment(candles: list[list[float]], bar_ms: int, htf_ms: int) -> list[int]:
    """Per ogni candela: +1 se sull'ultima candela chiusa del timeframe superiore chiusura ed EMA9 sono sopra il VWAP,
    -1 se entrambe sotto, 0 se misto o non disponibile. È il controllo che lo scanner mostra come pro/contro."""
    if htf_ms <= bar_ms:
        return [0] * len(candles)
    hc = aggregate(candles, htf_ms)
    ema = ema_series([c[4] for c in hc], 9)
    vw = vwap_series(hc)
    sign = []
    for k, c in enumerate(hc):
        if math.isnan(ema[k]):
            sign.append(0)
            continue
        a = 1 if c[4] > vw[k] else -1
        b = 1 if ema[k] > vw[k] else -1
        sign.append(a if a == b else 0)
    out, k = [], -1
    for c in candles:
        close_t = c[0] + bar_ms
        while k + 1 < len(hc) and hc[k + 1][0] + htf_ms <= close_t:
            k += 1
        out.append(sign[k] if k >= 0 else 0)
    return out


def soldiers_side(candles: list[list[float]], atr: list[float], i: int, p: Params) -> int:
    """Three White Soldiers (+1) o Three Black Crows (-1) sulle candele i-2, i-1, i; 0 se non c'è.

    Tre candele dello stesso colore con chiusure crescenti (decrescenti), corpo di almeno `body_atr` ATR ciascuna,
    ombra contro la direzione al massimo `wick_max` del range, e ogni apertura dentro il corpo della candela prima.
    L'ATR è quello della candela prima del pattern, così il pattern stesso non gonfia la soglia."""
    if i < 3:
        return 0
    a = atr[i - 3]
    if math.isnan(a) or a <= 0:
        return 0
    k3 = candles[i - 2:i + 1]
    for side in (1, -1):
        ok = True
        for j, (_, o, h, l, c, _) in enumerate(x[:6] for x in k3):
            body = side * (c - o)
            rng = h - l
            if body <= 0 or body < p.body_atr * a or rng <= 0:
                ok = False
                break
            wick = (h - c) if side == 1 else (c - l)  # ombra contro la direzione: sopra per i long, sotto per gli short
            if wick > p.wick_max * rng:
                ok = False
                break
            if j:
                po, pc = k3[j - 1][1], k3[j - 1][4]
                if side * (c - pc) <= 0 or not (min(po, pc) <= o <= max(po, pc)):
                    ok = False
                    break
        if ok:
            if p.context == "pullback" and (i < 13 or side * (candles[i - 3][4] - candles[i - 13][4]) >= 0):
                return 0
            return side
    return 0


def build_filter(candles: list[list[float]], p: Params, bar_ms: int, vw: list[float] | None = None,
                 atr: list[float] | None = None):
    """Filtri sui segnali (volume relativo, trend EMA, pendenza del VWAP, volatilità minima, fascia oraria,
    allineamento multi-timeframe): ritorna f(i, lato) -> motivo dello scarto oppure None.
    Usata dal Backtest e dai profili segnale dello scanner, così i due applicano esattamente le stesse regole."""
    cl = [c[4] for c in candles]
    vw = vw if vw is not None else vwap_series(candles)
    if p.atr_min_pct > 0 and atr is None:
        atr = atr_series(candles)
    rvol = rvol_series(candles) if p.rvol_min > 0 else None
    trend = ema_series(cl, p.trend_len) if p.trend_len > 1 else None
    mtf = []
    if p.mtf in ("15m", "both"):
        mtf.append(("15m", htf_alignment(candles, bar_ms, BAR_MS["15m"])))
    if p.mtf in ("1H", "both"):
        mtf.append(("1H", htf_alignment(candles, bar_ms, BAR_MS["1H"])))
    if p.mtf == "4H":
        mtf.append(("4H", htf_alignment(candles, bar_ms, BAR_MS["4H"])))
    mtf = [(name, arr) for name, arr in mtf if BAR_MS[name] > bar_ms]

    def blocked(i: int, side: int) -> str | None:
        if rvol is not None and not (rvol[i] >= p.rvol_min):
            return "volume relativo"
        if trend is not None and (math.isnan(trend[i]) or (cl[i] > trend[i]) != (side == 1)):
            return f"trend EMA{p.trend_len}"
        if p.vwap_slope and (i < 10 or (vw[i] - vw[i - 10]) * side <= 0):
            return "pendenza VWAP"
        if p.atr_min_pct > 0 and not (atr[i] / cl[i] * 100 >= p.atr_min_pct):
            return "volatilità minima"
        if p.hour_from is not None and p.hour_to is not None:
            hr = (int(candles[i][0]) // 3_600_000) % 24
            ok = p.hour_from <= hr < p.hour_to if p.hour_from < p.hour_to else (hr >= p.hour_from or hr < p.hour_to)
            if not ok:
                return "fascia oraria"
        for name, arr in mtf:
            if arr[i] != side:
                return f"allineamento {name}"
        return None
    return blocked


# ------------------------------------------------------------------ simulazione
def run_instrument(inst: str, candles: list[list[float]], p: Params, start_ts: int = 0) -> dict:
    """Simula la strategia su uno strumento. Le candele prima di `start_ts` servono solo a scaldare gli indicatori."""
    bar_ms = BAR_MS[p.bar]
    n = len(candles)
    funnel = {"signals": 0, "in_position": 0, "taken": 0, "blocked": {}}
    trades: list[dict] = []
    if n < p.ema_len + 2:
        return {"inst": inst, "trades": trades, "funnel": funnel}
    cl = [c[4] for c in candles]
    ema = ema_series(cl, p.ema_len)
    vw = vwap_series(candles)
    soldiers = p.entry == "soldiers"
    ctx = lib.prepare(p.entry, candles, p.sp, bar_ms) if p.entry in lib.STRATEGIES else None
    atr = ctx["atr"] if ctx else atr_series(candles) if (p.exit in ("atr", "trail") or p.atr_min_pct > 0 or soldiers) else None
    blocked = build_filter(candles, p, bar_ms, vw, atr)
    fee2 = 2 * p.fee_pct
    lev = p.leverage
    liq_move = 1 / lev - p.mmr_pct / 100  # movimento contrario (frazione) che porta alla liquidazione

    pos = None

    def close(i: int, px: float, reason: str):
        nonlocal pos
        side, ep = pos["side"], pos["entry_px"]
        move = side * (px / ep - 1) * 100  # movimento del prezzo a favore, in %
        gross, net = move * lev, (move - fee2) * lev  # in % del margine
        liq = reason == "liquidazione" or net <= -100
        if liq:  # margine isolato: non si perde più del margine
            gross, net, reason = max(gross, -100.0), -100.0, "liquidazione"
        trades.append({
            "inst": inst, "side": "long" if side == 1 else "short",
            "entry_ts": pos["entry_ts"], "entry_px": ep, "exit_ts": int(candles[i][0]) + bar_ms, "exit_px": px,
            "bars": i - pos["i"], "move": move, "gross": gross, "net": net, "reason": reason, "liq": liq,
            "mfe": pos["mfe"] * lev, "mae": max(-100.0, pos["mae"] * lev),
        })
        pos = None

    for i in range(1, n):
        ts, o, h, l, c, _ = candles[i][:6]
        if pos and i > pos["i"]:
            side, ep = pos["side"], pos["entry_px"]
            lq, st = pos["liq"], pos["stop"]
            stop_first = st is not None and lq is not None and side * (st - lq) > 0  # lo stop è più vicino della liquidazione
            if lq is not None and not stop_first and side * ((l if side == 1 else h) - lq) <= 0:
                close(i, o if side * (o - lq) <= 0 else lq, "liquidazione")
            elif p.exit in ("atr", "pattern", "trail", "levels"):
                tg = pos["target"]
                sl_name = "stop mobile" if p.exit == "trail" else "stop"
                if side * (o - st) <= 0:
                    close(i, o, f"{sl_name} (gap)")
                elif side * ((l if side == 1 else h) - st) <= 0:
                    close(i, st, sl_name)
                elif tg is None:
                    pass
                elif side * (o - tg) >= 0:
                    close(i, o, "target (gap)")
                elif side * ((h if side == 1 else l) - tg) >= 0:
                    close(i, tg, "target")
            if pos:  # escursioni favorevole/sfavorevole massime, in % dall'ingresso
                pos["mfe"] = max(pos["mfe"], side * ((h if side == 1 else l) / ep - 1) * 100)
                pos["mae"] = min(pos["mae"], side * ((l if side == 1 else h) / ep - 1) * 100)
                if p.exit == "trail":  # chandelier: si aggiorna a fine candela e vale dalla successiva
                    pos["ext"] = max(pos["ext"], h) if side == 1 else min(pos["ext"], l)
                    if not math.isnan(atr[i]):
                        ns = pos["ext"] - side * p.trail_atr * atr[i]
                        if side * (ns - pos["stop"]) > 0:
                            pos["stop"] = ns
                line = ema[i] if p.exit == "ema" else vw[i] if p.exit == "vwap" else None
                why_out = lib.exit_at(ctx, i, side) if (ctx and p.exit == "strategy" and i > pos["i"]) else None
                if why_out:
                    close(i, why_out[1], why_out[0])
                elif line is not None and not math.isnan(line) and side * (c - line) < 0:
                    close(i, c, EXIT_REASON[p.exit])
                elif p.max_bars and i - pos["i"] >= p.max_bars:
                    close(i, c, "tempo massimo")
        if ts < start_ts:
            continue
        e0, e1, v0, v1 = ema[i - 1], ema[i], vw[i - 1], vw[i]
        lv = None
        if ctx:
            lv = lib.signal_at(ctx, i)
            if not lv:
                continue
            side = lv[0]
        elif soldiers:
            side = soldiers_side(candles, atr, i, p)
            if not side:
                continue
        else:
            if any(math.isnan(x) for x in (e0, e1, v0, v1)):
                continue
            side = 1 if crossover(e0, e1, v0, v1) else -1 if crossunder(e0, e1, v0, v1) else 0
            if not side or (p.confirm and side * (c - e1) <= 0):
                continue
        if (p.sides == "long" and side == -1) or (p.sides == "short" and side == 1):
            continue
        funnel["signals"] += 1
        if pos:
            funnel["in_position"] += 1
            continue
        why = blocked(i, side)
        if why:
            funnel["blocked"][why] = funnel["blocked"].get(why, 0) + 1
            continue
        funnel["taken"] += 1
        a = atr[i] if atr else math.nan
        if p.exit in ("atr", "trail") and math.isnan(a):
            funnel["taken"] -= 1
            funnel["blocked"]["ATR non pronto"] = funnel["blocked"].get("ATR non pronto", 0) + 1
            continue
        stop = target = None
        if p.exit == "atr":
            stop, target = c - side * p.atr_stop * a, c + side * p.atr_target * a
        elif p.exit == "trail":
            stop = c - side * p.trail_atr * a
            target = trail_target(c, side, a, p.trail_target)
        elif p.exit == "levels":
            stop, target = lv[1], lv[2]
        elif p.exit == "pattern":
            # stop oltre l'estremo delle ultime tre candele (il pattern), target a N volte il rischio
            ext = min(x[3] for x in candles[i - 2:i + 1]) if side == 1 else max(x[2] for x in candles[i - 2:i + 1])
            risk = side * (c - ext)
            if risk <= 0:
                funnel["taken"] -= 1
                continue
            stop, target = ext, c + side * p.r_target * risk
        pos = {"side": side, "entry_px": c, "i": i, "entry_ts": int(ts) + bar_ms, "mfe": 0.0, "mae": 0.0,
               "liq": c * (1 - side * liq_move) if liq_move > 0 else None, "stop": stop, "target": target, "ext": c}
    if pos:
        close(n - 1, candles[-1][4], "fine periodo")
    return {"inst": inst, "trades": trades, "funnel": funnel}


# ------------------------------------------------------------------ statistiche
def stats(trades: list[dict], margin_pct: float = 100.0) -> dict:
    """Statistiche sui rendimenti per trade in % del margine, a margine fisso (somma, niente interesse composto).
    `compound` e `capital_dd` riguardano invece il capitale: ogni trade impegna `margin_pct`% del capitale del momento
    come margine (interesse composto); `ruined` se il capitale si azzera."""
    n = len(trades)
    base = {"count": n, "win_rate": None, "win_rate_gross": None, "avg_net": None, "avg_gross": None,
            "total_net": 0.0, "total_gross": 0.0, "profit_factor": None, "avg_win": None, "avg_loss": None,
            "max_drawdown": 0.0, "avg_bars": None, "best": None, "worst": None, "avg_mfe": None, "avg_mae": None,
            "win_rate_ci": None, "long": None, "short": None, "liquidations": 0, "compound": 0.0, "capital_dd": 0.0, "ruined": False}
    if not n:
        return base
    net = [t["net"] for t in trades]
    gross = [t["gross"] for t in trades]
    wins = [x for x in net if x > 0]
    losses = [x for x in net if x <= 0]
    eq, peak, dd = 0.0, 0.0, 0.0
    for t in sorted(trades, key=lambda t: t["exit_ts"]):
        eq += t["net"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    wr = len(wins) / n
    z = 1.96  # intervallo di Wilson al 95% sul win rate
    den = 1 + z * z / n
    mid = (wr + z * z / (2 * n)) / den
    half = z * math.sqrt(wr * (1 - wr) / n + z * z / (4 * n * n)) / den
    side_stats = {}
    for s in ("long", "short"):
        ts_ = [t["net"] for t in trades if t["side"] == s]
        side_stats[s] = {"count": len(ts_), "win_rate": (sum(1 for x in ts_ if x > 0) / len(ts_)) if ts_ else None,
                         "total_net": sum(ts_)}
    loss_sum = -sum(losses)
    f = margin_pct / 100
    cap = cpeak = 1.0
    cdd = 0.0
    for t in sorted(trades, key=lambda t: t["exit_ts"]):
        cap *= max(0.0, 1 + f * t["net"] / 100)
        cpeak = max(cpeak, cap)
        cdd = max(cdd, 1 - cap / cpeak)
    return {**base,
            "win_rate": wr, "win_rate_gross": sum(1 for x in gross if x > 0) / n, "win_rate_ci": [mid - half, mid + half],
            "avg_net": sum(net) / n, "avg_gross": sum(gross) / n, "total_net": sum(net), "total_gross": sum(gross),
            "profit_factor": (sum(wins) / loss_sum) if loss_sum > 0 else None,
            "avg_win": sum(wins) / len(wins) if wins else None, "avg_loss": sum(losses) / len(losses) if losses else None,
            "max_drawdown": dd, "avg_bars": sum(t["bars"] for t in trades) / n, "best": max(net), "worst": min(net),
            "avg_mfe": sum(t["mfe"] for t in trades) / n, "avg_mae": sum(t["mae"] for t in trades) / n,
            "liquidations": sum(1 for t in trades if t.get("liq")), "compound": (cap - 1) * 100, "capital_dd": cdd * 100, "ruined": cap <= 0,
            **side_stats}


def by_hour(trades: list[dict], bar_ms: int) -> list[dict]:
    out = [{"hour": h, "count": 0, "total_net": 0.0, "wins": 0} for h in range(24)]
    for t in trades:
        h = ((t["entry_ts"] - bar_ms) // 3_600_000) % 24  # ora UTC della candela del segnale
        o = out[h]
        o["count"] += 1
        o["total_net"] += t["net"]
        o["wins"] += 1 if t["net"] > 0 else 0
    return out


def equity_curve(trades: list[dict], max_points: int = 600, margin_pct: float = 100.0) -> list[list[float]]:
    """Capitale nel tempo, in % rispetto all'inizio, con `margin_pct`% del capitale come margine per trade."""
    pts, cap, f = [], 1.0, margin_pct / 100
    for t in sorted(trades, key=lambda t: t["exit_ts"]):
        cap *= max(0.0, 1 + f * t["net"] / 100)
        pts.append([t["exit_ts"], (cap - 1) * 100])
    if len(pts) > max_points:
        step = len(pts) / max_points
        pts = [pts[int(k * step)] for k in range(max_points)] + [pts[-1]]
    return pts


def monte_carlo(nets: list[float], sims: int = 5000, seed: int = 7, margin_pct: float = 100.0) -> dict | None:
    """Ricampiona con reinserimento i rendimenti netti dei trade (stesso numero di trade del test).
    Ritorna la distribuzione del risultato finale e del drawdown massimo, e la probabilità di chiudere in utile."""
    import random

    n = len(nets)
    if n < 5:
        return None
    rng = random.Random(seed)
    f = margin_pct / 100
    finals, dds, comps, cdds = [], [], [], []
    for _ in range(sims):
        eq = peak = dd = 0.0
        cap = cpeak = 1.0
        cdd = 0.0
        for _ in range(n):
            x = nets[rng.randrange(n)]
            eq += x
            cap *= max(0.0, 1 + f * x / 100)
            if cap > cpeak:
                cpeak = cap
            elif cpeak > 0 and 1 - cap / cpeak > cdd:
                cdd = 1 - cap / cpeak
            if eq > peak:
                peak = eq
            elif peak - eq > dd:
                dd = peak - eq
        finals.append(eq)
        dds.append(dd)
        comps.append((cap - 1) * 100)
        cdds.append(cdd * 100)
    finals.sort()
    dds.sort()
    ruin = sum(1 for x in comps if x <= -100) / sims
    p_half = sum(1 for x in cdds if x >= 50) / sims
    comps.sort()
    cdds.sort()
    q = lambda a, x: a[min(len(a) - 1, int(x * len(a)))]
    return {"sims": sims, "p_profit": sum(1 for x in finals if x > 0) / sims,
            "final_p5": q(finals, 0.05), "final_p50": q(finals, 0.5), "final_p95": q(finals, 0.95),
            "dd_p50": q(dds, 0.5), "dd_p95": q(dds, 0.95),
            "p_ruin": ruin, "compound_p5": q(comps, 0.05), "compound_p50": q(comps, 0.5), "compound_p95": q(comps, 0.95),
            "p_profit_capital": sum(1 for x in comps if x > 0) / sims, "capital_dd_p50": q(cdds, 0.5),
            "capital_dd_p95": q(cdds, 0.95), "p_dd50": p_half}


def summarize(results: list[dict], p: Params, max_trades: int = 3000) -> dict:
    trades = [t for r in results for t in r["trades"]]
    funnel = {"signals": 0, "in_position": 0, "taken": 0, "blocked": {}}
    per_inst = []
    for r in results:
        f = r["funnel"]
        for k in ("signals", "in_position", "taken"):
            funnel[k] += f[k]
        for k, v in f["blocked"].items():
            funnel["blocked"][k] = funnel["blocked"].get(k, 0) + v
        s = stats(r["trades"], p.margin_pct)
        per_inst.append({"inst": r["inst"], "count": s["count"], "win_rate": s["win_rate"], "total_net": s["total_net"],
                         "profit_factor": s["profit_factor"], "avg_net": s["avg_net"], "signals": f["signals"]})
    per_inst.sort(key=lambda x: x["total_net"], reverse=True)
    recent = sorted(trades, key=lambda t: t["entry_ts"], reverse=True)[:max_trades]
    return {"params": p.to_dict(), "stats": stats(trades, p.margin_pct), "funnel": funnel, "per_inst": per_inst,
            "by_hour": by_hour(trades, BAR_MS[p.bar]), "curve": equity_curve(trades, margin_pct=p.margin_pct),
            "monte_carlo": monte_carlo([t["net"] for t in trades], margin_pct=p.margin_pct), "trades": recent,
            "trades_total": len(trades)}
