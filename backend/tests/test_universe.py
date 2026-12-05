"""Universo dello scanner: solo gli strumenti tradabili dal conto reale, se l'elenco è noto."""
import asyncio

from backend.okx import market as market_mod
from backend.okx.market import Market


def spec(inst_id, kind="SWAP", quote="USDT"):
    return {"instId": inst_id, "instType": kind, "quote": quote, "label": inst_id, "ctVal": 1.0, "tickSz": 0.1}


SPECS = [spec("BTC-USDT-SWAP"), spec("ETH-USDT-SWAP"),
         spec("BTC-USD_UM_XPERP-310404", "FUTURES", "USD"), spec("BTC-USD_UM-261225", "FUTURES", "USD")]


def load(m, monkeypatch):
    async def tradable():
        return SPECS
    monkeypatch.setattr(market_mod.rest, "tradable", tradable)
    return asyncio.run(m.load_instruments())


def test_without_account_list_scanner_uses_perpetuals(monkeypatch):
    m = Market()
    load(m, monkeypatch)
    assert set(m.instruments) == {"BTC-USDT-SWAP", "ETH-USDT-SWAP"}
    assert set(m.extra) == {"BTC-USD_UM_XPERP-310404", "BTC-USD_UM-261225"}


def test_account_list_limits_scanner_to_tradable(monkeypatch):
    m = Market()
    load(m, monkeypatch)
    m.allowed = {"BTC-USD_UM_XPERP-310404", "BTC-USD_UM-261225"}
    added, removed = load(m, monkeypatch)
    assert set(m.instruments) == m.allowed
    assert set(added) == m.allowed and set(removed) == {"BTC-USDT-SWAP", "ETH-USDT-SWAP"}
    assert m.spec("BTC-USDT-SWAP")  # ancora consultabile per posizioni e preferiti vecchi
    assert {d["instId"] for d in m.all_specs() if d["scan"]} == m.allowed


def test_of_source_maps_xperp_to_usdt_perp():
    from backend.okx.market import Market
    m = Market()
    m.instruments = {"BTC-USD_UM_XPERP-310404": {"instId": "BTC-USD_UM_XPERP-310404", "instType": "FUTURES", "base": "BTC"},
                     "DOGE-USD_UM_XPERP-310404": {"instId": "DOGE-USD_UM_XPERP-310404", "instType": "FUTURES", "base": "DOGE"}}
    m.extra = {"BTC-USDT-SWAP": {"instId": "BTC-USDT-SWAP", "instType": "SWAP", "base": "BTC"}}
    assert m.of_source("BTC-USD_UM_XPERP-310404") == "BTC-USDT-SWAP"
    assert m.of_source("BTC-USDT-SWAP") == "BTC-USDT-SWAP"
    assert m.of_source("DOGE-USD_UM_XPERP-310404") == "DOGE-USD_UM_XPERP-310404"  # nessun perpetual USDT: resta com'è
    m.tickers = {"BTC-USD_UM_XPERP-310404": {"last": 99.8}, "BTC-USDT-SWAP": {"last": 100.0}}
    assert abs(m.of_ratio("BTC-USD_UM_XPERP-310404") - 0.998) < 1e-9
    assert m.of_ratio("BTC-USDT-SWAP") == 1.0


def test_scale_rows_and_footprint():
    from backend.storage.orderflow import scale_footprint, scale_rows
    assert scale_rows([[1, 100.0, 2, "long"]], 0.5) == [[1, 50.0, 2, "long"]]
    assert scale_footprint([{"t": 1, "levels": [[100.0, 1, 2]]}], 2.0) == [{"t": 1, "levels": [[200.0, 1, 2]]}]
