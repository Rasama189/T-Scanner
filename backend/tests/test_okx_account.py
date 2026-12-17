"""OkxAccount con un finto REST in memoria: conferma, tetto, sola lettura, leva, SL/TP mai scoperti, risincronizzazione."""
import asyncio

import pytest

from backend.live.okx_account import OkxAccount
from backend.okx.private import OkxApiError

BTC = {"instId": "BTC-USDT-SWAP", "base": "BTC", "ctVal": 0.01, "lotSz": 0.01, "minSz": 0.01, "tickSz": 0.1}
ONE = {"instId": "ONE-USDT-SWAP", "base": "ONE", "ctVal": 0.01, "lotSz": 1.0, "minSz": 1.0, "tickSz": 0.1}
INSTS = {"BTC-USDT-SWAP": BTC, "ONE-USDT-SWAP": ONE}


class FakeRest:
    def __init__(self):
        self.calls: list[tuple[str, str, object]] = []
        self.fail: dict[str, OkxApiError] = {}
        self.positions: list[dict] = []
        self.orders: list[dict] = []
        self.algos: dict[str, list[dict]] = {"trigger": [], "conditional": [], "oco": []}
        self.perm = "read_only,trade"
        self.n = 0

    def _maybe_fail(self, path):
        if path in self.fail:
            raise self.fail[path]

    async def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        self._maybe_fail(path)
        if path == "/api/v5/account/config":
            return [{"acctLv": "2", "posMode": "net_mode", "perm": self.perm}]
        if path == "/api/v5/account/balance":
            return [{"details": [{"ccy": "USDT", "cashBal": "100", "eq": "100", "availEq": "90", "imr": "10"}]}]
        if path == "/api/v5/account/positions":
            return self.positions
        if path == "/api/v5/trade/orders-pending":
            return self.orders
        if path == "/api/v5/trade/orders-algo-pending":
            return self.algos.get(params["ordType"], [])
        return []

    async def post(self, path, body):
        self.calls.append(("POST", path, body))
        self._maybe_fail(path)
        self.n += 1
        return [{"ordId": str(self.n), "algoId": str(self.n), "sCode": "0"}]

    async def close(self):
        pass

    def posts(self, path=None):
        return [(p, b) for m, p, b in self.calls if m == "POST" and (path is None or p == path)]


SETTINGS = {"leverage": 3, "margin_mode": "cross"}


def make(rest=None, cap=10.0, price=100000.0):
    rest = rest or FakeRest()
    acc = OkxAccount(rest=rest, instrument=INSTS.get, settings=lambda: SETTINGS, cap=lambda: cap,
                     price=lambda inst: price)
    asyncio.run(acc.test())
    return acc, rest


def run(c):
    return asyncio.run(c)


def pos(side="long", contracts="2", avg="100000", inst="BTC-USDT-SWAP"):
    return {"instId": inst, "pos": contracts if side == "long" else "-" + contracts, "avgPx": avg, "lever": "3",
            "mgnMode": "cross", "imr": "5", "markPx": avg, "upl": "0", "liqPx": "", "cTime": "1"}


def pos_algo(algo_id, sl=None, tp=None, inst="BTC-USDT-SWAP", side="sell"):
    return {"algoId": algo_id, "instId": inst, "side": side, "ordType": "oco" if sl and tp else "conditional",
            "closeFraction": "1", "sz": "", "slTriggerPx": str(sl or ""), "tpTriggerPx": str(tp or ""),
            "reduceOnly": "true", "cTime": "1"}


def test_place_requires_confirmation():
    acc, rest = make()
    with pytest.raises(ValueError, match="Conferma richiesta"):
        run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.0001))
    assert rest.posts() == []


def test_read_only_blocks_orders():
    rest = FakeRest()
    rest.perm = "read_only"
    acc, _ = make(rest)
    assert acc.status()["can_trade"] is False and acc.snapshot()["can_trade"] is False
    with pytest.raises(ValueError, match="sola lettura"):
        run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.0001, confirmed=True))
    with pytest.raises(ValueError, match="sola lettura"):
        run(acc.position_action("BTC-USDT-SWAP", "close"))
    assert rest.posts() == []


