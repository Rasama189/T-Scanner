"""Client REST pubblico OKX v5 con rispetto dei rate limit."""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from backend.config import OKX_REST

log = logging.getLogger("okx.rest")

BAR_MS = {"1m": 60_000, "3m": 180_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
          "1H": 3_600_000, "4H": 14_400_000, "1D": 86_400_000,
          "1Dutc": 86_400_000, "1W": 604_800_000, "1Wutc": 604_800_000}



TRADABLE_SETTLE = ("USDT", "USDC", "USD")


def is_tradable(d: dict) -> bool:
    return (d.get("state") == "live" and d.get("ctType") == "linear"
            and d.get("settleCcy") in TRADABLE_SETTLE and d.get("instType") in ("SWAP", "FUTURES"))


def inst_label(inst_id: str) -> str:
    """Nome leggibile: BTC-USDT, BTC-USD XPerp, BTC-USD 25.12.26."""
    if inst_id.endswith("-SWAP"):
        return inst_id[:-5]
    fam, _, tail = inst_id.rpartition("-")
    base_quote = fam.split("_")[0]
    if "_XPERP" in fam:
        return f"{base_quote} XPerp"
    if len(tail) == 6 and tail.isdigit():
        return f"{base_quote} {tail[4:6]}.{tail[2:4]}.{tail[0:2]}"
    return inst_id


def inst_spec(d: dict) -> dict:
    inst_id = d["instId"]
    return {
        "instId": inst_id,
        "instType": d.get("instType") or "SWAP",
        "label": inst_label(inst_id),
        "base": inst_id.split("-")[0],
        "quote": d["settleCcy"],
        "tickSz": float(d["tickSz"]),
        "lotSz": float(d["lotSz"]),
        "minSz": float(d["minSz"]),
        "ctVal": float(d["ctVal"]),
        "lever": float(d.get("lever") or 0),
        "category": d.get("instCategory") or "1",  # 1 crypto, 3 azioni, 4 materie prime
        "expTime": int(d.get("expTime") or 0) or None,
    }


class RateLimiter:
    """Finestra scorrevole: al massimo `n` richieste ogni `per` secondi."""

    def __init__(self, n: int, per: float):
        self.n, self.per = n, per
        self.stamps: list[float] = []
        self.lock = asyncio.Lock()

    async def wait(self):
        async with self.lock:
            while True:
                now = time.monotonic()
                self.stamps = [t for t in self.stamps if now - t < self.per]
                if len(self.stamps) < self.n:
                    self.stamps.append(now)
                    return
                await asyncio.sleep(self.per - (now - self.stamps[0]) + 0.01)


