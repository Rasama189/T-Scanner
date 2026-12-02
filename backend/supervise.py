"""Attività in background che non muoiono in silenzio.

- keep(): tiene un riferimento alle attività asyncio (altrimenti Python può eliminarle a metà lavoro).
- forever(): esegue un ciclo di lavoro e, se si ferma per un errore, lo registra nel log e lo fa ripartire.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

log = logging.getLogger("supervise")
_tasks: set[asyncio.Task] = set()
restarts: dict[str, int] = {}


def keep(coro: Awaitable) -> asyncio.Task:
    task = asyncio.ensure_future(coro)
    _tasks.add(task)
    task.add_done_callback(_done)
    return task


def _done(task: asyncio.Task):
    _tasks.discard(task)
    if not task.cancelled() and task.exception() is not None:
        log.error("attività terminata con errore", exc_info=task.exception())


def forever(name: str, fn: Callable[[], Awaitable], delay: float = 5.0) -> asyncio.Task:
    async def run():
        while True:
            try:
                await fn()
                log.warning("%s si è fermato da solo: riparte tra %.0f s", name, delay)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("%s: errore, riparte tra %.0f s", name, delay)
            restarts[name] = restarts.get(name, 0) + 1
            await asyncio.sleep(delay)

    return keep(run())
