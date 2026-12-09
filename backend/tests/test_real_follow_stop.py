"""Stop mobile dello scanner portato sulla posizione del conto OKX reale: solo a favore, solo se c'è già uno stop,
e la dashboard riceve subito il nuovo stato (snapshot del conto e avviso)."""
import asyncio

from backend.live import okx_account
from backend.scanner.engine import Scanner
from backend.tests.test_okx_account import FakeRest, make, pos, run

INST = "BTC-USDT-SWAP"


def setup(monkeypatch, side="short", sl=101000.0):
    rest = FakeRest()
    rest.positions = [pos(side, "2", "100000")]
    rest.algos["conditional"] = [{"algoId": "p1", "instId": INST, "side": "buy" if side == "short" else "sell",
                                  "ordType": "conditional", "closeFraction": "1", "sz": "",
                                  "slTriggerPx": str(sl) if sl else "", "tpTriggerPx": "", "reduceOnly": "true",
                                  "cTime": "1"}] if sl else []
    acc, _ = make(rest, price=100000.0)
    run(acc.resync())
    events, pushes = [], []
    acc.on_event = lambda k, d: events.append((k, d))
    acc.on_change = lambda: pushes.append(acc.snapshot())
    monkeypatch.setattr(okx_account, "okx_real", acc)
    return acc, rest, events, pushes


def follow(t, new):
    async def go():
        Scanner._real_follow_stop(None, t, new)
        await asyncio.sleep(0.05)
    run(go())


def row(side="short"):
    return {"inst": INST, "side": side, "real_pos": 1, "paper_pos": 0}


def test_trailing_stop_is_moved_on_okx_and_pushed_at_once(monkeypatch):
    acc, rest, events, pushes = setup(monkeypatch)
    follow(row(), 100500.0)
    assert rest.posts("/api/v5/trade/amend-algos") == [
        ("/api/v5/trade/amend-algos", {"instId": INST, "algoId": "p1", "newSlTriggerPx": "100500", "newSlOrdPx": "-1"})]
    assert ("sltp_moved", {"inst": INST, "sl": 100500.0, "old": 101000.0}) in events
    # dopo lo spostamento gli ordini sono riletti e lo stato va subito alla dashboard
    assert pushes and rest.calls[-1][1] == "/api/v5/trade/orders-algo-pending"


def test_never_widens_the_stop_and_never_adds_one(monkeypatch):
    acc, rest, events, _ = setup(monkeypatch)
    follow(row(), 101500.0)  # short: più in alto = perdita maggiore
    assert rest.posts() == [] and events == []
    acc, rest, events, _ = setup(monkeypatch, sl=None)
    follow(row(), 100500.0)  # nessuno stop su OKX: lo scanner non ne mette uno di suo
    assert rest.posts() == [] and events == []


def test_rows_not_linked_to_the_real_position_are_ignored(monkeypatch):
    acc, rest, events, _ = setup(monkeypatch)
    follow({**row(), "real_pos": 0}, 100500.0)
    follow(row("long"), 100500.0)  # lato diverso dalla posizione reale
    assert rest.posts() == [] and events == []


def test_refused_move_is_reported(monkeypatch):
    from backend.okx.private import OkxApiError
    acc, rest, events, _ = setup(monkeypatch)
    rest.fail["/api/v5/trade/amend-algos"] = OkxApiError("50011", "Too many requests")
    follow(row(), 100500.0)
    assert events and events[0][0] == "reject" and "Stop mobile non spostato" in events[0][1]["error"]
