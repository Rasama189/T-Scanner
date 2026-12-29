"""Dati pubblici di OKX dal vivo. Nessuna chiave, nessun ordine: solo candele, prezzi e funding.

Al massimo 5 richieste ogni 2 secondi, così scanner e modulo insieme restano sotto i limiti di OKX.
"""
from __future__ import annotations

import time
from collections import deque

import httpx
import polars as pl

API = "https://www.okx.com/api/v5"
BAR_MS = {"1m": 60_000, "15m": 900_000, "1H": 3_600_000, "4H": 14_400_000, "1Dutc": 86_400_000}
SCHEMA = {"ts": pl.Int64, "close_ts": pl.Int64, "o": pl.Float64, "h": pl.Float64, "l": pl.Float64, "c": pl.Float64, "vol": pl.Float64}


class Errore(Exception):
    """OKX non ha risposto bene: si riprova al giro dopo."""


class Ritmo:
    def __init__(self, quante: int, secondi: float, orologio=time.monotonic, dormi=time.sleep):
        self.tempi, self.secondi, self.orologio, self.dormi = deque(maxlen=quante), secondi, orologio, dormi

    def aspetta(self) -> None:
        if len(self.tempi) == self.tempi.maxlen:
            manca = self.tempi[0] + self.secondi - self.orologio()
            if manca > 0:
                self.dormi(manca)
        self.tempi.append(self.orologio())


def crea_client() -> httpx.Client:
    # solo IPv4: da questo PC le connessioni IPv6 verso OKX restano appese
    return httpx.Client(base_url=API, headers={"User-Agent": "scanner-okx-local/1.0"}, timeout=httpx.Timeout(15, connect=8),
                        transport=httpx.HTTPTransport(local_address="0.0.0.0", retries=1))


class Okx:
    def __init__(self, client: httpx.Client | None = None, pausa: float = 2.0):
        self.client = client or crea_client()
        self.ritmo = Ritmo(5, pausa)

    def get(self, dove: str, **q) -> list:
        self.ritmo.aspetta()
        try:
            r = self.client.get(dove, params=q)
            js = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as e:
            raise Errore(f"{dove}: {type(e).__name__}") from e
        if js is None or js.get("code") != "0":
            raise Errore(f"{dove}: {r.status_code} {(js or {}).get('msg', '')}".strip())
        return js["data"]

    def candele(self, inst: str, bar: str, da: int, adesso: int) -> pl.DataFrame:
        """Candele concluse con apertura >= `da`, dalla più vecchia. Tutte o nessuna: a metà guasto solleva `Errore`."""
        ms, righe, prima = BAR_MS[bar], [], None
        recente = (adesso - da) // ms < 1_300  # /candles arriva alle ultime 1.440
        while True:
            q = {"instId": inst, "bar": bar, "limit": "300"} | ({"after": str(prima)} if prima else {})
            pagina = self.get("/market/candles" if recente else "/market/history-candles", **q)
            righe += [r for r in pagina if r[8] == "1" and int(r[0]) >= da]
            if len(pagina) < 300 or int(pagina[-1][0]) <= da:
                break
            prima = int(pagina[-1][0])
        righe = [(int(r[0]), int(r[0]) + ms, *(float(v) for v in r[1:6])) for r in righe]
        return pl.DataFrame(righe, schema=SCHEMA, orient="row").unique("ts").sort("ts")

    def volumi(self, inst: str) -> pl.DataFrame:
        """Scambi in dollari di ogni giornata UTC conclusa."""
        r = [(int(x[0]), float(x[7])) for x in self.get("/market/candles", instId=inst, bar="1Dutc", limit="300") if x[8] == "1"]
        return pl.DataFrame(r, schema={"ts": pl.Int64, "usd": pl.Float64}, orient="row").sort("ts")

    def xperp(self) -> dict[str, dict]:
        """Prezzo, spread e scambi di ogni X-Perp, per moneta o titolo. Una sola richiesta."""
        out = {}
        for t in self.get("/market/tickers", instType="FUTURES"):
            if "_XPERP" not in t["instId"]:
                continue
            bid, ask, last = (float(t.get(k) or 0) for k in ("bidPx", "askPx", "last"))
            if 0 < bid < ask:
                out[t["instId"].split("-")[0]] = {"inst": t["instId"], "bid": bid, "ask": ask, "last": last, "ts": int(t["ts"]),
                                                  "spread_pct": 200 * (ask - bid) / (ask + bid), "usd24h": float(t.get("volCcy24h") or 0) * last}
        return out

    def funding(self, inst: str) -> pl.DataFrame:
        r = [(int(x["fundingTime"]), float(x["realizedRate"] or x["fundingRate"])) for x in self.get("/public/funding-rate-history", instId=inst, limit="100")]
        return pl.DataFrame(r, schema={"ts": pl.Int64, "rate": pl.Float64}, orient="row").sort("ts")

    def swap(self) -> list[str]:
        return [t["instId"] for t in self.get("/public/instruments", instType="SWAP") if t["instId"].endswith("-USDT-SWAP") and t.get("state") == "live"]
