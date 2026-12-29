import polars as pl
import pytest

from ml.giudice import blocchi, insieme

DAY = 86_400_000
S = blocchi.SIGILLO["crypto"]


def test_il_periodo_sigillato_non_si_legge_per_sbaglio(tmp_path):
    d = pl.DataFrame({"id": [1, 2, 3], "t": [S - 30 * DAY, S - DAY, S + DAY], "uscita_ts": [S - 29 * DAY, S + DAY, S + 2 * DAY]})
    insieme.salva(d, "crypto", "ingressi", tmp_path)
    assert insieme.leggi("crypto", "ingressi", root=tmp_path)["id"].to_list() == [1]
    assert not (tmp_path / "sigillo_aperto.txt").exists()
    assert sorted(insieme.leggi("crypto", "ingressi", sigillo=True, root=tmp_path)["id"]) == [1, 2, 3]
    assert "crypto ingressi" in (tmp_path / "sigillo_aperto.txt").read_text(encoding="utf-8")


def test_i_trade_che_toccano_uno_stacco_si_scartano():
    chiusure = [k * 10 for k in range(1, 101)]
    e = pl.DataFrame({"t": [100, 310, 310, 600], "uscita_ts": [290, 400, 500, 700]})
    # stacco a 450: il secondo trade finisce prima; il terzo lo attraversa; il quarto parte 15 candele dopo
    assert insieme.senza_stacchi(e, [450], chiusure)["uscita_ts"].to_list() == [290, 400]
    assert insieme.senza_stacchi(e, [], chiusure).height == 4


def test_split_di_un_azione_okx():
    h = pl.DataFrame({"ts": [1, 2, 3, 4], "close_ts": [2, 3, 4, 5], "o": [100.0, 100, 10, 10], "h": [101.0, 101, 10.1, 10.1],
                      "l": [99.0, 99, 9.9, 9.9], "c": [100.0, 100, 10, 10], "vol": [1.0] * 4})
    d, quando = insieme.senza_split(h)
    assert quando == [3] and d["c"].to_list() == pytest.approx([10, 10, 10, 10]) and d["close_ts"].to_list() == [2, 3, 4, 5]
    assert insieme.senza_split(h.head(2))[1] == []


def test_uno_split_fatto_a_borsa_chiusa():
    """KORU, 15 luglio 2026: OKX divide per 20 di notte e il trade finisce in stop prima della riapertura."""
    H = 3_600_000
    h = pl.DataFrame({"ts": [0, H, 20 * H], "close_ts": [H, 2 * H, 21 * H], "o": [470.0, 470, 24], "h": [471.0, 471, 24.1],
                      "l": [469.0, 469, 23.9], "c": [470.0, 470, 24], "vol": [1.0] * 3})
    e = pl.DataFrame({"t": [H, H], "uscita_ts": [14 * H, 2 * H]})
    assert insieme.senza_stacchi(e, insieme.senza_split(h)[1], h["close_ts"].to_list())["uscita_ts"].to_list() == [2 * H]


def test_una_riga_di_tenuta_su_quattro_solo_per_le_ore():
    H = 3_600_000
    t = pl.DataFrame({"id": [1] * 8 + [2] * 8, "t": [k * H for k in range(8)] * 2, "rif": ["1h"] * 8 + ["4h"] * 8})
    d = insieme.dirada(t)
    assert d.filter(pl.col("id") == 1)["t"].to_list() == [3 * H, 7 * H] and d.filter(pl.col("id") == 2).height == 8
