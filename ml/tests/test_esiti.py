import numpy as np
import polars as pl
import pytest

from ml.giudice import costi, esiti, regole
from ml.giudice.regole import Trade

M, H, DAY = 60_000, 3_600_000, 86_400_000
T0 = 1_700_006_400_000
LATO = 0.001  # costo per lato di prova: 0,1%


def percorso(righe, passo=M, da=T0):
    a = np.array(righe, float)
    ts = da + np.arange(len(a)) * passo
    return esiti.Percorso(ts, *a.T, ts + passo)


def uno(p, lato=1, atr=1.0, t=T0, funding=None, fine=T0 + 400 * DAY, chiusure=(), **k):
    c = pl.DataFrame({"id": [7], "t": [t], "lato": [lato], "rif": ["1h"], "atr": [atr]})
    e, h = esiti.calcola(c, p, funding, LATO, fine, {"1h": np.array(chiusure, np.int64)}, **k)
    return (e.row(0, named=True) if e.height else None), h


def test_long_in_stop_fatto_a_mano():
    p = percorso([[100, 101, 99.5, 100], [100, 100, 97, 97.5]])
    f = pl.DataFrame({"ts": [T0 - H, T0 + M], "rate": [0.5, 0.0001]})  # il primo pagamento è prima dell'ingresso
    e, _ = uno(p, funding=f)
    assert e["motivo"] == "stop" and e["ingresso"] == 100 and e["uscita"] == 98 and e["uscita_ts"] == T0 + 2 * M
    assert e["r_lordo"] == -1 and e["r_costi"] == pytest.approx(-0.001 * 198 / 2) and e["r_funding"] == pytest.approx(-0.005)
    assert e["r_netto"] == pytest.approx(-1 - 0.099 - 0.005) and e["r_stress"] == pytest.approx(-1 - 0.1485 - 0.0075)
    assert e["mfe_r"] == 0.5 and e["mae_r"] == -1 and not e["funding_stimato"]


def test_short_a_tempo_fatto_a_mano():
    """Short da 200 con ATR 5: rischio 10. Scende di 1 al giorno, esce al decimo giorno a 190: +1 R."""
    p = percorso([[200 - k, 200 - k, 199 - k, 199 - k] for k in range(12)], passo=DAY)
    f = pl.DataFrame({"ts": [T0 + k * DAY for k in range(-1, 11)], "rate": [0.001] * 12})
    e, _ = uno(p, lato=-1, atr=5, funding=f)
    assert e["motivo"] == "tempo" and e["uscita"] == 190 and e["r_lordo"] == 1 and e["ore"] == 240
    assert e["r_costi"] == pytest.approx(-0.001 * 390 / 10)
    incassato = 0.001 * sum(200 - k for k in range(1, 11)) / 10  # lo short incassa il funding positivo
    assert e["r_funding"] == pytest.approx(incassato)
    assert e["r_stress"] == pytest.approx(1 - 1.5 * 0.039 + incassato)


def test_buco_all_ingresso():
    p = percorso([[100, 101, 97, 98]] * 3, da=T0 + 5 * M)
    assert uno(p)[0] is not None
    assert uno(percorso([[100, 101, 97, 98]] * 3, da=T0 + 6 * M))[0] is None


def test_moneta_tolta_dal_listino_a_trade_aperto():
    p = percorso([[100, 100.5, 99.5, 100.4]] * 30)
    e, _ = uno(p)
    assert e["motivo"] == "fuori listino" and e["uscita"] == 100.4 and e["uscita_ts"] == T0 + 30 * M


def test_interruzione_di_due_giorni_a_trade_aperto():
    a, b = percorso([[100, 100.5, 99.5, 100.4]] * 30), percorso([[50, 50, 50, 50]] * 30, da=T0 + 2 * DAY)
    p = esiti.Percorso(*(np.concatenate([x, y]) for x, y in zip(a, b)))
    assert uno(p)[0]["motivo"] == "fuori listino" and uno(p)[0]["uscita"] == 100.4


def test_a_fine_dati_nessun_esito_inventato():
    p = percorso([[100, 100.5, 99.5, 100.4]] * 30)
    assert uno(p, fine=T0 + 30 * M)[0] is None


