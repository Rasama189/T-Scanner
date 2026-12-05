"""Dati di mercato OKX: universo strumenti, candele 3m live per tutti, ticker/trade/book per gli strumenti seguiti."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable

from backend.config import OKX_WS_BUSINESS, OKX_WS_PUBLIC, config
from backend.okx.rest import rest
from backend.okx.ws import OkxSocket
from backend.supervise import keep

log = logging.getLogger("market")

CANDLE_BATCH = 120  # strumenti per connessione business


class Market:
    def __init__(self):
        self.instruments: dict[str, dict] = {}  # universo dello scanner (perpetual USDT/USDC)
        self.extra: dict[str, dict] = {}  # altri derivati lineari, fuori dallo scanner (posizioni e preferiti vecchi)
        self.allowed: set[str] | None = None  # strumenti tradabili dal conto OKX reale (None: nessun elenco)
        self.live: dict[str, dict[int, dict]] = {}  # inst -> ts -> candela (ultime 3)
        self.tickers: dict[str, dict] = {}  # inst -> {bid, ask, last, ts}
        self.vol24h: dict[str, float] = {}  # inst -> volume 24h in valuta di quotazione
        self.funding: dict[str, dict] = {}
        self.oi: dict[str, dict] = {}
        self.business: list[OkxSocket] = []
        self.public: OkxSocket | None = None
        self.state: dict[str, bool] = {}
        self.listeners_ticker: list[Callable[[str, dict], None]] = []
        self.listeners_trades: list[Callable[[str, list], None]] = []
        self.listeners_book: list[Callable[[str, dict], None]] = []
        self.listeners_liq: list[Callable[[str, list], None]] = []
        self.listeners_state: list[Callable[[bool], None]] = []
        self.focus: str | None = None
        self.chart_sub: tuple[str, str, str] | None = None  # (strumento, canale OKX, timeframe del grafico) in diretta
        self.ticker_needs: dict[str, set[str]] = {}  # inst -> motivi (focus, paper, tracked)
        self.books: dict[str, dict] = {}  # inst -> {"bids": {px: sz}, "asks": {px: sz}, "ts"}
        self.trade_watch: set[str] = set()  # coppie di cui registrare sempre i trade (preferiti, posizioni)
        self.of_focus: str | None = None  # da dove arriva l'order flow dello strumento nel grafico (vedi of_source)

    # ---------- stato connessione ----------
    @property
    def connected(self) -> bool:
        return bool(self.state) and all(self.state.values())

    def _on_state(self, name: str, ok: bool):
        before = self.connected
        self.state[name] = ok
        if before != self.connected:
            for fn in self.listeners_state:
                fn(self.connected)

    # ---------- universo ----------
    async def load_instruments(self) -> tuple[list[str], list[str]]:
        """Universo dello scanner: gli strumenti che il conto OKX può tradare davvero (se l'elenco è noto),
        altrimenti i perpetual nelle valute scelte. Gli altri derivati restano in extra, solo per consultazione."""
        specs = await rest.tradable()
        excl = set(config["excluded_instruments"])
        if self.allowed is not None:
            scan = {d["instId"]: d for d in specs if d["instId"] in self.allowed}
        else:
            scan = {d["instId"]: d for d in specs
                    if d["instType"] == "SWAP" and d["quote"] in config["quote_ccys"]}
        new = {k: d for k, d in scan.items() if k not in excl}
        added = [k for k in new if k not in self.instruments]
        removed = [k for k in self.instruments if k not in new]
        self.instruments = new
        self.extra = {d["instId"]: d for d in specs if d["instId"] not in new}
        return added, removed

    def spec(self, inst: str) -> dict | None:
        return self.instruments.get(inst) or self.extra.get(inst)

    def of_source(self, inst: str | None) -> str | None:
        """Strumento da cui prendere l'order flow (trade, big trade, footprint, liquidazioni, open interest).
        Gli X-Perp e i future in USD hanno pochi scambi e OKX non ne dà le liquidazioni: si usa il perpetual USDT della
        stessa moneta, che ha lo storico registrato, con i prezzi riportati in scala (of_ratio)."""
        sp = self.spec(inst) if inst else None
        if not sp or sp.get("instType") == "SWAP":
            return inst
        src = f"{sp.get('base')}-USDT-SWAP"
        return src if self.spec(src) else inst

    def of_ratio(self, inst: str | None) -> float:
        """Prezzo dello strumento / prezzo della sorgente dell'order flow (1 se coincidono o se manca un prezzo)."""
        src = self.of_source(inst)
        if not inst or src == inst:
            return 1.0
        a = (self.tickers.get(inst) or {}).get("last")
        b = (self.tickers.get(src) or {}).get("last")
        r = a / b if a and b else 1.0
        return r if 0.9 < r < 1.1 else 1.0

    def all_specs(self) -> list[dict]:
        return [{**d, "scan": True} for d in self.instruments.values()] + [{**d, "scan": False} for d in self.extra.values()]

    async def refresh_vol24h(self):
        try:
            for t in await rest.tickers():
                inst = t.get("instId")
                if inst in self.instruments:
                    last = float(t.get("last") or 0)
                    self.vol24h[inst] = float(t.get("volCcy24h") or 0) * last
                    if inst not in self.tickers:
                        self.tickers[inst] = {"last": last, "bid": float(t.get("bidPx") or last),
                                              "ask": float(t.get("askPx") or last), "ts": int(t.get("ts") or 0),
                                              "open24h": float(t.get("sodUtc0") or 0)}
        except Exception as e:
            log.warning("tickers REST: %s", e)

    # ---------- candele live ----------
    async def start_candles(self, insts: list[str]):
        for i in range(0, len(insts), CANDLE_BATCH):
            chunk = insts[i:i + CANDLE_BATCH]
            placed = False
            for sock in self.business:
                if len(sock.subs) + len(chunk) <= CANDLE_BATCH:
                    await sock.subscribe([{"channel": "candle3m", "instId": x} for x in chunk])
                    placed = True
                    break
            if not placed:
                sock = OkxSocket(OKX_WS_BUSINESS, f"business-{len(self.business)}", self._on_business, self._on_state)
                sock.subs = [{"channel": "candle3m", "instId": x} for x in chunk]
                self.business.append(sock)
                self.state[sock.name] = False
                sock.start()
                await asyncio.sleep(0.4)

    async def stop_candles(self, insts: list[str]):
        args = [{"channel": "candle3m", "instId": x} for x in insts]
        for sock in self.business:
            await sock.unsubscribe(args)

    async def set_chart_bar(self, inst: str, bar: str, okx_bar: str):
        """Candele in diretta del timeframe aperto nel grafico (oltre al 3m che arriva già per tutti gli strumenti)."""
        want = None if bar == "3m" else (inst, f"candle{okx_bar}", bar)
        if want == self.chart_sub or not self.business:
            self.chart_sub = want if self.business else self.chart_sub
            return
        if self.chart_sub:
            await self.business[0].unsubscribe([{"channel": self.chart_sub[1], "instId": self.chart_sub[0]}])
        self.chart_sub = want
        if want:
            await self.business[0].subscribe([{"channel": want[1], "instId": inst}])

    def _on_business(self, msg: dict):
        arg = msg.get("arg", {})
        if arg.get("channel") != "candle3m":
            cs = self.chart_sub
            if cs and arg.get("channel") == cs[1] and arg.get("instId") == cs[0] and msg.get("data"):
                from backend.hub import hub
                r = max(msg["data"], key=lambda x: int(x[0]))
                hub.push("candle", {"inst": cs[0], "bar": cs[2], "candle": {
                    "ts": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]),
                    "vol": float(r[5]), "volCcy": float(r[6]), "confirm": r[8] == "1"}})
            return
        inst = arg.get("instId")
        book = self.live.setdefault(inst, {})
        for r in msg.get("data", []):
            ts = int(r[0])
            book[ts] = {"ts": ts, "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]),
                        "vol": float(r[5]), "volCcy": float(r[6]), "confirm": r[8] == "1"}
        if len(book) > 3:
            for k in sorted(book)[:-3]:
                del book[k]
        if inst == self.focus:
            from backend.hub import hub
            last = book[max(book)]
            hub.push("candle", {"inst": inst, "bar": "3m", "candle": last})

    # ---------- canali pubblici ----------
    def start_public(self):
        self.public = OkxSocket(OKX_WS_PUBLIC, "public", self._on_public, self._on_state)
        # liquidazioni forzate di tutti i perpetual: un solo canale, dati gratuiti e in tempo reale
        self.public.subs.append({"channel": "liquidation-orders", "instType": "SWAP"})
        self.state["public"] = False
        self.public.start()

    async def need_ticker(self, inst: str, reason: str, on: bool = True):
        reasons = self.ticker_needs.setdefault(inst, set())
        had = bool(reasons)
        (reasons.add if on else reasons.discard)(reason)
        args = [{"channel": "tickers", "instId": inst}]
        if inst.endswith("-SWAP"):  # i future (anche X-Perp) non hanno il canale funding-rate
            args.append({"channel": "funding-rate", "instId": inst})
        if reasons and not had:
            await self.public.subscribe(args)
        elif not reasons and had:
            await self.public.unsubscribe(args)
            self.ticker_needs.pop(inst, None)

    async def set_focus(self, inst: str | None):
        if inst == self.focus:
            return
        old, old_src = self.focus, self.of_focus
        src = self.of_source(inst)
        self.focus, self.of_focus = inst, src
        # il book resta quello dello strumento (DOM, muri, heatmap sono ciò su cui si opera); trade, liquidazioni e
        # open interest arrivano dalla sorgente dell'order flow (lo stesso strumento, o il perpetual USDT per gli X-Perp)
        if old:
            gone = [{"channel": "books", "instId": old}, {"channel": "open-interest", "instId": old_src}]
            if old_src not in self.trade_watch:  # i preferiti e le posizioni continuano a registrare i trade
                gone.append({"channel": "trades", "instId": old_src})
            await self.public.unsubscribe(gone)
            await self.need_ticker(old, "focus", False)
            if old_src != old:
                await self.need_ticker(old_src, "focus_src", False)
            self.books.pop(old, None)
        if inst:
            self.books[inst] = {"bids": {}, "asks": {}, "ts": 0}
            await self.need_ticker(inst, "focus", True)
            if src != inst:
                await self.need_ticker(src, "focus_src", True)  # per il rapporto tra i due prezzi
            await self.public.subscribe([{"channel": "trades", "instId": src}, {"channel": "books", "instId": inst},
                                         {"channel": "open-interest", "instId": src}])

    async def sync_trade_watch(self, wanted: set[str], limit: int = 40):
        """Registra sempre i trade di queste coppie, anche quando non sono aperte nel grafico."""
        wanted = set(sorted({self.of_source(i) for i in wanted if self.spec(i)})[:limit])
        add = wanted - self.trade_watch
        drop = self.trade_watch - wanted
        self.trade_watch = wanted
        if add:
            await self.public.subscribe([{"channel": "trades", "instId": i} for i in sorted(add)])
        drop = [i for i in drop if i != self.of_focus]
        if drop:
            await self.public.unsubscribe([{"channel": "trades", "instId": i} for i in sorted(drop)])

    def _on_public(self, msg: dict):
        arg = msg.get("arg", {})
        ch, inst = arg.get("channel"), arg.get("instId")
        data = msg.get("data", [])
        if ch == "tickers":
            for d in data:
                t = {"last": float(d["last"]), "bid": float(d.get("bidPx") or d["last"]),
                     "ask": float(d.get("askPx") or d["last"]), "ts": int(d["ts"]),
                     "open24h": float(d.get("sodUtc0") or 0), "high24h": float(d.get("high24h") or 0),
                     "low24h": float(d.get("low24h") or 0)}
                self.tickers[inst] = t
                self.vol24h[inst] = float(d.get("volCcy24h") or 0) * t["last"]
                for fn in self.listeners_ticker:
                    fn(inst, t)
        elif ch == "trades":
            ctv = (self.spec(inst) or {}).get("ctVal", 1.0)
            trades = [[int(d["ts"]), float(d["px"]), float(d["sz"]) * ctv, 1 if d["side"] == "buy" else -1] for d in data]
            for fn in self.listeners_trades:
                fn(inst, trades)
        elif ch == "books":
            self._apply_book(inst, msg)
        elif ch == "funding-rate":
            for d in data:
                self.funding[inst] = {"rate": float(d.get("fundingRate") or 0),
                                      "next": int(d.get("fundingTime") or 0),
                                      "nextRate": float(d.get("nextFundingRate") or 0) if d.get("nextFundingRate") else None}
        elif ch == "open-interest":
            for d in data:
                self.oi[inst] = {"oi": float(d.get("oiCcy") or 0), "oiUsd": float(d.get("oiUsd") or 0),
                                 "ts": int(d.get("ts") or 0)}
                if inst == self.of_focus and self.focus:
                    from backend.hub import hub
                    hub.push("oi", {"inst": self.focus, **self.oi[inst]})
        elif ch == "liquidation-orders":
            for d in data:
                li = d.get("instId")
                spec = self.spec(li)
                if not spec:
                    continue
                rows = [[int(x["ts"]), float(x["bkPx"]), float(x["sz"]) * spec["ctVal"], x.get("posSide") or
                         ("long" if x.get("side") == "sell" else "short")] for x in d.get("details", [])]
                for fn in self.listeners_liq:
                    fn(li, rows)

    def _apply_book(self, inst: str, msg: dict):
        bk = self.books.get(inst)
        if bk is None:
            return
        ctv = (self.spec(inst) or {}).get("ctVal", 1.0)
        for d in msg.get("data", []):
            if msg.get("action") == "snapshot":
                bk["bids"], bk["asks"] = {}, {}
            for side, key in (("bids", "bids"), ("asks", "asks")):
                levels = bk[key]
                for lv in d.get(side, []):
                    px, sz = float(lv[0]), float(lv[1]) * ctv
                    if sz == 0:
                        levels.pop(px, None)
                    else:
                        levels[px] = sz
            bk["ts"] = int(d.get("ts") or time.time() * 1000)
        # ripulisce livelli incrociati (può succedere se perdiamo un update)
        if bk["bids"] and bk["asks"]:
            best_bid, best_ask = max(bk["bids"]), min(bk["asks"])
            if best_bid >= best_ask:
                keep(self._resubscribe_book(inst))
                return
        for fn in self.listeners_book:
            fn(inst, bk)

    async def _resubscribe_book(self, inst: str):
        arg = [{"channel": "books", "instId": inst}]
        await self.public.unsubscribe(arg)
        await asyncio.sleep(0.2)
        if self.focus == inst:
            await self.public.subscribe(arg)

    def best(self, inst: str) -> dict | None:
        return self.tickers.get(inst)


market = Market()