def test_cap_blocks_and_reduce_only_passes():
    acc, rest = make(cap=10)
    with pytest.raises(ValueError, match="oltre il tetto di 10.00 USDT"):
        run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.001, confirmed=True))  # 100 USDT
    assert rest.posts() == []
    run(acc.place("BTC-USDT-SWAP", "sell", "market", 0.001, reduce_only=True, confirmed=True))
    assert rest.posts("/api/v5/trade/order")


def test_cap_uses_limit_price_and_allows_closing_side():
    rest = FakeRest()
    rest.positions = [pos("long", "2")]  # 0.02 BTC long
    acc, _ = make(rest, cap=10)
    run(acc.resync())
    # vendita fino alla dimensione della posizione: chiude, non è limitata dal tetto
    run(acc.place("BTC-USDT-SWAP", "sell", "market", 0.02, confirmed=True))
    # vendita oltre la posizione: apre uno short, limitata
    with pytest.raises(ValueError, match="tetto"):
        run(acc.place("BTC-USDT-SWAP", "sell", "limit", 0.03, px=100000, confirmed=True))


def test_leverage_synced_before_order():
    acc, rest = make(cap=1e9)
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, confirmed=True))
    posts = rest.posts()
    assert posts[0] == ("/api/v5/account/set-leverage", {"instId": "BTC-USDT-SWAP", "lever": "3", "mgnMode": "cross"})
    assert posts[1][0] == "/api/v5/trade/order" and posts[1][1]["tdMode"] == "cross"
    # ogni ordine che apre riallinea la leva: una modifica fatta dall'app OKX non resta mai nascosta
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, confirmed=True))
    assert len(rest.posts("/api/v5/account/set-leverage")) == 2


def test_leverage_failure_stops_order():
    rest = FakeRest()
    rest.fail["/api/v5/account/set-leverage"] = OkxApiError("59000", "x")
    acc, _ = make(rest, cap=1e9)
    with pytest.raises(ValueError, match="cambiare modalità"):
        run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, confirmed=True))
    assert rest.posts("/api/v5/trade/order") == []


def test_sltp_replace_never_unprotected():
    rest = FakeRest()
    rest.positions = [pos("long")]
    rest.algos["conditional"] = [pos_algo("old1", sl=90000)]
    acc, _ = make(rest)
    run(acc.resync())
    assert acc.snapshot()["positions"][0]["sl"] == 90000
    run(acc.set_sltp("BTC-USDT-SWAP", tp=110000))  # aggiunge il TP allo SL esistente: OKX ne ammette uno solo
    assert rest.posts() == [("/api/v5/trade/amend-algos", {"instId": "BTC-USDT-SWAP", "algoId": "old1",
                                                          "newTpTriggerPx": "110000", "newTpOrdPx": "-1"})]


def test_sltp_clear_one_leg_amends_with_zero():
    rest = FakeRest()
    rest.positions = [pos("long")]
    rest.algos["oco"] = [pos_algo("old1", sl=90000, tp=110000)]
    acc, _ = make(rest)
    run(acc.resync())
    run(acc.set_sltp("BTC-USDT-SWAP", clear_tp=True))
    assert rest.posts() == [("/api/v5/trade/amend-algos", {"instId": "BTC-USDT-SWAP", "algoId": "old1",
                                                          "newTpTriggerPx": "0"})]


def test_sltp_same_kind_is_amended():
    rest = FakeRest()
    rest.positions = [pos("long")]
    rest.algos["conditional"] = [pos_algo("old1", sl=90000)]
    acc, _ = make(rest)
    run(acc.resync())
    run(acc.set_sltp("BTC-USDT-SWAP", sl=95000))
    assert rest.posts() == [("/api/v5/trade/amend-algos",
                             {"instId": "BTC-USDT-SWAP", "algoId": "old1", "newSlTriggerPx": "95000", "newSlOrdPx": "-1"})]


def test_sltp_replace_failure_keeps_old():
    rest = FakeRest()
    rest.positions = [pos("long")]
    rest.algos["conditional"] = [pos_algo("old1", sl=90000)]
    rest.fail["/api/v5/trade/amend-algos"] = OkxApiError("51000", "bad")
    acc, _ = make(rest)
    run(acc.resync())
    with pytest.raises(ValueError):
        run(acc.set_sltp("BTC-USDT-SWAP", tp=110000))
    assert rest.posts("/api/v5/trade/cancel-algos") == [] and rest.posts("/api/v5/trade/order-algo") == []


