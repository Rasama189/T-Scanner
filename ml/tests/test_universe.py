from datetime import date, timedelta

import polars as pl
import pytest

from ml.dati import bulk, universe

G0 = date(2023, 1, 1)


def giorni(key, usd, da=0, n=151):
    return [(key, G0 + timedelta(i), float(usd(i) if callable(usd) else usd)) for i in range(da, n)]


def tab(*serie):
    return pl.DataFrame([r for s in serie for r in s], schema={"key": pl.String, "day": pl.Date, "usd": pl.Float64}, orient="row")


def mese(df, m):
    return df.filter(pl.col("month") == m).sort("rank")["key"].to_list()


def test_il_mese_non_guarda_il_futuro():
    maggio = (date(2023, 5, 1) - G0).days
    d = tab(giorni("A", 100), giorni("B", lambda i: 1e9 if i >= maggio else 50))
    assert mese(universe.monthly(d, top=1), date(2023, 5, 1)) == ["A"]


def test_eta_minima_e_moneta_gia_rimossa():
    d = tab(giorni("A", 100), giorni("NUOVA", 900, da=60), giorni("MORTA", 900, n=80))
    u = universe.monthly(d, top=5)
    assert mese(u, date(2023, 5, 1)) == ["A"]          # NUOVA ha 60 giorni; MORTA non scambia più da 40
    assert u["month"].min() == date(2023, 4, 1)        # prima di 90 giorni di storia nessuno entra


def test_non_crypto_esclusi_e_limite():
    d = tab(giorni("XAU-USDT-SWAP", 999), giorni("A-USDT-SWAP", 3), giorni("B-USDT-SWAP", 2), giorni("C-USDT-SWAP", 1))
    assert mese(universe.monthly(d, top=2, exclude={"XAU"}), date(2023, 5, 1)) == ["A-USDT-SWAP", "B-USDT-SWAP"]


def salva(root, day, righe):
    p = bulk.day_path("candele", day, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(righe, schema={"key": pl.String, "ts": pl.Int64, "o": pl.Float64, "h": pl.Float64, "l": pl.Float64,
                                "c": pl.Float64, "vol": pl.Float64, "vol_ccy": pl.Float64}, orient="row").write_parquet(p)


def foto(*r):
    return pl.DataFrame(r, schema={"inst": pl.String, "day": pl.Date, "ct_val": pl.Float64}, orient="row")


def test_controvalore_misurato_o_dalle_fotografie(tmp_path):
    r = lambda k, vol, ccy: (k, 1, 10.0, 10.0, 10.0, 10.0, vol, ccy)
    salva(tmp_path, G0, [r("A-USDT-SWAP", 100.0, None), r("LUNA-USDT-SWAP-OLD", 5.0, None), r("IGNOTA-USDT-SWAP", 5.0, None)])
    salva(tmp_path, G0 + timedelta(1), [r("A-USDT-SWAP", 100.0, 100.0)])  # contratto cambiato: da 0,01 a 1
    s = universe.summary(tmp_path)
    f = foto(("A-USDT-SWAP", G0, 0.01), ("LUNA-USDT-SWAP", G0 - timedelta(20), 0.1), ("LUNA-USDT-SWAP", G0 + timedelta(3), 1.0))
    d = universe.daily_usd(s, f).sort("key", "day")
    assert d.rows() == [("A-USDT-SWAP", G0, pytest.approx(10)), ("A-USDT-SWAP", G0 + timedelta(1), pytest.approx(1000)),
                        ("LUNA-USDT-SWAP-OLD", G0, pytest.approx(5))]  # mai il valore della LUNA nuova
    assert universe.unknown(s, f) == ["IGNOTA-USDT-SWAP"]              # non si inventa


def test_fotografia_successiva_solo_se_vicina(tmp_path):
    r = ("A-USDT-SWAP", 1, 10.0, 10.0, 10.0, 10.0, 1.0, None)
    salva(tmp_path, G0, [r])
    s = universe.summary(tmp_path)
    assert universe.daily_usd(s, foto(("A-USDT-SWAP", G0 + timedelta(14), 1.0))).height == 1
    assert universe.daily_usd(s, foto(("A-USDT-SWAP", G0 + timedelta(90), 1.0))).is_empty()


def test_la_moneta_rinominata_resta_una_serie_sola(tmp_path):
    r = lambda k: [(k, 1, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)]
    salva(tmp_path, date(2023, 8, 20), r("EOS-USDT-SWAP#OLD#1747929879402"))
    salva(tmp_path, date(2023, 8, 21), r("EOS-USDT-SWAP"))
    for _ in range(2):  # anche rileggendo il riassunto salvato
        assert universe.summary(tmp_path)["key"].unique().to_list() == ["EOS-USDT-SWAP"]


def test_strumenti_di_prova_gia_archiviati_non_entrano(tmp_path):
    r = lambda k: (k, 1, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
    salva(tmp_path, G0, [r("TESTD-USDT-SWAP"), r("A-USDT-SWAP")])
    assert universe.summary(tmp_path)["key"].to_list() == ["A-USDT-SWAP"]


def test_chi_e_gia_fuori_a_inizio_mese_non_si_sceglie():
    """Rimossa il 15 aprile: ha ancora volume nei 30 giorni prima di maggio, ma il 1° maggio si sa che non c'è più."""
    d = tab(giorni("A", 100), giorni("MORTA", 900, n=(date(2023, 4, 16) - G0).days))
    u = universe.monthly(d, top=1)
    assert mese(u, date(2023, 4, 1)) == ["MORTA"] and mese(u, date(2023, 5, 1)) == ["A"]


def test_chi_torna_quotata_ricomincia_da_zero():
    d = tab(giorni("A", 100, n=300), giorni("Z", 900, n=100), giorni("Z", 900, da=130, n=300))
    u = universe.monthly(d, top=1)
    assert mese(u, date(2023, 4, 1)) == ["Z"]
    assert mese(u, date(2023, 7, 1)) == ["A"]   # rientrata l'11 maggio: 51 giorni
    assert mese(u, date(2023, 9, 1)) == ["Z"]


def test_il_riassunto_si_aggiorna_con_le_giornate_nuove(tmp_path):
    riga = ("A-USDT-SWAP", 1, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
    salva(tmp_path, G0, [riga])
    assert universe.summary(tmp_path).height == 1
    salva(tmp_path, G0 + timedelta(1), [riga])
    assert universe.summary(tmp_path).height == 2
