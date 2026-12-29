import json

import numpy as np
import polars as pl
import pytest

from ml.giudice import variabili as V
from ml.tests.finti import T0, quarti
from ml.tests.test_motore import KEYS, Okx, Orari
from ml.vivo import analisi, mercato as M, parere

H, DAY = 3_600_000, 86_400_000


class Finto:
    """Un analista che dice sempre la stessa cosa e ricorda cosa gli hanno chiesto."""
    info = {"platt": [0, 1]}

    def __init__(self):
        self.viste = []

    def giudica(self, d):
        self.viste.append(d)
        return pl.DataFrame({"prob": [0.4] * d.height, "lordo": [0.1] * d.height})


@pytest.fixture(scope="module")
def dati():
    return {k: quarti(420, seme=n + 3, vol=0.006) for n, k in enumerate(KEYS)}


@pytest.fixture
def m(tmp_path, dati):
    adesso = T0 + 410 * DAY + 60_000
    x = M.Mercato.__new__(M.Mercato)
    x.root, x.okx, x.orari, x.classi, x.rango, x.mese = tmp_path, Okx(dati, lambda: adesso), Orari(), {}, {k: n + 1 for n, k in enumerate(KEYS)}, 0
    x.serie, x._archivio, x._funding, x._merc, x._barre = {k: M.Serie(tmp_path, k, dati[k].filter(pl.col("close_ts") <= adesso)) for k in KEYS[:2]}, {}, {}, {}, {}
    return x, adesso


PROVA = {"crypto": {"utile": True, "fasce": [{"dichiarata": 0.38, "reale": 0.36, "trade": 900}, {"dichiarata": 0.6, "reale": 0.61, "trade": 900}], "alto": 0.14, "basso": -0.16, "righe": 1800}}


def consulente(monkeypatch):
    monkeypatch.setattr(parere.perche, "motivi", lambda s, r, g: {"base": 0.02, "voci": [{"gruppo": "tuo", "nome": "I tuoi livelli", "r": 0.08, "soprattutto": "x"}]})
    f = Finto()
    f.g = None
    return parere.Consulente({"crypto": f}, PROVA, {"taker_pct_lato": 0.05, "slittamento_pct_lato": 0.02}), f


def chiedi(c, m, **k):
    x, adesso = m
    p = float(x.serie[KEYS[0]].d["c"][-1])
    base = dict(inst="BTC-USD_UM_XPERP-310404", lato=1, prezzo=p, sl=p * 0.98, tp=p * 1.04, rischio=50.0, spread_pct=0.02)
    return c.chiedi(x, adesso, **base | k), p


def test_costi_probabilita_del_caso_e_soldi(m, monkeypatch):
    c, f = consulente(monkeypatch)
    r, p = chiedi(c, m)
    assert r["caso"] == pytest.approx(1 / 3) and r["rapporto"] == pytest.approx(2.0)
    assert r["costo"] == pytest.approx(2 * 0.0008 / 0.02) and r["lordo"] == pytest.approx(0.1)
    assert r["netto"] == pytest.approx(0.1 - 0.08) and r["prob"] == 0.4 and r["reale"] == {"dichiarata": 0.4, "reale": pytest.approx(0.36 + 0.02 / 0.22 * 0.25), "trade": 900}
    q = f.viste[0]
    atr = V.atr(m[0].barre(KEYS[0])["1h"])[-1] / m[0].barre(KEYS[0])["1h"]["c"][-1]
    assert q["sl_atr"][0] == pytest.approx(0.02 / atr) and q["tp_atr"][0] == pytest.approx(0.04 / atr) and set(analisi.COLONNE) <= set(q.columns)
    assert [a["sl"] for a in r["alternative"]] == pytest.approx([p * 0.97, p * 0.96]) and r["alternative"][1]["costo"] == pytest.approx(0.04)


def test_dove_il_modello_non_sa_distinguere_restano_solo_i_costi(m, monkeypatch):
    c, _ = consulente(monkeypatch)
    c.prova = {"crypto": PROVA["crypto"] | {"utile": False}}
    r, _ = chiedi(c, m)
    assert r["lordo"] == 0 and r["netto"] == pytest.approx(-r["costo"]) and r["utile"] is False and r["motivi"] is None


def test_moneta_mai_seguita_legge_le_candele_al_momento(m, monkeypatch):
    c, _ = consulente(monkeypatch)
    r, _ = chiedi(c, m, inst="BBB-USDT-SWAP", prezzo=100.0, sl=99.0, tp=None)
    assert r["caso"] is None and r["rapporto"] is None and np.isfinite(r["netto"]) and KEYS[2] not in m[0].serie


def test_livelli_sbagliati(m, monkeypatch):
    c, _ = consulente(monkeypatch)
    with pytest.raises(ValueError, match="stop"):
        chiedi(c, m, sl=None)
    with pytest.raises(ValueError, match="sotto"):
        chiedi(c, m, sl=1e9)


def test_livelli_lontanissimi_lo_dice(m, monkeypatch):
    c, f = consulente(monkeypatch)
    r, p = chiedi(c, m, sl=1e-9, tp=None)
    assert r["fuori_misura"] and f.viste[0]["sl_atr"][0] == analisi.SL[1]


def test_la_prova_riassunta(tmp_path):
    r = np.random.default_rng(1)
    n = 6_000
    prev = r.normal(0, 0.1, n)
    d = pl.DataFrame({"t": np.arange(n) * H, "prob": r.random(n), "vinto": (r.random(n) < 0.4).astype(float), "previsto": prev, "lordo": 3 * prev + r.normal(0, 0.5, n), "costo": np.full(n, 0.1),
                      "caso": r.random(n), "tp_atr": np.ones(n)})
    x = parere.riassunto(d)
    assert x["utile"] and x["alto"] > 0 > x["basso"] and len(x["fasce"]) == 8 and sum(f["trade"] for f in x["fasce"]) == n and json.dumps(x)
    assert not parere.riassunto(d.with_columns(lordo=pl.Series(r.normal(0, 1, n))))["utile"]