def test_sltp_validation_like_paper():
    rest = FakeRest()
    rest.positions = [pos("long")]
    acc, _ = make(rest)
    run(acc.resync())
    with pytest.raises(ValueError, match="lato della perdita"):
        run(acc.set_sltp("BTC-USDT-SWAP", sl=101000))
    with pytest.raises(ValueError, match="lato del guadagno"):
        run(acc.set_sltp("BTC-USDT-SWAP", tp=99000))


def attached(algo_id="att", cl="x", side="sell", sz="1", sl="90000", tp="110000"):
    """SL/TP agganciato a un ordine, come OKX lo restituisce dopo l'esecuzione: ha una quantità, non closeFraction."""
    return {"algoId": algo_id, "algoClOrdId": cl, "instId": "BTC-USDT-SWAP", "side": side, "ordType": "oco", "sz": sz,
            "closeFraction": "", "slTriggerPx": sl, "tpTriggerPx": tp, "reduceOnly": "true", "cTime": "1"}


def test_attached_sltp_covering_the_position_is_kept_as_position_sltp():
    """OKX conta l'SL/TP agganciato che copre tutta la posizione come quello di posizione: crearne un altro dà 51088."""
    rest = FakeRest()
    acc, _ = make(rest, cap=1e9)
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, sl=90000, tp=110000, confirmed=True))
    cl = rest.posts("/api/v5/trade/order")[0][1]["clOrdId"]
    rest.positions = [pos("long", "1")]
    rest.algos["oco"] = [attached(cl=cl + "a")]
    rest.calls.clear()
    run(acc.on_order_msg({"instId": "BTC-USDT-SWAP", "ordId": "1", "clOrdId": cl, "state": "filled", "side": "buy",
                          "ordType": "market", "sz": "1", "fillSz": "1", "fillPx": "100000", "avgPx": "100000"}))
    assert rest.posts("/api/v5/trade/order-algo") == [] and rest.posts("/api/v5/trade/cancel-algos") == []
    snap = acc.snapshot()
    assert snap["positions"][0]["sl"] == 90000 and snap["positions"][0]["tp"] == 110000
    assert snap["orders"] == []


def test_attached_sltp_covering_the_position_is_moved_by_amend_and_survives_cancel_orders():
    rest = FakeRest()
    rest.positions = [pos("short", "1")]
    rest.algos["oco"] = [attached(side="buy", sl="110000", tp="90000")]
    acc, _ = make(rest)
    run(acc.resync())
    run(acc.set_sltp("BTC-USDT-SWAP", sl=105000))
    assert rest.posts() == [("/api/v5/trade/amend-algos",
                             {"instId": "BTC-USDT-SWAP", "algoId": "att", "newSlTriggerPx": "105000", "newSlOrdPx": "-1"})]
    rest.calls.clear()
    run(acc.position_action("BTC-USDT-SWAP", "cancel_orders"))
    assert rest.posts("/api/v5/trade/cancel-algos") == []


def test_fill_adding_to_a_position_moves_attached_sltp_onto_the_position_one():
    rest = FakeRest()
    rest.positions = [pos("long", "2")]
    rest.algos["conditional"] = [pos_algo("old1", sl=90000)]
    acc, _ = make(rest, cap=1e9)
    run(acc.resync())
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, sl=95000, confirmed=True))
    cl = rest.posts("/api/v5/trade/order")[0][1]["clOrdId"]
    rest.positions = [pos("long", "3")]
    rest.algos["oco"] = [attached(cl=cl + "a", sl="95000", tp="")]
    rest.calls.clear()
    run(acc.on_order_msg({"instId": "BTC-USDT-SWAP", "ordId": "1", "clOrdId": cl, "state": "filled", "side": "buy",
                          "ordType": "market", "sz": "1", "fillSz": "1", "fillPx": "100000", "avgPx": "100000"}))
    order = [p for p, _ in rest.posts()]
    assert order.index("/api/v5/trade/amend-algos") < order.index("/api/v5/trade/cancel-algos")
    assert rest.posts("/api/v5/trade/amend-algos")[0][1] == {"instId": "BTC-USDT-SWAP", "algoId": "old1",
                                                             "newSlTriggerPx": "95000", "newSlOrdPx": "-1"}
    assert rest.posts("/api/v5/trade/cancel-algos")[0][1] == [{"instId": "BTC-USDT-SWAP", "algoId": "att"}]
    assert rest.posts("/api/v5/trade/order-algo") == []


