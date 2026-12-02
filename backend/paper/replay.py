"""Replay: riproduce le candele storiche di uno strumento con ricalcolo di EMA9, VWAP e segnali.

Velocità: 1x = una candela al secondo (come il bar replay di TradingView), poi 2x, 5x, 10x; oppure passo a passo.
Ogni candela viene animata in 4 tappe (apertura, estremi, chiusura) e il conto 'replay' riceve quei prezzi.
"""
from __future__ import annotations

import asyncio
import logging

from backend.hub import hub
from backend.indicators.core import IndicatorState, session_start
from backend.okx.market import market
from backend.okx.rest import rest
from backend.paper.engine import paper
from backend.storage.orderflow import recorder

log = logging.getLogger("replay")
BAR = 180_000


class Replay:
    def __init__(self):
        self.inst: str | None = None
        self.candles: list[dict] = []
        self.cursor = 0  # indice della prossima candela da riprodurre
        self.speed = 1.0
        self.playing = False
        self.state: IndicatorState | None = None
        self.task: asyncio.Task | None = None

    def info(self) -> dict:
        cur = self.candles[self.cursor - 1]["ts"] if self.inst and self.cursor else None
        return {"active": self.inst is not None, "inst": self.inst, "speed": self.speed, "playing": self.playing,
                "cursor_ts": cur, "end_ts": self.candles[-1]["ts"] if self.candles else None,
                "remaining": len(self.candles) - self.cursor if self.candles else 0}

    async def start(self, inst: str, start_ts: int, speed: float = 1.0) -> dict:
        await self.stop()
        start_ts = (int(start_ts) // BAR) * BAR
        warm_from = min(session_start(start_ts), start_ts - 200 * BAR)
        cs = await rest.candles_between(inst, "3m", warm_from, start_ts + 2 * 86_400_000)
        cs = [c for c in cs if c["confirm"]]
        if not cs or cs[-1]["ts"] < start_ts:
            raise ValueError("Nessuna candela disponibile dalla data scelta")
        self.inst = inst
        self.candles = cs
        self.cursor = next(i for i, c in enumerate(cs) if c["ts"] >= start_ts)
        self.state = IndicatorState.from_history([[c["ts"], c["o"], c["h"], c["l"], c["c"], c["vol"]]
                                                  for c in cs[:self.cursor]])
        self.speed = float(speed)
        self.playing = False
        history = self._history_payload(cs[:self.cursor])
        hub.push("replay_state", self.info())
        return {"info": self.info(), "history": history}

    def _history_payload(self, cs: list[dict]) -> dict:
        st = self.state
        n = len(cs)
        return {"inst": self.inst, "candles": cs, "ema": st.ema[-n:], "vwap": st.vwap[-n:]}

    async def control(self, action: str, value=None) -> dict:
        if not self.inst:
            raise ValueError("Nessun replay attivo")
        if action == "play":
            self.playing = True
            if not self.task or self.task.done():
                self.task = asyncio.create_task(self._loop())
        elif action == "pause":
            self.playing = False
        elif action == "speed":
            self.speed = float(value)
        elif action == "step":
            self.playing = False
            await self._emit_bar(animated=False)
        hub.push("replay_state", self.info())
        return self.info()

    async def stop(self):
        self.playing = False
        if self.task:
            self.task.cancel()
            self.task = None
        if self.inst:
            self.inst = None
            self.candles = []
            hub.push("replay_state", self.info())
        return self.info()

    async def _loop(self):
        try:
            while self.playing and self.cursor < len(self.candles):
                await self._emit_bar(animated=True)
            if self.cursor >= len(self.candles):
                self.playing = False
                hub.push("replay_state", self.info())
        except asyncio.CancelledError:
            pass

    async def _emit_bar(self, animated: bool):
        if self.cursor >= len(self.candles):
            return
        c = self.candles[self.cursor]
        o, h, l, cl = c["o"], c["h"], c["l"], c["c"]
        path = [o, h, l, cl] if cl < o else [o, l, h, cl]
        acc = paper.accounts["replay"]
        hi = lo = o
        for k, px in enumerate(path):
            hi, lo = max(hi, px), min(lo, px)
            partial = {**c, "h": hi, "l": lo, "c": px, "confirm": k == 3}
            acc.on_price(self.inst, px, px, px)
            if k < 3:
                hub.push("replay_bar", {"inst": self.inst, "candle": partial, "closed": False})
                if animated:
                    await asyncio.sleep(0.25 / self.speed)
        self.state.push([c["ts"], o, h, l, cl, c["vol"]])
        ev = self.state.evaluate_entry()
        fp = recorder.footprint(self.inst, c["ts"], c["ts"] + BAR)
        hub.push("replay_bar", {"inst": self.inst, "candle": c, "closed": True, "ema": self.state.ema[-1],
                                "vwap": self.state.vwap[-1],
                                "signal": ({"ts": c["ts"], **ev, "price": cl} if ev else None),
                                "footprint": fp[0] if fp else None})
        paper.push("replay")
        self.cursor += 1
        if animated:
            await asyncio.sleep(0.25 / self.speed)


replay = Replay()
