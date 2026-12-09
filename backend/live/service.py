"""Comandi hub del conto OKX reale e collegamento con il programma (push dello stato, chiavi, avvio)."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Awaitable, Callable

from backend.config import DATA_DIR

from backend.hub import hub
from backend.live import journal as real_journal
from backend.live.okx_account import okx_real
from backend.okx.keys import keystore

log = logging.getLogger("okx.service")
ALLOWED_PATH = DATA_DIR / "okx_allowed.json"  # ultimo elenco degli strumenti tradabili, per l'avvio
universe_listeners: list[Callable[[], Awaitable[None]]] = []  # ricostruzione dell'universo dello scanner
OKX_ACCOUNTS = ("okx_real",)
_push_pending = False


def is_okx(account: str) -> bool:
    return account in OKX_ACCOUNTS


def _flush():
    global _push_pending
    _push_pending = False
    if okx_real.rest is not None:
        hub.push("paper", okx_real.snapshot())
        real_journal.snap(okx_real)
        _schedule_tracking()
    hub.push("okx_status", _status())


# ---------- posizione reale aperta = "Entrato" automatico (come per il paper) ----------
_real_seen: dict[str, str] | None = None  # ultime posizioni reali allineate: strumento -> lato
_track_lock = asyncio.Lock()
RECENT_MS = 10 * 60_000  # solo una posizione appena aperta viene collegata a un segnale dello scanner


def _schedule_tracking():
    if not okx_real.synced:
        return
    if _track_lock.locked() or {i: p["side"] for i, p in okx_real.positions.items()} == _real_seen:
        return
    from backend.supervise import keep
    keep(sync_tracking())


async def sync_tracking():
    """Allinea le posizioni seguite alle posizioni del conto reale: si aprono, si invertono e si chiudono da sole.
    Non tocca mai gli ordini su OKX: aggiorna solo l'elenco "In posizione"."""
    global _real_seen
    from backend.paper.engine import paper
    from backend.scanner.engine import now_ms, scanner
    from backend.storage.db import db

    async with _track_lock:
        if not okx_real.synced:  # scollegato nel frattempo: le posizioni in memoria non valgono
            return
        cur = {i: dict(p) for i, p in okx_real.positions.items()}
        try:
            rows = db.q("SELECT * FROM tracked WHERE status='open'")
            changed = False
            for t in rows:
                p = cur.get(t["inst"])
                if not t["real_pos"] or (p and p["side"] == t["side"]):
                    continue
                pp = paper.accounts["live"].positions.get(t["inst"])
                if t["paper_pos"] and pp and pp.side == t["side"]:  # resta seguita per la posizione paper
                    db.x("UPDATE tracked SET real_pos=0 WHERE id=?", (t["id"],))
                    changed = True
                else:
                    px, reason = okx_real.last_fill.get(t["inst"], (None, "chiusura"))
                    await scanner.exit(t["id"], px, "reale: inversione" if p else f"reale: {reason}")
            for inst, p in cur.items():
                same = [t for t in rows if t["inst"] == inst and t["side"] == p["side"]]
                if same:
                    if not same[0]["real_pos"]:  # già seguita (segnata con "Entrato" o aperta in paper): la collega
                        db.x("UPDATE tracked SET real_pos=1 WHERE id=?", (same[0]["id"],))
                        changed = True
                    continue
                opened = int(p.get("open_ts") or 0) or now_ms()
                sig = scanner.recent_signal(inst, p["side"]) if now_ms() - opened < RECENT_MS else None
                await scanner.enter(inst, p["side"], p["entry"], opened, sig, real_pos=True)
            if changed:
                hub.push("tracked", scanner.tracked())
        except Exception as e:  # un errore qui non deve ripetersi a ogni aggiornamento del conto
            log.warning("posizioni seguite del conto reale: %s", e)
        finally:
            _real_seen = {i: p["side"] for i, p in cur.items()}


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
    if kind in ("fill", "closed", "reject", "sltp_moved"):
        hub.push("paper_event", {"account": "okx_real", "kind": kind, "data": data})
    if kind == "closed":  # lo storico di OKX si aggiorna dopo qualche secondo: poi il diario reale
        try:
            asyncio.get_running_loop().call_later(5, lambda: asyncio.ensure_future(sync_journal(force=True)))
        except RuntimeError:
            pass


async def sync_journal(force: bool = False):
    """Porta nel diario reale le posizioni chiuse su OKX; avvisa il browser se ne sono arrivate di nuove."""
    try:
        added = await real_journal.sync(okx_real, force)
    except Exception as e:
        log.warning("diario reale: %s", type(e).__name__)
        return
    if added:
        hub.push("journal_add", {"account": "okx_real", "count": added})


def cached_allowed() -> set[str] | None:
    """Elenco salvato all'ultimo collegamento: lo scanner parte subito sugli strumenti giusti."""
    if not keystore.has("real") or not ALLOWED_PATH.exists():
        return None
    try:
        got = set(json.loads(ALLOWED_PATH.read_text(encoding="utf-8")))
        return got or None
    except Exception:
        return None


def _set_universe(allowed: set[str] | None):
    from backend.okx.market import market
    from backend.supervise import keep
    if market.allowed == allowed:
        return
    market.allowed = allowed
    for fn in universe_listeners:
        keep(fn())


def _on_allowed(allowed: set[str]):
    try:
        ALLOWED_PATH.write_text(json.dumps(sorted(allowed)), encoding="utf-8")
    except OSError as e:
        log.warning("elenco strumenti tradabili non salvato: %s", e)
    _set_universe(allowed)


okx_real.on_change = _on_change
okx_real.on_event = _on_event
okx_real.on_allowed = _on_allowed


_start_done = False  # False finché il collegamento iniziale del conto non è finito (bene o male)


async def start():
    """All'avvio: se la chiave è salvata, collega il conto (in background, senza bloccare)."""
    global _start_done
    try:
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
            return
    finally:
        _start_done = True
        hub.push("okx_status", _status())  # da qui "in collegamento" non vale più
    await sync_journal(force=True)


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


async def position_action(inst, action, pos_id=""):
    await okx_real.position_action(inst, action, pos_id)
    return {"ok": True}


# ---------- chiavi e stato ----------
def _status() -> dict:
    # pending: la chiave è salvata ma il conto non è ancora verificato perché il programma è appena partito.
    # La dashboard resta sul conto scelto invece di tornare su Paper da sola.
    st = okx_real.status()
    return {"real": {**st, "pending": not _start_done and not st.get("tested") and keystore.has("real")}}


@hub.command("okx_link_status")
async def cmd_okx_link_status():
    return _status()


@hub.command("okx_keys_set")
async def cmd_okx_keys_set(key: str, secret: str, passphrase: str):
    keystore.save("real", key, secret, passphrase)
    creds = keystore.load("real")
    if creds:
        await okx_real.connect(creds)
        await sync_journal(force=True)
    return _status()


@hub.command("okx_keys_delete")
async def cmd_okx_keys_delete():
    await okx_real.disconnect()
    keystore.delete("real")
    ALLOWED_PATH.unlink(missing_ok=True)
    _set_universe(None)  # senza chiave lo scanner torna sui perpetual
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
