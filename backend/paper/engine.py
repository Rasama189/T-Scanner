"""Gestione dei conti paper (live e replay): persistenza, diario, funding, notifiche."""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import time

from backend.config import config
from backend.hub import hub
from backend.okx.market import market
from backend.paper.account import PaperAccount, PaperError, stats
from backend.paper.metrics import account_metrics
from backend.scanner.context import relation
from backend.storage.db import db

log = logging.getLogger("paper")
ACCOUNTS = ("live", "replay")
SNAP_MS = 300_000  # istantanea dell'equity ogni 5 minuti (storico del saldo nelle Metriche)


class PaperEngine:
    def __init__(self):
        self.accounts: dict[str, PaperAccount] = {}
        self._dirty = False
        self._sync_pending: set[str] = set()
        self._last_exit: dict[str, tuple[float, str]] = {}  # inst -> (prezzo, motivo) dell'ultima chiusura

    def load(self):
        for name in ACCOUNTS:
            acc = PaperAccount.load(name, config["paper"], db.get(f"paper:{name}"))
            acc.settings = config["paper"]
            acc.on_event = (lambda n: (lambda kind, data: self._on_event(n, kind, data)))(name)
            self.accounts[name] = acc
        market.listeners_ticker.append(self._on_ticker)

    async def start(self):
        for inst in self.instruments_in_use("live"):
            await market.need_ticker(inst, "paper", True)
        # posizioni già aperte prima dell'aggiornamento: diventano "Entrato" anche loro
        for inst in list(self.accounts["live"].positions):
            self._schedule_tracking(inst)
        from backend.supervise import forever
        forever("conto paper", self._loop)

    def instruments_in_use(self, account: str) -> set[str]:
        a = self.accounts[account]
        return set(a.positions) | {o.inst for o in a.orders}

    async def sync_subscriptions(self):
        need = self.instruments_in_use("live")
        for inst in list(market.ticker_needs):
            if "paper" in market.ticker_needs.get(inst, set()) and inst not in need:
                await market.need_ticker(inst, "paper", False)
        for inst in need:
            await market.need_ticker(inst, "paper", True)

    def acc(self, name: str) -> PaperAccount:
        if name not in self.accounts:
            raise PaperError("Conto sconosciuto")
        return self.accounts[name]

    # ---------- eventi ----------
    def _on_event(self, account: str, kind: str, data: dict):
        self._dirty = True
        if account == "live" and kind in ("fill", "closed"):
            if kind == "closed":
                self._last_exit[data["inst"]] = (data["exit_px"], data["reason"])
            self._schedule_tracking(data["inst"])
        if kind == "closed":
            db.x("""INSERT INTO journal(account,inst,side,entry_px,exit_px,qty,open_ts,close_ts,fees,funding,pnl,signal_id,reason)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (account, data["inst"], data["side"], data["entry_px"], data["exit_px"], data["qty"], data["open_ts"],
                  data["close_ts"], data["fees"], data["funding"], data["pnl"], data["signal_id"], data["reason"]))
            hub.push("journal_add", {"account": account, "trade": data})
            if account == "live":
                self.snap("live", force=True)
        if kind in ("fill", "closed", "reject"):
            hub.push("paper_event", {"account": account, "kind": kind, "data": data})
        self.push(account)

    # ---------- trade aperto = "Entrato" automatico ----------
    def _schedule_tracking(self, inst: str):
        if inst in self._sync_pending:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # nessun loop (test)
            return
        self._sync_pending.add(inst)
        from backend.supervise import keep
        keep(self._sync_tracking(inst))

    async def _sync_tracking(self, inst: str):
        """Allinea le posizioni seguite alla posizione paper live: si apre, si inverte e si chiude da sola."""
        from backend.scanner.engine import now_ms, scanner  # import locale: evita dipendenze circolari

        await asyncio.sleep(0.05)  # lascia finire l'esecuzione in corso (chiusure parziali, inversioni)
        self._sync_pending.discard(inst)
        pos = self.accounts["live"].positions.get(inst)
        open_rows = db.q("SELECT * FROM tracked WHERE inst=? AND status='open'", (inst,))
        exit_px, reason = self._last_exit.get(inst, (None, "chiusura"))
        # posizione chiusa o invertita: chiude il tracking collegato al vecchio lato
        for t in open_rows:
            if t["paper_pos"] and (not pos or pos.side != t["side"]):
                if t.get("real_pos"):  # seguita anche sul conto reale: resta aperta, si scollega solo dal paper
                    db.x("UPDATE tracked SET paper_pos=0 WHERE id=?", (t["id"],))
                    hub.push("tracked", scanner.tracked())
                else:
                    await scanner.exit(t["id"], exit_px, "paper: inversione" if pos else f"paper: {reason}")
        if not pos:
            return
        same = [t for t in open_rows if t["side"] == pos.side]
        if same:
            # già seguita (anche se segnata a mano con "Entrato"): la collega alla posizione paper
            if not same[0]["paper_pos"]:
                db.x("UPDATE tracked SET paper_pos=1 WHERE id=?", (same[0]["id"],))
                hub.push("tracked", scanner.tracked())
            return
        sig = pos.signal_id or scanner.recent_signal(inst, pos.side)
        await scanner.enter(inst, pos.side, pos.entry, now_ms(), sig, paper_pos=True)
        hub.push("paper_event", {"account": "live", "kind": "auto_track", "data": {"inst": inst, "side": pos.side}})

    def push(self, account: str):
        hub.push("paper", self.accounts[account].snapshot())

    def save(self):
        for name, a in self.accounts.items():
            db.set(f"paper:{name}", a.dump())
        self._dirty = False

    def _on_ticker(self, inst: str, t: dict):
        acc = self.accounts["live"]
        if inst in acc.positions or any(o.inst == inst for o in acc.orders):
            acc.on_price(inst, t["last"], t["bid"], t["ask"])
            self._dirty = True

    def snap(self, account: str = "live", force: bool = False):
        """Salva un'istantanea di saldo ed equity (al massimo una ogni 5 minuti, o subito con force)."""
        acc = self.accounts[account]
        now = int(time.time() * 1000)
        ts = now if force else now // SNAP_MS * SNAP_MS
        db.x("INSERT OR REPLACE INTO equity_hist(account,ts,balance,equity) VALUES(?,?,?,?)",
             (account, ts, acc.balance, acc.equity()))

    async def _loop(self):
        last_push = 0.0
        last_snap = 0
        while True:
            await asyncio.sleep(1.0)
            acc = self.accounts["live"]
            acc.roll_day()
            if int(time.time() * 1000) // SNAP_MS != last_snap:
                last_snap = int(time.time() * 1000) // SNAP_MS
                try:
                    self.snap("live")
                except Exception as e:
                    log.warning("istantanea equity: %s", e)
            # funding reale dello strumento all'orario di regolamento
            if config["paper"]["funding"]:
                now = int(time.time() * 1000)
                for inst, p in list(acc.positions.items()):
                    f = market.funding.get(inst)
                    if f and f.get("next") and now >= f["next"] and p.last_funding < f["next"]:
                        acc.apply_funding(inst, f["rate"], f["next"])
            if acc.positions and time.monotonic() - last_push > 1.0:
                self.push("live")
                last_push = time.monotonic()
            if self._dirty:
                self.save()
                await self.sync_subscriptions()

    # ---------- comandi ----------
    def place(self, account: str, inst: str, side: str, type: str, qty: float, px=None, trigger=None,
              reduce_only=False, sl=None, tp=None, signal_id=None, bid=None, ask=None):
        acc = self.acc(account)
        acc.settings = config["paper"]
        if account == "live":
            t = market.tickers.get(inst)
            if t:
                if config["paper"]["market_at_book"]:
                    bid, ask = t["bid"], t["ask"]
                else:
                    bid = ask = t["last"]
                acc.marks[inst] = t["last"]
        o = acc.place(inst, side, type, float(qty), px, trigger, reduce_only, sl, tp, bid, ask, signal_id)
        self._dirty = True
        self.push(account)
        return {"order": o.id}

    @staticmethod
    def _since(account: str) -> int:
        """Da quando contano le operazioni: dall'ultimo azzeramento. Quelle del replay hanno date simulate, spesso
        precedenti all'azzeramento: lì contano tutte (azzerando il conto il suo diario si svuota comunque)."""
        return 0 if account == "replay" else db.get(f"paper_reset:{account}", 0)

    def journal(self, account: str, limit: int = 1000) -> dict:
        rows = db.q("SELECT * FROM journal WHERE account=? ORDER BY close_ts DESC LIMIT ?", (account, limit))
        init = float(config["paper"]["initial_balance"])
        reset_ts = self._since(account)
        st = stats([r for r in rows if r["close_ts"] >= reset_ts], init)
        return {"trades": rows, "stats": st}

    def metrics(self, account: str = "live") -> dict:
        """Metriche del conto dalle operazioni chiuse dopo l'ultimo azzeramento e dalle istantanee dell'equity."""
        init = float(config["paper"]["initial_balance"])
        reset_ts = self._since(account)
        rows = db.q("SELECT * FROM journal WHERE account=? AND close_ts>=? ORDER BY close_ts", (account, reset_ts))
        snaps = db.q("SELECT ts, balance, equity FROM equity_hist WHERE account=? AND ts>=? ORDER BY ts", (account, reset_ts))
        ids = sorted({r["signal_id"] for r in rows if r["signal_id"]})
        prof = {}
        if ids:
            q = ",".join("?" * len(ids))
            prof = {r["id"]: r["profile"] or "ema_vwap_3m" for r in db.q(f"SELECT id, profile FROM signals WHERE id IN ({q})", tuple(ids))}
        out = account_metrics(rows, init, snaps, self.acc(account).snapshot(), prof,
                              # replay: "adesso" è l'ultima operazione simulata, non la data di oggi
                              now_ms=max(r["close_ts"] for r in rows) if account == "replay" and rows else None)
        out.update({"account": account, "reset_ts": reset_ts or None})
        return out

    def journal_csv(self, account: str) -> str:
        rows = db.q("SELECT * FROM journal WHERE account=? ORDER BY close_ts", (account,))
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["strumento", "direzione", "ingresso", "uscita", "quantita", "apertura_utc", "chiusura_utc",
                    "durata_min", "commissioni", "funding", "pnl", "segnale", "motivo", "contesto_4h"])
        for r in rows:
            f = lambda ts: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts / 1000)) if ts else ""
            w.writerow([r["inst"], r["side"], r["entry_px"], r["exit_px"], r["qty"], f(r["open_ts"]), f(r["close_ts"]),
                        round((r["close_ts"] - r["open_ts"]) / 60000, 1) if r["open_ts"] else "",
                        round(r["fees"] or 0, 4), round(r["funding"] or 0, 4), round(r["pnl"] or 0, 4),
                        r["signal_id"] or "", r["reason"] or "",
                        {"pro": "a favore", "contro": "contro", "misto": "misto"}.get(relation(r.get("ctx4h"), r["side"]), "")])
        return buf.getvalue()

    def reset(self, account: str):
        old = self.accounts.get(account)
        acc = PaperAccount(account, config["paper"])
        if old:  # azzerato a replay in corso: ora simulata e prezzo attuale restano
            acc.clock, acc.marks = old.clock, dict(old.marks)
        acc.on_event = (lambda n: (lambda kind, data: self._on_event(n, kind, data)))(account)
        self.accounts[account] = acc
        db.x("DELETE FROM journal WHERE account=?", (account,))
        db.x("DELETE FROM equity_hist WHERE account=?", (account,))
        db.set(f"paper_reset:{account}", int(time.time() * 1000))
        self.save()
        self.push(account)


paper = PaperEngine()
