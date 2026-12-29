from datetime import date

import polars as pl
import pytest

from ml.dati import bulk, quality
from ml.dati.registry import Registry

H, M = 3_600_000, 60_000


def serie(n, f):
    return pl.DataFrame({"ts": [i * H for i in range(n)], "o": [f(i) for i in range(n)]}, schema={"ts": pl.Int64, "o": pl.Float64})


onda = lambda i: 100.0 + (i * 7919 % 13)


def test_serie_uguali():
    r = quality.compare(serie(200, onda), serie(200, onda))
    assert r["corr"] == pytest.approx(1) and r["scarto_pct"] == 0 and r["n"] == 199


def test_serie_diverse():
    r = quality.compare(serie(200, onda), serie(200, lambda i: 101.0 + (i * 104729 % 17)))
    assert r["corr"] < 0.5 and r["scarto_pct"] > 0


def test_pochi_dati_in_comune():
    assert quality.compare(serie(50, onda), serie(50, onda))["corr"] is None


def test_le_notti_non_entrano_nei_rendimenti():
    y = serie(400, onda).filter(pl.col("ts") // H % 24 < 7)
    assert quality.compare(y, serie(400, onda))["n"] == pytest.approx(17 * 6, abs=6)


def test_giorni_da_rifare_e_assenti(tmp_path):
    reg = Registry(tmp_path / "r.db")
    reg.set("candele", date(2022, 1, 1), "ok", 10, 1, 100)
    reg.set("candele", date(2022, 1, 2), "assente")
    reg.set("candele", date(2022, 1, 4), "errore", err="rete")
    r = quality.days(reg, "candele", date(2022, 1, 1), date(2022, 1, 5))
    assert r == {"ok": 1, "assente": ["2022-01-02"], "errore": ["2022-01-04"], "mai_provati": ["2022-01-03", "2022-01-05"]}


def test_valuta_diversa_non_e_un_errore_ma_si_vede():
    r = quality.compare(serie(200, onda), serie(200, lambda i: onda(i) * 0.128))  # titolo in dollari di Hong Kong
    assert r["corr"] == pytest.approx(1) and r["scarto_pct"] == pytest.approx(0, abs=1e-9)
    assert r["rapporto"] == pytest.approx(0.128)


def test_buchi_fra_un_blocco_e_l_altro(tmp_path, monkeypatch):
    monkeypatch.setattr(quality, "BLOCK", 1)
    t = 1_700_006_400_000 // 86_400_000 * 86_400_000
    for g, inizi in ((0, (0, 1)), (1, (4, 5)), (9, (9 * 1440,))):  # 2 minuti mancanti, poi 9 giorni fuori listino
        p = bulk.day_path("candele", date(2023, 11, 14 + g), tmp_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame([("A-USDT-SWAP", t + i * M, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0) for i in inizi], orient="row",
                     schema=["key", "ts", "o", "h", "l", "c", "vol", "vol_ccy"]).write_parquet(p)
    r = quality.issues(tmp_path, ["A-USDT-SWAP"]).row(0, named=True)
    assert (r["rows"], r["gaps"], r["missing"], r["stops"], r["bad"], r["jumps"]) == (5, 1, 2, 1, 0, 0)
