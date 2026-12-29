import polars as pl
import pytest

from ml.giudice import conto

C = ["id", "asset", "ingresso_ts", "uscita_ts", "atteso", "ingresso", "atr", "r_netto"]


def occ(*righe):
    return pl.DataFrame(righe, schema=C, orient="row")


def test_conto_fatto_a_mano():
    d = occ((1, "A", 10, 50, 0.20, 100.0, 1.0, 2.0),    # stop al 2%: quota 0,5 del capitale
            (2, "A", 10, 60, 0.10, 100.0, 1.0, 9.0),    # stesso asset, stesso istante, meno atteso
            (3, "B", 20, 90, 0.04, 100.0, 1.0, 9.0),    # sotto la soglia
            (4, "A", 50, 70, 0.06, 100.0, 1.0, -1.1),   # si entra nel minuto in cui A è uscito
            (5, "C", 55, 80, 0.30, 100.0, 1.0, 1.0),
            (6, "D", 60, 80, 0.30, 100.0, 1.0, 1.0))
    r = conto.simula(d, posti=2)
    assert r["id"].to_list() == [1, 4, 5]
    assert r["quota"].to_list() == [0.5, 0.5, 0.5]
    # 10.000 + 2 R da 100; poi rischio 1% di 10.200 per entrambi: -112,2 a 70 e +102 a 80
    assert r["utile"].to_list() == pytest.approx([200, -112.2, 102]) and r["capitale"].to_list() == pytest.approx([10_200, 10_087.8, 10_189.8])


def test_il_valore_totale_non_supera_tre_volte_il_capitale():
    """Stop allo 0,5%: ogni posizione vale 2 volte il capitale, la seconda non ci sta."""
    d = occ((1, "A", 10, 50, 0.2, 100.0, 0.25, 1.0), (2, "B", 20, 60, 0.2, 100.0, 0.25, 1.0), (3, "C", 30, 60, 0.2, 100.0, 1.0, 1.0))
    assert conto.simula(d)["id"].to_list() == [1, 3]


def test_cinque_posti_e_nessuna_occasione():
    d = occ(*[(k, f"X{k}", 10 + k, 99, 0.2, 100.0, 3.0, 0.5) for k in range(7)])
    assert conto.simula(d)["id"].to_list() == [0, 1, 2, 3, 4]
    vuoto = conto.simula(d.with_columns(atteso=pl.lit(0.0)))
    assert vuoto.is_empty() and "capitale" in vuoto.columns and conto.calo_massimo(vuoto["capitale"]) == 0


def test_calo_massimo():
    assert conto.calo_massimo(pl.Series([11_000.0, 9_900, 12_000, 9_000])) == pytest.approx(0.25)
    assert conto.calo_massimo(pl.Series([9_000.0])) == pytest.approx(0.1)  # conta anche il capitale iniziale


def test_la_curva_segue_le_chiusure_non_gli_ingressi():
    """Il primo trade aperto si chiude per ultimo: il capitale finale è il suo."""
    d = occ((1, "A", 10, 90, 0.2, 100.0, 1.0, 3.0), (2, "B", 20, 30, 0.2, 100.0, 1.0, -1.0))
    c = conto.curva(conto.simula(d))
    assert c["uscita_ts"].to_list() == [30, 90] and c["capitale"].to_list() == pytest.approx([9_900, 10_200])
