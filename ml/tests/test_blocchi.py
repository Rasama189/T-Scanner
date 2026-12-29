from datetime import datetime, timezone

import numpy as np
import polars as pl
import pytest

from ml.giudice import blocchi

DAY = 86_400_000
ms = lambda *a: int(datetime(*a, tzinfo=timezone.utc).timestamp() * 1000)


def righe(classe, n=20_000, lunga=14, seme=0):
    r = np.random.default_rng(seme)
    a, z = (ms(2021, 12, 1), ms(2026, 12, 27)) if classe == "crypto" else (ms(2024, 2, 1), ms(2026, 12, 27))
    t = np.sort(r.integers(a, z, n))
    return pl.DataFrame({"t": t, "uscita_ts": t + r.integers(1, lunga * DAY, n)})


@pytest.mark.parametrize("classe", ["crypto", "altri"])
def test_nessuna_sovrapposizione(classe):
    d = righe(classe)
    for b in blocchi.schema(classe):
        al, ca, pr = blocchi.dividi(d, b)
        assert al.height and ca.height and pr.height
        assert al["uscita_ts"].max() < b.calibra[0] <= ca["t"].min() and al["t"].max() <= b.calibra[0] - 11 * DAY
        assert ca["uscita_ts"].max() < b.prova[0] <= pr["t"].min() and ca["t"].max() <= b.prova[0] - 11 * DAY
        assert pr["uscita_ts"].max() < blocchi.SIGILLO[classe]


def test_lo_schema_crypto():
    s = blocchi.schema("crypto")
    assert s[0].allena == (ms(2021, 12, 1), ms(2023, 6, 1)) and s[0].calibra == (ms(2023, 6, 1), ms(2023, 8, 1))
    assert s[0].prova == (ms(2023, 8, 1), ms(2023, 11, 1)) and s[1].prova[0] == s[0].prova[1]
    assert s[-1].prova[1] == blocchi.SIGILLO["crypto"] == ms(2026, 6, 28) and len(s) == 12


def test_lo_schema_degli_altri():
    s = blocchi.schema("altri")
    assert s[0].prova[0] == ms(2025, 4, 1) and s[-1].prova[1] == blocchi.SIGILLO["altri"] == ms(2026, 9, 28) and len(s) == 6


def test_allena_con_tutto_il_passato_anche_prima_dell_inizio():
    """Il giornaliero delle azioni arriva al 2016: conta per imparare, non sposta i blocchi."""
    b = blocchi.schema("altri")[0]
    d = pl.DataFrame({"t": [ms(2018, 1, 1)], "uscita_ts": [ms(2018, 1, 5)]})
    assert blocchi.dividi(d, b)[0].height == 1


def correlazione_fuori_campione(d):
    """Regressione lineare allenata sul passato di ogni blocco: quanto le previsioni seguono gli esiti mai visti."""
    out = []
    for b in blocchi.schema("crypto"):
        al, _, pr = blocchi.dividi(d, b)
        X = lambda x: np.column_stack([x["a"], x["b"], np.ones(x.height)])
        w = np.linalg.lstsq(X(al), al["y"].to_numpy(), rcond=None)[0]
        out.append(np.corrcoef(X(pr) @ w, pr["y"].to_numpy())[0, 1])
    return float(np.mean(out))


def test_esiti_mescolati():
    d, r = righe("crypto", 60_000), np.random.default_rng(1)
    d = d.with_columns(a=pl.Series(r.normal(size=d.height)), b=pl.Series(r.normal(size=d.height)))
    d = d.with_columns(y=0.3 * pl.col("a") + pl.Series(r.normal(size=d.height)))
    assert correlazione_fuori_campione(d) > 0.25
    assert abs(correlazione_fuori_campione(d.with_columns(pl.col("y").shuffle(seed=2)))) < 0.05
