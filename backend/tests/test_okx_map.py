"""Mappatura tra il formato del paper e quello di OKX (contratti, corpi d'ordine, posizioni, algo)."""
import pytest

from backend.live.okx_map import (account_totals, err_text, order_body, parse_algo, parse_order, parse_position,
                                  position_sltp_body, to_base, to_contracts)

BTC = {"instId": "BTC-USDT-SWAP", "base": "BTC", "ctVal": 0.01, "lotSz": 0.01, "minSz": 0.01, "tickSz": 0.1}
DOGE = {"instId": "DOGE-USDT-SWAP", "base": "DOGE", "ctVal": 1000.0, "lotSz": 1.0, "minSz": 1.0, "tickSz": 0.00001}


def test_contracts_rounding():
    assert to_contracts(0.0157, BTC) == "1.57"
    assert to_contracts(0.01579, BTC) == "1.57"  # per difetto
    assert to_contracts(0.02, BTC) == "2"
    assert to_contracts(2999, DOGE) == "2"


def test_contracts_below_min():
    with pytest.raises(ValueError, match="troppo piccola"):
        to_contracts(0.00009, BTC)
    with pytest.raises(ValueError, match="troppo piccola"):
        to_contracts(999, DOGE)  # arrotondata a 0 contratti


def test_to_base():
    assert to_base("3", DOGE) == 3000.0 and to_base(-2, BTC) == pytest.approx(-0.02)


def test_market_with_sltp():
    path, b = order_body(BTC, "buy", "market", 0.02, None, False, 90000.04, 110000.0, "isolated", "sc1")
    assert path == "/api/v5/trade/order"
    assert b["sz"] == "2" and b["tdMode"] == "isolated" and b["ordType"] == "market" and b["side"] == "buy"
    assert "posSide" not in b and "px" not in b and b["clOrdId"] == "sc1" and b["instId"] == "BTC-USDT-SWAP"
    assert b["attachAlgoOrds"] == [{"slTriggerPx": "90000", "slOrdPx": "-1", "tpTriggerPx": "110000", "tpOrdPx": "-1",
                                    "attachAlgoClOrdId": "sc1a"}]


def test_limit_body():
    path, b = order_body(BTC, "sell", "limit", 0.01, 100000.07, False, None, None, "cross", "sc2")
    assert path == "/api/v5/trade/order" and b["ordType"] == "limit" and b["px"] == "100000"
    assert "attachAlgoOrds" not in b and b["tdMode"] == "cross"


def test_tick_formatting_small_prices():
    _, b = order_body(DOGE, "buy", "limit", 1000, 0.123456, False, None, None, "isolated", "sc")
    assert b["px"] == "0.12345"


def test_stop_limit_body():
    path, b = order_body(BTC, "buy", "stop_limit", 0.01, 101000, False, None, None, "isolated", "sc3", trigger=100500)
    assert path == "/api/v5/trade/order-algo"
    assert b["ordType"] == "trigger" and b["triggerPx"] == "100500" and b["orderPx"] == "101000"
    assert b["triggerPxType"] == "last" and b["algoClOrdId"] == "sc3" and "clOrdId" not in b


def test_stop_market_body():
    _, b = order_body(BTC, "sell", "stop_market", 0.01, None, False, 99000, None, "isolated", "sc4", trigger=95000)
    assert b["orderPx"] == "-1" and b["attachAlgoOrds"] == [{"slTriggerPx": "99000", "slOrdPx": "-1", "attachAlgoClOrdId": "sc4a"}]


def test_reduce_only_flag():
    _, b = order_body(BTC, "sell", "market", 0.01, None, True, None, None, "isolated", "sc5")
    assert b["reduceOnly"] is True


def test_missing_prices():
    with pytest.raises(ValueError, match="limite"):
        order_body(BTC, "buy", "limit", 0.01, None, False, None, None, "isolated", "x")
    with pytest.raises(ValueError, match="attivazione"):
        order_body(BTC, "buy", "stop_market", 0.01, None, False, None, None, "isolated", "x")


def test_position_sltp_oco_and_single():
    b = position_sltp_body(BTC, "isolated", "long", 90000, 110000, "sc9")
    assert b["ordType"] == "oco" and b["side"] == "sell" and b["closeFraction"] == "1" and b["reduceOnly"] is True
    assert b["slTriggerPx"] == "90000" and b["slOrdPx"] == "-1" and b["tpTriggerPx"] == "110000" and b["tpOrdPx"] == "-1"
    assert "sz" not in b
    b = position_sltp_body(BTC, "cross", "short", 110000, None, "sc10")
    assert b["ordType"] == "conditional" and b["side"] == "buy" and "tpTriggerPx" not in b


def test_parse_position_short_and_base_qty():
    p = parse_position({"instId": "BTC-USDT-SWAP", "pos": "-3", "avgPx": "100000", "lever": "3", "mgnMode": "isolated",
                        "margin": "10", "imr": "", "markPx": "99000", "upl": "0.3", "liqPx": "130000",
                        "cTime": "1700000000000", "fee": "-0.15", "fundingFee": "-0.02", "realizedPnl": "0"}, BTC)
    assert p["side"] == "short" and p["qty"] == pytest.approx(0.03) and p["entry"] == 100000
    assert p["leverage"] == 3 and p["mode"] == "isolated" and p["margin"] == 10 and p["mark"] == 99000
    assert p["upnl"] == 0.3 and p["liq"] == 130000 and p["open_ts"] == 1700000000000
    assert p["fees"] == pytest.approx(0.15) and p["funding"] == pytest.approx(0.02) and p["sl"] is None


