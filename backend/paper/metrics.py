"""Metriche del conto: rendimento, rischio, distribuzione dei trade e storico del saldo.

Modulo puro (nessun database, nessuna rete): riceve le operazioni chiuse del diario (pnl netto in USDT, già al netto
di commissioni e funding), il saldo iniziale, le istantanee periodiche dell'equity e lo stato attuale del conto.
Serve sia il conto paper sia, in futuro, il conto OKX collegato (stessi campi del diario).
"""
from __future__ import annotations

import math
import time
from collections import defaultdict

DAY_MS = 86_400_000
WEEKDAYS = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")


def _wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if not n:
        return None
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [mid - half, mid + half]


def _streaks(pnls: list[float]) -> tuple[int, int, int]:
    """Serie più lunga di vinte, di perse, e serie attuale (positiva = vinte di fila, negativa = perse)."""
    best_w = best_l = cur = 0
    for x in pnls:
        if x > 0:
            cur = cur + 1 if cur > 0 else 1
            best_w = max(best_w, cur)
        else:
            cur = cur - 1 if cur < 0 else -1
            best_l = max(best_l, -cur)
    return best_w, best_l, cur


def _group(trades: list[dict], key) -> list[dict]:
    g: dict = defaultdict(list)
    for t in trades:
        g[key(t)].append(t["pnl"])
    out = []
    for k, xs in g.items():
        w = [x for x in xs if x > 0]
        loss = -sum(x for x in xs if x <= 0)
        out.append({"key": k, "count": len(xs), "net": sum(xs), "win_rate": len(w) / len(xs),
                    "profit_factor": (sum(w) / loss) if loss > 0 else None, "avg": sum(xs) / len(xs)})
    return sorted(out, key=lambda r: r["net"], reverse=True)


