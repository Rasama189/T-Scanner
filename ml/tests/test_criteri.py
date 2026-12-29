import numpy as np
import polars as pl
import pytest

from ml.giudice import criteri

SETT = 7 * 86_400_000


def presi(n=600, media=0.4, seme=0, **altro):
    r = np.random.default_rng(seme)
    d = pl.DataFrame({"id": np.arange(n), "asset": [f"A{k % 20}" for k in range(n)], "blocco": np.arange(n) * 10 // n, "t": np.arange(n) * SETT // 5,
                      "r_netto": r.normal(media, 1, n), "r_stress": r.normal(media - 0.05, 1, n)})
    return d.with_columns(prob=pl.lit(float((d["r_netto"] > 0).mean())), **altro)


def esito(p, **k):
    base = dict(blocchi=10, tutti=-0.07, senza_giudice=-0.08, casuali=np.full(200, -0.1))
    return {c.numero: c for c in criteri.valuta(p, **(base | k))}


def test_una_strategia_buona_passa_tutto():
    e = esito(presi())
    assert sorted(e) == [1, 2, 3, 4, 5, 6, 7] and all(c.passa for c in e.values())


@pytest.mark.parametrize("numero, p, extra", [
    (1, presi(media=0.05), {}),
    (2, presi(), {"blocchi": 20}),                                  # dieci blocchi senza trade: non sono positivi
    (3, presi().with_columns(r_stress=pl.lit(-0.01)), {}),
    (4, presi(), {"casuali": np.concatenate([np.full(189, -0.1), np.full(11, 2.0)])}),
    (5, presi(), {"tutti": 0.9}),
    (5, presi(), {"senza_giudice": 0.9}),
    (6, presi().with_columns(prob=pl.col("prob") + 0.06), {}),
    (7, presi(n=299), {}),
    (7, presi().with_columns(asset=pl.when(pl.col("id") < 300).then(pl.lit("BTC")).otherwise("asset")), {}),
    (7, presi().with_columns(r_netto=pl.when(pl.col("id") < 5).then(100.0).otherwise(-0.1)), {}),
])
def test_ogni_criterio_puo_non_passare(numero, p, extra):
    assert not esito(p, **extra)[numero].passa


def test_nessun_trade_nessun_criterio_superato():
    e = esito(presi().clear())
    assert len(e) == 7 and not any(c.passa for c in e.values())


def test_l_intervallo_tiene_conto_dei_trade_che_si_muovono_insieme():
    r = np.random.default_rng(1)
    sett = np.repeat(np.arange(60), 20)
    insieme = np.repeat(r.normal(0, 1, 60), 20)
    a, b = criteri.intervallo(insieme, sett * SETT, 0.983)
    c, d = criteri.intervallo(r.permutation(insieme), sett * SETT, 0.983)
    assert b - a > 2.5 * (d - c) and a < insieme.mean() < b
    assert (b - a) / 2 == pytest.approx(2.39 / np.sqrt(60), rel=0.25)


def test_blocco_positivo_conta_solo_sopra_zero():
    p = presi().with_columns(r_netto=pl.when(pl.col("blocco") < 6).then(0.5).otherwise(-0.1))
    assert esito(p)[2].passa and not esito(p.with_columns(r_netto=pl.when(pl.col("blocco") < 5).then(0.5).otherwise(-0.1)))[2].passa
