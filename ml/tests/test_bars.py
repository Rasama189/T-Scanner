from datetime import date

import polars as pl
import pytest

from backend.backtest.engine import aggregate
from ml.dati import bars, bulk

M, H, DAY = 60_000, 3_600_000, 86_400_000
T = 1_700_006_400_000 // DAY * DAY  # una mezzanotte UTC


def minuti(start, n, key="A-USDT-SWAP", salta=()):
    r = [(key, start + i * M, 100 + i, 101.5 + i, 99.0 + i, 100.5 + i, 10.0 + i, None) for i in range(n) if i not in salta]
    return pl.DataFrame(r, schema={"key": pl.String, "ts": pl.Int64, "o": pl.Float64, "h": pl.Float64, "l": pl.Float64,
                                   "c": pl.Float64, "vol": pl.Float64, "vol_ccy": pl.Float64}, orient="row")


def test_un_ora_completa():
    r = bars.resample(minuti(T, 60), H).row(0, named=True)
    assert (r["ts"], r["o"], r["h"], r["l"], r["c"]) == (T, 100, 160.5, 99, 159.5)
    assert r["vol"] == sum(10 + i for i in range(60)) and r["n"] == 60 and r["full"]


def test_un_minuto_mancante_segna_la_candela_incompleta():
    r = bars.resample(minuti(T, 60, salta={30}), H).row(0, named=True)
    assert r["n"] == 59 and not r["full"]


def test_il_giorno_inizia_a_mezzanotte_utc_anche_se_il_file_inizia_alle_16():
    d = bars.resample(minuti(T - 8 * H, 1440), DAY)
    assert d["ts"].to_list() == [T - DAY, T] and d["n"].to_list() == [480, 960] and not d["full"].any()


def test_uguale_al_motore_dello_scanner():
    m = minuti(T, 600)
    mio = bars.resample(m, H).select("ts", "o", "h", "l", "c", "vol").rows()
    suo = aggregate([list(r) for r in m.select("ts", "o", "h", "l", "c", "vol").iter_rows()], H)
    assert len(suo) == len(mio) == 10
    for a, b in zip(suo, mio):
        assert list(a) == pytest.approx(list(b))


def test_problemi():
    m = minuti(T, 60, salta={10, 11, 12})
    r = bars.problems(m).row(0, named=True)
    assert (r["gaps"], r["missing"], r["bad"], r["jumps"]) == (1, 3, 0, 0)
    rotta = m.with_columns(h=pl.when(pl.col("ts") == T).then(50.0).otherwise(pl.col("h")))
    assert bars.problems(rotta).row(0, named=True)["bad"] == 1
    salto = m.with_columns(pl.when(pl.col("ts") >= T + 40 * M).then(pl.col(c) * 2).otherwise(pl.col(c)).alias(c)
                           for c in ("o", "h", "l", "c"))
    assert bars.problems(salto).row(0, named=True)["jumps"] == 1


def test_un_buco_non_conta_come_salto_e_le_monete_non_si_mescolano():
    m = pl.concat([minuti(T, 5), minuti(T, 5, key="B-USDT-SWAP").with_columns(pl.col("o", "h", "l", "c") * 100)])
    assert bars.problems(m)["jumps"].to_list() == [0, 0] and bars.problems(m)["gaps"].to_list() == [0, 0]


def test_carica_solo_il_periodo_chiesto(tmp_path):
    for d, start in ((date(2023, 11, 15), T - 8 * H), (date(2023, 11, 16), T + 16 * H)):
        p = bulk.day_path("candele", d, tmp_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        minuti(start, 1440).write_parquet(p)
    assert T == 1_700_006_400_000
    d = bars.load(tmp_path, T, T + DAY)
    assert d["ts"].min() == T and d["ts"].max() == T + DAY - M and d.height == 1440
    assert bars.load(tmp_path, T, T + DAY, keys=["ZZZ"]).is_empty()


def test_i_minuti_senza_scambi_non_decidono_apertura_e_ombre():
    """OKX nei minuti vuoti ripete l'ultimo prezzo, ma le sue candele lunghe partono dal primo scambio vero."""
    m = minuti(T, 60).with_columns(vol=pl.when(pl.col("ts") == T).then(0.0).otherwise(pl.col("vol")),
                                   l=pl.when(pl.col("ts") == T).then(1.0).otherwise(pl.col("l")))
    r = bars.resample(m, H).row(0, named=True)
    assert (r["o"], r["l"], r["c"], r["n"], r["full"]) == (101, 100, 159.5, 60, True)


def test_un_ora_tutta_senza_scambi_resta_con_l_ultimo_prezzo():
    m = minuti(T, 60).with_columns(pl.lit(50.0).alias(c) for c in ("o", "h", "l", "c")).with_columns(vol=pl.lit(0.0))
    r = bars.resample(m, H).row(0, named=True)
    assert (r["o"], r["h"], r["l"], r["c"], r["vol"]) == (50, 50, 50, 50, 0)


def test_carica_la_moneta_rinominata_come_una_sola(tmp_path):
    cambio = 1_692_547_200_000  # 2023-08-20 16:00 UTC
    for g, k, t in ((date(2023, 8, 20), "EOS-USDT-SWAP#OLD#1747929879402", cambio - 2 * M), (date(2023, 8, 21), "EOS-USDT-SWAP", cambio)):
        p = bulk.day_path("candele", g, tmp_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        pl.concat([minuti(t, 2, key=k), minuti(t, 2, key="ALTRA-USDT-SWAP")]).write_parquet(p)
    d = bars.load(tmp_path, cambio - H, cambio + H, ["EOS-USDT-SWAP"])
    assert d["key"].unique().to_list() == ["EOS-USDT-SWAP"] and d["ts"].to_list() == [cambio + i * M for i in (-2, -1, 0, 1)]
    assert sorted(bars.load(tmp_path, cambio - H, cambio + H)["key"].unique()) == ["ALTRA-USDT-SWAP", "EOS-USDT-SWAP"]


def test_un_interruzione_di_giorni_non_e_un_minuto_mancante():
    r = bars.problems(pl.concat([minuti(T, 5), minuti(T + 3 * DAY, 5)])).row(0, named=True)
    assert (r["gaps"], r["missing"], r["stops"]) == (0, 0, 1)
