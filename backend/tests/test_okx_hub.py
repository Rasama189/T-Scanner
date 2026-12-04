"""Comandi hub del conto OKX: le chiavi non escono mai, gli ordini okx_real vanno al conto OKX, tetto validato."""
import asyncio
import json

import pytest

from backend.config import clean_okx, config
from backend.live import service
from backend.okx.private import Creds


class FakeAccount:
    def __init__(self):
        self.calls = []
        self.rest = None

    async def connect(self, creds):
        self.calls.append(("connect", creds))
        self.rest = object()
        return self.status()

    async def disconnect(self):
        self.calls.append(("disconnect",))
        self.rest = None

    def status(self):
        return {"set": self.rest is not None, "connected": False, "tested": True, "can_trade": False, "error": None,
                "acct_ok": True, "pos_mode": "net_mode"}

    async def place(self, **kw):
        self.calls.append(("place", kw))
        return {"order": "o:1"}

    async def cancel(self, order_id=None, inst=None):
        self.calls.append(("cancel", order_id, inst))
        return 1


class FakeStore:
    def __init__(self):
        self.saved = None

    def save(self, env, key, secret, passphrase):
        self.saved = (env, key, secret, passphrase)

    def load(self, env):
        return Creds(*self.saved[1:]) if self.saved else None

    def has(self, env):
        return self.saved is not None

    def delete(self, env):
        self.saved = None


@pytest.fixture
def fakes(monkeypatch):
    acc, store = FakeAccount(), FakeStore()
    monkeypatch.setattr(service, "okx_real", acc)
    monkeypatch.setattr(service, "keystore", store)
    return acc, store


def test_public_config_has_no_keys():
    s = json.dumps(config.public())
    assert "okx_keys" not in s and "passphrase" not in s.lower()


def test_link_status_never_returns_secrets(fakes):
    acc, store = fakes
    res = asyncio.run(service.cmd_okx_keys_set(key="KEYVALUE", secret="SECRETVALUE", passphrase="PASSVALUE"))
    assert store.saved == ("real", "KEYVALUE", "SECRETVALUE", "PASSVALUE")
    for r in (res, asyncio.run(service.cmd_okx_link_status())):
        s = json.dumps(r)
        assert "KEYVALUE" not in s and "SECRETVALUE" not in s and "PASSVALUE" not in s
    assert asyncio.run(service.cmd_okx_link_status())["real"]["set"] is True


def test_keys_delete_disconnects(fakes):
    acc, store = fakes
    asyncio.run(service.cmd_okx_keys_set(key="a", secret="b", passphrase="c"))
    res = asyncio.run(service.cmd_okx_keys_delete())
    assert store.saved is None and ("disconnect",) in acc.calls and res["real"]["set"] is False


def test_order_routes_to_okx(fakes):
    acc, _ = fakes
    asyncio.run(service.order(inst="BTC-USDT-SWAP", side="buy", type="market", qty=0.01, confirmed=True))
    assert acc.calls[-1] == ("place", {"inst": "BTC-USDT-SWAP", "side": "buy", "type": "market", "qty": 0.01,
                                       "px": None, "trigger": None, "reduce_only": False, "sl": None, "tp": None,
                                       "confirmed": True})


def test_is_okx():
    assert service.is_okx("okx_real") and not service.is_okx("live") and not service.is_okx("replay")


def test_max_order_validation():
    assert clean_okx({"max_order_usdt": "25"}) == {"max_order_usdt": 25.0}
    with pytest.raises(ValueError):
        clean_okx({"max_order_usdt": -5})
    with pytest.raises(ValueError):
        clean_okx({"max_order_usdt": "abc"})
    assert clean_okx({"other": 1}) == {}


# ---------- solo pagine locali possono comandare il programma (difesa da siti esterni / DNS rebinding) ----------
from backend.hub import local_request_ok  # noqa: E402


@pytest.mark.parametrize("origin,host,ok", [
    ("http://localhost:8000", "localhost:8000", True),
    ("http://127.0.0.1:8000", "127.0.0.1:8000", True),
    ("http://localhost:5173", "localhost:5173", True),  # Vite in sviluppo
    (None, "127.0.0.1:8000", True),  # client non browser (script locali): nessun Origin
    ("https://evil.example", "127.0.0.1:8000", False),
    ("http://localhost.evil.example", "127.0.0.1:8000", False),
    ("null", "127.0.0.1:8000", False),
    ("http://localhost:8000", "evil.example:8000", False),  # DNS rebinding
    ("http://evil.example:8000", "evil.example:8000", False),
    (None, None, False),
])
def test_local_request_ok(origin, host, ok):
    assert local_request_ok(origin, host) is ok