def test_second_order_same_side_leaves_one_sltp_on_the_whole_position():
    """Secondo acquisto con SL/TP sulla stessa coppia: lo SL/TP agganciato al primo ordine copriva tutta la posizione,
    ora ne copre solo una parte. Si mette quello di posizione intera e si tolgono entrambi gli agganciati, così
    resta una posizione sola con un solo stop e un solo target (prima quello del primo ordine restava vivo)."""
    rest = FakeRest()
    acc, _ = make(rest, cap=1e9)
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, sl=90000, tp=110000, confirmed=True))
    cl1 = rest.posts("/api/v5/trade/order")[0][1]["clOrdId"]
    rest.positions = [pos("long", "1")]
    rest.algos["oco"] = [attached("att1", cl=cl1 + "a")]
    run(acc.on_order_msg({"instId": "BTC-USDT-SWAP", "ordId": "1", "clOrdId": cl1, "state": "filled", "side": "buy",
                          "ordType": "market", "sz": "1", "fillSz": "1", "fillPx": "100000", "avgPx": "100000"}))
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, sl=92000, tp=112000, confirmed=True))
    cl2 = rest.posts("/api/v5/trade/order")[-1][1]["clOrdId"]
    rest.positions = [pos("long", "2", avg="101000")]
    rest.algos["oco"] = [attached("att1", cl=cl1 + "a"), attached("att2", cl=cl2 + "a", sl="92000", tp="112000")]
    rest.calls.clear()
    run(acc.on_order_msg({"instId": "BTC-USDT-SWAP", "ordId": "2", "clOrdId": cl2, "state": "filled", "side": "buy",
                          "ordType": "market", "sz": "1", "fillSz": "1", "fillPx": "102000", "avgPx": "102000"}))
    new = rest.posts("/api/v5/trade/order-algo")
    assert len(new) == 1 and new[0][1]["closeFraction"] == "1"
    assert new[0][1]["slTriggerPx"] == "92000" and new[0][1]["tpTriggerPx"] == "112000"
    order = [p for p, _ in rest.posts()]
    assert order.index("/api/v5/trade/order-algo") < order.index("/api/v5/trade/cancel-algos")
    cancelled = {x["algoId"] for _, b in rest.posts("/api/v5/trade/cancel-algos") for x in b}
    assert cancelled == {"att1", "att2"}


def test_partial_take_profit_set_by_hand_survives_a_second_order():
    """Un TP parziale messo a mano non è agganciato a un ordine: il secondo acquisto non lo tocca."""
    rest = FakeRest()
    rest.positions = [pos("long", "1")]
    rest.algos["conditional"] = [{"algoId": "part", "algoClOrdId": "", "instId": "BTC-USDT-SWAP", "side": "sell",
                                  "ordType": "conditional", "closeFraction": "", "sz": "1", "tpTriggerPx": "120000",
                                  "slTriggerPx": "", "reduceOnly": "true", "cTime": "1"}]
    acc, _ = make(rest, cap=1e9)
    run(acc.resync())
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, sl=95000, confirmed=True))
    cl = rest.posts("/api/v5/trade/order")[0][1]["clOrdId"]
    rest.positions = [pos("long", "2")]
    rest.algos["oco"] = [attached("att", cl=cl + "a", sl="95000", tp="")]
    rest.calls.clear()
    run(acc.on_order_msg({"instId": "BTC-USDT-SWAP", "ordId": "1", "clOrdId": cl, "state": "filled", "side": "buy",
                          "ordType": "market", "sz": "1", "fillSz": "1", "fillPx": "100000", "avgPx": "100000"}))
    cancelled = {x["algoId"] for _, b in rest.posts("/api/v5/trade/cancel-algos") for x in b}
    assert cancelled == {"att"}


