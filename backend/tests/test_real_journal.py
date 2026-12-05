"""Diario reale: righe dello storico posizioni di OKX con le stesse convenzioni del paper."""
from backend.live.journal import row_from_history

SPEC = {"instId": "BTC-USD_UM_XPERP-310404", "ctVal": "0.001"}


def test_row_from_history_net_pnl_and_costs():
    h = {"instId": SPEC["instId"], "posId": "7", "direction": "short", "posSide": "net", "openAvgPx": "100000",
         "closeAvgPx": "99000", "closeTotalPos": "5", "cTime": "1000", "uTime": "5000", "type": "2",
         "fee": "-0.4", "fundingFee": "0.1", "pnl": "5", "realizedPnl": "4.7"}
    r = row_from_history(h, SPEC)
    assert r["side"] == "short" and r["qty"] == 0.005
    assert r["fees"] == 0.4 and r["funding"] == -0.1  # costo positivo, funding incassato negativo
    assert r["pnl"] == 4.7 and r["reason"] == "chiusura"
    assert (r["open_ts"], r["close_ts"]) == (1000, 5000)


def test_same_position_keeps_same_key_after_partial_close():
    base = {"instId": "X", "posId": "9", "direction": "long", "cTime": "1000", "openAvgPx": "1", "closeAvgPx": "1"}
    a = row_from_history({**base, "uTime": "2000", "type": "1"}, None)
    b = row_from_history({**base, "uTime": "3000", "type": "2"}, None)
    assert a["ext_id"] == b["ext_id"] and a["reason"] == "chiusura parziale" and a["qty"] is None
