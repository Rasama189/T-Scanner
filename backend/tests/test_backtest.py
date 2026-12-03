import math

import pytest

from backend.backtest.engine import (Params, aggregate, atr_series, htf_alignment, monte_carlo, run_instrument,
                                     stats, summarize)
from backend.indicators.core import evaluate_series

DAY = 86_400_000
BAR = 180_000


def mk(closes, t0=DAY, spread=0.0, vols=None):
    return [[t0 + i * BAR, c, c * (1 + spread), c * (1 - spread), c, (vols[i] if vols else 1.0)]
            for i, c in enumerate(closes)]


def wave(n=600, amp=3.0, period=40):
    return [100 + amp * math.sin(i * 2 * math.pi / period) + i * 0.002 for i in range(n)]


def test_entries_match_scanner_signals():
    cs = mk(wave())
    res = run_instrument("X", cs, Params(fee_pct=0))
    sig = [s for s in evaluate_series(cs) if s["confirmed"]]
    first = res["trades"][0]
    assert first["entry_ts"] == sig[0]["ts"] + BAR  # ingresso alla chiusura della candela del segnale
    assert first["entry_px"] == pytest.approx(sig[0]["price"])
    assert res["funnel"]["signals"] == len(sig)


def test_fees_are_charged_on_both_sides():
    cs = mk(wave())
    a = run_instrument("X", cs, Params(fee_pct=0))["trades"]
    b = run_instrument("X", cs, Params(fee_pct=0.05))["trades"]
    assert len(a) == len(b)
    for x, y in zip(a, b):
        assert y["net"] == pytest.approx(x["gross"] - 0.10)


def test_ema_exit_on_close_beyond_ema():
    closes = [100] * 20 + [95] * 15 + [110] * 10 + [90] * 5
    t = run_instrument("X", mk(closes), Params(fee_pct=0))["trades"]
    long = [x for x in t if x["side"] == "long"][0]
    assert long["reason"] == "chiusura oltre EMA"
    assert long["exit_px"] == 90


def test_atr_stop_wins_when_both_hit_in_same_bar():
    closes = [100] * 20 + [95] * 15 + [110] * 4
    cs = mk(closes, spread=0.001)
    # candela enorme dopo l'ingresso: tocca sia stop che target
    ts = cs[-1][0] + BAR
    cs.append([ts, 110, 200, 50, 110, 1.0])
    t = run_instrument("X", cs, Params(exit="atr", atr_stop=1, atr_target=1, fee_pct=0))["trades"]
    first = [x for x in t if x["side"] == "long"][0]
    assert first["reason"].startswith("stop")
    assert first["net"] < 0


def test_filters_are_counted_in_funnel():
    cs = mk(wave())
    res = run_instrument("X", cs, Params(rvol_min=5.0))  # volume costante: nessun segnale passa
    f = res["funnel"]
    assert not res["trades"]
    assert f["blocked"].get("volume relativo") == f["signals"] - f["in_position"] > 0