def test_cancel_orders_cancels_foreign_but_keeps_position_sltp():
    rest = FakeRest()
    rest.positions = [pos("long")]
    rest.orders = [{"ordId": "9", "clOrdId": "", "instId": "BTC-USDT-SWAP", "side": "buy", "ordType": "limit",
                    "sz": "1", "px": "90000", "reduceOnly": "false", "cTime": "1"}]
    rest.algos["conditional"] = [pos_algo("p1", sl=90000),
                                 {"algoId": "part", "instId": "BTC-USDT-SWAP", "side": "sell", "ordType": "conditional",
                                  "closeFraction": "", "sz": "1", "tpTriggerPx": "120000", "slTriggerPx": "",
                                  "reduceOnly": "true", "cTime": "1"}]
    acc, _ = make(rest)
    run(acc.resync())
    run(acc.position_action("BTC-USDT-SWAP", "cancel_orders"))
    assert rest.posts("/api/v5/trade/cancel-batch-orders")[0][1] == [{"instId": "BTC-USDT-SWAP", "ordId": "9"}]
    assert rest.posts("/api/v5/trade/cancel-algos")[0][1] == [{"instId": "BTC-USDT-SWAP", "algoId": "part"}]


def test_half_rounds_to_lot():
    rest = FakeRest()
    rest.positions = [pos("long", "3", inst="ONE-USDT-SWAP")]
    acc, _ = make(rest)
    run(acc.resync())
    run(acc.position_action("ONE-USDT-SWAP", "half"))
    b = rest.posts("/api/v5/trade/order")[0][1]
    assert b["sz"] == "1" and b["side"] == "sell" and b["reduceOnly"] is True and b["ordType"] == "market"


def test_close_uses_close_position():
    rest = FakeRest()
    rest.positions = [pos("short")]
    acc, _ = make(rest)
    run(acc.resync())
    run(acc.position_action("BTC-USDT-SWAP", "close"))
    assert rest.posts() == [("/api/v5/trade/close-position", {"instId": "BTC-USDT-SWAP", "mgnMode": "cross"})]


def test_modify_order_and_algo():
    rest = FakeRest()
    rest.orders = [{"ordId": "9", "clOrdId": "sc1", "instId": "BTC-USDT-SWAP", "side": "buy", "ordType": "limit",
                    "sz": "1", "px": "90000", "reduceOnly": "false", "cTime": "1"}]
    rest.algos["trigger"] = [{"algoId": "t1", "instId": "BTC-USDT-SWAP", "side": "buy", "ordType": "trigger",
                              "sz": "1", "triggerPx": "101000", "orderPx": "-1", "cTime": "1"}]
    acc, _ = make(rest)
    run(acc.resync())
    run(acc.modify("o:9", px=91000))
    run(acc.modify("a:t1", trigger=102000))
    assert rest.posts() == [
        ("/api/v5/trade/amend-order", {"instId": "BTC-USDT-SWAP", "ordId": "9", "newPx": "91000"}),
        ("/api/v5/trade/amend-algos", {"instId": "BTC-USDT-SWAP", "algoId": "t1", "newTriggerPx": "102000"}),
    ]


def test_resync_after_reconnect_drops_ghosts():
    rest = FakeRest()
    rest.positions = [pos("long")]
    acc, _ = make(rest)
    run(acc.resync())
    assert len(acc.snapshot()["positions"]) == 1
    rest.positions = []
    run(acc.resync())
    assert acc.snapshot()["positions"] == []


def test_snapshot_shape_matches_paper():
    from backend.paper.account import PaperAccount
    paper_keys = set(PaperAccount("x", {"initial_balance": 1, "maint_margin": 0.5}).snapshot())
    rest = FakeRest()
    rest.positions = [pos("long")]
    acc, _ = make(rest)
    run(acc.resync())
    snap = acc.snapshot()
    assert paper_keys <= set(snap) and snap["can_trade"] is True and snap["name"] == "okx_real"
    p = snap["positions"][0]
    for k in ("inst", "side", "qty", "entry", "leverage", "mode", "margin", "mark", "upnl", "liq", "sl", "tp", "open_ts"):
        assert k in p
    assert snap["balance"] == 100 and snap["available"] == 90


def test_permission_error_sets_read_only():
    rest = FakeRest()
    rest.fail["/api/v5/trade/order"] = OkxApiError("50120", "no perm")
    acc, _ = make(rest, cap=1e9)
    with pytest.raises(ValueError, match="sola lettura"):
        run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, confirmed=True))
    assert acc.status()["can_trade"] is False


