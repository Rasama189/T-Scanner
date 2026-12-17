"""Conto OKX reale: stato in tempo reale dal WebSocket privato, ordini via REST firmato.

Risponde agli stessi comandi del paper (place, cancel, modify, set_sltp, position_action) e produce lo stesso snapshot,
così ticket, grafico e pannelli non cambiano. Barriere: conferma obbligatoria, tetto per ordine, sola lettura.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import time
from typing import Callable

from backend.live.okx_map import (account_totals, err_text, order_body, parse_algo, parse_order, parse_position,
                                  merge_positions, position_sltp_body, to_contracts)
from backend.live.okx_map import px as fmt_px
from backend.okx.private import Creds, OkxApiError, PrivateRest, ws_login_args

log = logging.getLogger("okx.account")
_BRIEF = ("instId", "side", "ordType", "sz", "px", "reduceOnly", "closeFraction", "ordId", "algoId", "triggerPx",
          "slTriggerPx", "tpTriggerPx", "newSlTriggerPx", "newTpTriggerPx", "newTriggerPx", "newPx", "mgnMode")


def _brief(body) -> str:
    """Il succo di una richiesta d'ordine per il registro: strumento, lato, quantità, prezzi. Nessuna chiave."""
    rows = body if isinstance(body, list) else [body or {}]
    return "; ".join(" ".join(f"{k}={r[k]}" for k in _BRIEF if r.get(k) not in (None, "")) for r in rows if isinstance(r, dict))

_seq = itertools.count(int(time.time()) % 1_000_000)
READ_ONLY_CODES = ("50120", "50121")
ALGO_KINDS = ("trigger", "conditional", "oco")
# OKX dice che l'ordine non c'è più (eseguito, annullato o mai esistito): l'elenco in memoria è indietro
GONE_CODES = ("51400", "51401", "51402", "51503", "51509", "51527", "51603")
RELOAD_EVERY = 60.0  # secondi: rilettura REST degli ordini in attesa, per gli aggiornamenti persi dal canale


def _now_ms() -> int:
    return int(time.time() * 1000)


def _cl() -> str:
    return f"sc{next(_seq)}"


