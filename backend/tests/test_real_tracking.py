"""Posizioni del conto reale seguite da sole: si aprono, si collegano e si chiudono con la posizione su OKX."""
import asyncio
import time
from types import SimpleNamespace

import pytest

from backend.live import service
from backend.storage.db import DB

ARB, HYPE = "ARB-USD_UM_XPERP-310815", "HYPE-USD_UM_XPERP-310523"


class FakeScanner:
    def __init__(self, db):
        self.db, self.signal, self.exits = db, None, []

    def recent_signal(self, inst, side):
        return self.signal

    async def enter(self, inst, side, entry_px, entry_ts, signal_id, paper_pos=False, real_pos=False):
        self.db.x("""INSERT INTO tracked(signal_id,inst,side,entry_px,entry_ts,candle_ts,paper_pos,real_pos,profile)
                     VALUES(?,?,?,?,?,?,?,?,'manual')""",
                  (signal_id, inst, side, entry_px, entry_ts, entry_ts, int(paper_pos), int(real_pos)))

    async def exit(self, tid, px, reason=None):
        self.exits.append((tid, px, reason))
        self.db.x("UPDATE tracked SET status='closed' WHERE id=?", (tid,))

    def tracked(self):
        return self.db.q("SELECT * FROM tracked WHERE status='open' ORDER BY id")


@pytest.fixture
def env(monkeypatch, tmp_path):
    import backend.paper.engine as paper_engine
    import backend.scanner.engine as scanner_engine
    import backend.storage.db as storage

    db = DB(tmp_path / "t.db")
    sc = FakeScanner(db)
    acc = SimpleNamespace(synced=True, positions={}, last_fill={})
    paper = SimpleNamespace(accounts={"live": SimpleNamespace(positions={})})
    monkeypatch.setattr(storage, "db", db)
    monkeypatch.setattr(scanner_engine, "scanner", sc)
    monkeypatch.setattr(paper_engine, "paper", paper)
    monkeypatch.setattr(service, "okx_real", acc)
    monkeypatch.setattr(service, "_real_seen", None)
    monkeypatch.setattr(service, "_track_lock", asyncio.Lock())
    monkeypatch.setattr(service.hub, "push", lambda *a, **k: None)
    return SimpleNamespace(db=db, scanner=sc, acc=acc, paper=paper)


def rpos(side="long", entry=1.0, open_ts=1):
    return {"side": side, "entry": entry, "open_ts": open_ts}


def sync():
    asyncio.run(service.sync_tracking())


def test_real_position_is_tracked_without_signal_when_opened_long_ago(env):
    env.scanner.signal = 77
    env.acc.positions = {HYPE: rpos("long", 62.1, open_ts=1)}
    sync()
    rows = env.scanner.tracked()
    assert [(r["inst"], r["side"], r["entry_px"], r["real_pos"], r["paper_pos"], r["signal_id"]) for r in rows] == \
        [(HYPE, "long", 62.1, 1, 0, None)]
    sync()  # una seconda passata non la raddoppia
    assert len(env.scanner.tracked()) == 1


def test_real_position_just_opened_is_linked_to_the_recent_signal(env):
    env.scanner.signal = 77
    env.acc.positions = {ARB: rpos("short", 0.108, open_ts=int(time.time() * 1000))}
    sync()
    assert env.scanner.tracked()[0]["signal_id"] == 77


def test_row_marked_entered_by_hand_is_linked_not_duplicated(env):
    env.db.x("""INSERT INTO tracked(signal_id,inst,side,entry_px,entry_ts,candle_ts,profile)
                VALUES(3872,?,?,0.10846,1,1,'trend_1h')""", (ARB, "short"))
    env.acc.positions = {ARB: rpos("short", 0.1081)}
    sync()
    rows = env.scanner.tracked()
    assert len(rows) == 1 and rows[0]["real_pos"] == 1 and rows[0]["signal_id"] == 3872


def test_closed_real_position_closes_its_row_with_the_fill_reason(env):
    env.acc.positions = {ARB: rpos("short", 0.108)}
    sync()
    tid = env.scanner.tracked()[0]["id"]
    env.acc.positions = {}
    env.acc.last_fill = {ARB: (0.11115, "stop loss")}
    sync()
    assert env.scanner.exits == [(tid, 0.11115, "reale: stop loss")] and env.scanner.tracked() == []


def test_paper_rows_are_left_alone_and_nothing_happens_while_disconnected(env):
    env.db.x("""INSERT INTO tracked(inst,side,entry_px,entry_ts,candle_ts,paper_pos,profile)
                VALUES('BTC-USDT-SWAP','long',43791.1,1,1,1,'manual')""")
    sync()
    assert env.scanner.exits == [] and len(env.scanner.tracked()) == 1
    env.acc.synced = False  # scollegato: le posizioni in memoria sono vuote ma non vuol dire "chiuse"
    env.db.x("UPDATE tracked SET real_pos=1")
    sync()
    assert env.scanner.exits == [] and len(env.scanner.tracked()) == 1


def test_row_open_on_both_accounts_survives_the_real_close(env):
    env.db.x("""INSERT INTO tracked(inst,side,entry_px,entry_ts,candle_ts,paper_pos,real_pos,profile)
                VALUES(?,?,1.0,1,1,1,1,'manual')""", (ARB, "short"))
    env.paper.accounts["live"].positions = {ARB: SimpleNamespace(side="short")}
    sync()
    rows = env.scanner.tracked()
    assert env.scanner.exits == [] and rows[0]["real_pos"] == 0 and rows[0]["paper_pos"] == 1


def test_status_says_the_account_is_still_connecting_until_startup_ends(monkeypatch):
    """Nei primi secondi dopo l'avvio la chiave c'è ma il conto non è ancora verificato: la dashboard deve saperlo,
    altrimenti torna su Paper da sola e gli spostamenti di SL/TP finiscono sul conto sbagliato."""
    monkeypatch.setattr(service.keystore, "has", lambda name: True)
    monkeypatch.setattr(service, "okx_real", SimpleNamespace(status=lambda: {"set": False, "tested": False}, tested=False))
    monkeypatch.setattr(service, "_start_done", False)
    assert service._status()["real"]["pending"] is True
    monkeypatch.setattr(service, "_start_done", True)
    assert service._status()["real"]["pending"] is False
    monkeypatch.setattr(service, "_start_done", False)
    monkeypatch.setattr(service.keystore, "has", lambda name: False)
    assert service._status()["real"]["pending"] is False


def test_status_pushed_during_startup_also_says_still_connecting(monkeypatch):
    """Il collegamento iniziale azzera il conto e manda subito lo stato: anche quello deve dire "in collegamento"."""
    sent = []
    monkeypatch.setattr(service.hub, "push", lambda kind, data: sent.append((kind, data)))
    monkeypatch.setattr(service.keystore, "has", lambda name: True)
    monkeypatch.setattr(service, "okx_real", SimpleNamespace(status=lambda: {"set": False, "tested": False}, rest=None))
    monkeypatch.setattr(service, "_start_done", False)
    service._flush()
    assert sent == [("okx_status", {"real": {"set": False, "tested": False, "pending": True}})]