def test_position_closed_emits_event():
    rest = FakeRest()
    rest.positions = [pos("long")]
    acc, _ = make(rest)
    run(acc.resync())
    events = []
    acc.on_event = lambda k, d: events.append((k, d))
    run(acc.on_positions_msg([{"instId": "BTC-USDT-SWAP", "pos": "0", "realizedPnl": "1.5", "avgPx": "",
                               "markPx": "101000"}]))
    assert acc.snapshot()["positions"] == []
    assert events and events[0][0] == "closed" and events[0][1]["pnl"] == 1.5 and events[0][1]["inst"] == "BTC-USDT-SWAP"


def test_closing_side_order_is_forced_reduce_only_in_position_mode():
    rest = FakeRest()
    p = pos("long", "2")
    p["mgnMode"] = "isolated"  # le impostazioni dicono cross
    rest.positions = [p]
    acc, _ = make(rest, cap=10)
    run(acc.resync())
    run(acc.place("BTC-USDT-SWAP", "sell", "limit", 0.02, px=101000, confirmed=True))
    b = rest.posts("/api/v5/trade/order")[0][1]
    assert b["reduceOnly"] is True and b["tdMode"] == "isolated"
    assert rest.posts("/api/v5/account/set-leverage") == []


def test_opening_with_other_margin_mode_than_position_is_refused():
    rest = FakeRest()
    p = pos("long", "2")
    p["mgnMode"] = "isolated"  # le impostazioni dicono cross: OKX aprirebbe una seconda posizione
    rest.positions = [p]
    acc, _ = make(rest, cap=1e9)
    run(acc.resync())
    with pytest.raises(ValueError, match="margine"):
        run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.01, confirmed=True))
    assert rest.posts() == []


def test_order_on_instrument_not_allowed_for_account_is_refused():
    acc, rest = make()
    acc.allowed = {"ONE-USDT-SWAP"}
    with pytest.raises(ValueError, match="non è tradabile"):
        run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.0001, confirmed=True))
    assert not rest.posts()
    acc.allowed = {"BTC-USDT-SWAP"}
    run(acc.place("BTC-USDT-SWAP", "buy", "market", 0.0001, confirmed=True))
    assert rest.posts("/api/v5/trade/order")


def test_load_allowed_keeps_linear_dollar_derivatives_only():
    rest = FakeRest()
    rows = {"SWAP": [{"instId": "BTC-USDT-SWAP", "state": "live", "ctType": "linear", "settleCcy": "USDT"},
                     {"instId": "BTC-USD-SWAP", "state": "live", "ctType": "inverse", "settleCcy": "BTC"}],
            "FUTURES": [{"instId": "BTC-USD_UM_XPERP-310404", "state": "live", "ctType": "linear", "settleCcy": "USD"},
                        {"instId": "ETH-USD_UM-261225", "state": "suspend", "ctType": "linear", "settleCcy": "USD"}]}
    orig = rest.get

    async def get(path, params=None):
        if path == "/api/v5/account/instruments":
            rest.calls.append(("GET", path, params))
            return rows[params["instType"]]
        return await orig(path, params)
    rest.get = get
    acc, _ = make(rest)
    run(acc.load_allowed())
    assert acc.allowed == {"BTC-USDT-SWAP", "BTC-USD_UM_XPERP-310404"}
    assert acc.status()["tradable"] == sorted(["BTC-USD_UM_XPERP-310404", "BTC-USDT-SWAP"])


def test_resync_reads_every_instrument_type():
    acc, rest = make()
    run(acc.resync())
    gets = {p: params for m, p, params in rest.calls if m == "GET"}
    assert not (gets["/api/v5/account/positions"] or {}).get("instType")
    assert not (gets["/api/v5/trade/orders-pending"] or {}).get("instType")
    assert not (gets["/api/v5/account/balance"] or {}).get("ccy")


def prow(pos_id, contracts, avg, inst="BTC-USDT-SWAP", upl="0"):
    return {**pos("long", contracts, avg, inst), "posId": pos_id, "upl": upl}