def test_funding_mancante_si_stima_e_si_dice():
    p = percorso([[200 - k, 200 - k, 199 - k, 199 - k] for k in range(12)], passo=DAY)
    for f in (None, pl.DataFrame({"ts": [T0 + 5 * DAY], "rate": [0.001]})):
        e, _ = uno(p, lato=-1, atr=5, funding=f, stima_giorno=0.0003)
        assert e["funding_stimato"] and e["r_funding"] == pytest.approx(0.0003 * 10 * 200 / 10)


def caso(seme, n=3000, passo=5 * M):
    r = np.random.default_rng(seme)
    c = 100 * np.exp(np.cumsum(r.normal(r.normal(0, 1e-4), 0.001, n)))
    o = np.concatenate([[100], c[:-1]]) * (1 + r.normal(0, 2e-4, n))
    return percorso(np.stack([o, np.maximum(o, c) * (1 + abs(r.normal(0, 3e-4, n))), np.minimum(o, c) * (1 - abs(r.normal(0, 3e-4, n))), c], 1), passo)


@pytest.mark.parametrize("orologio", [None, regole.senza_fine_settimana])
def test_il_calcolo_veloce_e_il_trade_passo_passo_coincidono(orologio):
    motivi = set()
    for s in range(300):
        p, lato, atr = caso(s), 1 if s % 2 else -1, [0.5, 1.5, 4][s % 3]
        t, u = Trade(lato, int(p.ts[0]), p.o[0], atr, orologio), None
        for k in range(len(p.ts)):
            u = t.candela(int(p.ts[k]), p.o[k], p.h[k], p.l[k], p.c[k], int(p.fine[k]))
            if u:
                break
        j, ts, px, motivo = esiti.controllo(p, 0, lato, atr, orologio)
        assert (j, ts, px, motivo) == (k, u.ts, u.prezzo, u.motivo), s
        e, _ = uno(p, lato, atr, orologio=orologio)
        assert e["mfe_r"] == pytest.approx(t.mfe_r) and e["mae_r"] == pytest.approx(t.mae_r)
        motivi.add(motivo)
    assert motivi == {"stop", "fermo", "tempo"}


def test_le_righe_di_tenuta():
    p = caso(4)
    f = pl.DataFrame({"ts": [T0 + k * 8 * H for k in range(-3, 40)], "rate": [2e-4] * 43})
    e, h = uno(p, 1, 1.5, funding=f, chiusure=[T0 + k * H for k in range(300)])
    assert h.height == int((e["uscita_ts"] - 1 - T0) // H) and h["t"].is_sorted() and h["t"][0] == T0 + H and set(h["id"]) == {7}
    r = h.row(10, named=True)
    k = int(np.searchsorted(p.ts, r["t"]))
    assert r["r_ora"] == pytest.approx((p.o[k] - 100) / 3 if p.o[0] == 100 else (p.o[k] - p.o[0]) / 3)
    pagato = -sum(2e-4 * p.c[np.searchsorted(p.fine, x, "right") - 1] / 3 for x in f["ts"] if T0 < x <= r["t"])
    assert r["r_ora"] + r["r_residuo"] + pagato == pytest.approx(e["r_lordo"] + e["r_funding"])
    assert r["mfe_r"] == pytest.approx(max(0, (p.h[:k].max() - p.o[0]) / 3)) and r["ore_aperto"] == 11
    assert (h["mfe_residuo"] >= h["r_ora"] - 1e-12).all() and h["mfe_residuo"].max() <= e["mfe_r"] + 1e-12


def test_costo_per_lato():
    cfg = {"taker_pct_lato": 0.05, "slittamento_pct_lato": 0.02}
    assert costi.lato(0.04, cfg) == pytest.approx(0.0009)  # 0,05% + metà di 0,04% + 0,02%


def test_spread_mancante_prudente():
    m = {f"A{i}-USD_UM_XPERP-310404": {"spread_pct": s, "usd24h": 1, "n": 1} for i, s in enumerate((0.01, 0.02, 0.03, 0.04, 0.05))}
    per_asset, riserva = costi.spread(m, {f"A{i}": "crypto" for i in range(5)})
    assert per_asset["A1"] == 0.02 and riserva["crypto"] == 0.04


def test_le_ore_senza_record_seguono_l_orologio_di_borsa():
    ven = T0 + 2 * DAY + 20 * H
    p = percorso([[100, 100, 100, 100]] * 90, passo=H, da=ven)
    _, h = uno(p, t=ven, chiusure=[ven + 66 * H], orologio=regole.senza_fine_settimana)
    assert h["ore_senza_record"].to_list() == [18.0] and h["ore_aperto"].to_list() == [66.0]