def test_hour_filter_wraps_midnight():
    cs = mk(wave(2000))
    t = run_instrument("X", cs, Params(hour_from=22, hour_to=2, fee_pct=0))["trades"]
    assert t
    for x in t:
        hr = ((x["entry_ts"] - BAR) // 3_600_000) % 24
        assert hr >= 22 or hr < 2


def test_aggregate_builds_utc_aligned_bars():
    cs = mk([1, 2, 3, 4, 5, 6], vols=[1, 1, 1, 1, 1, 1])
    agg = aggregate(cs, 900_000)  # 5 candele da 3m
    assert agg[0][0] == DAY and agg[0][1] == 1 and agg[0][4] == 5 and agg[0][5] == 5
    assert agg[1][0] == DAY + 900_000 and agg[1][4] == 6


def test_htf_alignment_uses_only_closed_bars():
    cs = mk([100 + i for i in range(200)])  # salita costante: allineamento long
    al = htf_alignment(cs, BAR, 900_000)
    assert al[3] == 0  # nessuna candela da 15m ancora chiusa
    assert al[-1] == 1


def test_atr_matches_rma_definition():
    cs = mk([10, 11, 12, 11, 13], spread=0.0)
    a = atr_series(cs, 3)
    assert math.isnan(a[1]) and a[2] == pytest.approx((0 + 1 + 1) / 3)


def test_stats_and_monte_carlo():
    trades = [{"inst": "X", "side": "long", "entry_ts": i, "exit_ts": i, "bars": 1, "gross": g, "net": g,
               "mfe": 0, "mae": 0} for i, g in enumerate([1, -0.5, 1, -0.5, 1, -0.5])]
    s = stats(trades)
    assert s["win_rate"] == pytest.approx(0.5)
    assert s["profit_factor"] == pytest.approx(2.0)
    assert s["total_net"] == pytest.approx(1.5)
    assert s["max_drawdown"] == pytest.approx(0.5)
    mc = monte_carlo([t["net"] for t in trades], sims=500)
    assert 0 < mc["p_profit"] <= 1 and mc["final_p5"] <= mc["final_p50"] <= mc["final_p95"]


def test_summarize_shape():
    cs = mk(wave())
    out = summarize([run_instrument("X", cs, Params())], Params())
    assert out["stats"]["count"] == out["trades_total"] == len(out["trades"])
    assert out["per_inst"][0]["inst"] == "X"
    assert len(out["by_hour"]) == 24


def test_params_validation():
    with pytest.raises(ValueError):
        Params.from_dict({"bar": "2m"})
    p = Params.from_dict({"hour_from": "", "hour_to": 25, "unknown": 1})
    assert p.hour_from is None and p.hour_to == 1


def test_leverage_scales_returns_on_margin():
    cs = mk(wave())
    a = run_instrument("X", cs, Params(fee_pct=0.05))["trades"]
    b = run_instrument("X", cs, Params(fee_pct=0.05, leverage=5))["trades"]
    assert len(a) == len(b)
    for x, y in zip(a, b):
        assert y["move"] == pytest.approx(x["move"])
        if not y["liq"]:
            assert y["net"] == pytest.approx(x["net"] * 5)


def test_liquidation_loses_only_the_margin():
    # long che scende del 15%: a 10x (liquidazione a circa -9,5%) perde tutto il margine, a 1x no
    closes = wave(300) + [100.0] * 5
    cs = mk(closes)
    p10 = Params(fee_pct=0, leverage=10, sides="long")
    tr = run_instrument("X", cs, p10)["trades"]
    assert tr
    # forzo un crollo subito dopo l'ingresso del primo trade
    i = next(k for k, c in enumerate(cs) if c[0] + BAR == tr[0]["entry_ts"])
    ep = cs[i][4]
    crash = [r[:] for r in cs]
    crash[i + 1] = [crash[i + 1][0], ep, ep, ep * 0.85, ep * 0.86, 1.0]
    t10 = run_instrument("X", crash, p10)["trades"][0]
    assert t10["liq"] and t10["net"] == -100 and t10["reason"] == "liquidazione"
    assert t10["exit_px"] == pytest.approx(ep * (1 - (0.1 - 0.005)))
    t1 = run_instrument("X", crash, Params(fee_pct=0, leverage=1, sides="long"))["trades"][0]
    assert not t1["liq"] and t1["net"] > -100


def test_tight_stop_fires_before_liquidation():
    cs = mk(wave(), spread=0.002)
    p = Params(fee_pct=0, leverage=10, exit="atr", atr_stop=0.5, atr_target=3)
    for t in run_instrument("X", cs, p)["trades"]:
        assert not t["liq"]


def test_compound_and_ruin():
    tr = [{"net": 50.0, "gross": 50.0, "side": "long", "exit_ts": 1, "bars": 1, "mfe": 0, "mae": 0},
          {"net": -100.0, "gross": -100.0, "side": "long", "exit_ts": 2, "bars": 1, "mfe": 0, "mae": 0, "liq": True}]
    s = stats(tr)
    assert s["liquidations"] == 1 and s["ruined"] and s["compound"] == pytest.approx(-100)
    mc = monte_carlo([10.0] * 9 + [-100.0], sims=500)
    assert 0 < mc["p_ruin"] < 1


def test_margin_fraction_scales_capital():
    tr = [{"net": 20.0, "gross": 20.0, "side": "long", "exit_ts": 1, "bars": 1, "mfe": 0, "mae": 0},
          {"net": -100.0, "gross": -100.0, "side": "long", "exit_ts": 2, "bars": 1, "mfe": 0, "mae": 0, "liq": True}]
    s = stats(tr, margin_pct=10)
    assert not s["ruined"]
    assert s["compound"] == pytest.approx((1.02 * 0.9 - 1) * 100)
    assert s["capital_dd"] == pytest.approx(10)
    full = monte_carlo([10.0] * 9 + [-100.0], sims=500)
    part = monte_carlo([10.0] * 9 + [-100.0], sims=500, margin_pct=10)
    assert part["p_ruin"] == 0 and full["p_ruin"] > 0


def _flat(n=40, px=100.0):
    # candele tranquille con range 1 (ATR circa 1) per scaldare l'ATR
    return [[DAY + i * BAR, px, px + 0.5, px - 0.5, px, 1.0] for i in range(n)]


def _soldiers(cs, side=1, body=1.0, wick=0.1, inside=True):
    t = cs[-1][0]
    c = cs[-1][4]
    out = list(cs)
    o = c
    for k in range(3):
        cl = o + side * body
        hi, lo = (cl + wick, o - 0.05) if side == 1 else (o + 0.05, cl - wick)
        out.append([t + (k + 1) * BAR, o, hi, lo, cl, 1.0])
        o = (o + cl) / 2 if inside else cl + side * 0.3  # apertura dentro (o fuori) il corpo precedente
    return out


def test_three_soldiers_and_crows_detected():
    from backend.backtest.engine import soldiers_side
    p = Params(entry="soldiers", body_atr=0.5, wick_max=0.35)
    for side in (1, -1):
        cs = _soldiers(_flat(), side)
        atr = atr_series(cs)
        assert soldiers_side(cs, atr, len(cs) - 1, p) == side
        assert soldiers_side(cs, atr, len(cs) - 2, p) == 0  # servono tutte e tre


def test_three_soldiers_rules_reject():
    from backend.backtest.engine import soldiers_side
    p = Params(entry="soldiers", body_atr=0.5, wick_max=0.35)
    for cs in (_soldiers(_flat(), 1, body=0.2),  # corpi troppo piccoli rispetto all'ATR
               _soldiers(_flat(), 1, wick=3.0),  # ombra superiore lunga
               _soldiers(_flat(), 1, inside=False)):  # aperture fuori dal corpo precedente
        assert soldiers_side(cs, atr_series(cs), len(cs) - 1, p) == 0
    # contesto "pullback": sui soldati serve un ribasso prima
    cs = _soldiers(_flat(), 1)
    assert soldiers_side(cs, atr_series(cs), len(cs) - 1, Params(entry="soldiers", context="pullback")) == 0
    down = [[DAY + i * BAR, 120 - i, 120.5 - i, 119.5 - i, 120 - i, 1.0] for i in range(40)]
    cs = _soldiers(down, 1)
    assert soldiers_side(cs, atr_series(cs), len(cs) - 1, Params(entry="soldiers", context="pullback")) == 1


def test_pattern_exit_stop_beyond_pattern_and_r_target():
    cs = _soldiers(_flat(), 1)
    ep = cs[-1][4]
    low = min(c[3] for c in cs[-3:])
    t0 = cs[-1][0]
    cs.append([t0 + BAR, ep, ep + 10, ep - 0.1, ep + 5, 1.0])  # tocca il target
    tr = run_instrument("X", cs, Params(entry="soldiers", exit="pattern", r_target=2, fee_pct=0))["trades"]
    assert tr and tr[0]["entry_px"] == ep
    assert tr[0]["reason"] == "target"
    assert tr[0]["exit_px"] == pytest.approx(ep + 2 * (ep - low))