def test_two_separate_positions_on_one_instrument_are_shown_as_one():
    """OKX "Split Position": due ingressi sullo stesso strumento restano due righe con posId diversi."""
    acc, _ = make()
    events = []
    acc.on_event = lambda k, d: events.append(k)
    run(acc.on_positions_msg([prow("a", "12", "43765.3", upl="1"), prow("b", "24", "43649.2", upl="2")], "snapshot", "1", True))
    p = acc.snapshot()["positions"]
    assert len(p) == 1 and p[0]["contracts"] == 36 and p[0]["qty"] == pytest.approx(0.36) and p[0]["upnl"] == 3
    assert p[0]["entry"] == pytest.approx((12 * 43765.3 + 24 * 43649.2) / 36)
    assert [(x["pos_id"], x["contracts"]) for x in p[0]["parts"]] == [("a", 12), ("b", 24)]
    run(acc.on_positions_msg([{**prow("a", "0", ""), "pos": "0"}], "event_update"))  # se ne chiude una: resta l'altra
    p = acc.snapshot()["positions"]
    assert len(p) == 1 and p[0]["contracts"] == 24 and p[0]["entry"] == 43649.2 and p[0]["parts"] == []
    assert "closed" not in events


def test_channel_snapshot_is_the_full_list_and_only_it_marks_positions_as_known():
    """La lettura REST non riporta tutte le posizioni (mancano quelle separate): fa fede l'elenco completo del canale."""
    rest = FakeRest()
    rest.positions = [pos("long")]
    acc, _ = make(rest)
    run(acc.resync())
    assert acc.synced is False and len(acc.snapshot()["positions"]) == 1
    events = []
    acc.on_event = lambda k, d: events.append(k)
    run(acc.on_positions_msg([pos("long"), prow("x", "5", "2", inst="ONE-USDT-SWAP")], "snapshot", "1", True))
    assert acc.synced is True and len(acc.snapshot()["positions"]) == 2 and events == []
    run(acc.on_positions_msg([prow("x", "6", "2", inst="ONE-USDT-SWAP")], "event_update"))  # un aggiornamento non toglie le altre
    assert len(acc.snapshot()["positions"]) == 2
    run(acc.on_positions_msg([pos("long")], "snapshot", "1", False))  # elenco su due pagine
    run(acc.on_positions_msg([prow("x", "6", "2", inst="ONE-USDT-SWAP")], "snapshot", "2", True))
    assert len(acc.snapshot()["positions"]) == 2 and events == []
    run(acc.on_positions_msg([pos("long")], "snapshot", "1", True))  # ONE non c'è più nell'elenco completo: chiusa
    assert [p["inst"] for p in acc.snapshot()["positions"]] == ["BTC-USDT-SWAP"] and events == ["closed"]


def test_one_of_two_separate_positions_is_closed_by_its_own_size():
    acc, rest = make()
    run(acc.on_positions_msg([prow("a", "12", "43765.3"), prow("b", "24", "43649.2")], "snapshot", "1", True))
    run(acc.position_action("BTC-USDT-SWAP", "close_part", "a"))
    path, b = rest.posts()[0]
    assert path == "/api/v5/trade/order" and len(rest.posts()) == 1
    assert b["sz"] == "12" and b["side"] == "sell" and b["reduceOnly"] is True and b["ordType"] == "market"
    with pytest.raises(ValueError, match="non c'è più"):
        run(acc.position_action("BTC-USDT-SWAP", "close_part", "zzz"))
    assert len(rest.posts()) == 1


def test_sltp_refused_on_separate_positions_is_explained():
    acc, rest = make()
    run(acc.on_positions_msg([prow("a", "12", "43765.3"), prow("b", "24", "43649.2")], "snapshot", "1", True))
    rest.fail["/api/v5/trade/order-algo"] = OkxApiError("51023", "Position doesn't exist.")
    with pytest.raises(ValueError, match="2 posizioni separate"):
        run(acc.set_sltp("BTC-USDT-SWAP", sl=40000.0))
    acc2, rest2 = make()  # su una posizione normale l'errore di OKX resta com'è
    run(acc2.on_positions_msg([pos("long")], "snapshot", "1", True))
    rest2.fail["/api/v5/trade/order-algo"] = OkxApiError("51023", "Position doesn't exist.")
    with pytest.raises(ValueError, match="51023"):
        run(acc2.set_sltp("BTC-USDT-SWAP", sl=90000.0))