class OkxRest:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=OKX_REST, timeout=15.0,
                                        headers={"User-Agent": "scanner-okx-local/1.0"})
        # limiti documentati: candles 40/2s, history-candles 20/2s, instruments 20/2s. Teniamo margine.
        self.rl_candles = RateLimiter(30, 2.0)
        self.rl_history = RateLimiter(15, 2.0)
        self.rl_misc = RateLimiter(10, 2.0)

    async def _get(self, path: str, params: dict, rl: RateLimiter, retries: int = 4) -> list:
        last_err = None
        for attempt in range(retries):
            await rl.wait()
            try:
                r = await self.client.get(path, params=params)
                if r.status_code == 429:
                    await asyncio.sleep(1 + attempt)
                    continue
                r.raise_for_status()
                js = r.json()
                if js.get("code") not in ("0", 0):
                    if js.get("code") == "50011":  # rate limit
                        await asyncio.sleep(1 + attempt)
                        continue
                    raise RuntimeError(f"OKX {path}: {js.get('code')} {js.get('msg')}")
                return js.get("data", [])
            except (httpx.HTTPError, ValueError) as e:
                last_err = e
                await asyncio.sleep(0.5 * (attempt + 1))
        raise RuntimeError(f"OKX {path} fallito: {last_err}")

    async def instruments(self, quote_ccys: list[str]) -> list[dict]:
        """Universo dello scanner: perpetual lineari regolati nelle valute scelte."""
        data = await self._get("/api/v5/public/instruments", {"instType": "SWAP"}, self.rl_misc)
        out = [inst_spec(d) for d in data
               if d.get("state") == "live" and d.get("ctType") == "linear" and d.get("settleCcy") in quote_ccys]
        out.sort(key=lambda x: x["instId"])
        return out

    async def tradable(self) -> list[dict]:
        """Tutti i derivati lineari regolati in USDT, USDC o USD: perpetual, X-Perp e future a scadenza."""
        out = []
        for kind in ("SWAP", "FUTURES"):
            data = await self._get("/api/v5/public/instruments", {"instType": kind}, self.rl_misc)
            out += [inst_spec(d) for d in data if is_tradable(d)]
        out.sort(key=lambda x: x["instId"])
        return out

    @staticmethod
    def _parse_candles(data: list) -> list[dict]:
        # [ts,o,h,l,c,vol(contratti),volCcy(base),volCcyQuote,confirm]
        return [{
            "ts": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]),
            "vol": float(r[5]), "volCcy": float(r[6]), "confirm": r[8] == "1",
        } for r in data]

    async def candles(self, inst: str, bar: str = "3m", limit: int = 300, after: int | None = None,
                      history: bool = False) -> list[dict]:
        """Candele in ordine crescente. `after`: restituisce quelle più vecchie di questo ts."""
        params = {"instId": inst, "bar": bar, "limit": str(min(limit, 300))}
        if after:
            params["after"] = str(after)
        path = "/api/v5/market/history-candles" if history else "/api/v5/market/candles"
        data = await self._get(path, params, self.rl_history if history else self.rl_candles)
        return sorted(self._parse_candles(data), key=lambda c: c["ts"])

    async def candles_range(self, inst: str, bar: str, count: int, end: int | None = None,
                            max_pages: int = 200) -> list[dict]:
        """Scarica almeno `count` candele fino a `end` (escluso), paginando all'indietro."""
        out: dict[int, dict] = {}
        after = end
        use_history = False
        guard = 0
        while len(out) < count and guard < max_pages:
            guard += 1
            try:
                batch = await self.candles(inst, bar, 300, after, history=use_history)
            except RuntimeError:
                if not use_history:
                    use_history = True
                    continue
                raise
            if not batch:
                if not use_history:
                    use_history = True  # market/candles copre solo le ultime 1440: passa allo storico
                    continue
                break
            for c in batch:
                out[c["ts"]] = c
            after = batch[0]["ts"]
        return sorted(out.values(), key=lambda c: c["ts"])[-count:] if count else sorted(out.values(), key=lambda c: c["ts"])

    async def candles_between(self, inst: str, bar: str, start: int, end: int) -> list[dict]:
        bar_ms = BAR_MS[bar]
        end = min(end, int(time.time() * 1000))
        n = max(1, (end - start) // bar_ms + 1)
        cs = await self.candles_range(inst, bar, n + 2, end=end + bar_ms, max_pages=max(200, n // 100 + 30))
        return [c for c in cs if start <= c["ts"] <= end]

    async def liquidations(self, inst: str) -> list[list]:
        """Ultime liquidazioni eseguite della coppia: [ts, prezzo, quantità in contratti, lato della posizione]."""
        if not inst.endswith("-SWAP"):
            return []  # per X-Perp e future OKX risponde 400: niente storico liquidazioni
        fam = inst.rsplit("-", 1)[0]
        d = await self._get("/api/v5/public/liquidation-orders",
                            {"instType": "SWAP", "instFamily": fam, "state": "filled", "limit": "100"}, self.rl_misc)
        out = []
        for g in d:
            if g.get("instId") != inst:
                continue
            for x in g.get("details", []):
                out.append([int(x["ts"]), float(x["bkPx"]), float(x["sz"]),
                            x.get("posSide") or ("long" if x.get("side") == "sell" else "short")])
        return out

    async def open_interest_history(self, inst: str, period: str = "5m", limit: int = 288,
                                    end: int | None = None) -> list[list]:
        """Open interest storico: [ts, in valuta base, in USD], dal più vecchio. `end`: solo i punti precedenti."""
        params = {"instId": inst, "period": period, "limit": str(limit)}
        if end:
            params["end"] = str(end)
        d = await self._get("/api/v5/rubik/stat/contracts/open-interest-history", params, self.rl_misc)
        return sorted([[int(r[0]), float(r[2]), float(r[3])] for r in d], key=lambda r: r[0])

    async def books_full(self, inst: str, sz: int = 5000) -> tuple[list, list]:
        """Book completo (fino a 5000 livelli per lato, molto più largo del canale books): per la heatmap."""
        d = await self._get("/api/v5/market/books-full", {"instId": inst, "sz": str(sz)}, self.rl_misc)
        if not d:
            return [], []
        return ([[float(x[0]), float(x[1])] for x in d[0].get("bids", [])],
                [[float(x[0]), float(x[1])] for x in d[0].get("asks", [])])

    async def ticker(self, inst: str) -> dict:
        d = await self._get("/api/v5/market/ticker", {"instId": inst}, self.rl_misc)
        return d[0] if d else {}

    async def tickers(self) -> list[dict]:
        out = []
        for kind in ("SWAP", "FUTURES"):
            out += await self._get("/api/v5/market/tickers", {"instType": kind}, self.rl_misc)
        return out

    async def funding_rate(self, inst: str) -> dict:
        d = await self._get("/api/v5/public/funding-rate", {"instId": inst}, self.rl_misc)
        return d[0] if d else {}

    async def funding_history(self, inst: str, start: int, end: int) -> list[list]:
        """Funding già pagato fra start e end: [ts, tasso], dal più vecchio (OKX tiene circa 3 mesi)."""
        out: dict[int, float] = {}
        after = end
        for _ in range(20):
            d = await self._get("/api/v5/public/funding-rate-history",
                                {"instId": inst, "limit": "100", "after": str(after)}, self.rl_misc)
            for r in d:
                out[int(r["fundingTime"])] = float(r.get("realizedRate") or r.get("fundingRate") or 0)
            if not d or min(out) <= start:
                break
            after = min(out)
        return sorted([ts, r] for ts, r in out.items() if start <= ts < end)

    async def open_interest(self, inst: str) -> dict:
        d = await self._get("/api/v5/public/open-interest", {"instType": "SWAP", "instId": inst}, self.rl_misc)
        return d[0] if d else {}

    async def books(self, inst: str, sz: int = 400) -> dict:
        d = await self._get("/api/v5/market/books", {"instId": inst, "sz": str(sz)}, self.rl_misc)
        return d[0] if d else {}

    async def close(self):
        await self.client.aclose()


rest = OkxRest()
