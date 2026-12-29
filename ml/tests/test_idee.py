from datetime import date

import numpy as np
import polars as pl
import pytest

from ml.giudice import criteri, idee, variabili as V
from ml.tests.finti import DAY, H, T0, barre, quarti

B = barre(quarti(120, seme=4))


def test_due_lati_a_ogni_chiusura_della_candela_lunga():
    c = idee.trova(B, "crypto")
    attese = B["4h"]["close_ts"].to_list()
    assert c.filter(pl.col("lato") == 1)["t"].to_list() == attese == c.filter(pl.col("lato") == -1)["t"].to_list()
    assert set(c["fonte"]) == {"idea"} and set(c["rif"]) == {"4h"}
    assert c.filter(pl.col("lato") == 1)["prezzo"].to_list() == B["4h"]["c"].to_list()
    assert set(idee.trova(B, "azioni")["rif"]) == {"1d"}


def test_solo_nei_mesi_in_cui_la_moneta_era_fra_le_piu_scambiate():
    u = pl.DataFrame({"key": ["X", "Y"], "month": [date(2024, 1, 1), date(2024, 2, 1)], "rank": [7, 1]}, schema_overrides={"rank": pl.Int64})
    c = idee.trova(B, "crypto", "X", u)
    m = c.select(pl.from_epoch("t", time_unit="ms").dt.date().dt.truncate("1mo")).to_series()
    assert set(m) == {date(2024, 1, 1)} and set(c["rango"]) == {7}


def test_gli_id_non_si_confondono_con_quelli_dei_segnali():
    assert idee.primo_id(0) == 1_000_000_000 and idee.primo_id(236) + 1_000_000 < 2**31 and idee.primo_id(3) - idee.primo_id(2) == 1_000_000


def test_sorteggio_ripetibile_e_della_misura_giusta():
    d = pl.DataFrame({"id": pl.int_range(0, 80_000, eager=True) + idee.primo_id(5)})
    s = d.filter(idee.sorteggiata("crypto"))
    assert s.equals(d.filter(idee.sorteggiata("crypto"))) and 0.115 < s.height / d.height < 0.135
    assert 0.23 < d.filter(idee.sorteggiata("altri")).height / d.height < 0.27
    assert 0.4 < (s["id"] % 2).mean() < 0.6  # long e short in parti uguali


def _criteri(passati, basso):
    return [criteri.Criterio(k, "", k in passati, {"basso": basso} if k == 1 else {}) for k in range(1, 8)]


@pytest.mark.parametrize("prima, dopo, esito", [
    (({5, 6}, -0.12), ({2, 5, 6}, -0.05), True),
    (({5, 6}, -0.12), ({5, 6}, 0.05), False),          # non supera più criteri
    (({5, 6}, -0.12), ({2, 3, 5}, -0.05), False),      # ne perde uno
    (({5, 6}, -0.12), ({2, 5, 6}, -0.13), False),      # più incerto di prima
])
def test_regola_di_ammissione(prima, dopo, esito):
    assert idee.ammessa(_criteri(*prima), _criteri(*dopo)) is esito


def test_ogni_idea_prevista_solo_da_un_modello_che_non_l_ha_vista(tmp_path, monkeypatch):
    """Le previsioni di prova coprono tutte le idee del blocco, anche quelle non sorteggiate, e sono quelle del modello del blocco."""
    from ml.giudice import blocchi, modello
    r, n = np.random.default_rng(1), 9_000
    inizio, fine = blocchi.schema("altri")[0].allena[0], blocchi.SIGILLO["altri"]
    t = np.sort(r.integers(inizio, fine - DAY, n))
    d = pl.DataFrame({"id": np.arange(n) + idee.primo_id(1), "t": t, "uscita_ts": t + DAY // 2, "r_netto": r.normal(size=n), "mfe_r": r.random(n),
                      **{c: r.normal(size=n) for c in V.INGRESSO if c not in modello.CATEGORIE}, "fonte": ["idea"] * n, "rif": ["1d"] * n, "classe": ["azioni"] * n})
    p = idee.giudica_ingressi(d.filter(idee.sorteggiata("altri")), lambda da, a: d.filter(pl.col("t").is_between(da, a, closed="left")), "altri", tmp_path, soglia=-9.0)
    prova = p.filter(pl.col("uso") == "prova")
    b = blocchi.schema("altri")
    for k, x in enumerate(b):
        assert set(prova.filter(pl.col("blocco") == k)["id"]) == set(d.filter(pl.col("t").is_between(x.prova[0], x.prova[1], closed="left"))["id"])
    s = modello.Stima.leggi(tmp_path / "02_ingresso.json")
    y = prova.filter(pl.col("blocco") == 2).join(d, on="id")
    assert np.allclose(y["atteso"], s.prevedi(y)) and p["n"].is_unique().all()
    solo = idee.giudica_ingressi(d.filter(idee.sorteggiata("altri")), lambda da, a: d.filter(pl.col("t").is_between(da, a, closed="left")), "altri", tmp_path, soglia=9.0)
    assert solo.filter(pl.col("uso") == "prova").height == prova.join(d.filter(idee.sorteggiata("altri")), on="id", how="semi").height


def test_la_scheda_racconta_il_tentativo():
    from ml.vivo import storico
    e = {"crypto": {"ammessa": False, "segnali": {"media": 0.058}, "insieme": {"media": 0.031}}, "altri": {"ammessa": True, "segnali": {"media": 0.19}, "insieme": {"media": 0.04}}}
    n = storico.nota_idee(e, accese=())
    assert "+0,06" in n and "+0,03" in n and "crypto" in n and "non sono accese" in n
    assert storico.nota_idee(None, accese=()) is None
