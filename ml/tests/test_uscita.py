import numpy as np
import polars as pl
import pytest

from ml.giudice import esiti, regole, uscita
from ml.giudice.esiti import Percorso
from ml.giudice.regole import Trade

M, H, DAY = 60_000, 3_600_000, 86_400_000
T0 = 1_700_006_400_000


def casuale(seme, n=1500, passo=15 * M):
    r = np.random.default_rng(seme)
    c = 100 * np.exp(np.cumsum(r.normal(0, 0.004, n)))
    o = np.concatenate([[100.0], c[:-1] * (1 + r.normal(0, 0.001, n - 1))])
    h, l = np.maximum(o, c) * (1 + abs(r.normal(0, 0.002, n))), np.minimum(o, c) * (1 - abs(r.normal(0, 0.002, n)))
    ts = T0 + np.arange(n) * passo
    return Percorso(ts, o, h, l, c, ts + passo), r


def uno(p, giudizio, lato=1, atr=1.0, **k):
    c = pl.DataFrame({"id": [7], "t": [T0], "lato": [lato], "rif": ["1h"], "atr": [atr]})
    e = uscita.esiti(c, p, k.pop("funding", None), 0.001, T0 + 400 * DAY, {7: giudizio}, **k)
    return e.row(0, named=True)


def giudizio(primo, *righe):
    ct, res, tgt = zip(*righe) if righe else ((), (), ())
    return uscita.Giudizio(primo, np.array(ct, np.int64), np.array(res, float), np.array(tgt, float))


def percorso(righe, passo=M):
    a = np.array(righe, float)
    ts = T0 + np.arange(len(a)) * passo
    return Percorso(ts, *a.T, ts + passo)


@pytest.mark.parametrize("orologio", [None, regole.senza_fine_settimana])
def test_uguale_alle_regole_passo_passo(orologio):
    """200 percorsi a caso, con giudizi a caso: la versione veloce e l'oggetto usato dal vivo dicono la stessa cosa."""
    motivi = set()
    for seme in range(200):
        p, r = casuale(seme)
        lato, atr = int(r.choice([-1, 1])), float(r.uniform(0.3, 2.5))
        ct = np.arange(T0 + H, T0 + 12 * DAY, H * int(r.choice([1, 4])))
        g = uscita.Giudizio(float(r.uniform(0.2, 4)), ct, r.normal(0.6, 0.25, len(ct)), r.uniform(0.0, 5, len(ct)))
        t = Trade(lato, T0, p.o[0], atr, orologio)
        t.decidi(target=p.o[0] + lato * t.rischio * g.primo)
        d, u = 0, None
        for i in range(len(p.ts)):
            while d < len(ct) and ct[d] <= p.ts[i]:
                t.decidi(target=p.o[0] + lato * t.rischio * g.target[d], chiudi=g.residuo[d] < 0)
                d += 1
            u = t.candela(int(p.ts[i]), p.o[i], p.h[i], p.l[i], p.c[i], int(p.fine[i]))
            if u:
                break
        e = uno(p, g, lato, atr, orologio=orologio)
        assert (e["uscita_ts"], e["motivo"]) == (u.ts, u.motivo) and e["uscita"] == pytest.approx(u.prezzo)
        assert e["mfe_r"] == pytest.approx(t.mfe_r) and e["mae_r"] == pytest.approx(t.mae_r)
        motivi.add(u.motivo)
    assert {"stop", "modello", "target"} <= motivi


def test_senza_giudizi_e_target_lontano_e_l_uscita_di_controllo():
    for seme in range(40):
        p, _ = casuale(seme)
        e, c = uno(p, giudizio(1e9)), esiti.controllo(p, 0, 1, 1.0)
        assert (e["uscita_ts"], e["uscita"], e["motivo"]) == c[1:]


def test_target_a_mano_con_costi_e_funding():
    """Long da 100, rischio 2, target 1,5 R = 103: toccato nel secondo minuto."""
    p = percorso([[100, 101, 99.5, 101], [101, 104, 100.5, 103.5], [103, 103, 90, 90]])
    f = pl.DataFrame({"ts": [T0 - H, T0 + M], "rate": [0.0, 0.0001]})
    e = uno(p, giudizio(1.5), funding=f)
    assert e["motivo"] == "target" and e["uscita"] == 103 and e["uscita_ts"] == T0 + 2 * M and e["r_lordo"] == 1.5
    assert e["r_costi"] == pytest.approx(-0.001 * 203 / 2) and e["r_funding"] == pytest.approx(-0.0001 * 101 / 2)
    assert e["r_netto"] == pytest.approx(1.5 - 0.1015 - 0.00505)


def test_il_modello_chiude_all_apertura_successiva():
    p = percorso([[100, 101, 99.5, 101], [101.5, 104, 100.5, 103.5], [103, 103, 90, 90]])
    e = uno(p, giudizio(9, (T0 + M, -0.01, 9)))
    assert (e["motivo"], e["uscita"], e["uscita_ts"]) == ("modello", 101.5, T0 + M)


def test_target_gia_superato_si_esce_all_apertura():
    p = percorso([[100, 101, 99.5, 101], [101.5, 104, 100.5, 103.5], [103, 103, 90, 90]])
    e = uno(p, giudizio(9, (T0 + M, 0.5, 0.2)))
    assert (e["motivo"], e["uscita"]) == ("target", 101.5)


def test_stop_e_target_nella_stessa_candela_conta_lo_stop():
    e = uno(percorso([[100, 105, 97, 104]]), giudizio(1.0))
    assert (e["motivo"], e["r_lordo"]) == ("stop", -1)


def test_mai_dopo_l_uscita_di_controllo():
    for seme in range(60):
        p, r = casuale(seme)
        ct = np.arange(T0 + H, T0 + 12 * DAY, H)
        e = uno(p, uscita.Giudizio(2.0, ct, r.normal(0.6, 0.3, len(ct)), r.uniform(0, 5, len(ct))))
        assert e["uscita_ts"] <= esiti.controllo(p, 0, 1, 1.0)[1]
