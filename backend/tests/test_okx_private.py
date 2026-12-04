"""Livello firmato OKX: firma, intestazioni, host EEA, errori. Nessuna chiamata di rete (httpx.MockTransport)."""
import asyncio
import base64
import hashlib
import hmac
import json

import httpx
import pytest

from backend.okx.private import Creds, OkxApiError, PrivateRest, auth_headers, iso_ts, sign, ws_login_args


def _ref(secret: str, msg: str) -> str:
    return base64.b64encode(hmac.new(secret.encode(), msg.encode(), hashlib.sha256).digest()).decode()


def test_sign_known_vector():
    assert sign("secret", "2020-12-08T09:08:57.715Z", "GET", "/api/v5/account/balance?ccy=BTC") == \
        _ref("secret", "2020-12-08T09:08:57.715ZGET/api/v5/account/balance?ccy=BTC")
    # metodo in minuscolo: firmato comunque in maiuscolo
    assert sign("s", "t", "post", "/p", "{}") == _ref("s", "tPOST/p{}")


def test_iso_ts_format():
    assert iso_ts(1607418537.7151) == "2020-12-08T09:08:57.715Z"


def test_headers_real_have_no_simulated_flag():
    h = auth_headers(Creds("k", "s", "p"), "POST", "/api/v5/trade/order", '{"a":1}', now=0)
    assert h["OK-ACCESS-KEY"] == "k" and h["OK-ACCESS-PASSPHRASE"] == "p"
    assert h["OK-ACCESS-TIMESTAMP"] == "1970-01-01T00:00:00.000Z"
    assert h["OK-ACCESS-SIGN"] == _ref("s", '1970-01-01T00:00:00.000ZPOST/api/v5/trade/order{"a":1}')
    assert "x-simulated-trading" not in h and h["Content-Type"] == "application/json"


def test_headers_simulated_flag():
    assert auth_headers(Creds("k", "s", "p"), "GET", "/x", "", simulated=True, now=0)["x-simulated-trading"] == "1"


def test_creds_repr_hides_secrets():
    r = repr(Creds("mykey", "s3cr3t", "pp4ss"))
    assert "s3cr3t" not in r and "pp4ss" not in r and "mykey" not in r
    assert "s3cr3t" not in str(Creds("mykey", "s3cr3t", "pp4ss"))


def _client(handler, creds=Creds("k", "sec", "pp")):
    return PrivateRest(creds, transport=httpx.MockTransport(handler))


def test_get_signs_query_and_uses_eea_host():
    seen = {}

    def handler(req: httpx.Request):
        seen["req"] = req
        return httpx.Response(200, json={"code": "0", "msg": "", "data": [{"ok": 1}]})

    async def go():
        c = _client(handler)
        try:
            return await c.get("/api/v5/account/balance", {"ccy": "USDT"})
        finally:
            await c.close()

    data = asyncio.run(go())
    req = seen["req"]
    assert data == [{"ok": 1}]
    assert req.url.host == "eea.okx.com"
    ts = req.headers["OK-ACCESS-TIMESTAMP"]
    assert req.headers["OK-ACCESS-SIGN"] == _ref("sec", ts + "GET/api/v5/account/balance?ccy=USDT")
    assert "x-simulated-trading" not in req.headers


def test_post_signs_exact_body_sent():
    seen = {}

    def handler(req: httpx.Request):
        seen["req"] = req
        return httpx.Response(200, json={"code": "0", "msg": "", "data": []})

    async def go():
        c = _client(handler)
        try:
            await c.post("/api/v5/trade/order", {"instId": "BTC-USDT-SWAP", "sz": "1"})
        finally:
            await c.close()

    asyncio.run(go())
    req = seen["req"]
    body = req.content.decode()
    assert json.loads(body) == {"instId": "BTC-USDT-SWAP", "sz": "1"}
    assert req.headers["OK-ACCESS-SIGN"] == _ref("sec", req.headers["OK-ACCESS-TIMESTAMP"] + "POST/api/v5/trade/order" + body)


def test_post_error_raises_okx_api_error():
    def handler(req):
        return httpx.Response(200, json={"code": "1", "msg": "All operations failed",
                                         "data": [{"sCode": "51008", "sMsg": "Insufficient margin"}]})

    async def go():
        c = _client(handler)
        try:
            await c.post("/api/v5/trade/order", {"a": 1})
        finally:
            await c.close()

    with pytest.raises(OkxApiError) as ei:
        asyncio.run(go())
    assert ei.value.code == "51008" and "Insufficient margin" in ei.value.msg


def test_http_error_with_okx_body_raises_okx_api_error():
    def handler(req):
        return httpx.Response(401, json={"code": "50113", "msg": "Invalid Sign", "data": []})

    async def go():
        c = _client(handler)
        try:
            await c.get("/api/v5/account/config")
        finally:
            await c.close()

    with pytest.raises(OkxApiError) as ei:
        asyncio.run(go())
    assert ei.value.code == "50113"


def test_error_messages_never_contain_secrets():
    def handler(req):
        return httpx.Response(200, json={"code": "50111", "msg": "Invalid OK-ACCESS-KEY", "data": []})

    async def go():
        c = _client(handler, Creds("KEYVALUE", "SECRETVALUE", "PASSVALUE"))
        try:
            await c.get("/api/v5/account/config")
        finally:
            await c.close()

    with pytest.raises(OkxApiError) as ei:
        asyncio.run(go())
    s = str(ei.value) + repr(ei.value)
    assert "KEYVALUE" not in s and "SECRETVALUE" not in s and "PASSVALUE" not in s


def test_ws_login_args_signature():
    a = ws_login_args(Creds("k", "s", "p"), now=1700000000)
    assert a == {"apiKey": "k", "passphrase": "p", "timestamp": "1700000000",
                 "sign": _ref("s", "1700000000GET/users/self/verify")}
