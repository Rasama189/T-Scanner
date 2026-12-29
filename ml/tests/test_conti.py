import json

import numpy as np
import polars as pl
import pytest

from ml.giudice import esiti as E, uscita as U
from ml.vivo import archivio, conti

MIN, H, DAY = 60_000, 3_600_000, 86_400_000
T0 = 1_700_006_400_000


def minuti(giorni, seme=1, vol=0.0009):
    r = np.random.default_rng(seme)
    n = giorni * 1440
    c = 100 * np.exp(np.cumsum(r.normal(0, vol, n)))
    o = np.concatenate([[100.0], c[:-1]])
    return pl.DataFrame({"ts": T0 + np.arange(n) * MIN, "o": o, "h": np.maximum(o, c) * 1.0004, "l": np.minimum(o, c) * 0.9996, "c": c, "vol": np.ones(n)})


def giudice(ct, stato):
    """Un giudizio qualunque ma ripetibile, che dipende dal momento e da com'è messo il trade."""
    x = np.random.default_rng([ct // H, 5]).normal(0.15, 0.12)
    return float(x), stato["r_ora"] + float(abs(x) * 8) + 0.1


def chiusure(a, z):
    return [t for t in range(a // H * H + H, z + 1, H)]


def nuovo(m, i0, lato, atr=1.0, modello=True, spinta=2.5):
    return conti.Seguito.apri(lato, int(m["ts"][i0]), float(m["o"][i0]), atr, spinta if modello else None)


def segui(s, m, passi):
    """Come dal vivo: a ogni passo arrivano le candele nuove."""
    for a, z in zip(passi, passi[1:]):
        x = m[a:z]
        if x.height:
            s.avanza(x, chiusure(s.t0, int(x["ts"][-1])), giudice if s.usa_modello else None)
    return s


@pytest.mark.parametrize("lato", [1, -1])
@pytest.mark.parametrize("seme", range(6))
def test_uguale_allo_storico(lato, seme):
    m, i0 = minuti(12, seme), 95
    p = E.Percorso.da(m)
    s = segui(nuovo(m, i0, lato), m[i0:], [0, m.height - i0])
    ctrl = E.controllo(p, i0, lato, 1.0)
    assert (s.uscita_controllo.ts, s.uscita_controllo.motivo) == (ctrl[1], ctrl[3]) and s.uscita_controllo.prezzo == pytest.approx(ctrl[2])
    d = s.decisioni
    g = U.Giudizio(2.5, *(np.array([x[k] for x in d]) for k in range(3)))
    risk, px = 2.0, float(m["o"][i0])
    k = slice(i0, int(np.searchsorted(p.ts, p.ts[i0] + 10 * DAY)) + 1)
    j, ts, prezzo, motivo = U.anticipa(g, p, k, lato, px, risk, ctrl)
    assert (s.uscita.ts, s.uscita.motivo) == (ts, motivo) and s.uscita.prezzo == pytest.approx(prezzo)


@pytest.mark.parametrize("seme", range(4))
def test_ricostruzione_uguale_al_vivo(seme):
    m, i0 = minuti(12, seme), 95
    vivo = segui(nuovo(m, i0, 1), m[i0:], list(range(0, m.height - i0, 3)) + [m.height - i0])
    x = m[i0:]
    prima = segui(nuovo(m, i0, 1), x, [0, 200])
    dopo = conti.Seguito.da(json.loads(json.dumps(prima.stato())))  # il PC si spegne e riparte
    segui(dopo, x, [200, x.height])
    assert dopo.uscita == vivo.uscita and dopo.uscita_controllo == vivo.uscita_controllo


def test_se_il_giudizio_non_e_ancora_pronto_aspetta():
    m = minuti(1)
    s = nuovo(m, 0, 1, atr=5.0)
    s.avanza(m[:200], chiusure(s.t0, int(m["ts"][199])), lambda ct, st: None)
    assert s.fatte_fino < T0 + H and s.decisioni == []
    s.avanza(m.filter(pl.col("ts") > s.fatte_fino)[:200], chiusure(s.t0, int(m["ts"][199])), lambda ct, st: (0.1, 5.0))
    assert [d[0] for d in s.decisioni] == [T0 + H, T0 + 2 * H, T0 + 3 * H]


def test_senza_modello_vale_solo_l_uscita_di_controllo():
    m = minuti(12, 2)
    s = segui(nuovo(m, 0, 1, modello=False), m, [0, m.height])
    assert s.uscita == s.uscita_controllo and s.decisioni == [] and s.trade.target is None


def test_costi_e_funding_nel_risultato():
    s = conti.Seguito.apri(1, T0, 100.0, 1.0, None)
    s.uscita = conti.Uscita(T0 + 9 * H, 104.0, "target")
    f = pl.DataFrame({"ts": [T0 + 4 * H, T0 + 8 * H, T0 + 12 * H], "rate": [0.001, -0.0005, 0.9]})
    r = s.risultato(s.uscita, 0.001, f, lambda t: 100.0)
    assert r["r_lordo"] == pytest.approx(2.0) and r["r_costi"] == pytest.approx(-0.001 * 204 / 2)
    assert r["r_funding"] == pytest.approx(-(0.1 - 0.05) / 2) and r["r_netto"] == pytest.approx(sum(r[k] for k in ("r_lordo", "r_costi", "r_funding")))


OK = dict(atteso=0.2, eta=30_000, sospeso=False, storia=True, volume=2e6, spread=0.02, aperta=True)


@pytest.mark.parametrize("cambia, motivo", [
    ({}, None), ({"atteso": 0.04}, "poco"), ({"storia": False}, "storia"), ({"volume": 9e5}, "liquidita"), ({"spread": 0.07}, "liquidita"),
    ({"aperta": False}, "borsa"), ({"sospeso": True}, "sospeso"), ({"eta": 16 * MIN}, "tardi")])
def test_perche_scarta(cambia, motivo):
    assert conti.scarto("principale", **OK | cambia) == motivo


def test_l_esplorazione_prende_anche_cio_che_vale_poco_ma_non_ciò_che_non_si_scambia():
    assert conti.scarto("esplorazione", **OK | {"atteso": -0.3, "storia": False, "volume": 2e5, "spread": 0.2}) is None
    assert conti.scarto("esplorazione", **OK | {"volume": 5e4}) == "liquidita"
    assert conti.scarto("esplorazione", **OK | {"eta": 20 * MIN}) == "tardi"


def test_troppo_tardi():
    assert conti.scarto("principale", **OK | {"eta": 15 * MIN + 1}) == "tardi" and conti.scarto("principale", **OK | {"eta": 15 * MIN}) is None


def test_posti_asset_e_valore():
    c = conti.Conto("principale", 10_000.0, [])
    assert c.dimensiona("BTC", 100.0, 1.0) == (None, 100.0, 5_000.0)  # rischia l'1%: 100 $ su uno stop di 2
    aperti = [("ETH", 5_000.0)]
    assert conti.Conto("principale", 10_000.0, aperti).dimensiona("ETH", 100.0, 1.0)[0] == "doppio"
    assert conti.Conto("principale", 10_000.0, [(str(k), 1.0) for k in range(5)]).dimensiona("BTC", 100.0, 1.0)[0] == "posti"
    assert conti.Conto("principale", 10_000.0, [("ETH", 26_000.0)]).dimensiona("BTC", 100.0, 1.0)[0] == "valore"
    assert conti.Conto("esplorazione", 10_000.0, []).dimensiona("BTC", 100.0, 1.0)[1] == 25.0


def test_sorteggio_ripetibile_uno_su_dieci():
    s = [conti.pescata("BTC", T0 + k * H, "segnale:trend_1h", 1) for k in range(5_000)]
    assert s == [conti.pescata("BTC", T0 + k * H, "segnale:trend_1h", 1) for k in range(5_000)] and 0.08 < np.mean(s) < 0.12


def test_archivio_non_ripete_le_occasioni_e_ritrova_i_trade(tmp_path):
    a = archivio.Archivio(tmp_path / "ml.db")
    o = dict(t=T0, asset="BTC", key="BTC-USDT-SWAP", lato=1, fonte="segnale:trend_1h", rif="1h", prezzo=100.0, atteso=0.1, prob=0.3, spinta=2.0, motivo="poco", variabili={"a": 1.0})
    i = a.occasione(**o)
    assert i and a.occasione(**o) is None
    t = a.trade(conto="principale", occasione=i, asset="BTC", inst="BTC-X", key="BTC-USDT-SWAP", classe="crypto", lato=1, fonte="segnale:trend_1h", rif="1h", t0=T0,
                ingresso=100.0, atr=1.0, costo_lato=0.001, rischio=100.0, valore=5_000.0, atteso=0.1, prob=0.3, motivi={"base": 0, "voci": []}, prima=[], stato={"x": 1})
    a.candele(t, minuti(1)[:5])
    a.candele(t, minuti(1)[:7])
    assert a.percorso(t).height == 7
    b = archivio.Archivio(tmp_path / "ml.db")
    assert [r["id"] for r in b.da_seguire()] == [t] and b.da_seguire()[0]["stato"] == {"x": 1}
    b.aggiorna(t, uscita_ts=T0 + H, uscita=101.0, motivo="target", r_netto=0.4, c_ts=T0 + H, c_r=0.4, c_motivo="stop")
    assert b.da_seguire() == [] and b.capitale("principale") == pytest.approx(10_040.0)
    a.chiudi(), b.chiudi()
