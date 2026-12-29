from datetime import date, datetime, timezone

import polars as pl

from backend.scanner import profiles, triple_rsi
from ml.giudice import candidati
from ml.tests.finti import DAY, H, M15, barre, fino_a, quarti

B = barre(quarti(500, 5))


def lista(d):
    return [list(r) for r in d.select("ts", "o", "h", "l", "c", "vol").rows()]


def visti(c, fonte):
    return c.filter(pl.col("fonte") == f"segnale:{fonte}").select("t", "lato", "prezzo").rows()


def attesi(segnali, bar_ms):
    return [(s["ts"] + bar_ms, 1 if s["side"] == "long" else -1, s["price"]) for s in segnali]


def test_i_segnali_sono_quelli_dello_scanner():
    c = candidati.trova(B, "crypto")
    h1, m15 = lista(B["1h"]), lista(B["15m"])
    prove = {"trend_1h": attesi(profiles.trend_signals(h1, {}), H), "revert_1h": attesi(profiles.lib_signals("revert_1h", h1), H),
             "soldiers_15m": attesi(profiles.soldiers_signals(m15, {}), M15),
             "orb_ny_15m": attesi(profiles.lib_signals("orb_ny_15m", m15), M15),
             "alphatrend_4h": attesi(profiles.lib_signals("alphatrend_4h", lista(B["4h"])), 4 * H),
             "trsi_crypto": attesi(triple_rsi.signals("trsi_crypto", lista(B["1d"])), DAY)}
    for p, a in prove.items():
        assert a and visti(c, p) == a, p
    assert c["t"].is_sorted() and set(c["fonte"]) == {f"segnale:{p}" for p in prove}


def test_la_candela_di_riferimento():
    c = candidati.trova(B, "crypto")
    assert dict(c.select("fonte", "rif").unique().rows()) == {
        "segnale:trend_1h": "1h", "segnale:revert_1h": "1h", "segnale:soldiers_15m": "1h", "segnale:orb_ny_15m": "1h",
        "segnale:alphatrend_4h": "4h", "segnale:trsi_crypto": "1d"}


def test_il_futuro_non_cambia_i_segnali_passati():
    c = candidati.trova(B, "crypto")
    t = c["t"][len(c) // 2]
    assert candidati.trova(fino_a(B, t), "crypto").equals(c.filter(pl.col("t") <= t))


def test_i_profili_delle_azioni():
    f = set(candidati.trova(B, "azioni")["fonte"])
    assert "segnale:trsi_stock" in f and not f & {"segnale:alphatrend_4h", "segnale:trsi_crypto"}
    assert "segnale:trsi_stock" not in set(candidati.trova(B, "materie")["fonte"])


def test_senza_candele_da_15_minuti_restano_gli_altri_profili():
    f = set(candidati.trova({k: v for k, v in B.items() if k != "15m"}, "azioni")["fonte"])
    assert f == {"segnale:trend_1h", "segnale:revert_1h", "segnale:trsi_stock"}


def test_solo_i_mesi_in_cui_la_moneta_era_fra_le_piu_scambiate():
    ms = lambda *a: int(datetime(*a, tzinfo=timezone.utc).timestamp() * 1000)
    c = pl.DataFrame({"t": [ms(2024, 1, 31, 23), ms(2024, 2, 1), ms(2024, 2, 29, 23), ms(2024, 3, 1)]})
    u = pl.DataFrame({"month": [date(2024, 2, 1), date(2024, 3, 1)], "key": ["A", "B"], "rank": [7, 1]})
    d = candidati.nell_universo(c, "A", u)
    assert d["t"].to_list() == [ms(2024, 2, 1), ms(2024, 2, 29, 23)] and d["rango"].to_list() == [7, 7]
