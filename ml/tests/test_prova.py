import numpy as np
import polars as pl
import pytest

from ml.giudice import blocchi, modello, prova

DAY = 86_400_000


@pytest.fixture(autouse=True)
def veloce(monkeypatch):
    monkeypatch.setattr(modello, "ALBERI", 40)
    monkeypatch.setattr(modello, "SEMI", (1,))


def occasioni(n=6_000, seme=0, legame=0.5):
    r = np.random.default_rng(seme)
    s = blocchi.schema("altri")
    t = np.sort(r.integers(s[0].allena[0], s[-1].sigillo, n))
    a = r.normal(size=n)
    y = -0.07 + legame * a + r.normal(0, 1.2, n)
    d = pl.DataFrame({"id": np.arange(n), "t": t, "uscita_ts": t + r.integers(1, 9 * DAY, n), "a": a, "r_netto": y, "mfe_r": np.abs(y)})
    return d.filter(pl.col("uscita_ts") < s[0].sigillo)


def test_ogni_occasione_di_prova_ha_una_sola_previsione():
    d = occasioni()
    p, info = prova.ingressi(d, "altri", ["a"])
    pr = p.filter(pl.col("uso") == "prova")
    attese = d.filter(pl.col("t") >= blocchi.schema("altri")[0].prova[0])
    assert sorted(pr["id"]) == sorted(attese["id"]) and len(info) == 6 and p["n"].to_list() == list(range(p.height))
    assert pr["prob"].is_between(0, 1).all() and (pr["spinta"] > 0).all()
    assert np.corrcoef(pr["atteso"], pr.join(d.select("id", "a"), on="id", maintain_order="left")["a"])[0, 1] > 0.8


def test_il_futuro_non_entra_nelle_previsioni():
    """Esiti assurdi da un certo blocco in poi: le previsioni fino a quel blocco non cambiano."""
    d, b = occasioni(), blocchi.schema("altri")[2]
    folle = pl.when(pl.col("uscita_ts") >= b.prova[0]).then(1e3)
    x, _ = prova.ingressi(d, "altri", ["a"])
    y, _ = prova.ingressi(d.with_columns(r_netto=folle.otherwise("r_netto"), mfe_r=folle.otherwise("mfe_r")), "altri", ["a"])
    fino = pl.col("blocco") <= 2
    assert x.filter(fino).equals(y.filter(fino)) and not x.filter(~fino).equals(y.filter(~fino))


def test_giudizi_per_trade():
    g = pl.DataFrame({"n": [3, 3, 5], "t": [10, 20, 10], "residuo": [0.1, -0.1, 0.2], "target": [1.0, 2.0, 3.0]})
    r = prova.per_trade(g, pl.DataFrame({"n": [3, 4, 5], "spinta": [1.5, 1.6, 1.7]}))
    assert r[3].primo == 1.5 and r[3].quando.tolist() == [10, 20] and r[3].residuo.tolist() == [0.1, -0.1]
    assert r[4].primo == 1.6 and len(r[4].quando) == 0 and r[5].target.tolist() == [3.0]
