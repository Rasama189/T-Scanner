"""Mette insieme previsioni, esiti, conto e ingressi casuali e applica i criteri. Solo periodo visibile."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.dati import spreads
from ml.giudice import blocchi, casuali, conto, criteri, insieme, modello
from ml.giudice.prova import cartella

ORDINI = 20  # volte in cui lo stesso conto prende i segnali senza giudice, a parità di istante in ordine casuale
SPREAD_MASSIMO, VOLUME_MINIMO = 0.06, 1e6  # filtro del conto principale
ESITO = ["ingresso_ts", "ingresso", "uscita_ts", "motivo", "ore", "r_lordo", "r_costi", "r_funding", "r_netto", "r_stress", "mfe_r", "mae_r"]


def confronta_uscite(d: pl.DataFrame) -> dict:
    x = (d["r_modello"] - d["r_netto"]).to_numpy()
    basso, alto = criteri.intervallo(x, d["t"].to_numpy(), 0.95)
    return {"controllo": d["r_netto"].mean(), "modello": d["r_modello"].mean(), "differenza": float(x.mean()), "basso": basso, "alto": alto, "usa_modello": basso > 0}


def fasce(d: pl.DataFrame, col: str = "grezzo", n: int = 5) -> pl.DataFrame:
    """Occasioni divise in n fasce uguali secondo il giudizio, blocco per blocco: se il giudice sa scegliere, l'ultima rende di più."""
    posto = ((pl.col(col).rank("ordinal") - 1) * n // pl.len()).over("blocco") + 1
    return d.with_columns(fascia=posto.cast(pl.Int64)).group_by("fascia").agg(pl.len().alias("righe"), pl.col("r_lordo", "r_netto").mean()).sort("fascia")


def auc(p: np.ndarray, y: np.ndarray) -> float:
    """Probabilità che un trade vinto abbia ricevuto un voto più alto di uno perso. 0,5 = a caso."""
    r, n1 = pl.Series(p).rank("average").to_numpy(), y.sum()
    return float((r[y > 0].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1)))


def carica(root: Path, gruppo: str) -> pl.DataFrame:
    """Previsioni (calibrazione e prova) con gli esiti delle due uscite; quelli del modello hanno `m_` davanti."""
    c, dove = insieme.leggi(gruppo, root=root), cartella(root, gruppo)
    c = c.select("id", "asset", "dati", "t", "lato", "fonte", "rif", "atr", *ESITO)
    u = pl.read_parquet(dove / "uscite.parquet").select("n", *(pl.col(x).alias(f"m_{x}") for x in ESITO))
    return pl.read_parquet(dove / "previsioni.parquet").join(c, on="id").join(u, on="n").sort("t", "id").with_columns(r_modello="m_r_netto")


def con_uscita_del_modello(d: pl.DataFrame) -> pl.DataFrame:
    """Esiti del modello al posto di quelli di controllo, e probabilità ricalibrate sui 2 mesi prima di ogni prova."""
    d = d.with_columns(**{x: pl.col(f"m_{x}") for x in ESITO})
    out = []
    for _, x in sorted(d.partition_by("blocco", as_dict=True).items()):
        ca = x.filter(pl.col("uso") == "calibra")
        w = modello.platt(ca["prob_grezza"].to_numpy(), (ca["r_netto"] > 0).cast(pl.Float64).to_numpy())
        out.append(x.with_columns(prob=pl.Series(modello.applica_platt(w, x["prob_grezza"].to_numpy()))))
    return pl.concat(out)


def liquidi(root: Path) -> list[str]:
    """Asset il cui X-Perp oggi passerebbe il filtro del conto principale."""
    return sorted({k.split("-")[0] for k, m in spreads.medians(root / "spread.db").items()
                   if m["spread_pct"] <= SPREAD_MASSIMO and m["usd24h"] >= VOLUME_MINIMO})


def senza_giudice(d: pl.DataFrame) -> tuple[float, float]:
    """Lo stesso conto che prende i segnali come arrivano: rendimento medio e capitale finale, media di 20 ordini a caso."""
    r = []
    for s in range(ORDINI):
        x = conto.simula(d.with_columns(atteso=pl.Series(np.random.default_rng(s).random(d.height))), soglia=None)
        r.append((x["r_netto"].mean(), conto.curva(x)["capitale"][-1]))
    return tuple(float(v) for v in np.mean(r, axis=0))


def probabilita(p: pl.DataFrame, n: int = 3) -> pl.DataFrame | None:
    """Trade presi in n fasce di probabilità dichiarata: media dichiarata, frequenza reale, quanti."""
    if p.height < 50 * n:
        return None
    f = p.with_columns(f=(pl.col("prob").rank("ordinal") - 1) * n // pl.len(), v=(pl.col("r_netto") > 0).cast(pl.Float64))
    return f.group_by("f").agg(pl.col("prob").mean(), pl.col("v").mean(), n=pl.len()).sort("f").drop("f")


def calcola(gruppo: str, root: Path = settings.DATA) -> dict:
    tutto = carica(root, gruppo)
    prova = tutto.filter(pl.col("uso") == "prova")
    principale = "okx" if gruppo == "crypto" else "yahoo"
    uscite = confronta_uscite(prova.filter(pl.col("dati") == principale))
    if uscite["usa_modello"]:
        prova = con_uscita_del_modello(tutto).filter(pl.col("uso") == "prova")
    d = prova.filter(pl.col("dati") == principale)
    presi, n = conto.simula(d), len(blocchi.schema(gruppo))
    libero, capitale_libero = senza_giudice(d)
    if uscite["usa_modello"] and gruppo != "crypto":
        raise NotImplementedError("ingressi casuali con l'uscita del modello: solo crypto, per ora")
    caso = casuali.simulazioni(casuali.pesca_col_modello(root, presi) if uscite["usa_modello"] else casuali.pesca(root, gruppo, presi))
    crit = criteri.valuta(presi, n, float(d["r_netto"].mean()), libero, caso)
    return {"gruppo": gruppo, "blocchi": n, "uscite": uscite, "prova": d, "presi": presi, "criteri": crit, "superato": all(c.passa for c in crit),
            "libero": libero, "capitale_libero": capitale_libero, "caso": caso, "fasce": fasce(d), "liquidi": liquidi(root),
            "auc": auc(d["prob_grezza"].to_numpy(), (d["r_netto"] > 0).cast(pl.Int64).to_numpy()),
            "prob_fasce": probabilita(presi), "accettate": d.filter(pl.col("atteso") >= 0.05), "okx": prova.filter(pl.col("dati") == "okx") if gruppo == "altri" else None}
