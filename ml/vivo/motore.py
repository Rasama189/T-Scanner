"""Il ciclo che fa lavorare il modulo da solo: candele nuove, occasioni, giudizio, trade aperti e chiusi. Solo paper."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import polars as pl

from ml import settings
from ml.giudice import candidati, costi, insieme, variabili as V
from ml.vivo import casuali_vivo, conti, modelli, perche
from ml.vivo.archivio import Archivio
from ml.vivo.conti import Seguito
from ml.vivo.mercato import Mercato, recenti
from ml.vivo.okx import Errore, Okx

M1, M15, H1, DAY = 60_000, 900_000, 3_600_000, 86_400_000
ATTESA_CANDELA, ATTESA_BORSA = 8_000, 5 * DAY
VECCHIE = 2 * M15 + 10 * M1  # due candele di ritardo, più il tempo di un giro
CALIBRAZIONE, SCARTO_MASSIMO = 200, 0.10
log = logging.getLogger("ml.motore")


def base(key: str) -> str:
    return key.split("-")[0]


class Motore:
    def __init__(self, root: Path = settings.DATA, okx: Okx | None = None, mercato: Mercato | None = None, archivio: Archivio | None = None,
                 versioni: dict | None = None, ora=lambda: int(time.time() * 1000)):
        self.root, self.ora, self.blocco = root, ora, threading.RLock()
        self.okx = okx or Okx()
        self.mercato = mercato or Mercato(root, self.okx)
        self.archivio = archivio or Archivio(root / "vivo" / "ml.db")
        self.versioni = versioni or {g: modelli.Versione.leggi(modelli.in_uso(root) / g) for g in modelli.GRUPPI}
        self.costi = settings.load()["costi"]
        self.xp: dict[str, dict] = {}
        self.xp_ts = 0
        self.pronto = {"crypto": 0, "altri": 0}  # ultimo quarto d'ora con tutte le candele aggiornate
        self.quarto_fatto = self.minuto_fatto = self.ora_fatta = 0
        self.guasti: dict[str, str] = {}
        self.viste: dict[tuple[str, str], int] = {}  # strumento e candela: ultima chiusura in cui si sono cercati i segnali
        self.casuali: list | None = None
        self.seguiti: dict[int, tuple[dict, Seguito]] = {r["id"]: (r, Seguito.da(r["stato"])) for r in self.archivio.da_seguire()}
        if self.archivio.leggi("inizio") is None:
            self.archivio.scrivi("inizio", ora())

    def gruppo(self, key: str) -> str:
        return "crypto" if self.mercato.classe(key) == "crypto" else "altri"

    # -------------------------------------------------------------- stato
    def sospeso(self) -> str | None:
        """Perché non si aprono nuovi trade, in parole; None se va tutto bene."""
        fino = self.pronto["crypto"]
        if self.ora() - fino > VECCHIE:
            return "le candele sono in ritardo" if fino else "sto ancora leggendo le candele"
        r = self.archivio.righe("SELECT prob, r_netto FROM trade WHERE uscita_ts IS NOT NULL ORDER BY uscita_ts DESC LIMIT ?", CALIBRAZIONE)
        if len(r) == CALIBRAZIONE and abs(sum(x["prob"] for x in r) - sum(x["r_netto"] > 0 for x in r)) / len(r) > SCARTO_MASSIMO:
            return "le probabilità dichiarate si sono allontanate troppo dalla realtà"
        return None

    # -------------------------------------------------------------- ciclo
    def giro(self) -> None:
        """Un passo del ciclo; quello che non riesce si riprova al passo dopo."""
        self.prezzi()
        adesso = self.ora()
        q = adesso // M15 * M15
        if q > self.quarto_fatto and adesso >= q + ATTESA_CANDELA:
            self.quarto(q)
        m = self.ora() // M1
        if m > self.minuto_fatto:
            self.minuto_fatto = m
            self.segui_tutti()
            self.riprendi_attese()
        if adesso - self.ora_fatta > H1:
            self.ora_fatta = adesso
            with self.blocco:
                self.mercato.salva()
                self.casuali = casuali_vivo.banda(self)

    def prezzi(self) -> None:
        if self.ora() - self.xp_ts >= 10_000:
            try:
                self.xp, self.xp_ts = self.okx.xperp(), self.ora()
                self.guasti.pop("prezzi", None)
            except Errore as e:
                self.guasti["prezzi"] = str(e)

    def _da_leggere(self) -> dict[str, list[str]]:
        """Strumenti da aggiornare: universo e trade aperti. A borsa chiusa non ci sono candele nuove da leggere."""
        aperti = {r["key"] for r, _ in self.seguiti.values()}
        crypto = [*sorted(self.mercato.rango, key=self.mercato.rango.get)]
        crypto += [k for k in sorted(aperti) if self.gruppo(k) == "crypto" and k not in self.mercato.rango]
        adesso, altri = self.ora(), []
        for b in sorted(self.mercato.classi):
            s = self.mercato.orari.di(b)
            viva = s.filter((pl.col("a") > adesso - H1) & (pl.col("da") <= adesso)).height > 0
            if viva or f"{b}-USDT-SWAP" not in self.mercato.serie:
                altri.append(f"{b}-USDT-SWAP")
        return {"crypto": crypto, "altri": altri}

    def quarto(self, q: int) -> None:
        with self.blocco:
            try:
                if self.mercato.aggiorna_universo(self.ora()):
                    log.info("universo del mese: %d crypto", len(self.mercato.rango))
            except Errore as e:
                self.guasti["universo"] = str(e)
                return
            self.guasti.pop("universo", None)
            self.mercato.orari.aggiorna(self.ora())
        tutto_bene = True
        for g, keys in self._da_leggere().items():
            falliti = []
            for k in keys:
                try:
                    with self.blocco:
                        self.mercato.aggiorna(k, self.ora())
                except Errore as e:
                    falliti.append(k)
                    log.warning("candele di %s: %s", k, e)
                time.sleep(0.002)  # lascia entrare chi aspetta il blocco
            if len(falliti) <= len(keys) // 10:  # qualche asset muto non ferma gli altri
                self.pronto[g] = q
                self.guasti.pop(g, None)
            else:
                self.guasti[g] = f"{len(falliti)} asset su {len(keys)} senza candele nuove"
                tutto_bene = False
                continue
            self.valuta([k for k in keys if k not in falliti])
            if g == "crypto":
                self.segui_tutti()
        if tutto_bene:
            self.quarto_fatto = q

    # -------------------------------------------------------------- occasioni
    def valuta(self, keys: list[str]) -> None:
        """Trova i segnali nuovi, li giudica e decide, partendo da quelli con il voto più alto."""
        nuove: list[dict] = []
        for k in keys:
            try:
                with self.blocco:
                    nuove += self._giudica(k)
            except Exception:  # un asset con dati strani non deve fermare tutti gli altri
                log.exception("giudizio su %s", k)
            time.sleep(0.002)
        for o in sorted(nuove, key=lambda o: (o["t"], -o["atteso"])):
            with self.blocco:
                self._registra(o)

    def _giudica(self, k: str) -> list[dict]:
        adesso, classe = self.ora(), self.mercato.classe(k)
        b = self.mercato.barre(k)
        if classe == "crypto" and k not in self.mercato.rango or b["1h"].height < 30:
            return []
        fine = {n: int(x["close_ts"][-1]) for n, x in b.items() if x.height}
        nuove = {n: x for n, x in recenti(b).items() if fine.get(n, 0) > self.viste.get((k, n), adesso - DAY)}  # solo le candele appena chiuse
        c = candidati.trova(nuove, classe).filter((pl.col("t") > adesso - DAY) & (pl.col("t") <= adesso))
        self.viste.update({(k, n): fine[n] for n in nuove})
        if c.is_empty():
            return []
        note = {(r["t"], r["fonte"], r["lato"]) for r in self.archivio.righe("SELECT t, fonte, lato FROM occasioni WHERE asset=? AND t>?", base(k), adesso - DAY)}
        c = insieme._con_atr(c, b).with_columns(rango=pl.lit(self.mercato.rango.get(k), pl.Int64)).filter(pl.col("atr") > 0)
        c = c.filter(pl.Series([(t, f, l) not in note for t, f, l in c.select("t", "fonte", "lato").iter_rows()], dtype=pl.Boolean))
        if c.is_empty():
            return []
        v = self.mercato.variabili(c, k, adesso)
        g = self.versioni[self.gruppo(k)].ingresso(v)
        return [dict(t=r["t"], asset=base(k), key=k, lato=r["lato"], fonte=r["fonte"], rif=r["rif"], prezzo=r["prezzo"], atteso=j["atteso"], prob=j["prob"],
                     spinta=j["spinta"], variabili=x | {"_atr": r["atr"] / r["prezzo"]})
                for r, j, x in zip(c.to_dicts(), g.to_dicts(), v.to_dicts())]

    def _registra(self, o: dict) -> None:
        i = self.archivio.occasione(**o, motivo="tardi")
        if i is not None:
            self._decidi(o | {"id": i}, self.ora() - o["t"])

    def riprendi_attese(self) -> None:
        """Segnali arrivati a borsa chiusa: si decide all'apertura, come nello storico."""
        for o in self.archivio.righe("SELECT * FROM occasioni WHERE motivo='attesa'"):
            with self.blocco:
                if self.ora() - o["t"] > ATTESA_BORSA:
                    self.archivio.decidi(o["id"], "tardi", None)
                elif self.mercato.orari.aperta(o["asset"], self.ora()):
                    da = self.mercato.orari.di(o["asset"]).filter(pl.col("da") <= self.ora())["da"][-1]
                    self._decidi(o, self.ora() - max(da, o["t"]))

    def conto(self, nome: str) -> conti.Conto:
        aperti = [(r["asset"], r["valore"]) for r, s in self.seguiti.values() if r["conto"] == nome and s.uscita is None]
        return conti.Conto(nome, self.archivio.capitale(nome), aperti)

    def _decidi(self, o: dict, eta: int) -> None:
        self.prezzi()
        crypto, x = self.gruppo(o["key"]) == "crypto", self.xp.get(o["asset"])
        aperta = crypto or self.mercato.orari.aperta(o["asset"], self.ora())
        if not aperta and eta <= conti.TARDI:
            return self.archivio.decidi(o["id"], "attesa", None)
        com = dict(atteso=o["atteso"], eta=eta, sospeso=self.sospeso() is not None or self.ora() - self.xp_ts > M1, aperta=aperta,
                   storia=self.mercato.storia_sufficiente(o["key"], self.ora()), volume=x["usd24h"] if x else 0.0, spread=x["spread_pct"] if x else 99.0)
        primo = None
        for nome in ("principale", "esplorazione"):
            if nome == "esplorazione" and not conti.pescata(o["asset"], o["t"], o["fonte"], o["lato"]):
                break
            m = conti.scarto(nome, **com)
            if m is None:
                prezzo = (x["bid"] + x["ask"]) / 2
                atr = o["variabili"]["_atr"] * prezzo
                m, rischio, valore = self.conto(nome).dimensiona(o["asset"], prezzo, atr)
                if m is None:
                    self._apri(nome, o, x, prezzo, atr, rischio, valore)
                    return self.archivio.decidi(o["id"], primo or "preso", nome)
            primo = primo or m
        self.archivio.decidi(o["id"], primo, None)

    def _apri(self, nome: str, o: dict, x: dict, prezzo: float, atr: float, rischio: float, valore: float) -> None:
        g, adesso = self.gruppo(o["key"]), self.ora()
        v = self.versioni[g]
        s = Seguito.apri(o["lato"], adesso, prezzo, atr, o["spinta"] if g == "crypto" or nome == "esplorazione" else None)
        try:
            prima = self.okx.candele(x["inst"], "15m", adesso - 30 * H1, adesso).select("ts", "o", "h", "l", "c").rows()
        except Errore:
            prima = []
        riga = pl.DataFrame([{k: o["variabili"].get(k) for k in V.INGRESSO}], infer_schema_length=1)
        r = dict(conto=nome, occasione=o["id"], asset=o["asset"], inst=x["inst"], key=o["key"], classe=self.mercato.classe(o["key"]), lato=o["lato"], fonte=o["fonte"],
                 rif=o["rif"], t0=adesso, ingresso=prezzo, atr=atr, costo_lato=costi.lato(x["spread_pct"], self.costi), rischio=rischio, valore=valore,
                 atteso=o["atteso"], prob=o["prob"], motivi=perche.motivi(v.r, riga), prima=prima, stato=s.stato(), versione=v.info["nome"])
        i = self.archivio.trade(**r)
        self.seguiti[i] = (self.archivio.righe("SELECT * FROM trade WHERE id=?", i)[0], s)
        log.info("%s: aperto %s %s a %s (atteso %+.3f R)", nome, "long" if o["lato"] > 0 else "short", o["asset"], prezzo, o["atteso"])

    # -------------------------------------------------------------- trade aperti
    def segui_tutti(self) -> None:
        for i in list(self.seguiti):
            try:
                with self.blocco:
                    self._segui(i)
                self.guasti.pop(f"trade {i}", None)
            except Errore as e:
                self.guasti[f"trade {i}"] = str(e)
            except Exception:
                log.exception("trade %d", i)

    def _chiusure(self, r: dict, da: int, a: int) -> list[int]:
        if self.gruppo(r["key"]) == "crypto":
            ms = {"1h": H1, "4h": 4 * H1, "1d": DAY}[r["rif"]]
            return list(range(da // ms * ms + ms, a + 1, ms))
        return self.mercato.barre(r["key"])[r["rif"]].filter(pl.col("close_ts").is_between(da + 1, a))["close_ts"].to_list()

    def _tenuta(self, r: dict, ct: int, st: dict) -> tuple[float, float] | None:
        g = self.gruppo(r["key"])
        if self.pronto[g] < ct or r["key"] not in self.mercato.serie:
            return None
        q = pl.DataFrame([{"t": ct, "lato": r["lato"], "fonte": r["fonte"], "rif": r["rif"], "rango": self.mercato.rango.get(r["key"])}],
                         schema={"t": pl.Int64, "lato": pl.Int64, "fonte": pl.String, "rif": pl.String, "rango": pl.Int64})
        v = self.mercato.variabili(q, r["key"], self.ora()).with_columns(**{k: pl.lit(float(x)) for k, x in st.items()})
        x = self.versioni[g].tenuta(v)
        return float(x["residuo"][0]), float(x["target"][0])

    def _segui(self, i: int) -> None:
        r, s = self.seguiti[i]
        adesso = self.ora()
        da = max(s.fatte_fino + 1, s.t0)
        da = -(-da // M1) * M1
        if da + M1 > adesso:
            return
        d = self.okx.candele(r["inst"], "1m", da, adesso)
        if s.usa_modello and s.uscita is None:  # le candele dopo una chiusura aspettano il giudizio di quella chiusura
            d = d.filter(pl.col("ts") < self.pronto[self.gruppo(r["key"])] + M15)
        if d.is_empty():
            return
        prima, chiuso, controllo = s.fatte_fino, s.uscita, s.uscita_controllo
        s.avanza(d, self._chiusure(r, s.ultima_decisione, int(d["ts"][-1])) if s.usa_modello else [], (lambda ct, st: self._tenuta(r, ct, st)) if s.usa_modello else None)
        self.archivio.candele(i, d.filter(pl.col("ts") <= s.fatte_fino))
        self.archivio.decisioni(i, s.decisioni)
        s.decisioni = []
        cambia: dict = {"stato": s.stato()}
        if s.fatte_fino - prima > 20 * M1 and prima > s.t0:
            cambia["ricostruito"] = 1
        if s.uscita and not chiuso:
            f = s.risultato(s.uscita, r["costo_lato"], self._funding(r), self._prezzo_a(i))
            cambia |= dict(uscita_ts=s.uscita.ts, uscita=s.uscita.prezzo, motivo=s.uscita.motivo, **f)
            log.info("%s: chiuso %s (%s) %+.2f R", r["conto"], r["asset"], s.uscita.motivo, f["r_netto"])
        if s.uscita_controllo and not controllo:
            f = s.risultato(s.uscita_controllo, r["costo_lato"], self._funding(r), self._prezzo_a(i))
            cambia |= dict(c_ts=s.uscita_controllo.ts, c_motivo=s.uscita_controllo.motivo, c_r=f["r_netto"])
        self.archivio.aggiorna(i, **cambia)
        r.update({k: v for k, v in cambia.items() if k != "stato"})
        if s.uscita and s.uscita_controllo:
            del self.seguiti[i]

    def _funding(self, r: dict) -> pl.DataFrame:
        return self.okx.funding(r["inst"])

    def _prezzo_a(self, i: int):
        p = self.archivio.percorso(i)
        return lambda t: float(p["c"][max(0, p["ts"].search_sorted(t, "left") - 1)])
