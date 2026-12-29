"""Il parere su un trade con lo stop e il target di chi lo chiede: per “Analizza il trade” e per i trade aperti da Leo."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.giudice import costi, criteri, variabili as V, verdetto
from ml.vivo import analisi, perche
from ml.vivo.analisi import Analista
from ml.vivo.parole import GRUPPI as PAROLE

H1, DAY = 3_600_000, 86_400_000
GRUPPI = {**{k: v for k, v in PAROLE.items() if k != "segnale"},
          "tuo": ("I tuoi livelli", {"sl_atr": "quanto è lontano lo stop", "tp_atr": "quanto è lontano il target", "caso": "il rapporto fra i due",
                                     "lato": "se è long o short", "classe": "che tipo di asset è"})}


# ------------------------------------------------------------------ quanto ci si può fidare
def riassunto(d: pl.DataFrame, n: int = 8) -> dict:
    """Dalla prova in avanti: probabilità dichiarata contro realtà, e quanto rendono i momenti che giudica migliori e peggiori."""
    f = d.with_columns(f=(pl.col("prob").rank("ordinal") - 1) * n // pl.len()).group_by("f").agg(pl.col("prob").mean(), pl.col("vinto").mean(), n=pl.len()).sort("f")
    basso, alto = d.filter(pl.col("previsto") <= d["previsto"].quantile(0.2)), d.filter(pl.col("previsto") >= d["previsto"].quantile(0.8))
    ci = {k: criteri.intervallo(x["lordo"].to_numpy(), x["t"].to_numpy(), 0.95) for k, x in (("basso", basso), ("alto", alto))}
    return {"righe": d.height, "alto": float(alto["lordo"].mean()), "basso": float(basso["lordo"].mean()), "ci_alto": ci["alto"], "ci_basso": ci["basso"],
            "utile": ci["alto"][0] > 0 > ci["basso"][1],
            "fasce": [{"dichiarata": p, "reale": v, "trade": k} for _, p, v, k in f.iter_rows()]}


def rapporto(root: Path = settings.DATA) -> str:
    """Scrive `prova.json` per la scheda e restituisce il rapporto in italiano."""
    from ml.giudice.rapporto import _n
    P, R = (lambda v: f"{_n(v * 100, 0)}%"), (lambda v: f"{_n(v, 2, True)} R")
    out, L = {}, ["# “Analizza il trade”: quanto ci si può fidare", "", f"Generato il {datetime.now():%Y-%m-%d %H:%M}.", "",
                  "Il modello ha imparato da istanti a caso, long e short, con stop e target a caso, ed è stato provato su mesi che non aveva mai visto. "
                  "1 R = quanto si rischia, cioè la distanza dallo stop. I mesi sigillati non sono stati usati.", ""]
    for g, nome in (("crypto", "Crypto"), ("altri", "Azioni, ETF, indici e materie prime")):
        d = pl.read_parquet(analisi.cartella(root, g) / "prova.parquet")
        x = out[g] = riassunto(d)
        con = d.filter(pl.col("tp_atr").is_not_null())
        v = (con["vinto"] > 0).cast(pl.Int64).to_numpy()
        L += [f"## {nome}", "", f"{_n(d.height, 0)} trade di prova.", "",
              f"- **Prima dei costi un ingresso a caso rende {R(d['lordo'].mean())}:** vicino a zero, come deve essere. I costi valgono in media {R(-d['costo'].mean())}.",
              f"- **Riconosce i momenti?** Il quinto che giudica migliore ha reso {R(x['alto'])} prima dei costi (da {R(x['ci_alto'][0])} a {R(x['ci_alto'][1])}), "
              f"il peggiore {R(x['basso'])} (da {R(x['ci_basso'][0])} a {R(x['ci_basso'][1])}). "
              + ("Sì, un po': la differenza non è fortuna." if x["utile"] else "**No:** qui il parere sulla direzione non vale, e il popup conta solo i costi."),
              f"- **Dopo i costi** anche il quinto migliore resta a {R((lambda a: (a['lordo'] - a['costo']).mean())(d.filter(pl.col('previsto') >= d['previsto'].quantile(0.8))))}: riconoscere un po' i momenti non basta a guadagnare.",
              f"- Vincenti riconosciuti: {_n(verdetto.auc(con['prob'].to_numpy(), v), 3)}; con la sola distanza di stop e target {_n(verdetto.auc(con['caso'].to_numpy(), v), 3)}. "
              "Quasi tutto quello che si può dire sulla probabilità dipende da dove stanno i livelli.", "",
              "| Diceva | È successo | Trade |", "|---|---|---|", *(f"| {P(f['dichiarata'])} | {P(f['reale'])} | {_n(f['trade'], 0)} |" for f in x["fasce"]), ""]
    L += ["## Da tenere a mente", "", "- Il parere è una media su tanti trade simili, non una previsione su quel trade.",
          "- Impara da ingressi in momenti qualunque: non conosce notizie, libro ordini né il motivo per cui si vuole entrare.",
          "- Stop e target sono contati al loro prezzo: nei movimenti violenti lo stop vero è peggiore.",
          "- Un trade si considera chiuso dopo 10 giorni anche se non ha toccato nessun livello.", ""]
    (root / "vivo" / "analisi" / "prova.json").write_text(json.dumps(out), encoding="utf-8")
    return "\n".join(L)


# ------------------------------------------------------------------ parere
class Consulente:
    def __init__(self, analisti: dict, prova: dict, cfg_costi: dict):
        self.analisti, self.prova, self.costi = analisti, prova, cfg_costi

    @classmethod
    def leggi(cls, root: Path = settings.DATA) -> "Consulente":
        p = root / "vivo" / "analisi"
        return cls({g: Analista.leggi(p / g / "modello") for g in ("crypto", "altri")}, json.loads((p / "prova.json").read_text(encoding="utf-8")), settings.load()["costi"])

    def _barre(self, m, key: str, adesso: int) -> tuple[dict[str, pl.DataFrame], bool]:
        """Candele note e se il mercato è fra quelli seguiti. Per gli altri si leggono al momento, senza tenerle."""
        if key in m.serie:
            return m.barre(key), True
        ore, giorni = (m.okx.candele(key, bar, adesso - quanto, adesso) for bar, quanto in (("1H", 62 * DAY), ("1Dutc", 280 * DAY)))
        if ore.height < 60:
            raise ValueError(f"{key.split('-')[0]}: troppo pochi dati per dire qualcosa.")
        c = ["ts", "close_ts", "o", "h", "l", "c", "vol"]
        return {"1h": ore.select(c), "1d": giorni.select(c)}, False

    def chiedi(self, m, adesso: int, inst: str, lato: int, prezzo: float, sl: float | None, tp: float | None, rischio: float, spread_pct: float) -> dict:
        errore = analisi.controlla(lato, prezzo, sl, tp)
        if errore:
            raise ValueError(errore)
        key = f"{inst.split('-')[0]}-USDT-SWAP"
        classe = m.classe(key)
        g = "crypto" if classe == "crypto" else "altri"
        b, _ = self._barre(m, key, adesso)
        ore = b["1h"]
        atr = float(V.atr(ore)[-1] / ore["c"][-1]) * prezzo
        q = pl.DataFrame({"t": [int(ore["close_ts"][-1])], "lato": [lato], "fonte": [None], "rif": ["1h"], "rango": [m.rango.get(key)]},
                         schema={"t": pl.Int64, "lato": pl.Int64, "fonte": pl.String, "rif": pl.String, "rango": pl.Int64})
        v = V.calcola(q, b, m.mercato(g == "crypto"), m.funding(key, adesso), classe)
        prova, costo_lato = self.prova[g], costi.lato(spread_pct, self.costi)
        tuo = self._stima(g, v, lato, prezzo, sl, tp, atr, costo_lato, prova["utile"])
        riga = tuo.pop("_riga")
        larghi = [{"sl": s} | {k: x[k] for k in ("prob", "netto", "costo")} for f in (1.5, 2.0)
                  if (s := prezzo - lato * abs(prezzo - sl) * f) > 0 for x in [self._stima(g, v, lato, prezzo, s, tp, atr, costo_lato, prova["utile"])]]
        f = prova["fasce"]  # cosa è successo nella prova quando diceva questa probabilità, fra le due fasce più vicine
        fascia = {"dichiarata": tuo["prob"], "reale": float(np.interp(tuo["prob"], [x["dichiarata"] for x in f], [x["reale"] for x in f])),
                  "trade": min(f, key=lambda x: abs(x["dichiarata"] - tuo["prob"]))["trade"]}
        return {"inst": inst, "asset": inst.split("-")[0], "classe": classe, "lato": lato, "prezzo": prezzo, "sl": sl, "tp": tp, "rischio": rischio, "atr": atr, **tuo,
                "rapporto": abs(tp - prezzo) / abs(prezzo - sl) if tp else None, "reale": fascia, "utile": prova["utile"], "alto": prova["alto"], "basso": prova["basso"], "provati": prova["righe"],
                "motivi": perche.motivi(self.analisti[g].g, riga, GRUPPI) if prova["utile"] else None, "alternative": larghi,
                "candela": int(ore["close_ts"][-1])}

    def _stima(self, g: str, v: pl.DataFrame, lato: int, prezzo: float, sl: float, tp: float | None, atr: float, costo_lato: float, utile: bool) -> dict:
        dist = abs(prezzo - sl)
        sl_atr, tp_atr = dist / atr, abs(tp - prezzo) / atr if tp else None
        dentro = lambda x, lim: float(np.clip(x, *lim))
        s, t = dentro(sl_atr, analisi.SL), dentro(tp_atr, analisi.TP) if tp else None
        riga = v.with_columns(sl_atr=pl.lit(s), tp_atr=pl.lit(t, pl.Float64), caso=pl.lit(s / (s + t) if tp else None, pl.Float64))
        x = self.analisti[g].giudica(riga).row(0, named=True)
        costo, lordo = 2 * costo_lato * prezzo / dist, x["lordo"] if utile else 0.0
        return {"prob": x["prob"], "caso": sl_atr / (sl_atr + tp_atr) if tp else None, "lordo": lordo, "costo": costo, "netto": lordo - costo, "sl_atr": sl_atr, "tp_atr": tp_atr,
                "fuori_misura": s != sl_atr or (tp is not None and t != tp_atr), "_riga": riga}
