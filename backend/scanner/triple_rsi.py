"""Profili Triple RSI sul giornaliero (candele 1D allineate a UTC): uno per i perpetual crypto, uno per quelli azionari.

Regole (solo long, dalla Triple RSI di QuantifiedStrategies, ottimizzate nel backtest del 3/12/2026):
- RSI(n) di Wilder sotto `below`, in calo da `n_down` candele di fila;
- se `prior` < 100: RSI di `n_down` candele fa sotto `prior`;
- filtro trend: chiusura sopra la SMA(trend_len) (0 = spento);
- ingresso alla chiusura della candela giornaliera;
- uscita (la prima che scatta): RSI sopra `exit_rsi` in chiusura; target a `target_atr` × ATR(14) dall'ingresso;
  stop mobile a `trail_atr` × ATR(14) dalla chiusura più alta raggiunta, aggiornato a ogni chiusura del giorno e mai
  all'indietro (0 = spenti). Stop e target si controllano durante il giorno come gli altri profili con livelli.

Crypto (BTC 1D 2018-2026, selezione 2018-23 / verifica 2024-26): RSI(3) < 35, 3 cali, SMA150, uscita RSI > 70 /
target 2 ATR / stop mobile 3 ATR -> 53 trade, win 81%, CAGR 21,5%, drawdown 16%, regge in verifica.
Azioni (213 titoli presenti su OKX, storia 2010-2026, selezione 2010-19 / verifica 2020-26): RSI(5) < 20, 3 cali,
RSI 3 candele fa < 60, nessun filtro trend, uscita RSI > 60 -> verifica PF 1,62 su 4036 trade, win 69%; sui dati OKX
reali (feb-dic 2026) PF 2,0. Dal 15/12/2026 anche target a 2 ATR e stop fisso a `stop_atr` = 5 ATR dall'ingresso (216
titoli, stessi periodi: PF 1,49 / 1,47, OKX 1,90; senza livelli 1,67 / 1,55, OKX 2,13). Il target non toglie niente; lo
stop è un paracadute, e più è vicino più rovina la strategia, che compra mentre il titolo scende (verifica: 3 ATR PF
1,36, 1,5 ATR 1,27). Dal 17/12/2026 lo stop non sta mai oltre `stop_cap` = 20% dall'ingresso: sui titoli molto
volatili 5 ATR arrivava al -70% (MSTR con ATR al 14%). Verifica 2020-26: PF 1,32 invece di 1,47, ma l'1% dei trade
peggiori perde il 28% invece del 51% e, a rischio fisso, il guadagno per unità di rischio sale (+0,07 R contro +0,05;
dati OKX +0,17 contro +0,05). Escludere i titoli molto volatili invece peggiora: i segnali con ATR oltre il 10% sono i
migliori (PF 2,05). Per le azioni si usano solo le candele dei giorni feriali: nel weekend i perpetual OKX
quotano con volumi minimi e sfaserebbero l'RSI rispetto ai giorni di borsa.
"""
from __future__ import annotations

import math

from backend.backtest.engine import atr_series

DAY = 86_400_000

TRSI_PROFILES: dict[str, dict] = {
    "trsi_crypto": {"name": "Triple RSI crypto 1D", "short": "RSI 1D", "category": "1", "weekdays": False,
                    "rsi_len": 3, "below": 35.0, "n_down": 3, "prior": 100.0, "trend_len": 150,
                    "exit_rsi": 70.0, "target_atr": 2.0, "trail_atr": 3.0, "stop_atr": 0.0, "stop_cap": 0.0},
    "trsi_stock": {"name": "Triple RSI azioni 1D", "short": "RSI az. 1D", "category": "3", "weekdays": True,
                   "rsi_len": 5, "below": 20.0, "n_down": 3, "prior": 60.0, "trend_len": 0,
                   "exit_rsi": 60.0, "target_atr": 2.0, "trail_atr": 0.0, "stop_atr": 5.0, "stop_cap": 0.20},
}
RSI_EXIT = "RSI sopra"


def rsi_series(close: list[float], n: int) -> list[float]:
    """RSI di Wilder (come ta.rsi di TradingView): medie RMA dei rialzi e dei ribassi, prima media semplice."""
    out = [math.nan] * len(close)
    if len(close) <= n:
        return out
    up = [max(close[i] - close[i - 1], 0.0) for i in range(1, len(close))]
    dn = [max(close[i - 1] - close[i], 0.0) for i in range(1, len(close))]
    au, ad = sum(up[:n]) / n, sum(dn[:n]) / n
    for i in range(n, len(close)):
        if i > n:
            au = (au * (n - 1) + up[i - 1]) / n
            ad = (ad * (n - 1) + dn[i - 1]) / n
        out[i] = 100.0 if ad == 0 else 100 - 100 / (1 + au / ad)
    return out