class OkxAccount:
    def __init__(self, name: str = "okx_real", rest=None, instrument: Callable[[str], dict | None] | None = None,
                 settings: Callable[[], dict] | None = None, cap: Callable[[], float] | None = None,
                 price: Callable[[str], float | None] | None = None, ws_urls: list[str] | None = None):
        self.name = name
        self.rest = rest
        self._instrument = instrument
        self._settings = settings
        self._cap = cap
        self._price = price
        self.ws_urls = ws_urls
        self.on_event: Callable[[str, dict], None] | None = None
        self.on_change: Callable[[], None] | None = None
        self.on_allowed: Callable[[set[str]], None] | None = None  # elenco degli strumenti tradabili aggiornato
        self.positions: dict[str, dict] = {}
        self._parts: dict[str, dict[str, dict]] = {}  # strumento -> righe di posizione di OKX (per posId)
        self.orders: dict[str, dict] = {}
        self.algos: dict[str, dict] = {}
        self.totals = {"ccy": "USDT", "balance": 0.0, "equity": 0.0, "available": 0.0, "used_margin": 0.0}
        self.attached: dict[str, tuple[float | None, float | None]] = {}  # clOrdId -> SL/TP agganciati
        self.last_fill: dict[str, tuple[float, str]] = {}
        self.can_trade = False
        self.synced = False  # True dopo il primo elenco completo delle posizioni arrivato dal canale privato
        self._ws_seen: list | None = None
        self._snap_keys: set[tuple[str, str]] = set()
        self.connected = False
        self.tested = False
        self.error: str | None = None
        self.acct_ok: bool | None = None
        self.pos_mode: str | None = None
        self.allowed: set[str] | None = None  # strumenti che questo conto può tradare (None: elenco non ancora letto)
        self.day = 0
        self.day_start_equity = 0.0
        self._task: asyncio.Task | None = None
        self._reload_task: asyncio.Task | None = None
        self._last_reload = 0.0

    # ---------- dipendenze (predefinite: quelle del programma) ----------
    def inst(self, inst_id: str) -> dict:
        if self._instrument:
            d = self._instrument(inst_id)
        else:
            from backend.okx.market import market
            d = market.spec(inst_id)
        if not d:
            raise ValueError(f"Strumento non disponibile: {inst_id}")
        return d

    def settings(self) -> dict:
        if self._settings:
            return self._settings()
        from backend.config import config
        return config["paper"]

    def cap(self) -> float:
        if self._cap:
            return float(self._cap())
        from backend.config import config
        return float(config["okx"]["max_order_usdt"])

    def price(self, inst_id: str) -> float | None:
        if self._price:
            return self._price(inst_id)
        from backend.okx.market import market
        t = market.tickers.get(inst_id)
        return t["last"] if t else None

    async def ref_price(self, inst_id: str) -> float | None:
        """Prezzo per il tetto: ticker in diretta, altrimenti una lettura REST (strumenti non seguiti)."""
        p = self.price(inst_id)
        if p or self._price:
            return p
        from backend.okx.rest import rest
        try:
            t = await rest.ticker(inst_id)
            return float(t.get("last") or 0) or None
        except Exception:
            return None

    def _changed(self):
        if self.on_change:
            self.on_change()

    def _emit(self, kind: str, data: dict):
        if self.on_event:
            self.on_event(kind, data)

    # ---------- chiamate ----------
    async def _call(self, method: str, path: str, body=None, params=None) -> list:
        if not self.rest:
            raise ValueError("Conto OKX non collegato")
        try:
            if method == "GET":
                return await self.rest.get(path, params)
            res = await self.rest.post(path, body)
            log.info("OKX %s %s: accettato", path, _brief(body))
            return res
        except OkxApiError as e:
            if method != "GET":  # ogni richiesta che tocca ordini resta nel registro, con la risposta di OKX
                log.warning("OKX %s %s: rifiutato (%s: %s)", path, _brief(body), e.code, e.msg)
            if e.code in READ_ONLY_CODES:
                self.can_trade = False
                self._changed()
            raise ValueError(err_text(e.code, e.msg)) from None

    def _need_trade(self):
        if not self.tested:  # primi secondi dopo l'avvio, o chiave non ancora verificata
            raise ValueError("Il conto OKX non è ancora collegato: riprova tra qualche secondo")
        if not self.can_trade:
            raise ValueError("Chiave in sola lettura: abilita il permesso Trade su OKX")

    # ---------- stato ----------
    async def test(self) -> dict:
        try:
            cfg = (await self._call("GET", "/api/v5/account/config"))[0]
        except (ValueError, IndexError) as e:
            self.error = str(e) or "Risposta vuota da OKX"
            self.tested = False
            self._changed()
            return self.status()
        self.tested = True
        self.error = None
        self.can_trade = "trade" in str(cfg.get("perm", "")).split(",")
        self.acct_ok = str(cfg.get("acctLv")) != "1"
        self.pos_mode = cfg.get("posMode")
        if not self.acct_ok:
            self.error = "Il conto OKX è in modalità spot: per i perpetual serve almeno la modalità a margine"
        elif self.pos_mode != "net_mode":
            self.error = "Il conto OKX è in modalità long/short: passa alla modalità net"
        self._changed()
        return self.status()

    def status(self) -> dict:
        return {"set": self.rest is not None, "connected": self.connected, "tested": self.tested,
                "can_trade": self.can_trade, "error": self.error, "acct_ok": self.acct_ok, "pos_mode": self.pos_mode,
                "tradable": sorted(self.allowed) if self.allowed is not None else None}

    async def load_allowed(self):
        """Elenco degli strumenti che OKX consente a questo conto (EEA: meno perpetual, più X-Perp)."""
        from backend.okx.rest import is_tradable
        got: set[str] = set()
        for kind in ("SWAP", "FUTURES"):
            rows = await self._call("GET", "/api/v5/account/instruments", params={"instType": kind})
            got |= {d["instId"] for d in rows if is_tradable({**d, "instType": d.get("instType") or kind})}
        self.allowed = got
        self._changed()
        if got and self.on_allowed:  # un elenco vuoto (errore di OKX) non deve svuotare lo scanner
            self.on_allowed(set(got))

    async def _read_orders(self) -> tuple[list, list]:
        ords = await self._call("GET", "/api/v5/trade/orders-pending")
        algos = []
        for k in ALGO_KINDS:
            algos += await self._call("GET", "/api/v5/trade/orders-algo-pending", params={"ordType": k})
        return ords, algos

    def _load_orders(self, ords: list, algos: list):
        self.orders = {}
        for o in ords:
            self._set_order(o)
        self.algos = {}
        for a in algos:
            self._set_algo(a)
        self._last_reload = time.monotonic()

    async def reload_orders(self):
        """Solo gli ordini in attesa, riletti da OKX: toglie quelli di cui il canale privato non ha mandato la fine
        (per esempio lo stop agganciato che OKX annulla quando la posizione si chiude). Le posizioni non si toccano."""
        ords, algos = await self._read_orders()
        self._load_orders(ords, algos)
        self._changed()

    def _reload_soon(self):
        """Rilettura degli ordini in sottofondo, senza fermare la lettura del canale. Una alla volta."""
        if self._reload_task and not self._reload_task.done():
            return
        self._last_reload = time.monotonic()

        async def go():
            try:
                await self.reload_orders()
            except Exception as e:
                log.warning("rilettura ordini OKX: %s", e)
        try:
            self._reload_task = asyncio.get_running_loop().create_task(go())
        except RuntimeError:
            pass

    async def resync(self):
        bal = await self._call("GET", "/api/v5/account/balance")
        poss = await self._call("GET", "/api/v5/account/positions")
        ords, algos = await self._read_orders()
        if bal:
            self.totals = account_totals(bal[0])
        self.positions, self._parts = {}, {}
        # righe così come arrivano da OKX: servono a capire i casi in cui lo scanner ne mostra meno di OKX
        log.info("posizioni OKX: %s", [(p.get("instId"), p.get("mgnMode"), p.get("posSide"), p.get("pos"), p.get("lever"),
                                       p.get("avgPx"), p.get("posId")) for p in poss if float(p.get("pos") or 0)])
        for p in poss:
            self._set_position(p)
        self._load_orders(ords, algos)
        self._changed()

    def _set_position(self, p: dict) -> dict | None:
        """Aggiorna una riga di posizione di OKX. Sullo stesso strumento possono essercene più d'una (posId diversi):
        in self.positions finisce la loro somma. Restituisce la posizione appena sparita, se lo strumento è rimasto vuoto."""
        inst_id = p["instId"]
        parts = self._parts.setdefault(inst_id, {})
        key = str(p.get("posId") or inst_id)
        try:
            if float(p.get("pos") or 0) == 0:
                parts.pop(key, None)
            else:
                parts[key] = parse_position(p, self.inst(inst_id))
        except ValueError:
            log.info("posizione su strumento non seguito: %s", inst_id)
            return None
        merged = merge_positions(list(parts.values()))
        if merged:
            self.positions[inst_id] = merged
            return None
        self._parts.pop(inst_id, None)
        return self.positions.pop(inst_id, None)

    def _set_order(self, o: dict):
        try:
            self.orders["o:" + o["ordId"]] = parse_order(o, self.inst(o["instId"]))
        except ValueError:
            pass

    def _set_algo(self, a: dict):
        try:
            self.algos["a:" + a["algoId"]] = parse_algo(a, self.inst(a["instId"]))
        except ValueError:
            pass

    def _is_pos_sltp(self, a: dict) -> bool:
        """SL/TP della posizione: quello creato per l'intera posizione, oppure quello agganciato a un ordine che la
        copre tutta. OKX conta anche il secondo come SL/TP di posizione e ne rifiuta un altro (errore 51088)."""
        if a["position_sltp"]:
            return True
        p = self.positions.get(a["inst"])
        return bool(p and a["kind"] in ("conditional", "oco") and a["reduce_only"] and a["qty"] > 0
                    and a["side"] == ("sell" if p["side"] == "long" else "buy") and a["qty"] >= p["qty"] * 0.999)

    def pos_sltp(self, inst_id: str) -> list[dict]:
        own = [a for a in self.algos.values() if a["inst"] == inst_id and self._is_pos_sltp(a)]
        return sorted(own, key=lambda a: not a["position_sltp"])  # prima quello nato per l'intera posizione

    def snapshot(self) -> dict:
        eq = self.totals["equity"]
        d = _now_ms() // 86_400_000
        if d != self.day and eq:
            self.day, self.day_start_equity = d, eq
        pos = []
        for p in self.positions.values():
            q = dict(p)
            for a in self.pos_sltp(p["inst"]):
                q["sl"] = q["sl"] or a["sl"]
                q["tp"] = q["tp"] or a["tp"]
            pos.append(q)
        orders = list(self.orders.values()) + [a for a in self.algos.values() if not self._is_pos_sltp(a)]
        orders.sort(key=lambda o: o["ts"])
        return {"name": self.name, **self.totals, "day_pnl": eq - self.day_start_equity if self.day_start_equity else 0.0,
                "positions": pos, "orders": orders, "can_trade": self.can_trade, "real": True}

    # ---------- ordini ----------
    def _opens(self, inst_id: str, side: str, qty: float, reduce_only: bool) -> bool:
        if reduce_only:
            return False
        p = self.positions.get(inst_id)
        dir_ = "long" if side == "buy" else "short"
        return not (p and p["side"] != dir_ and qty <= p["qty"] * (1 + 1e-9))

    async def _sync_leverage(self, inst_id: str):
        """Prima di ogni ordine che apre: leva e margine delle Impostazioni (mai una cache che l'app OKX può smentire)."""
        s = self.settings()
        await self._call("POST", "/api/v5/account/set-leverage",
                         {"instId": inst_id, "lever": str(int(s["leverage"])), "mgnMode": s["margin_mode"]})

    async def place(self, inst: str, side: str, type: str, qty: float, px: float | None = None,
                    trigger: float | None = None, reduce_only: bool = False, sl: float | None = None,
                    tp: float | None = None, confirmed: bool = False) -> dict:
        if not confirmed:
            raise ValueError("Conferma richiesta per un ordine sul conto reale")
        self._need_trade()
        ins = self.inst(inst)
        if self.allowed is not None and inst not in self.allowed:
            raise ValueError(f"{ins.get('label') or inst} non è tradabile con il tuo conto OKX")
        qty = float(qty)
        if qty <= 0:
            raise ValueError("Quantità non valida")
        p = self.positions.get(inst)
        opens = self._opens(inst, side, qty, reduce_only)
        td_mode = self.settings()["margin_mode"]
        if not opens:
            # chiude o riduce: solo riduzione, nella modalità della posizione (mai una nuova posizione senza tetto)
            reduce_only = True
            if p:
                td_mode = p["mode"]
        elif p and p["mode"] != td_mode:
            raise ValueError(f"Su {inst} c'è già una posizione in margine {'cross' if p['mode'] == 'cross' else 'isolato'}: "
                             "imposta la stessa modalità margine nelle Impostazioni o chiudi prima la posizione")
        if opens:
            ref = px or trigger or await self.ref_price(inst)
            if not ref:
                raise ValueError("Prezzo non disponibile: attendi il primo ticker")
            cap = self.cap()
            if qty * ref > cap + 1e-9:
                raise ValueError(f"Ordine di {qty * ref:.2f} USDT oltre il tetto di {cap:.2f} USDT (Impostazioni)")
            await self._sync_leverage(inst)
        cl = _cl()
        path, body = order_body(ins, side, type, qty, px, reduce_only, sl, tp, td_mode, cl,
                                trigger=trigger)
        res = await self._call("POST", path, body)
        if sl or tp:
            self.attached[cl] = (sl, tp)
        r = res[0] if res else {}
        return {"order": ("a:" + r["algoId"]) if path.endswith("order-algo") and r.get("algoId") else
                ("o:" + r["ordId"]) if r.get("ordId") else cl}

    async def cancel(self, order_id: str | None = None, inst: str | None = None) -> int:
        self._need_trade()
        if order_id:
            o = self.orders.get(order_id) or self.algos.get(order_id)
            if not o:
                raise ValueError("Ordine non trovato")
            try:
                if order_id.startswith("o:"):
                    await self._call("POST", "/api/v5/trade/cancel-order", {"instId": o["inst"], "ordId": order_id[2:]})
                else:
                    await self._call("POST", "/api/v5/trade/cancel-algos", [{"instId": o["inst"], "algoId": order_id[2:]}])
            except ValueError as e:
                if not await self._gone(e, order_id):
                    raise
                log.info("ordine %s già chiuso su OKX: tolto dall'elenco", order_id)
            return 1
        if not inst:
            return 0
        ords = [{"instId": inst, "ordId": k[2:]} for k, o in self.orders.items() if o["inst"] == inst]
        algos = [{"instId": inst, "algoId": k[2:]} for k, a in self.algos.items()
                 if a["inst"] == inst and not self._is_pos_sltp(a)]
        for i in range(0, len(ords), 20):
            await self._call("POST", "/api/v5/trade/cancel-batch-orders", ords[i:i + 20])
        for i in range(0, len(algos), 10):
            await self._call("POST", "/api/v5/trade/cancel-algos", algos[i:i + 10])
        return len(ords) + len(algos)

    async def _gone(self, e: ValueError, order_id: str) -> bool:
        """Errore di OKX "ordine inesistente": rilegge gli ordini. True se l'ordine davvero non c'è più."""
        if not any(f"OKX {c}" in str(e) for c in GONE_CODES):
            return False
        try:
            await self.reload_orders()
        except ValueError:
            return False
        return order_id not in self.orders and order_id not in self.algos

    async def modify(self, order_id: str, px: float | None = None, trigger: float | None = None):
        self._need_trade()
        try:
            await self._modify(order_id, px, trigger)
        except ValueError as e:
            if await self._gone(e, order_id):
                raise ValueError("Quell'ordine non è più attivo su OKX (eseguito o annullato): tolto dall'elenco") from None
            raise

    async def _modify(self, order_id: str, px: float | None, trigger: float | None):
        new_px = px
        if order_id.startswith("o:"):
            o = self.orders.get(order_id)
            if not o or new_px is None:
                raise ValueError("Ordine non trovato")
            ins = self.inst(o["inst"])
            await self._call("POST", "/api/v5/trade/amend-order",
                             {"instId": o["inst"], "ordId": order_id[2:], "newPx": fmt_px(new_px, ins)})
            return
        a = self.algos.get(order_id)
        if not a:
            raise ValueError("Ordine non trovato")
        ins = self.inst(a["inst"])
        fmt = fmt_px
        body = {"instId": a["inst"], "algoId": order_id[2:]}
        if a["kind"] == "trigger":
            if trigger is not None:
                body["newTriggerPx"] = fmt(trigger, ins)
            if new_px is not None:
                body["newOrdPx"] = fmt(new_px, ins)
        else:  # SL/TP parziale: si sposta il suo prezzo di attivazione
            val = trigger if trigger is not None else new_px
            body["newTpTriggerPx" if a["tp"] and not a["sl"] else "newSlTriggerPx"] = fmt(val, ins)
        await self._call("POST", "/api/v5/trade/amend-algos", body)

    async def _replace_position_sltp(self, inst_id: str, sl: float | None, tp: float | None,
                                     also_cancel: list[str] | None = None):
        """Sostituisce lo SL/TP di posizione: amend se possibile, altrimenti prima il nuovo e solo dopo i vecchi."""
        p = self.positions.get(inst_id)
        if not p:
            raise ValueError("Nessuna posizione aperta")
        ins = self.inst(inst_id)
        old = self.pos_sltp(inst_id)
        extra = [k for k in (also_cancel or [])]
        if not sl and not tp:
            ids = [a["id"] for a in old] + extra
            if ids:
                await self._call("POST", "/api/v5/trade/cancel-algos", [{"instId": inst_id, "algoId": i[2:]} for i in ids])
            return
        if old:
            # OKX ammette un solo SL/TP di posizione intera: si modifica quello (aggiunge/toglie una gamba, "0" = via)
            o = old[0]
            body = {"instId": inst_id, "algoId": o["id"][2:]}
            for leg, new, cur in (("Sl", sl, o["sl"]), ("Tp", tp, o["tp"])):
                if new and new != cur:
                    body[f"new{leg}TriggerPx"] = fmt_px(new, ins)
                    body[f"new{leg}OrdPx"] = "-1"
                elif not new and cur:
                    body[f"new{leg}TriggerPx"] = "0"
            if len(body) > 2:
                await self._call("POST", "/api/v5/trade/amend-algos", body)
            ids = [a["id"] for a in old[1:]] + extra
        else:
            try:
                await self._call("POST", "/api/v5/trade/order-algo",
                                 position_sltp_body(ins, p["mode"], p["side"], sl, tp, _cl()))
            except ValueError as e:
                if "51023" in str(e) and p.get("parts"):  # "Position doesn't exist": OKX non vede una posizione unica
                    raise ValueError(f"OKX non accetta uno stop o un target unico qui: su questo strumento hai "
                                     f"{len(p['parts'])} posizioni separate. Mettilo su ciascuna dalla sua riga su OKX "
                                     f"(OKX 51023)") from None
                raise
            ids = extra
        if ids:
            await self._call("POST", "/api/v5/trade/cancel-algos", [{"instId": inst_id, "algoId": i[2:]} for i in ids])

    def _current_sltp(self, inst_id: str) -> tuple[float | None, float | None]:
        sl = tp = None
        for a in self.pos_sltp(inst_id):
            sl = sl or a["sl"]
            tp = tp or a["tp"]
        return sl, tp

    async def set_sltp(self, inst: str, sl: float | None = None, tp: float | None = None, clear_sl: bool = False,
                       clear_tp: bool = False):
        self._need_trade()
        p = self.positions.get(inst)
        if not p:
            raise ValueError("Nessuna posizione aperta")
        mark = self.price(inst) or p["mark"]
        if sl is not None and ((p["side"] == "long" and sl >= mark) or (p["side"] == "short" and sl <= mark)):
            raise ValueError("Lo stop deve stare dal lato della perdita rispetto al prezzo attuale")
        if tp is not None and ((p["side"] == "long" and tp <= mark) or (p["side"] == "short" and tp >= mark)):
            raise ValueError("Il target deve stare dal lato del guadagno rispetto al prezzo attuale")
        cur_sl, cur_tp = self._current_sltp(inst)
        new_sl = None if clear_sl else (sl if sl is not None else cur_sl)
        new_tp = None if clear_tp else (tp if tp is not None else cur_tp)
        await self._replace_position_sltp(inst, new_sl, new_tp)

    async def position_action(self, inst: str, action: str, pos_id: str = ""):
        self._need_trade()
        if action == "cancel_orders":
            await self.cancel(inst=inst)
            return
        p = self.positions.get(inst)
        if not p:
            raise ValueError("Nessuna posizione aperta")
        if action == "breakeven":
            _, tp = self._current_sltp(inst)
            await self._replace_position_sltp(inst, p["entry"], tp)
        elif action == "half":
            ins = self.inst(inst)
            sz = to_contracts(p["qty"] / 2, ins)
            await self._call("POST", "/api/v5/trade/order",
                             {"instId": inst, "tdMode": p["mode"], "side": "sell" if p["side"] == "long" else "buy",
                              "ordType": "market", "sz": sz, "reduceOnly": True, "clOrdId": _cl()})
        elif action == "close_part":
            # Una sola delle posizioni separate: si chiude a mercato una quantità pari alla sua. A quale delle
            # posizioni attribuire un ordine di chiusura lo decide OKX con le sue regole (non si indica nell'ordine).
            part = next((x for x in p["parts"] if x["pos_id"] == pos_id and x["side"] == p["side"]), None)
            if not part:
                raise ValueError("Quella posizione non c'è più: riprova")
            await self._call("POST", "/api/v5/trade/order",
                             {"instId": inst, "tdMode": p["mode"], "side": "sell" if p["side"] == "long" else "buy",
                              "ordType": "market", "sz": to_contracts(part["qty"], self.inst(inst)), "reduceOnly": True,
                              "clOrdId": _cl()})
        elif action == "close":
            await self._call("POST", "/api/v5/trade/close-position", {"instId": inst, "mgnMode": p["mode"]})
        else:
            raise ValueError("Azione sconosciuta")

    async def set_position_mode_net(self):
        if self.positions or self.orders or self.algos:
            raise ValueError("Chiudi posizioni e ordini prima di cambiare modalità")
        await self._call("POST", "/api/v5/account/set-position-mode", {"posMode": "net_mode"})
        return await self.test()

    # ---------- messaggi in tempo reale ----------
    async def on_order_msg(self, o: dict):
        key = "o:" + o["ordId"]
        state = o.get("state")
        if state in ("live", "partially_filled"):
            self._set_order(o)
        else:
            self.orders.pop(key, None)
        fill_sz = float(o.get("fillSz") or 0)
        if fill_sz > 0 and state in ("filled", "partially_filled"):
            fpx = float(o.get("fillPx") or o.get("avgPx") or 0)
            reason = self._fill_reason(o, fpx)
            self.last_fill[o["instId"]] = (fpx, reason)
            try:
                qty = fill_sz * float(self.inst(o["instId"])["ctVal"])
            except ValueError:
                qty = fill_sz
            self._emit("fill", {"inst": o["instId"], "side": o.get("side"), "qty": qty, "px": fpx, "reason": reason})
        cl = o.get("clOrdId") or o.get("algoClOrdId") or ""
        if state == "filled" and cl in self.attached:
            sl, tp = self.attached.pop(cl)
            await self._promote(o["instId"], sl, tp, cl + "a")
        self._changed()

    def _fill_reason(self, o: dict, fpx: float) -> str:
        cat = o.get("category") or ""
        if "liquidation" in cat:
            return "liquidazione"
        a = self.algos.get("a:" + (o.get("algoId") or ""))
        if a and (a["sl"] or a["tp"]):
            if a["sl"] and a["tp"]:
                return "stop loss" if abs(fpx - a["sl"]) < abs(fpx - a["tp"]) else "take profit"
            return "stop loss" if a["sl"] else "take profit"
        return "mercato" if o.get("ordType") == "market" else "limite"

    async def _promote(self, inst_id: str, sl, tp, attached_cl: str):
        """Dopo l'esecuzione: SL/TP di posizione con i prezzi dell'ordine, poi via quelli agganciati (mai scoperti).
        Se quello agganciato copre già tutta la posizione è lui lo SL/TP di posizione: resta com'è.
        Con un secondo ordine nella stessa direzione si tolgono anche gli agganciati degli ordini precedenti: ora
        coprono solo una parte, e resta una posizione sola (prezzo medio) con un solo stop e un solo target."""
        try:
            await self.resync()
            if inst_id not in self.positions:
                return
            cur_sl, cur_tp = self._current_sltp(inst_id)
            extra = [k for k, a in self.algos.items() if a["inst"] == inst_id and not self._is_pos_sltp(a)
                     and (a.get("cl_id") == attached_cl or self._attached_to_order(a))]
            await self._replace_position_sltp(inst_id, sl or cur_sl, tp or cur_tp, also_cancel=extra)
        except ValueError as e:
            self._emit("reject", {"inst": inst_id, "error": f"SL/TP di posizione non aggiornato: {e}"})
        finally:
            self._reload_soon()  # il canale non sempre manda il nuovo SL/TP e la cancellazione dei vecchi

    def _attached_to_order(self, a: dict) -> bool:
        """SL/TP che lo scanner ha agganciato a un suo ordine d'apertura (clOrdId dell'ordine + "a"), che chiude la
        posizione. Non quelli parziali messi a mano."""
        p = self.positions.get(a["inst"])
        cl = a.get("cl_id") or ""
        return bool(p and a["scanner"] and cl.endswith("a") and a["reduce_only"] and a["kind"] in ("conditional", "oco")
                    and a["side"] == ("sell" if p["side"] == "long" else "buy"))

    async def on_algo_msg(self, a: dict):
        if a.get("state") == "live":
            self._set_algo(a)
        else:
            self.algos.pop("a:" + a["algoId"], None)
        self._changed()

    async def on_positions_msg(self, rows: list[dict], event_type: str | None = None, cur_page=None, last_page=None):
        """Righe di posizione dal canale privato. Gli "snapshot" (ogni pochi secondi, anche su più pagine) sono
        l'elenco completo: fanno fede loro, perché la lettura REST non riporta le posizioni separate ("Split
        Position"). Ciò che manca da uno snapshot completo è chiuso; da lì le posizioni in memoria sono affidabili."""
        if event_type == "snapshot":
            seen = sorted((p.get("instId"), p.get("mgnMode"), p.get("pos"), p.get("lever"), p.get("avgPx"), p.get("posId"))
                          for p in rows)
            if seen != self._ws_seen:  # solo quando cambia: il canale ripete le stesse righe ogni pochi secondi
                self._ws_seen = seen
                log.info("posizioni OKX dal canale: %s", seen)
            if str(cur_page or "1") == "1":
                self._snap_keys = set()
            self._snap_keys |= {(p["instId"], str(p.get("posId") or p["instId"])) for p in rows}
        for p in rows:
            self._position_gone(p, self._set_position(p))
        if event_type == "snapshot" and str(last_page).lower() != "false":
            for inst_id, parts in list(self._parts.items()):
                for key in [k for k in parts if (inst_id, k) not in self._snap_keys]:
                    row = {"instId": inst_id, "posId": "" if key == inst_id else key, "pos": "0"}
                    self._position_gone(row, self._set_position(row))
            self.synced = True
        self._changed()

    def _position_gone(self, p: dict, gone: dict | None):
        if not gone:
            return
        self._reload_soon()  # OKX annulla gli SL/TP legati alla posizione, ma il canale non sempre lo dice
        exit_px, reason = self.last_fill.get(p["instId"], (float(p.get("markPx") or gone["mark"]), "chiusura"))
        pnl = float(p.get("realizedPnl") or 0) if p.get("realizedPnl") not in (None, "") else gone["upnl"]
        self._emit("closed", {"account": self.name, "inst": p["instId"], "side": gone["side"],
                              "entry_px": gone["entry"], "exit_px": exit_px, "qty": gone["qty"],
                              "pnl": pnl, "reason": reason, "close_ts": _now_ms()})

    def on_account_msg(self, rows: list[dict]):
        if rows:
            self.totals = account_totals(rows[0])
            self._changed()

    # ---------- collegamento ----------
    async def connect(self, creds: Creds):
        await self.disconnect()
        self.rest = PrivateRest(creds)
        st = await self.test()
        if not self.tested:
            return st
        try:
            await self.resync()
        except ValueError as e:
            self.error = str(e)
        try:
            await self.load_allowed()
        except ValueError as e:
            log.warning("elenco strumenti del conto: %s", e)
        from backend.supervise import keep
        self._task = keep(self._ws_loop(creds))
        return self.status()

    async def disconnect(self):
        if self._task:
            self._task.cancel()
            self._task = None
        if self._reload_task:
            self._reload_task.cancel()
            self._reload_task = None
        if self.rest and hasattr(self.rest, "close"):
            await self.rest.close()
        self.rest = None
        self.connected = self.tested = self.can_trade = self.synced = False
        self.positions, self.orders, self.algos, self._parts = {}, {}, {}, {}
        self.allowed = None
        self.error = None
        self._changed()

    async def _ws_loop(self, creds: Creds):
        import websockets

        from backend.config import OKX_WS_PRIVATE
        urls = self.ws_urls or OKX_WS_PRIVATE
        backoff, i = 1.0, 0
        while True:
            url = urls[i % len(urls)]
            try:
                # happy eyeballs: su questo PC IPv6 verso OKX non risponde e senza si aspettano ~16 s per connessione
                async with websockets.connect(url, ping_interval=None, open_timeout=20,
                                              happy_eyeballs_delay=0.25) as ws:
                    await ws.send(json.dumps({"op": "login", "args": [ws_login_args(creds)]}))
                    ok = await self._await_login(ws)
                    if not ok:
                        i += 1
                        raise ConnectionError("login rifiutato")
                    await ws.send(json.dumps({"op": "subscribe", "args": [
                        {"channel": "account"},
                        {"channel": "positions", "instType": "ANY"},
                        {"channel": "orders", "instType": "ANY"},
                        {"channel": "orders-algo", "instType": "ANY"}]}))
                    self.synced = False
                    await self.resync()
                    self.connected, backoff = True, 1.0
                    self._changed()
                    await self._read(ws)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("canale privato OKX (%s): %s", url, type(e).__name__)
                if not self.connected:
                    i += 1  # host successivo, se ce n'è più d'uno
            self.synced = False  # canale caduto: fino al prossimo elenco completo le posizioni non fanno fede
            if self.connected:
                self.connected = False
                self._changed()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)

    async def _await_login(self, ws) -> bool:
        while True:
            m = json.loads(await asyncio.wait_for(ws.recv(), 15))
            if m.get("event") == "login":
                return str(m.get("code")) == "0"
            if m.get("event") == "error":
                self.error = err_text(m.get("code", ""), m.get("msg", ""))
                return False

    async def _read(self, ws):
        while True:
            try:
                raw = await asyncio.wait_for(ws.recv(), 25)
            except asyncio.TimeoutError:
                await ws.send("ping")
                raw = await asyncio.wait_for(ws.recv(), 10)
            if time.monotonic() - self._last_reload > RELOAD_EVERY:
                self._reload_soon()
            if raw == "pong":
                continue
            m = json.loads(raw)
            ch = (m.get("arg") or {}).get("channel")
            data = m.get("data") or []
            try:
                if ch == "account":
                    self.on_account_msg(data)
                elif ch == "positions":
                    await self.on_positions_msg(data, m.get("eventType"), m.get("curPage"), m.get("lastPage"))
                elif ch == "orders":
                    for o in data:
                        await self.on_order_msg(o)
                elif ch == "orders-algo":
                    for a in data:
                        await self.on_algo_msg(a)
            except Exception:
                log.exception("messaggio OKX %s non gestito", ch)


okx_real = OkxAccount()
