import numpy as np
import polars as pl
import pytest

from backend.backtest.engine import atr_series
from backend.indicators.core import ema_series
from ml.giudice import candidati, variabili as V
from ml.tests.finti import DAY, H, T0, barre, fino_a, quarti

B, G = barre(quarti(500, 5)), barre(quarti(500, 8))
FUND = pl.DataFrame({"ts": [T0 + k * 8 * H for k in range(1500)], "rate": np.random.default_rng(3).normal(1e-4, 1e-4, 1500)})


def guarda(b, q, guida=G, funding=FUND, classe="crypto"):
    m = V.mercato(guida["1h"], [b["1h"], guida["1h"]])
    return V.calcola(q, b, m, funding, classe)


def uguali(a, b, quanto):
    """1e-12 è solo arrotondamento: polars somma in ordine diverso secondo la lunghezza della serie."""
    for c in V.INGRESSO:
        x, y = a[c][0], b[c][0]
        assert x == y or x == pytest.approx(y, rel=quanto, abs=quanto), (c, x, y)


@pytest.fixture(scope="module")
def occasioni():
    c = candidati.trova(B, "crypto").filter(pl.col("t") > T0 + 410 * DAY).with_columns(rango=pl.lit(3))
    return pl.concat([x.head(25) for x in c.partition_by("fonte")]).sort("t", "fonte", "lato")


def test_quante_e_quali(occasioni):
    x = guarda(B, occasioni)
    assert len(V.INGRESSO) <= 60 and len(V.TENUTA) <= 60 and set(V.INGRESSO) < set(V.TENUTA)
    assert set(V.DESCRIZIONI) == set(V.TENUTA) and x.columns == V.INGRESSO and x.height == occasioni.height
    numeri = [c for c in V.INGRESSO if x[c].dtype.is_numeric()]
    vuote = [c for c in numeri if x[c].null_count() + x[c].cast(pl.Float64).is_nan().fill_null(False).sum()]
    assert vuote == [] or set(vuote) <= {"distanza_media200", "volume_stessa_ora", "volatilita_regime"}
    assert not [c for c in numeri if x[c].cast(pl.Float64).is_infinite().any()]


def test_futuro_tagliato(occasioni):
    tutto = guarda(B, occasioni)
    for i in range(0, occasioni.height, 9):
        q = occasioni[i]
        t = q["t"][0]
        uguali(guarda(fino_a(B, t), q, fino_a(G, t), FUND.filter(pl.col("ts") <= t)), tutto[i], 1e-12)


def test_dal_vivo_bastano_400_giorni(occasioni):
    tutto = guarda(B, occasioni)
    for i in range(0, occasioni.height, 13):
        q = occasioni[i]
        t = q["t"][0]
        corta = lambda b: barre(b["15m"].filter((pl.col("close_ts") <= t) & (pl.col("ts") >= t // DAY * DAY - V.STORIA_GIORNI * DAY)))
        vivo = guarda(corta(B), q, corta(G), FUND.filter(pl.col("ts") <= t))
        uguali(vivo, tutto[i], 1e-4)


def test_long_e_short_sono_speculari(occasioni):
    q = occasioni.with_columns(lato=pl.lit(1))
    su, giu = guarda(B, q), guarda(B, q.with_columns(lato=pl.lit(-1)))
    for c in V.CON_SEGNO:
        assert np.allclose(su[c].to_numpy(), -giu[c].to_numpy(), equal_nan=True), c
    for a, b in V.COPPIE:
        assert su[a].equals(giu[b], check_names=False) and su[b].equals(giu[a], check_names=False), a


def test_il_livello_del_prezzo_non_conta(occasioni):
    k = {n: d.with_columns(pl.col("o", "h", "l", "c") * 1000) for n, d in B.items()}
    a, b = guarda(B, occasioni), guarda(k, occasioni)
    for c in V.INGRESSO:
        if a[c].dtype.is_numeric():
            assert np.allclose(a[c].cast(pl.Float64).to_numpy(), b[c].cast(pl.Float64).to_numpy(), equal_nan=True, atol=1e-6), c


def test_indicatori_uguali_a_quelli_dello_scanner():
    righe = [list(r) for r in B["1h"].select("ts", "o", "h", "l", "c", "vol").rows()]
    t = V.tavola(B["1h"])
    for mio, suo in ((t["atr"], atr_series(righe)), (t["ema21"], ema_series([r[4] for r in righe], 21))):
        assert np.allclose(mio.fill_null(float("nan")).to_numpy(), suo, equal_nan=True, rtol=1e-10)


def test_una_candela_che_chiude_un_istante_dopo_non_entra(occasioni):
    q = occasioni.filter(pl.col("rif") == "1h")[:1]
    t = q["t"][0]
    prima = guarda(B, q.with_columns(t=pl.lit(t - 1)))
    assert prima.drop("ora_sin", "ora_cos", "giorno_sin", "giorno_cos").equals(
        guarda(fino_a(B, t - 1), q.with_columns(t=pl.lit(t - 1)), fino_a(G, t - 1)).drop("ora_sin", "ora_cos", "giorno_sin", "giorno_cos"))
    assert prima["corpo"][0] != guarda(B, q)["corpo"][0]


def test_moneta_appena_quotata(occasioni):
    """Le variabili lente restano vuote, non si calcolano su una storia troppo corta."""
    q = occasioni.filter(pl.col("rif") == "1h")[:1]
    t = q["t"][0]
    b = barre(B["15m"].filter((pl.col("close_ts") <= t) & (pl.col("ts") >= t // DAY * DAY - 5 * DAY)))
    x = guarda(b, q)
    assert x["distanza_media200"][0] is None and x["mov_30g"][0] is None and x["corpo"][0] is not None


def test_senza_funding_resta_vuoto(occasioni):
    x = guarda(B, occasioni[:3], funding=None)
    assert x["funding_24h"].null_count() == 3


def test_le_altre_colonne_delle_occasioni_non_disturbano(occasioni):
    """Le occasioni portano con sé il loro ATR (lo stop): le distanze usano comunque quello della candela di riferimento."""
    assert guarda(B, occasioni.with_columns(atr=pl.lit(99.0), c1=pl.lit(1.0), poc=pl.lit(1.0))).equals(guarda(B, occasioni))


def test_profilo_solo_per_i_giorni_che_servono():
    h = barre(quarti(60, seme=2))["1h"]
    tutto = V.profilo(h)
    for t in (T0 + 30 * DAY, T0 + 41 * DAY + 5 * H, T0 + 59 * DAY + 23 * H):
        poco = V.profilo(h, t)
        ultima = lambda p: p.filter(pl.col("close_ts") <= t).tail(1)
        assert ultima(poco).equals(ultima(tutto)) and poco.filter(pl.col("close_ts") > t).equals(tutto.filter(pl.col("close_ts") > t))
    assert V.profilo(h, T0 + 55 * DAY).height < 8
