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
