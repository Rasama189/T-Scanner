"""Conto di paper trading: posizioni nette per strumento, ordini mercato/limite/stop, SL/TP OCO, funding, liquidazione.

Le quantità sono in valuta base (es. BTC). Le commissioni sono percentuali sul nozionale.
Nessun ordine viene mai inviato all'exchange.
"""
from __future__ import annotations

import itertools
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

_ids = itertools.count(int(time.time()))


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class Order:
    id: int
    inst: str
    side: str  # buy | sell
    type: str  # market | limit | stop_market | stop_limit
    qty: float
    px: float | None = None  # limite
    trigger: float | None = None  # stop
    reduce_only: bool = False
    sl: float | None = None  # da collegare alla posizione quando si apre
    tp: float | None = None
    ts: int = 0
    triggered: bool = False
    signal_id: int | None = None


@dataclass
class Position:
    inst: str
    side: str  # long | short
    qty: float
    entry: float
    leverage: float
    mode: str
    margin: float
    open_ts: int
    fees: float = 0.0
    funding: float = 0.0
    realized: float = 0.0
    sl: float | None = None
    tp: float | None = None
    last_funding: int = 0
    signal_id: int | None = None


@dataclass
class Fill:
    inst: str
    side: str
    qty: float
    px: float
    fee: float
    ts: int
    reason: str


class PaperError(Exception):
    pass


