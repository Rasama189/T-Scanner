from datetime import date

import numpy as np
import polars as pl

from ml.giudice import casuali
from ml.tests import finti

H, DAY = 3_600_000, 86_400_000


def test_ingressi_a_caso_dentro_il_blocco_e_nell_universo():
    b = finti.barre(finti.quarti(90))
    da, a = finti.T0 + 20 * DAY, finti.T0 + 80 * DAY  # 5 dicembre 2023 → 3 febbraio 2024
    trade = [{"id": 7, "lato": -1, "rif": "4h", "blocco": 0}, {"id": 8, "lato": 1, "rif": "1h", "blocco": 0}]
    c = casuali.estrai(b, trade, {0: (da, a)}, 20, mesi=[date(2024, 1, 1)])
    t = c["t"].to_numpy()
    assert c.height == 40 and c.group_by("per").len()["len"].to_list() == [20, 20]
    assert (t % H == 0).all() and t.min() >= max(da, 1_704_067_200_000) and t.max() < 1_706_745_600_000
    assert set(c.filter(pl.col("per") == 7).select("lato", "rif").unique().rows()) == {(-1, "4h")}
    assert c["prezzo"].to_list() == c.join(b["1h"], left_on="t", right_on="close_ts", maintain_order="left")["c"].to_list()
    assert c.equals(casuali.estrai(b, trade, {0: (da, a)}, 20, mesi=[date(2024, 1, 1)]))
    assert casuali.estrai(b, trade, {0: (da, a)}, 20, mesi=[date(2022, 1, 1)]).is_empty()


def test_duecento_simulazioni():
    p = pl.DataFrame({"per": [1, 1, 2, 2, 2], "r_netto": [1.0, 1.0, -1.0, -1.0, 2.0]})
    m = casuali.simulazioni(p, 200)
    assert len(m) == 200 and set(np.round(m, 6)) == {0.0, 1.5} and 0.2 < (m == 1.5).mean() < 0.47


def test_nessun_trade():
    assert len(casuali.simulazioni(pl.DataFrame(schema={"per": pl.Int64, "r_netto": pl.Float64}), 200)) == 0