def test_parse_position_cross_uses_imr_and_empty_liq():
    p = parse_position({"instId": "BTC-USDT-SWAP", "pos": "2", "avgPx": "1", "lever": "1", "mgnMode": "cross",
                        "margin": "", "imr": "5", "markPx": "1", "upl": "0", "liqPx": "", "cTime": "1"}, BTC)
    assert p["side"] == "long" and p["margin"] == 5 and p["liq"] is None


def test_parse_order():
    o = parse_order({"ordId": "77", "clOrdId": "sc1", "instId": "BTC-USDT-SWAP", "side": "buy", "ordType": "limit",
                     "sz": "2", "px": "95000", "reduceOnly": "false", "cTime": "5"}, BTC)
    assert o == {"id": "o:77", "inst": "BTC-USDT-SWAP", "side": "buy", "type": "limit", "qty": pytest.approx(0.02),
                 "px": 95000.0, "trigger": None, "reduce_only": False, "ts": 5, "triggered": False,
                 "scanner": True}


def test_parse_algo_position_vs_partial():
    a = parse_algo({"algoId": "1", "instId": "BTC-USDT-SWAP", "side": "sell", "ordType": "oco", "sz": "",
                    "closeFraction": "1", "slTriggerPx": "90000", "tpTriggerPx": "110000", "reduceOnly": "true",
                    "cTime": "9"}, BTC)
    assert a["position_sltp"] is True and a["sl"] == 90000 and a["tp"] == 110000 and a["id"] == "a:1"
    # TP parziale messo dall'app: ordine normale con il suo trigger
    b = parse_algo({"algoId": "2", "instId": "BTC-USDT-SWAP", "side": "sell", "ordType": "conditional", "sz": "1",
                    "closeFraction": "", "tpTriggerPx": "120000", "slTriggerPx": "", "reduceOnly": "true",
                    "cTime": "9"}, BTC)
    assert b["position_sltp"] is False and b["type"] == "stop_market" and b["trigger"] == 120000
    assert b["qty"] == pytest.approx(0.01) and b["reduce_only"] is True
    # stop d'ingresso
    c = parse_algo({"algoId": "3", "instId": "BTC-USDT-SWAP", "side": "buy", "ordType": "trigger", "sz": "1",
                    "triggerPx": "101000", "orderPx": "101500", "cTime": "9", "algoClOrdId": "sc7"}, BTC)
    assert c["type"] == "stop_limit" and c["trigger"] == 101000 and c["px"] == 101500 and c["scanner"] is True
    d = parse_algo({"algoId": "4", "instId": "BTC-USDT-SWAP", "side": "buy", "ordType": "trigger", "sz": "1",
                    "triggerPx": "101000", "orderPx": "-1", "cTime": "9"}, BTC)
    assert d["type"] == "stop_market" and d["px"] is None and d["scanner"] is False


def test_account_totals():
    t = account_totals({"totalEq": "1000", "details": [
        {"ccy": "BTC", "eq": "1"},
        {"ccy": "USDT", "cashBal": "900", "eq": "950", "availEq": "800", "availBal": "", "imr": "100", "frozenBal": "120"}]})
    assert t == {"ccy": "USDT", "balance": 900.0, "equity": 950.0, "available": 800.0, "used_margin": 100.0}
    assert account_totals({"details": []}) == {"ccy": "USDT", "balance": 0.0, "equity": 0.0, "available": 0.0, "used_margin": 0.0}


def test_err_text_translates_known_codes():
    assert "Margine insufficiente" in err_text("51008", "Insufficient margin")
    assert "sola lettura" in err_text("50120", "x")
    assert err_text("99999", "Something") == "OKX 99999: Something"


def test_account_totals_sums_dollar_currencies():
    t = account_totals({"details": [
        {"ccy": "USDT", "cashBal": "10", "eq": "10", "availEq": "10", "imr": "0"},
        {"ccy": "USDC", "cashBal": "54", "eq": "54", "availEq": "50", "imr": "4"},
        {"ccy": "USD", "cashBal": "5", "eq": "6", "availEq": "5", "imr": "1"},
        {"ccy": "EUR", "cashBal": "100", "eq": "100", "availEq": "100"}]})
    assert t == {"ccy": "USDC", "balance": 69.0, "equity": 70.0, "available": 65.0, "used_margin": 5.0}


def test_instrument_labels_and_tradable_filter():
    from backend.okx.rest import inst_label, is_tradable
    assert inst_label("BTC-USDT-SWAP") == "BTC-USDT"
    assert inst_label("BTC-USD_UM_XPERP-310404") == "BTC-USD XPerp"
    assert inst_label("BTC-USD_UM-261225") == "BTC-USD 25.12.26"
    ok = {"instType": "FUTURES", "state": "live", "ctType": "linear", "settleCcy": "USD"}
    assert is_tradable(ok)
    assert not is_tradable({**ok, "ctType": "inverse"})
    assert not is_tradable({**ok, "settleCcy": "BTC"})
    assert not is_tradable({**ok, "instType": "SPOT"})
