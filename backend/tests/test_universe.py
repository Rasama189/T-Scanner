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
