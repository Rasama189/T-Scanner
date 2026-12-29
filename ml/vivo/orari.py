"""Quando è aperta la borsa di ogni asset, adesso. Le sedute passate vengono dallo storico Yahoo, quelle di questi giorni da
una richiesta per ogni mercato (New York, Seul, Tokyo, Hong Kong) e per ogni materia prima. Una festa non ha candele, quindi
non è una seduta."""
from __future__ import annotations

import logging
from pathlib import Path

import httpx
import polars as pl

from ml.dati import borsa, yahoo
from ml.dati.names import yahoo_symbol

H1, DAY, FRESCO = 3_600_000, 86_400_000, 10 * 60_000
RITARDO = 20 * 60_000  # quanto può tardare la prima candela di un'ora nuova
VUOTE = pl.DataFrame(schema={"da": pl.Int64, "a": pl.Int64})
log = logging.getLogger("ml.orari")


def sedute(js: dict, cat: str, adesso: int) -> pl.DataFrame:
    """Azioni: gli orari dichiarati da Yahoo, solo se quel giorno ci sono scambi. Materie prime: finché arrivano candele."""
    if cat != "azioni":
        d = borsa.pulisci(yahoo.parse(js, "1h", adesso + H1), cat)  # anche la candela in corso
        if d.is_empty():
            return VUOTE
        s = borsa.sedute(d).cast(VUOTE.schema)
        fine, solite = s["a"][-1], {a % DAY for a in s["a"][:-1]}
        if 0 <= adesso - fine < RITARDO and fine % DAY not in solite:  # la candela dell'ora nuova non è ancora arrivata
            s = pl.concat([s[:-1], s[-1:].with_columns(a=pl.col("a") + H1)])
        return s
    r = js["chart"]["result"][0]
    ts = [int(t) * 1000 for t in r.get("timestamp") or []]
    periodi = [(p["start"] * 1000, p["end"] * 1000) for g in r["meta"].get("tradingPeriods") or [] for p in g]
    righe = [(a, z) for a, z in periodi if any(a <= t < z for t in ts)]
    return pl.DataFrame(righe, schema=VUOTE.schema, orient="row").filter(pl.col("da") <= adesso)


def aperta(s: pl.DataFrame, adesso: int) -> bool:
    return s.filter((pl.col("da") <= adesso) & (pl.col("a") > adesso)).height > 0


def rappresentante(base: str, cat: str) -> str:
    """L'asset che dice se quel mercato è aperto."""
    s = yahoo_symbol(base)
    if cat != "azioni" or s.endswith("=F"):
        return base
    return next((r for coda, r in ((".KS", "SAMSUNG"), (".T", "SOFTBANK"), (".HK", "XIAOMI")) if s.endswith(coda)), "SPY")


class Orari:
    def __init__(self, root: Path, classi: dict[str, str], client: httpx.Client | None = None):
        self.root, self.classi = root, classi
        self.client = client or httpx.Client(headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        self.vive: dict[str, pl.DataFrame] = {}
        self.quando: dict[str, int] = {}
        self._storico: dict[str, pl.DataFrame] = {}
        self.sempre = {b for b in classi if not yahoo.path(b, "1h", root).exists()}

    def _futures(self, rep: str) -> bool:
        return yahoo_symbol(rep).endswith("=F")

    def aggiorna(self, adesso: int) -> None:
        for rep in {rappresentante(b, c) for b, c in self.classi.items() if b not in self.sempre}:
            if adesso - self.quando.get(rep, 0) < FRESCO:
                continue
            try:
                r = self.client.get(yahoo.URL + yahoo_symbol(rep), params={"interval": "1h", "range": "1mo"})
                r.raise_for_status()
                s = sedute(r.json(), "materie" if self._futures(rep) else "azioni", adesso)
            except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError) as e:
                log.warning("orari di %s: %s", rep, type(e).__name__)
                continue
            vecchie = self.vive.get(rep, VUOTE)
            if s.height:  # quelle uscite dalla finestra di un mese restano
                self.vive[rep] = pl.concat([vecchie.filter(pl.col("a") <= s["da"][0]), s])
            self.quando[rep] = adesso

    def di(self, base: str) -> pl.DataFrame:
        if base in self.sempre:
            return borsa.SEMPRE
        if base not in self._storico:
            cat = self.classi[base]
            self._storico[base] = borsa.orario(self.root, base, "materie" if yahoo_symbol(base).endswith("=F") else cat)
        s, v = self._storico[base], self.vive.get(rappresentante(base, self.classi[base]), VUOTE)
        return s if v.is_empty() else pl.concat([s.filter(pl.col("a") <= v["da"][0]), v.cast(s.schema)])

    def aperta(self, base: str, adesso: int) -> bool:
        return aperta(self.di(base), adesso)
