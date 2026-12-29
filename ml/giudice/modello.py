"""I modelli del giudice: LightGBM con parametri fissati prima di vedere i risultati, e previsioni rese prudenti.

La previsione usata è `media + b × (previsione − media)`: b, fra 0 e 1, dice quanto il modello ha saputo distinguere su
periodi che non aveva visto. Se non sa distinguere, b va a 0 e tutte le occasioni valgono la media dell'allenamento.
"""
from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl

from ml.giudice.blocchi import SCARTO
from ml.giudice.candidati import PROFILI, TUTTE

THREAD = 8
ALBERI, SEMI, FOGLIA = 300, (1, 2, 3), 0.01
QUANTILE = 0.75
PARAMETRI = dict(learning_rate=0.03, num_leaves=15, feature_fraction=0.5, bagging_fraction=0.7, bagging_freq=1, lambda_l2=10.0,
                 max_bin=127, verbosity=-1, deterministic=True, force_row_wise=True)
CATEGORIE = {"fonte": [f"segnale:{p}" for p in PROFILI], "rif": ["1h", "4h", "1d"], "classe": list(TUTTE)}


def matrice(d: pl.DataFrame, colonne: list[str]) -> np.ndarray:
    codice = lambda c: pl.col(c).replace_strict({v: i for i, v in enumerate(CATEGORIE[c])}, default=None, return_dtype=pl.Float32)
    x = d.select((codice(c) if c in CATEGORIE else pl.col(c).cast(pl.Float32)).fill_null(float("nan")).alias(c) for c in colonne)
    return x.to_numpy().astype(np.float32, copy=False)


class Modello:
    def __init__(self, alberi: list[lgb.Booster], colonne: list[str]):
        self.alberi, self.colonne = alberi, colonne

    def prevedi(self, X: np.ndarray) -> np.ndarray:
        return np.mean([a.predict(X, num_threads=THREAD) for a in self.alberi], axis=0) if len(X) else np.empty(0)

    def importanza(self) -> dict[str, float]:
        """Quota del guadagno di precisione dovuta a ogni variabile."""
        g = np.mean([a.feature_importance("gain") for a in self.alberi], axis=0)
        return dict(zip(self.colonne, (g / max(g.sum(), 1e-12)).tolist()))


    def scritto(self) -> dict:
        return {"colonne": self.colonne, "alberi": [a.model_to_string() for a in self.alberi]}

    @classmethod
    def da(cls, x: dict) -> "Modello":
        return cls([lgb.Booster(model_str=a) for a in x["alberi"]], x["colonne"])

    def salva(self, p: Path) -> None:
        _salva(self.scritto(), p)

    @classmethod
    def leggi(cls, p: Path) -> "Modello":
        return cls.da(json.loads(p.read_text(encoding="utf-8")))


def _salva(x: dict, p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x), encoding="utf-8")


def allena(X: np.ndarray, y: np.ndarray, colonne: list[str], obiettivo: str = "regression") -> Modello:
    p = PARAMETRI | {"objective": obiettivo, "min_data_in_leaf": max(20, int(len(y) * FOGLIA)), "num_threads": THREAD}
    if obiettivo == "quantile":
        p["alpha"] = QUANTILE
    cat = [i for i, c in enumerate(colonne) if c in CATEGORIE]
    d = lgb.Dataset(X, np.asarray(y, np.float32), categorical_feature=cat or "auto", params=p, free_raw_data=False).construct()
    return Modello([lgb.train(p | {"seed": s}, d, ALBERI) for s in SEMI], colonne)


def pieghe(t: np.ndarray, uscita: np.ndarray, n: int = 4) -> list[tuple[np.ndarray, np.ndarray]]:
    """Divide il tempo in n parti con le stesse righe; ogni parte dopo la prima si prevede solo con ciò che la precede."""
    bordi = np.quantile(t, np.linspace(0, 1, n + 1))
    out = []
    for a, b in zip(bordi[1:-1], bordi[2:]):
        dentro = np.flatnonzero((t >= a) & ((t < b) | (b == bordi[-1])))
        prima = np.flatnonzero((t <= a - SCARTO) & (uscita < a))
        if len(prima) and len(dentro):
            out.append((prima, dentro))
    return out


class Stima:
    """Modello più prudenza. `fuori`: previsioni grezze ed esiti fuori campione, `n_calibra` dei quali negli ultimi mesi."""

    def __init__(self, colonne: list[str], obiettivo: str = "regression"):
        self.colonne, self.obiettivo = colonne, obiettivo

    def allena(self, al: pl.DataFrame, ca: pl.DataFrame, esito: str) -> "Stima":
        X, y = matrice(al, self.colonne), al[esito].cast(pl.Float64).to_numpy()
        t, u = al["t"].to_numpy(), al["uscita_ts"].to_numpy()
        self.modello = allena(X, y, self.colonne, self.obiettivo)
        self.media = float(y.mean())
        parti = [(allena(X[a], y[a], self.colonne, self.obiettivo).prevedi(X[p]), y[p], float(y[a].mean())) for a, p in pieghe(t, u)]
        parti.append((self.modello.prevedi(matrice(ca, self.colonne)), ca[esito].cast(pl.Float64).to_numpy(), self.media))
        self.fuori, self.n_calibra = tuple(np.concatenate([x[k] for x in parti]) for k in (0, 1)), ca.height
        # dentro ogni parte: conta saper distinguere, non che un periodo sia andato meglio di un altro
        cov = sum(((x - x.mean()) * (v - v.mean())).sum() for x, v, _ in parti if len(x))
        var = sum(((x - x.mean()) ** 2).sum() for x, _, _ in parti if len(x))
        self.b = float(np.clip(cov / var, 0, 1)) if var > 0 else 0.0
        return self

    def grezza(self, d: pl.DataFrame) -> np.ndarray:
        return self.modello.prevedi(matrice(d, self.colonne))

    def prevedi(self, d: pl.DataFrame) -> np.ndarray:
        return self.media + self.b * (self.grezza(d) - self.media)


    def salva(self, p: Path) -> None:
        _salva({"colonne": self.colonne, "obiettivo": self.obiettivo, "media": self.media, "b": self.b, "modello": self.modello.scritto()}, p)

    @classmethod
    def leggi(cls, p: Path) -> "Stima":
        x = json.loads(p.read_text(encoding="utf-8"))
        s = cls(x["colonne"], x["obiettivo"])
        s.media, s.b, s.modello = x["media"], x["b"], Modello.da(x["modello"])
        return s


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def platt(p: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Logistica a 2 parametri che riporta le probabilità alla frequenza vista. Esiti addolciti come in Platt (1999)."""
    x, n1, n0 = _logit(p), float(y.sum()), float(len(y) - y.sum())
    z = np.where(y > 0, (n1 + 1) / (n1 + 2), 1 / (n0 + 2))
    X, w = np.column_stack([np.ones(len(x)), x]), np.array([_logit(np.array([z.mean()]))[0], 0.0])
    for _ in range(50):
        q = 1 / (1 + np.exp(-X @ w))
        passo = np.linalg.solve((X * (q * (1 - q))[:, None]).T @ X + 1e-6 * np.eye(2), X.T @ (z - q) - 1e-6 * w)
        w = w + passo
        if np.abs(passo).max() < 1e-9:
            break
    return float(w[0]), float(w[1])


def applica_platt(w: tuple[float, float], p: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-(w[0] + w[1] * _logit(p))))
