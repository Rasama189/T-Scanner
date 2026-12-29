"""La prova storica della tappa 3 nella forma che serve alla scheda (`data/ml/vivo/storico.json`). Si calcola una volta."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.giudice import blocchi, casuali, conto, criteri, verdetto
from ml.giudice.prova import cartella
from ml.vivo.parole import GRUPPI

DOMANDE = [("Guadagna dopo i costi?", "Sopra zero anche nel caso sfavorevole"), ("Guadagna con continuità?", "Almeno 60 periodi su 100"),
           ("Regge a costi più alti?", "Sopra zero con costi × 1,5"), ("Fa meglio del caso?", "Meglio di 95 prove casuali su 100"),
           ("Serve davvero il giudice?", "Meglio che prendere ogni segnale"), ("Le sue percentuali sono vere?", "Al massimo 5 punti di scarto"),
           ("Il risultato è di tanti trade?", "300 trade, nessuno indispensabile")]
PROVE = {"crypto": ("Crypto", "Prova da agosto 2023 a giugno 2026, su mesi che il giudice non aveva mai visto."),
         "altri": ("Azioni e materie", "Prova da aprile 2025 a settembre 2026, con i prezzi di Yahoo, su mesi mai visti.")}
_r = lambda v: f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.2f}".replace(".", ",")
_p = lambda v: f"{v * 100:.0f}"


def ottenuto(c: criteri.Criterio) -> str:
    v = c.valore
    return [lambda: f"{_r(v['media'])} R a trade, ma può stare fra {_r(v['basso'])} e {_r(v['alto'])}", lambda: f"{_p(v['quota'])} su 100", lambda: f"{_r(v['media'])} R",
            lambda: f"{_p(v['battuti'])} su 100", lambda: f"{_r(v['media'])} R contro {_r(v['tutti'])} R", lambda: f"diceva {_p(v['dichiarata'])}%, è successo {_p(v['reale'])}%",
            lambda: re.sub(r"(\d)(?=(\d{3})+$)", r"\1.", f"{v['trade']:.0f}") + " trade" + (", ma senza i 5 migliori perde" if v["senza_migliori"] < 0 else "")][c.numero - 1]()


def curva(presi: pl.DataFrame, esiti: pl.DataFrame, punti: int = 150) -> list[list[float]]:
    """istante, conto, e 5°, 50°, 95° percentile di 200 conti con ingressi a caso al posto di ogni trade."""
    p = presi.sort("uscita_ts", "asset")
    per = {k[0]: x["r_netto"].to_numpy() for k, x in esiti.partition_by("per", as_dict=True).items()}
    g = np.random.default_rng(3)
    m = np.array([g.choice(per[i], 200) if i in per else np.zeros(200) for i in p["id"].to_list()])
    q = np.quantile(conto.CAPITALE * np.cumprod(1 + 0.01 * m, axis=0), [0.05, 0.5, 0.95], axis=1)
    c, t = conto.curva(presi)["capitale"].to_numpy(), p["uscita_ts"].to_numpy()
    return [[int(t[i]), round(float(c[i]), 2), *(round(float(x[i]), 2) for x in q)] for i in np.unique(np.linspace(0, p.height - 1, punti).astype(int))]


def nota_idee(esito: dict | None, accese: tuple[str, ...]) -> str | None:
    """Com'è andato il tentativo della tappa 5, in una frase per il diario."""
    if not esito:
        return None
    c = esito["crypto"]
    return (f"Ha provato a proporre trade da solo, senza aspettare i segnali. Sulle crypto il conto di prova passava da {_r(c['segnali']['media'])} a {_r(c['insieme']['media'])} R a trade. "
            "Su azioni e materie prime comprava titoli che poi sono saliti, senza saper scegliere quando. " + ("Le idee sono accese su: " + ", ".join(accese) + "." if accese else "Le idee non sono accese."))


def costruisci(root: Path = settings.DATA) -> dict:
    out: dict = {"criteri": []}
    for g in ("crypto", "altri"):
        crypto, tutto = g == "crypto", verdetto.carica(root, g)
        d = (verdetto.con_uscita_del_modello(tutto) if crypto else tutto).filter((pl.col("uso") == "prova") & (pl.col("dati") == ("okx" if crypto else "yahoo")))
        presi = conto.simula(d)
        esiti = pl.read_parquet(cartella(root, g) / "casuali" / "esiti.parquet") if crypto else casuali.pesca(root, g, presi)
        c = criteri.valuta(presi, len(blocchi.schema(g)), float(d["r_netto"].mean()), verdetto.senza_giudice(d)[0], casuali.simulazioni(esiti))
        out["criteri"].append({"gruppo": g, "nome": PROVE[g][0], "prova": PROVE[g][1],
                               "voci": [{"nome": n, "serve": s, "ottenuto": ottenuto(x), "passa": bool(x.passa)} for (n, s), x in zip(DOMANDE, c)]})
        if crypto:
            f, info = verdetto.fasce(d), json.loads((cartella(root, g) / "ingressi.json").read_text(encoding="utf-8"))
            u = verdetto.confronta_uscite(tutto.filter(pl.col("uso") == "prova"))
            out |= {"curva": curva(presi, esiti),
                    "calibrazione": [{"dichiarata": a, "reale": b, "trade": n} for a, b, n in verdetto.probabilita(presi).iter_rows()],
                    "importanza": sorted(({"nome": nome, "quota": sum(i["importanza"][v] for i in info for v in var) / len(info)} for nome, var in GRUPPI.values()), key=lambda x: -x["quota"]),
                    "note": [f"Sa riconoscere le occasioni peggiori: quelle col voto più basso perdono in media {_r(abs(f['r_netto'][0]))[1:]} R.",
                             f"Non sa ancora scegliere bene le migliori: quelle col voto più alto rendono solo {_r(f['r_netto'][-1])} R.",
                             f"Sulle crypto le sue uscite rendono {_r(u['differenza'])[1:]} R a trade in più dell’uscita semplice. Sugli altri asset non l’ha dimostrato: lì il conto principale usa quella semplice."]}
    f = root / "giudice" / "idee" / "esito.json"
    if nota := nota_idee(json.loads(f.read_text(encoding="utf-8")) if f.exists() else None, ()):
        out["note"].append(nota)
    p = root / "vivo" / "storico.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