def sma_series(values: list[float], n: int) -> list[float]:
    out = [math.nan] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def weekday(ts: float) -> int:
    return (int(ts) // DAY + 3) % 7  # 1/1/1970 era giovedì: 0 = lunedì ... 5 = sabato, 6 = domenica


SPLITS = (2, 3, 4, 5, 6, 7, 8, 10, 12, 15, 20, 25, 30, 40, 50, 100)


def split_factor(prev_close: float, close: float) -> float | None:
    """Fattore che riporta i prezzi vecchi alla scala nuova se fra le due chiusure c'è stato uno split (o un
    raggruppamento), altrimenti None. Un 2:1 si riconosce solo se la chiusura è quasi esattamente la metà (o il doppio):
    un titolo può perdere davvero il 40% in un giorno."""
    if not (prev_close > 0 and close > 0):
        return None
    r = close / prev_close
    n = min(SPLITS, key=lambda k: abs(math.log(max(r, 1 / r) / k)))
    if abs(math.log(max(r, 1 / r) / n)) > math.log(1.06 if n == 2 else 1.25) or (n > 2 and max(r, 1 / r) < 2.5):
        return None
    return float(n) if r > 1 else 1 / n


def adjust_splits(candles: list[list[float]]) -> list[list[float]]:
    """Candele con i prezzi prima di uno split riportati alla scala di oggi: OKX non lo fa, e un 10:1 sembrerebbe un
    crollo del 90% (RSI e ATR sbagliati per settimane). La candela del giorno dello split ha prezzi misti."""
    out = candles
    for i in range(len(candles) - 1, 0, -1):
        f = split_factor(candles[i - 1][4], candles[i][4])
        if f is None:
            continue
        if out is candles:
            out = [list(c) for c in candles]
        k = out[i][4] / candles[i][4]  # scala già applicata da uno split successivo
        old, c = candles[i - 1][4], candles[i][4]
        day = [x * f if abs(math.log(x / old)) < abs(math.log(x / c)) else x for x in candles[i][1:4]]
        o, h, l = day[0] * k, max(*day, c) * k, min(*day, c) * k
        out[i][1:4] = [o, h, l]
        for row in out[:i]:
            row[1:5] = [x * f for x in row[1:5]]
    return out


def daily_rows(pid: str, candles: list[list[float]]) -> list[list[float]]:
    """Candele su cui lavora il profilo: per le azioni solo i giorni feriali, con gli split corretti."""
    if TRSI_PROFILES[pid]["weekdays"]:
        return [c for c in adjust_splits(candles) if weekday(c[0]) < 5]
    return candles


def signals(pid: str, candles: list[list[float]], only_last: bool = False) -> list[dict]:
    """Segnali long su candele giornaliere chiuse [ts,o,h,l,c,vol] in ordine crescente (già filtrate con daily_rows).
    Lo stop è quello mobile iniziale (trail_atr) o quello fisso (stop_atr), il target è fisso; None se spenti, o se lo
    strumento è troppo nuovo per avere un ATR."""
    p = TRSI_PROFILES[pid]
    n, nd = p["rsi_len"], p["n_down"]
    cl = [c[4] for c in candles]
    if len(cl) < max(n, p["trend_len"]) + nd + 2:
        return []
    r = rsi_series(cl, n)
    ma = sma_series(cl, p["trend_len"]) if p["trend_len"] else None
    atr = atr_series(candles)
    out = []
    for i in range(len(cl) - 1 if only_last else nd + 1, len(cl)):
        if i < nd or any(math.isnan(r[i - k]) for k in range(nd + 1)):
            continue
        if not r[i] < p["below"]:
            continue
        if not all(r[i - k] < r[i - k - 1] for k in range(nd)):
            continue
        if p["prior"] < 100 and not r[i - nd] < p["prior"]:
            continue
        if ma is not None and (math.isnan(ma[i]) or not cl[i] > ma[i]):
            continue
        a, c = atr[i], cl[i]
        if math.isnan(a) and p["trail_atr"]:
            continue  # senza ATR non c'è lo stop mobile, che è parte della strategia
        stop_k, has = p["trail_atr"] or p["stop_atr"], not math.isnan(a)
        dist = stop_k * a if stop_k and has else math.nan
        if p.get("stop_cap"):
            dist = min(dist, p["stop_cap"] * c)
        out.append({"ts": int(candles[i][0]), "side": "long", "price": c, "atr": a, "rsi": r[i],
                    "stop": c - dist if stop_k and has and c > dist else None,
                    "target": c + p["target_atr"] * a if p["target_atr"] and has else None})
    return out


def rsi_exit(pid: str, candles: list[list[float]]) -> tuple[float, str] | None:
    """Uscita sull'RSI alla chiusura dell'ultima candela: (prezzo, motivo) oppure None."""
    p = TRSI_PROFILES[pid]
    if not p["exit_rsi"]:
        return None
    r = rsi_series([c[4] for c in candles], p["rsi_len"])
    if r and not math.isnan(r[-1]) and r[-1] > p["exit_rsi"]:
        return candles[-1][4], f"{RSI_EXIT} {p['exit_rsi']:g} (RSI {r[-1]:.0f})"
    return None


def trail_stop(pid: str, candles: list[list[float]], entry_px: float, stop: float, entry_day: int) -> float:
    """Stop mobile dopo le candele giornaliere chiuse successive a quella d'ingresso: chiusura più alta raggiunta
    (dal prezzo d'ingresso) meno trail_atr × ATR(14) della candela; si sposta solo verso l'alto. Idempotente."""
    p = TRSI_PROFILES[pid]
    if not p["trail_atr"]:
        return stop
    atr = atr_series(candles)
    ext = entry_px
    for i, c in enumerate(candles):
        if c[0] <= entry_day:
            continue
        ext = max(ext, c[4])
        if not math.isnan(atr[i]):
            stop = max(stop, ext - p["trail_atr"] * atr[i])
    return stop


def aggregate_day(h1: list[list[float]], day_ts: int) -> list[float] | None:
    """Candela giornaliera UTC dalle 24 candele 1h del giorno; None se ne manca qualcuna."""
    part = [c for c in h1 if day_ts <= c[0] < day_ts + DAY]
    if len(part) != 24:
        return None
    return [float(day_ts), part[0][1], max(c[2] for c in part), min(c[3] for c in part), part[-1][4],
            sum(c[5] for c in part)]
