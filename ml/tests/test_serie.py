from datetime import date

import numpy as np
import polars as pl

from ml.dati import bars, serie

H, M15, DAY = 3_600_000, 900_000, 86_400_000
T0 = 1_700_006_400_000  # 2023-11-15 00:00 UTC


def minuti(n: int, seme: int = 1, fermi: float = 0.3) -> pl.DataFrame:
    """Candele 1m casuali; una parte senza scambi, con il prezzo fermo come le pubblica OKX."""
    r = np.random.default_rng(seme)
    c = 100 * np.exp(np.cumsum(r.normal(0, 0.001, n)))
    vol = np.where(r.random(n) < fermi, 0.0, r.integers(1, 100, n).astype(float))
    for i in range(1, n):
        if vol[i] == 0:
            c[i] = c[i - 1]
    o = np.concatenate([[100.0], c[:-1]])
    o = np.where(vol == 0, c, o * (1 + r.normal(0, 0.0002, n)))
    return pl.DataFrame({"key": "A", "ts": T0 + np.arange(n) * 60_000, "o": o, "h": np.maximum(o, c) * 1.0001 ** (vol > 0),
                         "l": np.minimum(o, c), "c": c, "vol": vol, "vol_ccy": vol})


def test_le_candele_lunghe_da_15m_sono_quelle_da_1m():
    m = minuti(3 * 1440)
    q = serie.con_chiusura(bars.resample(m, M15), M15)
    for bar in (H, 4 * H, DAY):
        attese = bars.resample(m, bar).select("ts", "o", "h", "l", "c", "vol")
        assert serie.allunga(q, bar).select("ts", "o", "h", "l", "c", "vol").equals(attese)


def test_la_candela_non_ancora_chiusa_non_esce():
    q = serie.con_chiusura(bars.resample(minuti(90), M15), M15)  # un'ora e mezza
    h = serie.allunga(q, H)
    assert h["ts"].to_list() == [T0] and h["close_ts"].to_list() == [T0 + H]


def test_una_moneta_tolta_e_tornata_ha_due_vite():
    q = serie.con_chiusura(bars.resample(minuti(1440), M15), M15)
    buco = lambda ms: pl.concat([q, q.with_columns(pl.col("ts", "close_ts") + DAY + ms)])
    assert [v.height for v in serie.vite(buco(2 * DAY))] == [96, 96]
    assert [v.height for v in serie.vite(buco(3 * H))] == [192]


def test_costruisci_riprende_e_crypto_rilegge(tmp_path):
    m = minuti(2 * 1440)
    for d in (date(2023, 11, 15), date(2023, 11, 16), date(2023, 11, 17)):
        p = tmp_path / "okx" / "candele" / f"{d}.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        m.filter(pl.col("ts").map_elements(bars.file_day, return_dtype=pl.Date) == d).write_parquet(p)
    pl.DataFrame({"month": [date(2023, 11, 1)], "key": ["A"], "rank": [1], "usd": [1.0]}).write_parquet(tmp_path / "universo.parquet")
    serie.costruisci(tmp_path, T0, T0 + 2 * DAY)
    x = serie.crypto(tmp_path, "A", T0, T0 + 2 * DAY)
    assert x.equals(serie.con_chiusura(bars.resample(m, M15), M15))
    f = next((tmp_path / "serie" / "15m").glob("*.parquet"))
    prima = f.stat().st_mtime_ns
    serie.costruisci(tmp_path, T0, T0 + 2 * DAY)
    assert f.stat().st_mtime_ns == prima


def test_gli_altri_asset_seguono_la_borsa_o_vanno_24_ore(tmp_path):
    from ml.dati import borsa
    m = pl.concat([minuti(1440).with_columns(key=pl.lit(f"{b}-USDT-SWAP")) for b in ("NVDA", "OPENAI")])
    for d in (date(2023, 11, 15), date(2023, 11, 16)):
        p = tmp_path / "okx" / "candele" / f"{d}.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        m.filter(pl.col("ts").map_elements(bars.file_day, return_dtype=pl.Date) == d).write_parquet(p)
    y = tmp_path / "yahoo" / "1h" / "NVDA.parquet"
    y.parent.mkdir(parents=True)
    a = T0 + 14 * H + H // 2
    pl.DataFrame({"ts": [a, a + H], "o": 1.0, "h": 1.0, "l": 1.0, "c": 1.0, "vol": 1.0}).write_parquet(y)
    borsa.costruisci(tmp_path, {"NVDA": "azioni", "OPENAI": "azioni"}, T0, T0 + DAY)
    n = borsa.okx(tmp_path, "NVDA", T0, T0 + DAY)
    assert n["1h"]["ts"].to_list() == [a, a + H] and n["1h"]["close_ts"][-1] == a + H + H // 2
    assert n["15m"].height == 6
    x = borsa.okx(tmp_path, "OPENAI", T0, T0 + DAY)
    assert x["1h"].height == 24 and x["15m"].height == 96


def test_con_nuovi_giorni_l_ultimo_blocco_si_sostituisce(tmp_path):
    m = minuti(2 * 1440)
    for d in (date(2023, 11, 15), date(2023, 11, 16), date(2023, 11, 17)):
        p = tmp_path / "okx" / "candele" / f"{d}.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        m.filter(pl.col("ts").map_elements(bars.file_day, return_dtype=pl.Date) == d).write_parquet(p)
    pl.DataFrame({"month": [date(2023, 11, 1)], "key": ["A"], "rank": [1], "usd": [1.0]}).write_parquet(tmp_path / "universo.parquet")
    for fine in (T0 + DAY, T0 + 2 * DAY):
        serie.costruisci(tmp_path, T0, fine)
    assert serie.crypto(tmp_path, "A", T0, T0 + 2 * DAY).height == 192
    from ml.dati import borsa
    n = m.with_columns(key=pl.lit("OPENAI-USDT-SWAP"))
    for p in (tmp_path / "okx" / "candele").glob("*.parquet"):
        n.filter(pl.col("ts").map_elements(bars.file_day, return_dtype=pl.Date) == date.fromisoformat(p.stem)).write_parquet(p)
    for fine in (T0 + DAY, T0 + 2 * DAY):
        borsa.costruisci(tmp_path, {"OPENAI": "azioni"}, T0, fine)
    assert borsa.okx(tmp_path, "OPENAI", T0, T0 + 2 * DAY)["1h"].height == 48
