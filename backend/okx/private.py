"""Livello firmato OKX v5 per il conto reale: firma, intestazioni, REST privato e argomenti di login WebSocket.

Le chiavi non compaiono mai in log, messaggi d'errore o repr.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx

from backend.config import OKX_PRIV_REST
from backend.okx.rest import RateLimiter

log = logging.getLogger("okx.private")


@dataclass(frozen=True)
class Creds:
    key: str = field(repr=False)
    secret: str = field(repr=False)
    passphrase: str = field(repr=False)

    def __repr__(self) -> str:
        return "Creds(***)"

    __str__ = __repr__


class OkxApiError(Exception):
    def __init__(self, code: str, msg: str, data: list | None = None):
        self.code, self.msg, self.data = str(code), msg or "", data or []
        super().__init__(f"OKX {self.code}: {self.msg}")


def sign(secret: str, ts: str, method: str, path: str, body: str = "") -> str:
    msg = f"{ts}{method.upper()}{path}{body}"
    return base64.b64encode(hmac.new(secret.encode(), msg.encode(), hashlib.sha256).digest()).decode()


def iso_ts(now: float | None = None) -> str:
    t = time.time() if now is None else now
    d = datetime.fromtimestamp(t, tz=timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(t * 1000) % 1000:03d}Z"


def auth_headers(creds: Creds, method: str, path: str, body: str, simulated: bool = False,
                 now: float | None = None) -> dict:
    ts = iso_ts(now)
    h = {
        "OK-ACCESS-KEY": creds.key,
        "OK-ACCESS-SIGN": sign(creds.secret, ts, method, path, body),
        "OK-ACCESS-TIMESTAMP": ts,
        "OK-ACCESS-PASSPHRASE": creds.passphrase,
        "Content-Type": "application/json",
    }
    if simulated:
        h["x-simulated-trading"] = "1"
    return h


def ws_login_args(creds: Creds, now: float | None = None) -> dict:
    ts = str(int(time.time() if now is None else now))
    return {"apiKey": creds.key, "passphrase": creds.passphrase, "timestamp": ts,
            "sign": sign(creds.secret, ts, "GET", "/users/self/verify")}


def _raise_from(js: dict) -> None:
    code = str(js.get("code"))
    if code in ("0", ""):
        return
    data = js.get("data") or []
    first = data[0] if data and isinstance(data[0], dict) else {}
    if first.get("sCode") not in (None, "", "0"):
        raise OkxApiError(first["sCode"], first.get("sMsg") or js.get("msg", ""), data)
    raise OkxApiError(code, js.get("msg", ""), data)


class PrivateRest:
    def __init__(self, creds: Creds, base_url: str = OKX_PRIV_REST, simulated: bool = False,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._creds = creds
        self.simulated = simulated
        self.client = httpx.AsyncClient(base_url=base_url, timeout=10.0, transport=transport,
                                        headers={"User-Agent": "scanner-okx-local/1.0"})
        self.rl = RateLimiter(20, 2.0)

    async def _req(self, method: str, path: str, params: dict | None = None, body=None) -> list:
        q = ("?" + urlencode({k: v for k, v in params.items() if v is not None})) if params else ""
        full = path + (q if q != "?" else "")
        raw = json.dumps(body, separators=(",", ":")) if body is not None else ""
        await self.rl.wait()
        headers = auth_headers(self._creds, method, full, raw, self.simulated)
        try:
            r = await self.client.request(method, full, content=raw.encode() if raw else None, headers=headers)
        except httpx.HTTPError as e:
            raise OkxApiError("net", f"rete: {type(e).__name__}") from None
        try:
            js = r.json()
        except ValueError:
            raise OkxApiError(str(r.status_code), f"risposta non valida (HTTP {r.status_code})") from None
        _raise_from(js)
        if r.status_code >= 400:
            raise OkxApiError(str(r.status_code), js.get("msg") or f"HTTP {r.status_code}")
        return js.get("data") or []

    async def get(self, path: str, params: dict | None = None) -> list:
        return await self._req("GET", path, params)

    async def post(self, path: str, body: dict | list) -> list:
        return await self._req("POST", path, None, body)

    async def close(self):
        await self.client.aclose()