@dataclass
class PaperAccount:
    name: str
    settings: dict
    balance: float = 0.0
    positions: dict[str, Position] = field(default_factory=dict)
    orders: list[Order] = field(default_factory=list)
    fills: list[dict] = field(default_factory=list)
    closed: list[dict] = field(default_factory=list)  # operazioni chiuse (diario)
    day_start_equity: float = 0.0
    day: int = 0
    marks: dict[str, float] = field(default_factory=dict)
    on_event: Callable[[str, dict], None] | None = None
    clock: Callable[[], int] | None = None  # ora del conto: quella simulata nel replay, altrimenti quella vera

    def _now(self) -> int:
        return self.clock() if self.clock else now_ms()

    def __post_init__(self):
        if not self.balance:
            self.balance = float(self.settings["initial_balance"])
        if not self.day_start_equity:
            self.day_start_equity = self.balance

    # ---------- utilità ----------
    def fee_rate(self, maker: bool) -> float:
        return float(self.settings["maker_fee" if maker else "taker_fee"]) / 100.0

    def unrealized(self, p: Position) -> float:
        mark = self.marks.get(p.inst, p.entry)
        return (mark - p.entry) * p.qty if p.side == "long" else (p.entry - mark) * p.qty

    def used_margin(self) -> float:
        return sum(p.margin for p in self.positions.values())

    def equity(self) -> float:
        return self.balance + sum(self.unrealized(p) for p in self.positions.values())

    def available(self) -> float:
        cross_upnl = sum(self.unrealized(p) for p in self.positions.values() if p.mode == "cross")
        # le perdite non realizzate in cross riducono il disponibile; i guadagni no (prudente)
        return self.balance - self.used_margin() + min(cross_upnl, 0)

    def liq_price(self, p: Position) -> float | None:
        mmr = float(self.settings.get("maint_margin", 0.5)) / 100.0
        if p.mode == "isolated":
            if p.side == "long":
                v = p.entry * (1 - 1 / p.leverage + mmr)
            else:
                v = p.entry * (1 + 1 / p.leverage - mmr)
            return v if v > 0 else None
        # cross: il margine di tutto il conto sostiene la posizione (stima)
        others = sum(self.unrealized(q) for q in self.positions.values() if q is not p)
        buffer = self.balance + others - sum(q.margin for q in self.positions.values() if q is not p and q.mode == "isolated")
        maint = p.entry * p.qty * mmr
        if p.side == "long":
            v = p.entry - (buffer - maint) / p.qty
        else:
            v = p.entry + (buffer - maint) / p.qty
        return v if v > 0 else None

    def _emit(self, kind: str, data: dict):
        if self.on_event:
            self.on_event(kind, data)

    def roll_day(self):
        d = self._now() // 86_400_000
        if d != self.day:
            self.day = d
            self.day_start_equity = self.equity()

    # ---------- ordini ----------
    def place(self, inst: str, side: str, type_: str, qty: float, px: float | None = None,
              trigger: float | None = None, reduce_only: bool = False, sl: float | None = None,
              tp: float | None = None, bid: float | None = None, ask: float | None = None,
              signal_id: int | None = None) -> Order:
        if qty <= 0:
            raise PaperError("Quantità non valida")
        if side not in ("buy", "sell"):
            raise PaperError("Lato non valido")
        if type_ in ("limit", "stop_limit") and not px:
            raise PaperError("Prezzo limite mancante")
        if type_ in ("stop_market", "stop_limit") and not trigger:
            raise PaperError("Prezzo di attivazione mancante")
        o = Order(next(_ids), inst, side, type_, qty, px, trigger, reduce_only, sl, tp, self._now(), signal_id=signal_id)
        if type_ == "market":
            if bid is None or ask is None:
                raise PaperError("Prezzo non disponibile: attendi il primo ticker")
            self._execute(o, ask if side == "buy" else bid, maker=False, reason="mercato")
        else:
            # un limite già eseguibile si comporta da taker
            if type_ == "limit" and bid is not None and ask is not None and (
                    (side == "buy" and px >= ask) or (side == "sell" and px <= bid)):
                self._execute(o, ask if side == "buy" else bid, maker=False, reason="limite")
            else:
                self.orders.append(o)
                self._emit("order", asdict(o))
        return o

    def cancel(self, order_id: int | None = None, inst: str | None = None) -> int:
        before = len(self.orders)
        self.orders = [o for o in self.orders if not ((order_id and o.id == order_id) or (inst and not order_id and o.inst == inst))]
        return before - len(self.orders)

    def modify(self, order_id: int, px: float | None = None, trigger: float | None = None):
        for o in self.orders:
            if o.id == order_id:
                if px is not None:
                    o.px = px
                if trigger is not None:
                    o.trigger = trigger
                return o
        raise PaperError("Ordine non trovato")

    def set_sltp(self, inst: str, sl: float | None = None, tp: float | None = None, clear_sl=False, clear_tp=False):
        p = self.positions.get(inst)
        if not p:
            raise PaperError("Nessuna posizione aperta")
        mark = self.marks.get(inst, p.entry)
        if sl is not None:
            if (p.side == "long" and sl >= mark) or (p.side == "short" and sl <= mark):
                raise PaperError("Lo stop deve stare dal lato della perdita rispetto al prezzo attuale")
            p.sl = sl
        if tp is not None:
            if (p.side == "long" and tp <= mark) or (p.side == "short" and tp >= mark):
                raise PaperError("Il target deve stare dal lato del guadagno rispetto al prezzo attuale")
            p.tp = tp
        if clear_sl:
            p.sl = None
        if clear_tp:
            p.tp = None
        return p

    # ---------- esecuzione ----------
    def _execute(self, o: Order, px: float, maker: bool, reason: str):
        lev = float(self.settings["leverage"])
        mode = self.settings["margin_mode"]
        p = self.positions.get(o.inst)
        fee = o.qty * px * self.fee_rate(maker)
        dir_ = "long" if o.side == "buy" else "short"
        qty = o.qty
        if p and p.side != dir_:
            close_qty = min(qty, p.qty)
            self._close(p, close_qty, px, fee * close_qty / qty, reason)
            qty -= close_qty
            fee = fee * qty / o.qty
            if qty <= 1e-12 or o.reduce_only:
                self._emit("fill", {"inst": o.inst, "side": o.side, "qty": o.qty, "px": px, "reason": reason})
                return
            p = None
        elif o.reduce_only:
            return
        notional = qty * px
        margin = notional / lev
        if margin + fee > self.available() + 1e-9:
            raise PaperError(f"Margine insufficiente: servono {margin + fee:.2f}, disponibili {self.available():.2f}")
        self.balance -= fee
        if p:
            tot = p.qty + qty
            p.entry = (p.entry * p.qty + px * qty) / tot
            p.qty = tot
            p.margin += margin
            p.fees += fee
        else:
            p = Position(o.inst, dir_, qty, px, lev, mode, margin, self._now(), fees=fee, signal_id=o.signal_id)
            self.positions[o.inst] = p
        if o.sl:
            p.sl = o.sl
        if o.tp:
            p.tp = o.tp
        self.fills.append(asdict(Fill(o.inst, o.side, qty, px, fee, self._now(), reason)))
        self.fills = self.fills[-500:]
        self._emit("fill", {"inst": o.inst, "side": o.side, "qty": qty, "px": px, "reason": reason})

    def _close(self, p: Position, qty: float, px: float, fee: float, reason: str):
        pnl = (px - p.entry) * qty if p.side == "long" else (p.entry - px) * qty
        frac = qty / p.qty
        margin_rel = p.margin * frac
        self.balance += pnl - fee
        p.realized += pnl
        open_fees = p.fees * frac
        fund = p.funding * frac
        trade = {"account": self.name, "inst": p.inst, "side": p.side, "entry_px": p.entry, "exit_px": px,
                 "qty": qty, "open_ts": p.open_ts, "close_ts": self._now(), "fees": open_fees + fee,
                 "funding": fund, "pnl": pnl - open_fees - fee - fund, "signal_id": p.signal_id, "reason": reason}
        self.closed.append(trade)
        p.qty -= qty
        p.margin -= margin_rel
        p.fees -= open_fees
        p.funding -= fund
        if p.qty <= 1e-12:
            del self.positions[p.inst]
        # l'evento parte a posizione già ridotta: chi legge l'equity qui (istantanea, dashboard) non deve contare
        # due volte il guadagno, già nel saldo e ancora nel non realizzato
        self._emit("closed", trade)

    def close_position(self, inst: str, frac: float = 1.0, bid: float | None = None, ask: float | None = None,
                       reason: str = "chiusura manuale"):
        p = self.positions.get(inst)
        if not p:
            raise PaperError("Nessuna posizione aperta")
        px = (bid if p.side == "long" else ask) or self.marks.get(inst, p.entry)
        qty = p.qty * frac
        fee = qty * px * self.fee_rate(False)
        self._close(p, qty, px, fee, reason)

    def breakeven(self, inst: str):
        p = self.positions.get(inst)
        if not p:
            raise PaperError("Nessuna posizione aperta")
        p.sl = p.entry
        return p

    # ---------- prezzo ----------
    def on_price(self, inst: str, last: float, bid: float, ask: float):
        self.marks[inst] = last
        # ordini in attesa
        for o in list(self.orders):
            if o.inst != inst:
                continue
            try:
                if o.type in ("stop_market", "stop_limit") and not o.triggered:
                    hit = last >= o.trigger if o.side == "buy" else last <= o.trigger
                    if not hit:
                        continue
                    if o.type == "stop_market":
                        self.orders.remove(o)
                        self._execute(o, ask if o.side == "buy" else bid, False, "stop")
                        continue
                    o.triggered = True
                    self._emit("order", asdict(o))
                if o.type in ("limit", "stop_limit"):
                    if (o.side == "buy" and ask <= o.px) or (o.side == "sell" and bid >= o.px):
                        self.orders.remove(o)
                        self._execute(o, o.px, True, "limite")
            except PaperError as e:
                self.orders.remove(o) if o in self.orders else None
                self._emit("reject", {"inst": inst, "error": str(e), "order": o.id})
        # SL / TP / liquidazione
        p = self.positions.get(inst)
        if not p:
            return
        liq = self.liq_price(p)
        if liq and ((p.side == "long" and last <= liq) or (p.side == "short" and last >= liq)):
            self._close(p, p.qty, liq, 0.0, "liquidazione")
            return
        if p.sl and ((p.side == "long" and last <= p.sl) or (p.side == "short" and last >= p.sl)):
            self.close_position(inst, 1.0, bid, ask, "stop loss")
            return
        if p.tp and ((p.side == "long" and last >= p.tp) or (p.side == "short" and last <= p.tp)):
            # il target vale come prezzo limite: se il prezzo lo salta in un colpo si incassa il target, non di più
            # (lo stop qui sopra invece subisce il salto per intero)
            if p.side == "long":
                bid = min(bid or last, p.tp)
            else:
                ask = max(ask or last, p.tp)
            self.close_position(inst, 1.0, bid, ask, "take profit")

    def walk(self, inst: str, a: float, b: float):
        """Prezzo che scorre da `a` a `b` (replay: dentro una candela il prezzo passa per tutti i valori intermedi).
        Ogni ordine, stop, target o liquidazione incontrato per strada scatta al suo prezzo, non all'estremo della candela."""
        cur = a
        for _ in range(500):
            lv = self._next_level(inst, cur, b)
            if lv is None:
                break
            self.on_price(inst, lv, lv, lv)
            cur = lv
        self.on_price(inst, b, b, b)

    def _next_level(self, inst: str, a: float, b: float) -> float | None:
        """Il primo livello che il prezzo incontra andando da `a` (escluso) a `b` (compreso)."""
        lv = [o.trigger if o.type in ("stop_market", "stop_limit") and not o.triggered else o.px
              for o in self.orders if o.inst == inst]
        p = self.positions.get(inst)
        if p:
            lv += [p.sl, p.tp, self.liq_price(p)]
        hit = [x for x in lv if x and (a < x <= b or b <= x < a)]
        return (min(hit) if b > a else max(hit)) if hit else None

    def apply_funding(self, inst: str, rate: float, ts: int):
        p = self.positions.get(inst)
        if not p or p.last_funding >= ts or p.open_ts >= ts:
            return
        mark = self.marks.get(inst, p.entry)
        pay = p.qty * mark * rate * (1 if p.side == "long" else -1)  # positivo = costo
        p.funding += pay
        p.last_funding = ts
        self.balance -= pay
        self._emit("funding", {"inst": inst, "amount": -pay, "rate": rate})

    # ---------- serializzazione ----------
    def snapshot(self) -> dict:
        pos = []
        for p in self.positions.values():
            d = asdict(p)
            d["mark"] = self.marks.get(p.inst, p.entry)
            d["upnl"] = self.unrealized(p)
            d["liq"] = self.liq_price(p)
            pos.append(d)
        eq = self.equity()
        return {"name": self.name, "balance": self.balance, "equity": eq, "available": self.available(),
                "used_margin": self.used_margin(), "day_pnl": eq - self.day_start_equity,
                "positions": pos, "orders": [asdict(o) for o in self.orders]}

    def dump(self) -> dict:
        return {"balance": self.balance, "positions": [asdict(p) for p in self.positions.values()],
                "orders": [asdict(o) for o in self.orders], "day": self.day, "day_start_equity": self.day_start_equity,
                "marks": self.marks}

    @classmethod
    def load(cls, name: str, settings: dict, d: dict | None) -> "PaperAccount":
        acc = cls(name, settings)
        if d:
            acc.balance = d.get("balance", acc.balance)
            acc.positions = {p["inst"]: Position(**p) for p in d.get("positions", [])}
            acc.orders = [Order(**o) for o in d.get("orders", [])]
            acc.day = d.get("day", 0)
            acc.day_start_equity = d.get("day_start_equity", acc.balance)
            acc.marks = d.get("marks", {})
        return acc


def stats(trades: list[dict], initial: float) -> dict:
    """Statistiche del diario: win rate, profit factor, medie, drawdown massimo, curva del capitale."""
    trades = sorted(trades, key=lambda t: t["close_ts"])
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] <= 0]
    eq, peak, mdd = initial, initial, 0.0
    curve = [{"ts": trades[0]["open_ts"] if trades else now_ms(), "equity": initial}]
    for t in trades:
        eq += t["pnl"]
        peak = max(peak, eq)
        mdd = max(mdd, (peak - eq) / peak if peak > 0 else 0)
        curve.append({"ts": t["close_ts"], "equity": eq})
    gross_w, gross_l = sum(wins), -sum(losses)
    return {
        "count": len(trades),
        "win_rate": len(wins) / len(trades) if trades else None,
        "profit_factor": (gross_w / gross_l) if gross_l > 0 else (None if not wins else float("inf")),
        "avg_win": gross_w / len(wins) if wins else None,
        "avg_loss": -gross_l / len(losses) if losses else None,
        "max_drawdown": mdd,
        "net": sum(t["pnl"] for t in trades),
        "fees": sum(t["fees"] for t in trades),
        "funding": sum(t["funding"] for t in trades),
        "curve": curve,
    }
