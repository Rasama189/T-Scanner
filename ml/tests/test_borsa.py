from datetime import datetime, timezone

import polars as pl

from ml.dati import borsa

H = 3_600_000


def t(s: str) -> int:
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() * 1000)


def ore(quando: list[str], c: list[float] | None = None, vol: list[float] | None = None, o: list[float] | None = None):
    n = len(quando)
    c = c or [100.0] * n
    o = o or c
    return pl.DataFrame({"ts": [t(q) for q in quando], "o": o, "h": [max(a, b) + 0.1 for a, b in zip(o, c)],
                         "l": [min(a, b) - 0.1 for a, b in zip(o, c)], "c": c, "vol": vol or [5.0] * n})


VIGILIA = ["2026-12-24 14:30", "2026-12-24 15:30", "2026-12-24 16:30", "2026-12-24 18:00"]


def test_via_la_candela_fantasma_dopo_la_chiusura():
    assert borsa.pulisci(ore(VIGILIA, vol=[5.0, 5.0, 5.0, 0.0]), "azioni")["ts"].to_list() == [t(q) for q in VIGILIA[:3]]


def test_la_pausa_pranzo_di_hong_kong_resta():
    hk = ["2026-12-22 01:30", "2026-12-22 02:30", "2026-12-22 03:30", "2026-12-22 05:00", "2026-12-22 06:00"]
    assert borsa.pulisci(ore(hk), "azioni").height == 5


def test_la_chiusura_di_ogni_candela():
    d = borsa.pulisci(ore(["2026-12-22 19:30", "2026-12-22 20:30", "2026-12-23 14:30"]), "azioni")
    assert d["close_ts"].to_list() == [t("2026-12-22 20:30"), t("2026-12-22 21:00"), t("2026-12-23 15:00")]
    f = borsa.pulisci(ore(["2026-12-22 21:00", "2026-12-22 23:00"]), "materie")
    assert f["close_ts"].to_list() == [t("2026-12-22 22:00"), t("2026-12-23 00:00")]


def test_stacco_di_scadenza_ma_non_il_fine_settimana():
    q = [f"2026-12-22 {h:02d}:00" for h in range(1, 12)] + ["2026-12-22 23:00", "2026-12-25 23:00"]
    c = [100.0] * 11 + [102.5, 110.0]
    assert borsa.stacchi(ore(q, c)) == [t("2026-12-22 23:00")]


def test_candele_okx_dentro_la_seduta():
    ts = [t("2026-12-22 14:00") + i * 60_000 for i in range(8 * 60)]
    m1 = pl.DataFrame({"ts": ts, "o": 1.0, "h": 2.0, "l": 0.5, "c": [float(i) for i in range(480)], "vol": 1.0})
    s = pl.DataFrame({"da": [t("2026-12-22 14:30")], "a": [t("2026-12-22 21:00")]})
    d = borsa.da_minuti(m1, s, H)
    assert d["ts"].to_list() == [t("2026-12-22 14:30") + k * H for k in range(7)]
    assert d["close_ts"].to_list()[-1] == t("2026-12-22 21:00")
    assert d["vol"].to_list() == [60.0] * 6 + [30.0] and d["c"][0] == 89.0


def test_sedute():
    s = borsa.sedute(borsa.pulisci(ore(["2026-12-22 19:30", "2026-12-22 20:30", "2026-12-23 14:30"]), "azioni"))
    assert s.rows() == [(t("2026-12-22 19:30"), t("2026-12-22 21:00")), (t("2026-12-23 14:30"), t("2026-12-23 15:00"))]


def test_giornaliere_note_solo_a_giorno_finito():
    q = [f"2026-12-{g} {h}:30" for g in (21, 22, 23) for h in (14, 15, 16)]
    d = borsa.pulisci(ore(q, c=[float(i) for i in range(1, 10)]), "azioni")
    g = borsa.giorni(d)
    assert g["c"].to_list() == [3.0, 6.0]  # il 23 è ancora in corso
    assert g["close_ts"].to_list() == [t("2026-12-22 00:00"), t("2026-12-23 00:00")]
    assert borsa.giorni(d.filter(pl.col("ts") != t(q[0])))["c"].to_list() == [6.0]  # 21: solo due ore