def test_every_trade_request_is_written_to_the_log(caplog):
    rest = FakeRest()
    rest.positions = [pos("long")]
    acc, _ = make(rest)
    run(acc.resync())
    with caplog.at_level("INFO", logger="okx.account"):
        run(acc.set_sltp("BTC-USDT-SWAP", sl=90000.0))
        rest.fail["/api/v5/trade/order-algo"] = OkxApiError("51088", "You can only place 1 TP/SL order")
        with pytest.raises(ValueError):
            run(acc.set_sltp("BTC-USDT-SWAP", sl=91000.0))
    text = caplog.text
    assert "/api/v5/trade/order-algo" in text and "BTC-USDT-SWAP" in text and "accettato" in text
    assert "rifiutato" in text and "51088" in text
    assert "GET" not in text  # le letture non riempiono il registro


def test_while_the_account_is_still_connecting_the_message_says_so():
    acc = OkxAccount(rest=FakeRest(), instrument=INSTS.get, settings=lambda: SETTINGS, cap=lambda: 10.0,
                     price=lambda inst: 100000.0)  # mai verificato: come nei primi secondi dopo l'avvio
    with pytest.raises(ValueError, match="non è ancora collegato"):
        run(acc.set_sltp("BTC-USDT-SWAP", sl=90000.0))


def test_order_already_gone_on_okx_is_dropped_on_cancel_and_modify():
    """Lo stop agganciato che OKX ha già annullato (posizione chiusa) non resta tra gli ordini in attesa."""
    rest = FakeRest()
    leftover = lambda i: {**pos_algo(i, sl=49569.8, side="buy"), "closeFraction": "", "sz": "2"}
    rest.algos["conditional"] = [leftover("s1")]
    acc, _ = make(rest)
    run(acc.resync())
    assert [o["id"] for o in acc.snapshot()["orders"]] == ["a:s1"]
    rest.algos["conditional"] = []  # su OKX non c'è più
    rest.fail["/api/v5/trade/amend-algos"] = OkxApiError("51527", "At least 1 of the attached TP/SL orders does not exist.")
    with pytest.raises(ValueError, match="non è più attivo su OKX"):
        run(acc.modify("a:s1", trigger=49800))
    assert acc.snapshot()["orders"] == []
    # stesso caso dall'annullamento: nessun errore, l'elenco si allinea
    rest.algos["conditional"] = [leftover("s2")]
    run(acc.resync())
    rest.algos["conditional"] = []
    rest.fail["/api/v5/trade/cancel-algos"] = OkxApiError("51400", "Order cancellation failed as the order has been "
                                                                    "filled, canceled or does not exist.")
    assert run(acc.cancel("a:s2")) == 1
    assert acc.snapshot()["orders"] == []


def test_other_cancel_errors_still_raise():
    rest = FakeRest()
    rest.algos["trigger"] = [{"algoId": "t1", "instId": "BTC-USDT-SWAP", "side": "buy", "ordType": "trigger",
                              "sz": "1", "triggerPx": "101000", "orderPx": "-1", "cTime": "1"}]
    acc, _ = make(rest)
    run(acc.resync())
    rest.fail["/api/v5/trade/cancel-algos"] = OkxApiError("50011", "Too many requests")
    with pytest.raises(ValueError):
        run(acc.cancel("a:t1"))
    assert [o["id"] for o in acc.snapshot()["orders"]] == ["a:t1"]


def test_closed_position_reloads_pending_orders():
    rest = FakeRest()
    rest.positions = [pos("short")]
    rest.orders = []
    rest.algos["conditional"] = [{**pos_algo("s1", sl=101000, side="buy"), "closeFraction": "", "sz": "2"}]
    acc, _ = make(rest)
    run(acc.resync())
    rest.algos["conditional"] = []  # OKX lo annulla con la posizione, il canale non lo dice

    async def close_and_wait():
        await acc.on_positions_msg([{"instId": "BTC-USDT-SWAP", "pos": "0", "markPx": "100000"}])
        await acc._reload_task
    run(close_and_wait())
    assert acc.snapshot()["orders"] == [] and acc.snapshot()["positions"] == []
