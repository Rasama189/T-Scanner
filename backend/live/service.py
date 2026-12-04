"""Comandi hub del conto OKX reale e collegamento con il programma (push dello stato, chiavi, avvio)."""
from __future__ import annotations

import asyncio
import logging

from backend.hub import hub
from backend.live.okx_account import okx_real
from backend.okx.keys import keystore

log = logging.getLogger("okx.service")
OKX_ACCOUNTS = ("okx_real",)
_push_pending = False


def is_okx(account: str) -> bool:
    return account in OKX_ACCOUNTS


def _flush():
    global _push_pending
    _push_pending = False
    if okx_real.rest is not None:
        hub.push("paper", okx_real.snapshot())
    hub.push("okx_status", {"real": okx_real.status()})


def _on_change():
    """Raggruppa i cambi ravvicinati in un solo invio al browser."""
    global _push_pending
    if _push_pending:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _push_pending = True
    loop.call_later(0.15, _flush)


def _on_event(kind: str, data: dict):
    if kind in ("fill", "closed", "reject"):
        hub.push("paper_event", {"account": "okx_real", "kind": kind, "data": data})


okx_real.on_change = _on_change
okx_real.on_event = _on_event


async def start():
    """All'avvio: se la chiave è salvata, collega il conto (in background, senza bloccare)."""
    if not keystore.has("real"):
        return
    creds = keystore.load("real")
    if not creds:
        log.warning("chiave OKX presente ma non leggibile (utente Windows diverso?)")
        return
    try:
        await okx_real.connect(creds)
    except Exception as e:
        log.warning("collegamento conto OKX: %s", type(e).__name__)


def snapshots() -> dict:
    return {"okx_real": okx_real.snapshot()} if okx_real.rest is not None else {}


# ---------- comandi d'ordine (chiamati da main quando account == "okx_real") ----------
async def order(inst: str, side: str, type: str, qty: float, px=None, trigger=None, reduce_only=False, sl=None,
                tp=None, confirmed=False):
    return await okx_real.place(inst=inst, side=side, type=type, qty=qty, px=px, trigger=trigger,
                                reduce_only=reduce_only, sl=sl, tp=tp, confirmed=confirmed)


async def cancel(order_id=None, inst=None):
    return {"cancelled": await okx_real.cancel(str(order_id) if order_id else None, inst)}


async def modify(order_id, px=None, trigger=None):
    await okx_real.modify(str(order_id), px, trigger)
    return {"ok": True}


async def sltp(inst, sl=None, tp=None, clear_sl=False, clear_tp=False):
    await okx_real.set_sltp(inst, sl, tp, clear_sl, clear_tp)
    return {"ok": True}


async def position_action(inst, action):
    await okx_real.position_action(inst, action)
    return {"ok": True}


# ---------- chiavi e stato ----------
def _status() -> dict:
    return {"real": okx_real.status()}


@hub.command("okx_link_status")
async def cmd_okx_link_status():
    return _status()


@hub.command("okx_keys_set")
async def cmd_okx_keys_set(key: str, secret: str, passphrase: str):
    keystore.save("real", key, secret, passphrase)
    creds = keystore.load("real")
    if creds:
        await okx_real.connect(creds)
    return _status()


@hub.command("okx_keys_delete")
async def cmd_okx_keys_delete():
    await okx_real.disconnect()
    keystore.delete("real")
    return _status()


@hub.command("okx_test")
async def cmd_okx_test():
    if okx_real.rest is None:
        raise ValueError("Nessuna chiave salvata")
    await okx_real.test()
    return _status()


@hub.command("okx_position_mode_net")
async def cmd_okx_position_mode_net():
    await okx_real.set_position_mode_net()
    return _status()
