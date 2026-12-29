"""I modelli in uso dal vivo: gli stessi della tappa 3, allenati su tutto il periodo che si può guardare.

Una versione è una cartella: cinque modelli, la correzione delle probabilità e una scheda con cosa ha studiato.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import polars as pl

from ml import settings
from ml.giudice import blocchi, insieme, modello, variabili as V
from ml.giudice.modello import Modello, Stima, matrice
from ml.giudice.prova import SPINTA_MINIMA

CALIBRA = 61 * blocchi.DAY
GRUPPI = ("crypto", "altri")


def cartella(root: Path = settings.DATA) -> Path:
    return root / "vivo" / "versioni"


def in_uso(root: Path = settings.DATA) -> Path:
    """Cartella della versione in uso: la più recente, le vecchie restano."""
    v = sorted((p for p in cartella(root).glob("v*") if (p / "altri" / "scheda.json").exists()), key=lambda p: int(p.name[1:]))
    if not v:
        raise FileNotFoundError("nessuna versione allenata: python -m ml versione")
    return v[-1]


def dividi(d: pl.DataFrame, fine: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Allenamento e, per ultimi, i due mesi di calibrazione. Niente che si chiuda dopo `fine`."""
    b = blocchi.Blocco((0, fine - CALIBRA), (fine - CALIBRA, fine), (fine, fine), fine)
    return blocchi.dividi(d, b)[:2]


def allena_versione(ing: pl.DataFrame, ten: pl.DataFrame, fine: int, dove: Path, scheda: dict) -> None:
    ing = ing.with_columns(vinto=(pl.col("r_netto") > 0).cast(pl.Float64))
    al, ca = dividi(ing, fine)
    r, p = Stima(V.INGRESSO).allena(al, ca, "r_netto"), Stima(V.INGRESSO, "binary").allena(al, ca, "vinto")
    w = modello.platt(*p.fuori)
    r.salva(dove / "ingresso.json")
    p.salva(dove / "vince.json")
    modello.allena(matrice(al, V.INGRESSO), al["mfe_r"].to_numpy(), V.INGRESSO, "quantile").salva(dove / "spinta.json")
    ta, tc = dividi(ten.with_columns(oltre=pl.col("mfe_residuo") - pl.col("r_ora")), fine)
    k = Stima(V.TENUTA).allena(ta, tc, "r_residuo")
    k.salva(dove / "residuo.json")
    modello.allena(matrice(ta, V.TENUTA), ta["oltre"].to_numpy(), V.TENUTA, "quantile").salva(dove / "oltre.json")
    modello._salva(scheda | {"platt": list(w), "esempi": al.height + ca.height, "dal": int(al["t"].min()), "al": fine, "b": r.b, "b_tenuta": k.b,
                             "nata": int(datetime.now().timestamp() * 1000), "importanza": r.modello.importanza()}, dove / "scheda.json")


class Versione:
    def __init__(self, r: Stima, p: Stima, spinta: Modello, residuo: Stima, oltre: Modello, info: dict):
        self.r, self.p, self.spinta, self.residuo, self.oltre, self.info = r, p, spinta, residuo, oltre, info

    @classmethod
    def leggi(cls, d: Path) -> "Versione":
        return cls(Stima.leggi(d / "ingresso.json"), Stima.leggi(d / "vince.json"), Modello.leggi(d / "spinta.json"), Stima.leggi(d / "residuo.json"),
                   Modello.leggi(d / "oltre.json"), json.loads((d / "scheda.json").read_text(encoding="utf-8")))

    def ingresso(self, d: pl.DataFrame) -> pl.DataFrame:
        s = lambda x: pl.Series(x, dtype=pl.Float64)
        return pl.DataFrame({"atteso": s(self.r.prevedi(d)), "prob": s(modello.applica_platt(tuple(self.info["platt"]), self.p.grezza(d))),
                             "spinta": s(np.maximum(self.spinta.prevedi(matrice(d, V.INGRESSO)), SPINTA_MINIMA))})

    def tenuta(self, d: pl.DataFrame) -> pl.DataFrame:
        s = lambda x: pl.Series(x, dtype=pl.Float64)
        oltre = np.clip(self.oltre.prevedi(matrice(d, V.TENUTA)), 0, None)
        return pl.DataFrame({"residuo": s(self.residuo.prevedi(d)), "target": s(d["r_ora"].to_numpy() + oltre)})


def costruisci(gruppo: str, numero: int = 1, root: Path = settings.DATA) -> None:
    """Allena una versione su tutto il periodo visibile. I mesi sigillati non si leggono."""
    dove = cartella(root) / f"v{numero}" / gruppo
    allena_versione(insieme.leggi(gruppo, root=root), insieme.leggi(gruppo, "tenuta", root=root), blocchi.SIGILLO[gruppo],
                    dove, {"nome": f"Versione {numero}", "gruppo": gruppo})
    if gruppo == "crypto":
        _probabilita_con_uscita_del_modello(root, dove)


def _probabilita_con_uscita_del_modello(root: Path, dove: Path) -> None:
    """Sulle crypto esce il modello, che cambia quanti trade chiudono in utile: le probabilità si correggono sugli esiti
    con quella uscita, già misurati fuori campione nella tappa 3."""
    from ml.giudice import verdetto
    d = verdetto.carica(root, "crypto").filter(pl.col("uso") == "prova")
    w = modello.platt(d["prob_grezza"].to_numpy(), (d["r_modello"] > 0).cast(pl.Float64).to_numpy())
    p = dove / "scheda.json"
    modello._salva(json.loads(p.read_text(encoding="utf-8")) | {"platt": list(w)}, p)
