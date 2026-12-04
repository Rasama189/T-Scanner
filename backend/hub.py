"""Collegamento con il browser: un'unica WebSocket per aggiornamenti (push) e comandi (RPC)."""
from __future__ import annotations

import asyncio
import json
import logging
import math
from typing import Any, Awaitable, Callable

from fastapi import WebSocket

from backend.supervise import keep

log = logging.getLogger("hub")


def _clean(o: Any):
    if isinstance(o, float):
        return None if math.isnan(o) or math.isinf(o) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def dumps(o: Any) -> str:
    return json.dumps(_clean(o), separators=(",", ":"), ensure_ascii=False)


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.commands: dict[str, Callable[..., Awaitable[Any]]] = {}

    def command(self, name: str):
        def deco(fn):
            self.commands[name] = fn
            return fn
        return deco

    async def send(self, ws: WebSocket, msg: dict):
        try:
            await ws.send_text(dumps(msg))
        except Exception:
            self.clients.discard(ws)

    def push(self, kind: str, data: Any):
        """Invia a tutti i browser collegati (non bloccante)."""
        if not self.clients:
            return
        txt = dumps({"type": kind, "data": data})
        for ws in list(self.clients):
            keep(self._send_raw(ws, txt))

    async def _send_raw(self, ws: WebSocket, txt: str):
        try:
            await ws.send_text(txt)
        except Exception:
            self.clients.discard(ws)

    async def handle(self, ws: WebSocket):
        # solo la dashboard locale: una pagina di un altro sito non deve poter inviare comandi (ordini reali!)
        if not local_request_ok(ws.headers.get("origin"), ws.headers.get("host")):
            log.warning("connessione WebSocket rifiutata da origine non locale")
            await ws.close(code=1008)
            return
        await ws.accept()
        self.clients.add(ws)
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                keep(self._dispatch(ws, msg))
        except Exception:
            pass
        finally:
            self.clients.discard(ws)

    async def _dispatch(self, ws: WebSocket, msg: dict):
        rid, cmd, args = msg.get("id"), msg.get("cmd"), msg.get("args") or {}
        fn = self.commands.get(cmd)
        if not fn:
            await self.send(ws, {"type": "rpc", "id": rid, "ok": False, "error": f"Comando sconosciuto: {cmd}"})
            return
        try:
            res = await fn(**args)
            await self.send(ws, {"type": "rpc", "id": rid, "ok": True, "result": res})
        except Exception as e:
            log.exception("comando %s", cmd)
            await self.send(ws, {"type": "rpc", "id": rid, "ok": False, "error": str(e)})


LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def _host_ok(hostport: str | None) -> bool:
    if not hostport:
        return False
    h = hostport.rsplit(":", 1)[0] if not hostport.endswith("]") else hostport
    return h.lower() in LOCAL_HOSTS


def local_request_ok(origin: str | None, host: str | None) -> bool:
    """Richiesta dalla dashboard su questo PC: Host locale (no DNS rebinding) e Origin locale se presente."""
    if not _host_ok(host):
        return False
    if origin is None:
        return True  # client non browser (i browser mandano sempre Origin sulle WebSocket)
    from urllib.parse import urlsplit
    u = urlsplit(origin)
    return u.scheme in ("http", "https") and _host_ok(u.netloc)


hub = Hub()
