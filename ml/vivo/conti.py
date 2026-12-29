"""I due conti paper: cosa aprire, quanto rischiare e come seguire un trade, una candela da 1 minuto alla volta.

`Seguito` usa `regole.Trade`, lo stesso oggetto dello storico. Le decisioni del modello cadono sulle chiusure delle candele,
non sull'ora in cui il programma gira: dopo uno spegnimento, rifare il percorso dà lo stesso risultato.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import NamedTuple

import polars as pl

from ml.giudice.regole import MIN, STOP_ATR, Trade, Uscita

H1 = 3_600_000
SOGLIA, POSTI, LEVA, TARDI = 0.05, 5, 3.0, 15 * MIN
RISCHIO = {"principale": 0.01, "esplorazione": 0.0025}
LIQUIDITA = {"principale": (1e6, 0.06), "esplorazione": (1e5, 0.25)}  # scambi minimi in 24 ore, spread massimo in %
UNA_SU = 10


def scarto(conto: str, atteso: float, eta: int, sospeso: bool, storia: bool, volume: float, spread: float, aperta: bool) -> str | None:
    """Primo motivo per cui il conto non può prendere l'occasione, None se può. L'esplorazione non guarda il voto."""
    principale, (vol_min, spread_max) = conto == "principale", LIQUIDITA[conto]
    if eta > TARDI:
        return "tardi"
    if sospeso:
        return "sospeso"
    if principale and not atteso >= SOGLIA:
        return "poco"
    if principale and not storia:
        return "storia"
    if not (volume >= vol_min and spread <= spread_max):
        return "liquidita"
    return None if aperta else "borsa"


def pescata(asset: str, t: int, fonte: str, lato: int) -> bool:
    """Sorteggio dell'esplorazione: una su dieci, sempre la stessa per la stessa occasione."""
    return int(hashlib.sha256(f"{asset}|{t}|{fonte}|{lato}".encode()).hexdigest()[:8], 16) % UNA_SU == 0


class Conto(NamedTuple):
    nome: str
    capitale: float
    aperti: list[tuple[str, float]]  # asset, valore della posizione

    def dimensiona(self, asset: str, prezzo: float, atr: float) -> tuple[str | None, float, float]:
        """(motivo per cui non si può, soldi a rischio, valore della posizione)."""
        rischio = RISCHIO[self.nome] * self.capitale
        valore = rischio * prezzo / (STOP_ATR * atr)
        if any(a == asset for a, _ in self.aperti):
            return "doppio", rischio, valore
        if len(self.aperti) >= POSTI:
            return "posti", rischio, valore
        return ("valore" if sum(v for _, v in self.aperti) + valore > LEVA * self.capitale else None), rischio, valore


_CAMPI = ("lato", "t0", "prezzo", "rischio", "stop", "target", "record", "record_ts", "peggiore", "_chiudi")


class Seguito:
    """Un trade seguito con due uscite: quella che vale per il conto e quella di controllo, per confronto."""

    def __init__(self, trade: Trade, controllo: Trade, usa_modello: bool):
        self.trade, self.controllo, self.usa_modello = trade, controllo, usa_modello
        self.uscita: Uscita | None = None
        self.uscita_controllo: Uscita | None = None
        self.fatte_fino = trade.t0 - 1  # apertura dell'ultima candela lavorata
        self.ultima_decisione = trade.t0
        self.decisioni: list[tuple[int, float, float]] = []  # quelle di questo giro: istante, residuo, target in R

    @property
    def t0(self) -> int:
        return self.trade.t0

    @classmethod
    def apri(cls, lato: int, t0: int, prezzo: float, atr: float, spinta: float | None) -> "Seguito":
        s = cls(Trade(lato, t0, prezzo, atr), Trade(lato, t0, prezzo, atr), spinta is not None)
        if spinta is not None:
            s.trade.decidi(target=prezzo + lato * spinta * s.trade.rischio)
        return s

    def stato(self) -> dict:
        t = lambda x: {k: getattr(x, k) for k in _CAMPI}
        return {"trade": t(self.trade), "controllo": t(self.controllo), "usa_modello": self.usa_modello, "uscita": self.uscita,
                "uscita_controllo": self.uscita_controllo, "fatte_fino": self.fatte_fino, "ultima_decisione": self.ultima_decisione}

    @classmethod
    def da(cls, x: dict) -> "Seguito":
        def t(v: dict) -> Trade:
            y = Trade(v["lato"], v["t0"], v["prezzo"], v["rischio"] / STOP_ATR)
            for k in _CAMPI:
                setattr(y, k, v[k])
            return y
        s = cls(t(x["trade"]), t(x["controllo"]), x["usa_modello"])
        s.uscita, s.uscita_controllo = (Uscita(*x[k]) if x[k] else None for k in ("uscita", "uscita_controllo"))
        s.fatte_fino, s.ultima_decisione = x["fatte_fino"], x["ultima_decisione"]
        return s

    def avanza(self, candele: pl.DataFrame, chiusure: list[int], giudica: Callable[[int, dict], tuple[float, float] | None] | None) -> None:
        """Lavora le candele da 1 minuto nuove. A ogni chiusura della candela di riferimento chiede il giudizio; se non è
        ancora disponibile si ferma lì e riprende al giro dopo."""
        t, attese = self.trade, [c for c in chiusure if c > self.ultima_decisione]
        for ts, o, h, l, c in candele.select("ts", "o", "h", "l", "c").iter_rows():
            if ts <= self.fatte_fino:
                continue
            while attese and attese[0] <= ts:
                ct = attese[0]
                if self.uscita is None and giudica:
                    g = giudica(ct, {"r_ora": t.r(o), "mfe_r": t.mfe_r, "mae_r": t.mae_r, "ore_aperto": (ct - t.t0) / H1, "ore_senza_record": (ct - t.record_ts) / H1})
                    if g is None:
                        return
                    t.decidi(target=t.prezzo + t.lato * g[1] * t.rischio, chiudi=g[0] < 0)
                    self.decisioni.append((ct, *g))
                self.ultima_decisione = attese.pop(0)
            if self.uscita is None:
                self.uscita = t.candela(ts, o, h, l, c)
            if self.uscita_controllo is None:
                self.uscita_controllo = self.controllo.candela(ts, o, h, l, c)
            self.fatte_fino = ts
            if self.uscita and self.uscita_controllo:
                return

    def risultato(self, u: Uscita, costo_lato: float, funding: pl.DataFrame | None, prezzo_a: Callable[[int], float]) -> dict:
        """In R, al netto di commissioni, spread, slittamento e funding pagato fra ingresso e uscita."""
        t = self.trade
        lordo, costi = t.r(u.prezzo), -costo_lato * (t.prezzo + u.prezzo) / t.rischio
        f = 0.0 if funding is None else -t.lato * sum(r * prezzo_a(q) for q, r in funding.select("ts", "rate").iter_rows() if t.t0 < q <= u.ts) / t.rischio
        return {"r_lordo": lordo, "r_costi": costi, "r_funding": f, "r_netto": lordo + costi + f}
