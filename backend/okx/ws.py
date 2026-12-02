"""Connessioni WebSocket OKX con riconnessione automatica e ping ogni 25 secondi."""
from __future__ import annotations

import asyncio
import json
import logging
import random
from typing import Awaitable, Callable

import websockets

log = logging.getLogger("okx.ws")

Handler = Callable[[dict], Awaitable[None] | None]


class OkxSocket:
    """Una connessione: mantiene l'elenco delle sottoscrizioni e le ripristina dopo ogni caduta."""

    def __init__(self, url: str, name: str, on_message: Handler, on_state: Callable[[str, bool], None] | None = None):
        self.url = url
        self.name = name
        self.on_message = on_message
        self.on_state = on_state
        self.subs: list[dict] = []
        self.ws = None
        self.connected = False
        self._task: asyncio.Task | None = None
        self._stop = False
        self.last_msg = 0.0

    def start(self):
        from backend.supervise import keep
        self._task = keep(self._run())

    async def stop(self):
        self._stop = True
        if self.ws:
            await self.ws.close()
        if self._task:
            self._task.cancel()

    async def subscribe(self, args: list[dict]):
        new = [a for a in args if a not in self.subs]
        self.subs.extend(new)
        if self.connected and new:
            await self._send_chunks("subscribe", new)

    async def unsubscribe(self, args: list[dict]):
        gone = [a for a in args if a in self.subs]
        self.subs = [a for a in self.subs if a not in gone]
        if self.connected and gone:
            await self._send_chunks("unsubscribe", gone)

    async def _send_chunks(self, op: str, args: list[dict]):
        for i in range(0, len(args), 50):
            try:
                await self.ws.send(json.dumps({"op": op, "args": args[i:i + 50]}))
            except Exception as e:  # la riconnessione ripristinerà tutto
                log.warning("%s: invio %s fallito: %s", self.name, op, e)
                return
            await asyncio.sleep(0.12)

    def _set_state(self, ok: bool):
        if self.connected != ok:
            self.connected = ok
            if self.on_state:
                self.on_state(self.name, ok)

    async def _run(self):
        backoff = 1.0
        loop = asyncio.get_running_loop()
        while not self._stop:
            try:
                async with websockets.connect(self.url, ping_interval=None, max_size=2**24, open_timeout=15,
                                              happy_eyeballs_delay=0.25) as ws:
                    self.ws = ws
                    self._set_state(True)
                    backoff = 1.0
                    if self.subs:
                        await self._send_chunks("subscribe", list(self.subs))
                    pinger = asyncio.create_task(self._pinger(ws))
                    try:
                        async for raw in ws:
                            self.last_msg = loop.time()
                            if raw == "pong":
                                continue
                            try:
                                msg = json.loads(raw)
                            except ValueError:
                                continue
                            if "event" in msg:
                                if msg["event"] == "error":
                                    log.warning("%s: %s", self.name, msg)
                                continue
                            res = self.on_message(msg)
                            if asyncio.iscoroutine(res):
                                await res
                    finally:
                        pinger.cancel()
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.warning("%s: connessione persa (%s)", self.name, e)
            self.ws = None
            self._set_state(False)
            if self._stop:
                break
            await asyncio.sleep(backoff + random.random())
            backoff = min(backoff * 2, 30)

    async def _pinger(self, ws):
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(25)
            try:
                await ws.send("ping")
            except Exception:
                return
            # se non arriva nulla per 60s la connessione è morta
            if loop.time() - self.last_msg > 60:
                await ws.close()
                return
