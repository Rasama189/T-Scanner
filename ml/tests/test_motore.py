"""Il ciclo intero con un OKX finto: candele inventate, modelli finti, tempo che scorre a comando."""
import json

import numpy as np
import polars as pl
import pytest

from ml.dati import serie
from ml.giudice import candidati, variabili as V
from ml.tests.finti import T0, barre, quarti
from ml.vivo import archivio, casuali_vivo, mercato as M, motore, okx

M1, M15, H, DAY = 60_000, 900_000, 3_600_000, 86_400_000
KEYS = ("BTC-USDT-SWAP", "AAA-USDT-SWAP", "BBB-USDT-SWAP")


class Okx:
    def __init__(self, dati, orologio):
        self.dati, self.ora, self.guasto, self.volume = dati, orologio, False, 5e6

    def _ok(self):
        if self.guasto:
            raise okx.Errore("giù")

    def _di(self, inst):
        return self.dati[inst.split("-")[0] + "-USDT-SWAP"]

    def candele(self, inst, bar, da, adesso):
        self._ok()
        d = self._di(inst)
        if bar == "1m":  # ogni quarto d'ora diventa 15 minuti che ne percorrono apertura, estremi e chiusura
            x = d.filter(pl.col("ts").is_between(da - M15, adesso))
            righe = []
            for ts, o, h, l, c in x.select("ts", "o", "h", "l", "c").iter_rows():
                p = [o, h, l, c] if c < o else [o, l, h, c]
                p = [p[0]] * 4 + [p[1]] * 4 + [p[2]] * 4 + [p[3]] * 3
                for k in range(15):
                    a, z = (o if k == 0 else p[k - 1]), p[k]
                    righe.append((ts + k * M1, ts + (k + 1) * M1, a, max(a, z), min(a, z), z, 1.0))
            r = pl.DataFrame(righe, schema=okx.SCHEMA, orient="row")
        else:
            r = d.select(okx.SCHEMA.keys())
        return r.filter((pl.col("ts") >= da) & (pl.col("close_ts") <= adesso))

    def xperp(self):
        self._ok()
        out = {}
        for k in KEYS:
            p = self._di(k).filter(pl.col("close_ts") <= self.ora())["c"][-1]
            out[k.split("-")[0]] = {"inst": k.split("-")[0] + "-USD_UM_XPERP-310404", "bid": p * 0.9999, "ask": p * 1.0001, "last": p, "ts": self.ora(), "spread_pct": 0.02, "usd24h": self.volume}
        return out

    def funding(self, inst):
        self._ok()
        return pl.DataFrame({"ts": [T0 + k * 8 * H for k in range(400)], "rate": [0.0001] * 400})


class Orari:
    sempre = set()

    def aggiorna(self, adesso):
        pass


class Versione:
    info = {"nome": "Finta", "platt": [0, 1]}
    voto = 0.2

    class r:
        media, b, colonne, modello = 0.0, 1.0, V.INGRESSO, None

    def ingresso(self, d):
        return pl.DataFrame({"atteso": [self.voto] * d.height, "prob": [0.3] * d.height, "spinta": [2.0] * d.height})

    def tenuta(self, d):
        assert d.columns == V.TENUTA
        x = float(np.nan_to_num(d["mov_6"][0]))
        return pl.DataFrame({"residuo": [0.2 + 0.1 * np.tanh(x)], "target": [d["r_ora"][0] + 2.0]})


@pytest.fixture(scope="module")
def dati():
    return {k: quarti(420, seme=n + 3, vol=0.006) for n, k in enumerate(KEYS)}


@pytest.fixture
def mondo(tmp_path, dati, monkeypatch):
    monkeypatch.setattr(motore.perche, "motivi", lambda s, r: {"base": 0.0, "voci": []})
    tempo = [T0 + 410 * DAY + M1]
    ora = lambda: tempo[0]
    o = Okx(dati, ora)

    def crea(versione=Versione()):
        m = M.Mercato.__new__(M.Mercato)
        m.root, m.okx, m.orari, m.classi, m.rango = tmp_path, o, Orari(), {}, {k: n + 1 for n, k in enumerate(KEYS)}
        m.mese, m.serie, m._archivio, m._funding, m._merc, m._barre = M.inizio_mese(tempo[0]), {}, {}, {}, {}, {}
        m.aggiorna_universo = lambda adesso: False
        m.serie = {k: M.Serie(tmp_path, k, dati[k].filter(pl.col("close_ts") <= tempo[0])) for k in KEYS}
        return motore.Motore(tmp_path, o, m, archivio.Archivio(tmp_path / "ml.db"), {"crypto": versione, "altri": versione}, ora)
    return tempo, o, crea


def scorri(m, tempo, fino, passo=15 * M1):
    while tempo[0] < fino:
        tempo[0] += passo
        m.giro()


def foto(m):
    return m.archivio.righe("SELECT conto, asset, lato, t0, ingresso, uscita_ts, uscita, motivo, r_netto, c_ts, c_r FROM trade ORDER BY id")


