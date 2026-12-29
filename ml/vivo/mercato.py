"""Le candele dal vivo: continuano l'archivio dello storico, così le variabili sono le stesse su cui il giudice ha imparato.

Crypto: le 40 più scambiate del mese. Altri: tutti gli asset non crypto, solo negli orari di borsa.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

from ml.dati import borsa, serie
from ml.dati.serie import COLONNE, DAY, H1, H4, M15
from ml.giudice import insieme, variabili as V
from ml.vivo.okx import Errore, Okx
from ml.vivo.orari import Orari

TOP, ETA_MINIMA, FINESTRA = 40, 90, 30
DIVERGENTI = ("BZ", "SOFTBANK", "US100", "US500", "XPT")  # non seguono abbastanza il titolo Yahoo (tappa 1)
SEI_MESI = 182 * DAY
log = logging.getLogger("ml.mercato")


class Serie:
    """Candele da 15 minuti di uno strumento, senza buchi: archivio più quelle arrivate dal vivo."""

    def __init__(self, root: Path, key: str, archivio: pl.DataFrame):
        self.key, self.file = key, root / "vivo" / "15m" / f"{key}.parquet"
        self.d = archivio.select(COLONNE)
        self.fine_archivio = self.d["ts"][-1] if self.d.height else -1
        if self.file.exists():
            mie = pl.read_parquet(self.file)
            nuove = mie.filter(pl.col("ts") > self.fine_archivio)
            if nuove.height and (self.fine_archivio < 0 or nuove["ts"][0] - self.fine_archivio == M15):
                self.d = pl.concat([self.d, nuove])
        self.sporca = False

    def aggiorna(self, okx: Okx, adesso: int, da: int | None = None) -> bool:
        """Aggiunge le candele mancanti. Se OKX non risponde solleva `Errore` e non tocca nulla."""
        inizio = self.d["ts"][-1] + M15 if self.d.height else da if da is not None else adesso - V.STORIA_GIORNI * DAY
        if inizio + M15 > adesso:
            return False
        n = okx.candele(self.key, "15m", inizio, adesso)
        if n.is_empty():
            return False
        self.d, self.sporca = pl.concat([self.d, n.select(COLONNE)]), True
        return True

    def salva(self) -> None:
        if self.sporca:
            insieme._scrivi(self.d.filter(pl.col("ts") > self.fine_archivio), self.file)
            self.sporca = False


def recenti(b: dict[str, pl.DataFrame]) -> dict[str, pl.DataFrame]:
    """Quanto basta ai segnali per dare gli stessi risultati di tutto lo storico."""
    quante = {"15m": 8 * 96, "1h": 60 * 24, "4h": 400 * 6, "1d": 400}
    return {k: v.tail(quante[k]) for k, v in b.items()}


def classifica(volumi: dict[str, pl.DataFrame], mese: int, top: int = TOP) -> dict[str, int]:
    """Le più scambiate nei 30 giorni prima del mese, quotate da almeno 90: stessa regola dello storico."""
    r = {}
    for k, d in volumi.items():
        x = d.filter(pl.col("ts") < mese)
        if x.height and x["ts"][0] <= mese - ETA_MINIMA * DAY and x["ts"][-1] >= mese - 2 * DAY:
            r[k] = float(x.filter(pl.col("ts") >= mese - FINESTRA * DAY)["usd"].sum())
    return {k: i + 1 for i, (k, v) in enumerate(sorted(r.items(), key=lambda x: (-x[1], x[0]))[:top]) if v > 0}


def inizio_mese(adesso: int) -> int:
    d = datetime.fromtimestamp(adesso / 1000, timezone.utc)
    return int(datetime(d.year, d.month, 1, tzinfo=timezone.utc).timestamp() * 1000)


class Mercato:
    def __init__(self, root: Path, okx: Okx, orari: Orari | None = None):
        self.root, self.okx = root, okx
        self.classi = insieme._classi(root)
        self.orari = orari or Orari(root, self.classi)
        self.rango: dict[str, int] = {}
        self.mese = 0
        self.serie: dict[str, Serie] = {}
        self._archivio: dict[str, dict[str, pl.DataFrame]] = {}
        self._funding: dict[str, tuple[int, pl.DataFrame]] = {}
        self._merc: dict[str, tuple[int, pl.DataFrame]] = {}
        self._barre: dict[str, tuple[int, dict]] = {}

    # -------------------------------------------------------------- universo
    def aggiorna_universo(self, adesso: int) -> bool:
        """Una volta al mese. Il mese in corso si legge dallo storico, se c'è."""
        mese = inizio_mese(adesso)
        if mese == self.mese:
            return False
        file = self.root / "vivo" / "universo.json"
        salvato = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
        if salvato.get("mese") == mese:
            nuovo = salvato["rango"]
        else:
            u = insieme._universo(self.root).filter(pl.col("month") == datetime.fromtimestamp(mese / 1000, timezone.utc).date())
            nuovo = dict(u.select("key", "rank").iter_rows()) if u.height else self._classifica_viva(mese)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps({"mese": mese, "rango": nuovo}), encoding="utf-8")
        self.rango, self.mese = nuovo, mese
        for k in [k for k in self.serie if k.split("-")[0] not in self.classi and k not in nuovo]:
            del self.serie[k]
        return True

    def _classifica_viva(self, mese: int) -> dict[str, int]:
        fuori = set(self.classi)
        keys = [k for k in self.okx.swap() if k.split("-")[0] not in fuori]
        log.info("universo nuovo: leggo gli scambi di %d monete", len(keys))
        return classifica({k: self.okx.volumi(k) for k in keys}, mese)

    # -------------------------------------------------------------- candele
    def chiavi(self) -> list[str]:
        """Prima le crypto, in ordine di scambi, poi gli altri."""
        return [*sorted(self.rango, key=self.rango.get), *(f"{b}-USDT-SWAP" for b in sorted(self.classi))]

    def classe(self, key: str) -> str:
        return self.classi.get(key.split("-")[0], "crypto")

    def _apri(self, key: str, adesso: int) -> Serie:
        base = key.split("-")[0]
        if base in self.classi:  # l'archivio ha già le candele di borsa: dal vivo servono solo quelle dopo
            b, _ = insieme.barre_okx(self.root, base)
            self._archivio[key] = b
            vuoto = b["15m"].clear()
            s = Serie(self.root, key, vuoto)
            return s
        d = serie.crypto(self.root, key, adesso - V.STORIA_GIORNI * DAY, insieme.FINE_DATI)
        v = serie.vite(d)
        return Serie(self.root, key, v[-1] if d.height and d["close_ts"][-1] >= insieme.FINE_DATI - DAY else d.clear())

    def aggiorna(self, key: str, adesso: int) -> bool:
        if key not in self.serie:
            self.serie[key] = self._apri(key, adesso)
        s = self.serie[key]
        return s.aggiorna(self.okx, adesso, insieme.FINE_DATI if key in self._archivio else None)

    def pronta_fino(self, key: str) -> int:
        s = self.serie.get(key)
        return int(s.d["close_ts"][-1]) if s and s.d.height else 0

    def salva(self) -> None:
        for s in self.serie.values():
            s.salva()

    def barre(self, key: str) -> dict[str, pl.DataFrame]:
        """Candele 15m, 1h, 4h, 1g note adesso, come nello storico."""
        fino = self.pronta_fino(key)
        if key in self._barre and self._barre[key][0] == fino:
            return self._barre[key][1]
        q = self.serie[key].d
        if key in self._archivio:
            s, a = self.orari.di(key.split("-")[0]), self._archivio[key]
            h, q15 = (pl.concat([a[n], borsa.da_minuti(q.drop("close_ts"), s, ms).filter(pl.col("close_ts") <= fino)]) for n, ms in (("1h", H1), ("15m", M15)))
            h, q15 = insieme.senza_split(h)[0], insieme.senza_split(q15)[0]
            b = {"15m": q15, "1h": h, "1d": borsa.giorni(h)}
        else:
            b = insieme._barre(q)
        self._barre[key] = (fino, b)
        return b

    def mercato(self, crypto: bool) -> pl.DataFrame:
        """BTC (o SPY) e quota di asset in salita, dalle serie aggiornate."""
        nome = "crypto" if crypto else "altri"
        mie = [k for k in self.serie if (k not in self._archivio) == crypto]
        fino = max((self.pronta_fino(k) for k in mie), default=0)
        vecchio = self._merc.get(nome)
        firma = hash((fino, sum(self.pronta_fino(k) for k in mie)))
        if vecchio and vecchio[0] == firma:
            return vecchio[1]
        if crypto:
            tutte = [self.barre(k)["1h"].tail(60 * 24) for k in mie]
            m = V.mercato(self.barre("BTC-USDT-SWAP")["1h"], tutte)
        else:
            az = [k for k in mie if self.classe(k) == "azioni" and k.split("-")[0] not in (*insieme.FUORI_YAHOO, *self.orari.sempre)]
            m = V.mercato(self.barre("SPY-USDT-SWAP")["1h"], [x for k in az if (x := self.barre(k)["1h"]).height], V.ore_al_giorno("azioni"))
        self._merc[nome] = (firma, m)
        return m

    def funding(self, key: str, adesso: int) -> pl.DataFrame | None:
        """Ultimi pagamenti dello strumento USDT, riletti a ogni ora nuova (il funding si paga alle ore piene)."""
        v = self._funding.get(key)
        if v is None or adesso // H1 != v[0] // H1:
            try:
                v = (adesso, self.okx.funding(key))
                self._funding[key] = v
            except Errore as e:
                log.warning("funding %s: %s", key, e)
                return v[1] if v else None
        return v[1]

    def variabili(self, q: pl.DataFrame, key: str, adesso: int) -> pl.DataFrame:
        classe = self.classe(key)
        return V.calcola(q, self.barre(key), self.mercato(classe == "crypto"), self.funding(key, adesso), classe)

    def storia_sufficiente(self, key: str, adesso: int) -> bool:
        """Almeno 6 mesi di dati (del titolo o dello strumento) e un prezzo che segue davvero il titolo."""
        b = key.split("-")[0]
        if b not in self.classi:
            return True
        if b in DIVERGENTI:
            return False
        h = self.barre(key)["1h"]
        da = min([h["ts"][0]] if h.height else [adesso])
        if b not in self.orari.sempre:
            da = min(da, int(self.orari.di(b)["da"][0]))
        return adesso - da >= SEI_MESI
