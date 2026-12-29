import numpy as np
import polars as pl
import pytest

from ml.giudice import blocchi, modello, variabili as V
from ml.vivo import modelli, parole, perche

DAY = 86_400_000
FINE = 1_000 * DAY


def righe(n=4_000, colonne=V.INGRESSO, seme=0):
    r = np.random.default_rng(seme)
    t = np.sort(r.integers(100 * DAY, FINE - DAY, n))
    d = {c: r.normal(size=n) for c in colonne if c not in modello.CATEGORIE}
    d |= {"fonte": r.choice(["segnale:trend_1h", "segnale:revert_1h"], n), "rif": ["1h"] * n, "classe": ["crypto"] * n}
    y = 0.4 * d["mov_1"] + r.normal(size=n)
    return pl.DataFrame({"id": np.arange(n), "t": t, "uscita_ts": t + DAY, "r_netto": y, "mfe_r": np.abs(y) + 0.1,
                         "r_residuo": y, "mfe_residuo": np.abs(y) + 1.0, "r_ora": np.zeros(n), **{k: v for k, v in d.items() if k != "r_ora"}})


@pytest.fixture(scope="module")
def versione(tmp_path_factory):
    p = tmp_path_factory.mktemp("v")
    modelli.allena_versione(righe(), righe(colonne=V.TENUTA, seme=1), FINE, p, {"nome": "Versione 1"})
    return modelli.Versione.leggi(p)


def test_la_versione_riletta_giudica_ingressi_e_tenuta(versione):
    g = versione.ingresso(righe(50, seme=5))
    assert g.columns == ["atteso", "prob", "spinta"] and g["prob"].is_between(0, 1).all() and (g["spinta"] >= 0.05).all()
    k = versione.tenuta(righe(50, V.TENUTA, 6))
    assert k.columns == ["residuo", "target"] and k.height == 50 and (k["target"] >= 0).all()
    assert versione.info["nome"] == "Versione 1" and versione.info["esempi"] > 3_000


def test_non_impara_dagli_ultimi_giorni_prima_della_fine(tmp_path):
    d, h = righe(), righe(colonne=V.TENUTA, seme=1)
    veleno = lambda x: x.with_columns(r_netto=pl.when(pl.col("uscita_ts") >= FINE - 2 * DAY).then(1e6).otherwise("r_netto"))
    pulito = d.filter(pl.col("uscita_ts") < FINE - 2 * DAY)
    for nome, x in (("a", pulito), ("b", veleno(d))):
        modelli.allena_versione(x, h, FINE - 2 * DAY, tmp_path / nome, {"nome": nome})
    q = righe(20, seme=9)
    a, b = (modelli.Versione.leggi(tmp_path / n).ingresso(q)["atteso"].to_numpy() for n in "ab")
    assert np.array_equal(a, b)


def test_i_motivi_sommati_danno_l_atteso(versione):
    x = righe(1, seme=7)
    m = perche.motivi(versione.r, x)
    assert m["base"] + sum(v["r"] for v in m["voci"]) == pytest.approx(versione.ingresso(x)["atteso"][0], abs=1e-3)
    assert len(m["voci"]) == len(parole.GRUPPI) and all(v["nome"] and v["soprattutto"] for v in m["voci"])


def test_ogni_variabile_ha_la_sua_parola():
    assert sorted(v for _, g in parole.GRUPPI.values() for v in g) == sorted(V.INGRESSO)