def test_opera_da_solo_e_sa_dire_perche(mondo):
    tempo, o, crea = mondo
    m = crea()
    scorri(m, tempo, tempo[0] + 36 * H)
    occ, tr = m.archivio.righe("SELECT * FROM occasioni"), m.archivio.righe("SELECT * FROM trade")
    assert len(occ) > 3 and any(t["conto"] == "principale" for t in tr) and any(t["uscita_ts"] for t in tr)
    vere = pl.concat([candidati.trova(barre(d), "crypto").with_columns(k=pl.lit(k)) for k, d in o.dati.items()]).filter(pl.col("t").is_between(T0 + 410 * DAY + 1, tempo[0] - M15))
    assert {(x["key"], x["t"], x["fonte"], x["lato"]) for x in occ if T0 + 410 * DAY < x["t"] <= tempo[0] - M15} == set(vere.select("k", "t", "fonte", "lato").rows())
    for t in tr:
        nato = next(x for x in occ if x["id"] == t["occasione"])
        assert 0 <= t["t0"] - nato["t"] <= 15 * M1
        aperti = [y for y in tr if y["conto"] == t["conto"] and y["id"] != t["id"] and y["t0"] <= t["t0"] and (y["uscita_ts"] or 9e18) > t["t0"]]
        assert len(aperti) < 5 and t["asset"] not in [y["asset"] for y in aperti]
    assert all(x["motivo"] for x in occ)


def test_spento_e_riacceso_da_lo_stesso_risultato(mondo, tmp_path):
    tempo, o, crea = mondo
    m = crea()
    while not foto(m):
        scorri(m, tempo, tempo[0] + H)
    nato, fine = tempo[0], tempo[0] + 30 * H
    m.archivio.c.execute(f"VACUUM INTO '{(tmp_path / 'copia.db').as_posix()}'")
    n = len(foto(m))
    scorri(m, tempo, fine)
    vivo = foto(m)[:n]
    m.archivio.chiudi()
    for f in ("ml.db", "ml.db-wal", "ml.db-shm"):
        (tmp_path / f).unlink(missing_ok=True)
    (tmp_path / "copia.db").rename(tmp_path / "ml.db")
    tempo[0] = fine  # trenta ore a PC spento
    r = crea()
    for _ in range(3):
        tempo[0] += M1
        r.giro()
    rifatto = foto(r)[:n]
    for a, b in zip(vivo, rifatto):
        assert {k: v for k, v in a.items() if v is not None and k != "r_netto" and k != "c_r"} == {k: b[k] for k in a if a[k] is not None and k != "r_netto" and k != "c_r"}
        assert a["r_netto"] is None or b["r_netto"] == pytest.approx(a["r_netto"])


def test_okx_giu_sospende_e_poi_riprende(mondo):
    tempo, o, crea = mondo
    m = crea()
    scorri(m, tempo, tempo[0] + H)
    assert m.sospeso() is None
    o.guasto = True
    scorri(m, tempo, tempo[0] + 2 * H)
    n = len(m.archivio.righe("SELECT id FROM trade"))
    assert m.sospeso() and m.guasti
    o.guasto = False
    scorri(m, tempo, tempo[0] + 20 * M1)
    assert m.sospeso() is None and not m.guasti
    d = m.mercato.serie["BTC-USDT-SWAP"].d["ts"]
    assert (d.diff().drop_nulls() == M15).all()
    assert all(0 <= t["t0"] - t["t"] <= 15 * M1 for t in m.archivio.righe("SELECT t0, o.t FROM trade JOIN occasioni o ON o.id=occasione")) and n >= 0


def test_voti_bassi_solo_esplorazione(mondo):
    tempo, o, crea = mondo
    v = Versione()
    v.voto = 0.01
    m = crea(v)
    scorri(m, tempo, tempo[0] + 24 * H)
    assert {t["conto"] for t in m.archivio.righe("SELECT conto FROM trade")} <= {"esplorazione"}
    assert {x["motivo"] for x in m.archivio.righe("SELECT motivo FROM occasioni WHERE t > ?", T0 + 410 * DAY)} == {"poco"}


def test_prezzi_vecchi_si_rileggono_prima_di_decidere(mondo):
    tempo, o, crea = mondo
    m = crea()
    scorri(m, tempo, tempo[0] + M15)
    tempo[0] += 5 * M1  # un giro lungo: i prezzi letti all'inizio non valgono più
    p = o.xperp()["BTC"]
    m._registra(dict(t=tempo[0] - M1, asset="BTC", key=KEYS[0], lato=1, fonte="segnale:prova", rif="1h", prezzo=p["last"], atteso=0.5, prob=0.3, spinta=2.0,
                     variabili={"_atr": 0.01}))
    r = m.archivio.righe("SELECT o.motivo, t.ingresso FROM occasioni o LEFT JOIN trade t ON t.occasione=o.id WHERE o.fonte='segnale:prova'")[0]
    assert r["motivo"] in ("preso", "doppio") and m.xp_ts == tempo[0]


def test_calibrazione_lontana_sospende(mondo):
    tempo, o, crea = mondo
    m = crea()
    scorri(m, tempo, tempo[0] + M15)
    for k in range(200):
        m.archivio.trade(conto="esplorazione", asset="X", inst="X", key="X-USDT-SWAP", t0=k, prob=0.5, rischio=1.0, r_netto=-1.0, uscita_ts=k + 1, c_ts=k + 1)
    assert "probabilità" in m.sospeso()


def test_ingressi_a_caso_dal_vivo(dati):
    b = barre(dati[KEYS[1]])
    fine = b["15m"]["close_ts"][-1]
    r = {"id": 4, "rif": "1h", "lato": 1, "costo_lato": 0.0008}
    a = casuali_vivo.pesca(b, r, fine - 60 * DAY, fine, True)
    assert 10 < len(a) <= 20 and np.array_equal(a, casuali_vivo.pesca(b, r, fine - 60 * DAY, fine, True)) and a.min() < 0
    s = casuali_vivo.simula([(k, a) for k in range(12)], 10_000.0, 0.01)
    assert len(s) == 12 and all(x[1] < x[2] for x in s)
