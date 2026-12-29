"""Controlli della tappa 3 sui dati veri: cercano vantaggi finti prima di credere ai risultati."""
from __future__ import annotations

import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import polars as pl

from ml.dati import bars
from ml.giudice import blocchi, insieme, prova, regole
from ml.giudice.regole import DAY

FATTI = ["r_netto", "r_stress", "mfe_r"]


def mescolati(d: pl.DataFrame, gruppo: str, seme: int = 5) -> dict:
    """Tutta la catena su esiti rimescolati: il giudice non deve trovare niente."""
    i = np.random.default_rng(seme).permutation(d.height)
    m = d.with_columns(d[FATTI][i])
    p, info = prova.ingressi(m, gruppo)
    p = p.filter(pl.col("uso") == "prova").join(m.select("id", "r_netto"), on="id")
    return {"correlazione": float(np.corrcoef(p["grezzo"], p["r_netto"])[0, 1]), "b": float(np.mean([x["b"] for x in info])),
            "accettate": float((p["atteso"] >= 0.05).mean()), "righe": p.height}


def futuro(d: pl.DataFrame, gruppo: str, blocco: int = 2) -> tuple[bool, bool]:
    """Esiti assurdi da un blocco in poi: le previsioni fino a quel blocco non cambiano, quelle dopo sì."""
    b = blocchi.schema(gruppo)[blocco]
    folle = pl.when(pl.col("uscita_ts") >= b.prova[0]).then(50.0)
    x, y = (prova.ingressi(z, gruppo)[0] for z in (d, d.with_columns(folle.otherwise(pl.col(c)).alias(c) for c in FATTI)))
    fino = pl.col("blocco") <= blocco
    return x.filter(fino).equals(y.filter(fino)), not x.filter(~fino).equals(y.filter(~fino))


def _rifai_uscita(a: tuple[Path, dict, list[tuple]]) -> bool:
    root, r, giudizi = a
    m = bars.load(root, r["ingresso_ts"], r["ingresso_ts"] + 11 * DAY, [r["asset"]])
    t = regole.Trade(r["lato"], r["ingresso_ts"], m["o"][0], r["atr"])
    al = lambda x: t.prezzo + t.lato * t.rischio * x
    t.decidi(target=al(r["spinta"]))
    for ts, o, h, l, c in m.select("ts", "o", "h", "l", "c").iter_rows():
        while giudizi and giudizi[0][0] <= ts:
            _, residuo, target = giudizi.pop(0)
            t.decidi(target=al(target), chiudi=residuo < 0)
        u = t.candela(ts, o, h, l, c)
        if u:
            return (u.ts, u.motivo) == (r["m_uscita_ts"], r["m_motivo"]) and math.isclose(t.r(u.prezzo), r["m_r_lordo"], abs_tol=1e-9)
    return r["m_motivo"] == "fuori listino"


def uscite_rifatte(root: Path, d: pl.DataFrame, quanti: int = 96) -> tuple[int, int]:
    """Uscite del modello rifatte minuto per minuto con le regole che userà dal vivo."""
    c = d.sample(quanti, seed=21)
    g = pl.scan_parquet(sorted((prova.cartella(root, "crypto") / "giudizi").glob("*.parquet"))).filter(pl.col("n").is_in(c["n"].implode())).collect()
    lavori = [(root, r, g.filter(pl.col("n") == r["n"]).sort("t").select("t", "residuo", "target").rows()) for r in c.to_dicts()]
    with ProcessPoolExecutor(6) as ex:
        ok = list(ex.map(_rifai_uscita, lavori, chunksize=4))
    return sum(ok), len(ok)


def conto_coerente(p: pl.DataFrame) -> bool:
    """Mai più di 5 posizioni, mai due sullo stesso asset, mai oltre 3 volte il capitale; il capitale torna con la somma degli utili."""
    if p.is_empty():
        return True
    a, z, asset, q = (p[c].to_list() for c in ("ingresso_ts", "uscita_ts", "asset", "quota"))
    for i, t in enumerate(a):
        aperti = [j for j in range(i + 1) if z[j] > t or j == i]
        if len(aperti) > 5 or len({asset[j] for j in aperti}) < len(aperti) or sum(q[j] for j in aperti) > 3.15:  # il capitale cambia un poco mentre sono aperte
            return False
    ultimo = p.sort("uscita_ts", "asset")["capitale"].last()
    return math.isclose(max(p["utile"].sum() + 10_000, 0), ultimo, rel_tol=1e-9) or math.isclose(10_000 + p["utile"].sum(), p.filter(pl.col("uscita_ts") == pl.col("uscita_ts").max())["capitale"].max(), rel_tol=1e-9)


def tutti(root: Path) -> dict:
    """Le crypto si provano su un'occasione ogni quattro: basta per vedere un errore e costa un quarto."""
    out = {}
    for g in ("altri", "crypto"):
        d = insieme.leggi(g, root=root)
        d = d if g == "altri" else d.filter(pl.col("id") % 4 == 0)
        out[g] = {"mescolati": mescolati(d, g), "futuro": futuro(d, g)}
    return out