def account_metrics(trades: list[dict], initial: float, snaps: list[dict] | None = None, now: dict | None = None,
                    profiles: dict[int, str] | None = None, now_ms: int | None = None) -> dict:
    """trades: righe del diario (inst, side, open_ts, close_ts, fees, funding, pnl, signal_id, reason).
    snaps: istantanee [{ts, balance, equity}] in ordine di tempo. now: istantanea attuale del conto (balance, equity,
    positions). profiles: signal_id -> profilo che ha generato il segnale."""
    now_ms = now_ms or int(time.time() * 1000)
    trades = sorted(trades, key=lambda t: t["close_ts"])
    snaps = snaps or []
    profiles = profiles or {}
    pnls = [float(t["pnl"] or 0) for t in trades]
    n = len(pnls)
    wins = [x for x in pnls if x > 0]
    losses = [x for x in pnls if x <= 0]
    gross_w, gross_l = sum(wins), -sum(losses)
    net = sum(pnls)
    balance = float(now["balance"]) if now else initial + net
    equity = float(now["equity"]) if now else balance
    upnl = sum(p.get("upnl", 0) for p in (now or {}).get("positions", []))

    # storico del saldo: un punto per ogni operazione chiusa (saldo realizzato) + istantanee dell'equity
    start_ts = (trades[0]["open_ts"] or trades[0]["close_ts"]) if trades else (snaps[0]["ts"] if snaps else now_ms)
    bal_curve = [[start_ts, initial]]
    b = initial
    for t, x in zip(trades, pnls):
        b += x
        bal_curve.append([t["close_ts"], b])
    eq_curve = [[s["ts"], s["equity"]] for s in snaps if s["ts"] >= start_ts]
    eq_curve.append([now_ms, equity])

    # drawdown sul saldo realizzato e sull'equity (istantanee incluse): si prende il peggiore
    def dd_info(curve: list[list[float]]):
        peak, peak_ts = -math.inf, None
        mdd = mdd_abs = 0.0
        longest = 0
        under_since = None
        series = []
        for ts, v in curve:
            if v >= peak:
                if under_since is not None:
                    longest = max(longest, ts - under_since)
                peak, peak_ts, under_since = v, ts, None
            elif under_since is None:
                under_since = peak_ts
            d = (peak - v) / peak if peak > 0 else 0.0
            if d > mdd:
                mdd, mdd_abs = d, peak - v
            series.append([ts, -d * 100])
        if under_since is not None:
            longest = max(longest, curve[-1][0] - under_since)
        cur = series[-1][1] if series else 0.0
        return mdd, mdd_abs, longest, cur, series

    merged = sorted(bal_curve + eq_curve, key=lambda p: p[0])
    mdd, mdd_abs, under_ms, cur_dd, dd_series = dd_info(merged)

    # rendimenti giornalieri (UTC) sul saldo realizzato: base per Sharpe, Sortino e calendario
    daily: dict[int, float] = defaultdict(float)
    for t, x in zip(trades, pnls):
        daily[t["close_ts"] // DAY_MS * DAY_MS] += x
    days_sorted = sorted(daily)
    rets = []
    run = initial
    day_rows = []
    for d in days_sorted:
        r = daily[d] / run if run > 0 else 0.0
        rets.append(r)
        day_rows.append({"ts": d, "pnl": daily[d], "ret": r * 100})
        run += daily[d]
    # giorni senza operazioni contano come rendimento zero tra il primo e l'ultimo giorno
    span_days = ((now_ms // DAY_MS) - (start_ts // DAY_MS) + 1) if trades else 0
    zeros = max(0, span_days - len(rets))
    all_rets = rets + [0.0] * zeros
    sharpe = sortino = None
    if len(all_rets) >= 5:
        mu = sum(all_rets) / len(all_rets)
        sd = math.sqrt(sum((r - mu) ** 2 for r in all_rets) / (len(all_rets) - 1))
        dn = math.sqrt(sum(min(0.0, r) ** 2 for r in all_rets) / len(all_rets))
        sharpe = mu / sd * math.sqrt(365) if sd > 0 else None
        sortino = mu / dn * math.sqrt(365) if dn > 0 else None

    monthly: dict[str, float] = defaultdict(float)
    for t, x in zip(trades, pnls):
        monthly[time.strftime("%Y-%m", time.gmtime(t["close_ts"] / 1000))] += x
    hold = [(t["close_ts"] - t["open_ts"]) for t in trades if t.get("open_ts")]
    hold_w = [(t["close_ts"] - t["open_ts"]) for t, x in zip(trades, pnls) if t.get("open_ts") and x > 0]
    hold_l = [(t["close_ts"] - t["open_ts"]) for t, x in zip(trades, pnls) if t.get("open_ts") and x <= 0]
    best_w, best_l, cur_streak = _streaks(pnls)
    by_hour = [{"hour": h, "count": 0, "net": 0.0} for h in range(24)]
    by_wd = [{"day": WEEKDAYS[d], "count": 0, "net": 0.0} for d in range(7)]
    for t, x in zip(trades, pnls):
        ts = t.get("open_ts") or t["close_ts"]
        h = by_hour[(ts // 3_600_000) % 24]
        h["count"] += 1
        h["net"] += x
        w = by_wd[time.gmtime(ts / 1000).tm_wday]
        w["count"] += 1
        w["net"] += x

    # distribuzione dei risultati: 12 classi tra il peggiore e il migliore
    hist = []
    if n >= 2 and max(pnls) > min(pnls):
        lo, hi = min(pnls), max(pnls)
        k = 12
        width = (hi - lo) / k
        hist = [{"from": lo + i * width, "to": lo + (i + 1) * width, "count": 0} for i in range(k)]
        for x in pnls:
            hist[min(k - 1, int((x - lo) / width))]["count"] += 1

    def reason(t):
        r = (t.get("reason") or "").lower()
        if "liquid" in r:
            return "liquidazione"
        if "stop" in r:
            return "stop loss"
        if "take" in r or "target" in r:
            return "take profit"
        return "manuale" if "manual" in r else (t.get("reason") or "altro")

    total_ret = (equity / initial - 1) * 100 if initial > 0 else None
    days_active = max(1.0, (now_ms - start_ts) / DAY_MS) if trades else None
    return {
        "initial": initial, "balance": balance, "equity": equity, "upnl": upnl,
        "net": net, "total_return": total_ret, "fees": sum(float(t["fees"] or 0) for t in trades),
        "funding": sum(float(t["funding"] or 0) for t in trades), "count": n,
        "win_rate": len(wins) / n if n else None, "win_rate_ci": _wilson(len(wins), n),
        "profit_factor": (gross_w / gross_l) if gross_l > 0 else None, "gross_win": gross_w, "gross_loss": gross_l,
        "expectancy": net / n if n else None, "avg_win": gross_w / len(wins) if wins else None,
        "avg_loss": -gross_l / len(losses) if losses else None,
        "payoff": (gross_w / len(wins)) / (gross_l / len(losses)) if wins and losses and gross_l > 0 else None,
        "best": max(pnls) if pnls else None, "worst": min(pnls) if pnls else None,
        "max_drawdown": mdd * 100, "max_drawdown_abs": mdd_abs, "current_drawdown": -cur_dd,
        "longest_underwater_ms": under_ms, "recovery_factor": (net / mdd_abs) if mdd_abs > 0 else None,
        "sharpe": sharpe, "sortino": sortino,
        "calmar": (total_ret / 100 * 365 / days_active) / mdd if (mdd > 0 and days_active and days_active >= 30 and total_ret is not None) else None,
        "max_win_streak": best_w, "max_loss_streak": best_l, "current_streak": cur_streak,
        "avg_hold_ms": sum(hold) / len(hold) if hold else None,
        "avg_hold_win_ms": sum(hold_w) / len(hold_w) if hold_w else None,
        "avg_hold_loss_ms": sum(hold_l) / len(hold_l) if hold_l else None,
        "trades_per_day": n / days_active if days_active else None,
        "days_positive": sum(1 for d in day_rows if d["pnl"] > 0), "days_traded": len(day_rows),
        "best_day": max(day_rows, key=lambda d: d["pnl"]) if day_rows else None,
        "worst_day": min(day_rows, key=lambda d: d["pnl"]) if day_rows else None,
        "long": next((g for g in _group(trades, lambda t: t["side"]) if g["key"] == "long"), None),
        "short": next((g for g in _group(trades, lambda t: t["side"]) if g["key"] == "short"), None),
        "by_inst": _group(trades, lambda t: t["inst"]),
        "by_profile": _group(trades, lambda t: profiles.get(t.get("signal_id")) or "manuale"),
        "by_reason": _group(trades, reason),
        "by_hour": by_hour, "by_weekday": by_wd, "hist": hist,
        "monthly": [{"month": k, "pnl": v} for k, v in sorted(monthly.items())],
        "daily": day_rows[-90:],
        "balance_curve": bal_curve, "equity_curve": eq_curve[-2000:], "drawdown": dd_series[-2000:],
        "start_ts": start_ts, "open_positions": len((now or {}).get("positions", [])),
    }
