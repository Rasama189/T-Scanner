import json
import os
import sqlite3
import threading

import httpx
import polars as pl
import pytest

from ml.tests.finti import T0
from ml.tests.test_motore import dati, mondo, scorri  # noqa: F401  (mondo finto già pronto)
from ml.vivo import api

M1, H, DAY = 60_000, 3_600_000, 86_400_000


class Consulente:
    def _barre(self, m, key, adesso):
        return m.barre("BTC-USDT-SWAP"), True

    def chiedi(self, m, adesso, inst, lato, prezzo, sl, tp, rischio, spread_pct):
        if not sl:
            raise ValueError("Manca lo stop loss")
        return {"netto": 0.12, "prob": 0.4, "sl": sl, "tp": tp, "spread": spread_pct}


@pytest.fixture
def scheda(mondo, tmp_path):
    tempo, o, crea = mondo
    (tmp_path / "vivo").mkdir(exist_ok=True)
    (tmp_path / "vivo" / "storico.json").write_text(json.dumps({"curva": [], "criteri": [], "calibrazione": [], "importanza": [], "note": ["x"]}), encoding="utf-8")
    m = crea()
    for v in m.versioni.values():
        v.info = v.info | {"nata": 1, "esempi": 10, "dal": 1, "al": 2}
    while not (r := m.archivio.righe("SELECT id FROM trade")):
        scorri(m, tempo, tempo[0] + H)
    scorri(m, tempo, tempo[0] + 5 * H)
    return api.Scheda(m, Consulente(), tmp_path / "scanner.db"), tempo


def test_l_oggetto_ha_tutto_cio_che_la_scheda_mostra(scheda):
    s, tempo = scheda
    d = json.loads(s.json())
    assert set(d) == {"ora", "inizio", "stato", "perche_sospeso", "posti", "conti", "trade", "occasioni", "storico", "casuali_vivo", "criteri", "tentativi", "tuoi", "versioni",
                      "prossimo", "calibrazione", "importanza", "salute"}
    t = d["trade"][0]
    assert t["candele"] and t["candele"][0][0] < t["t0"] and all(a[0] < b[0] for a, b in zip(t["candele"], t["candele"][1:]))
    assert t["lato"] * (t["ingresso"] - t["stop"]) > 0 and t["lato"] * (t["target0"] - t["ingresso"]) > 0 and t["decisioni"]
    c = d["conti"]["principale"]
    assert c["capitale"] == pytest.approx(c["curva"][-1][1], abs=0.01) and c["chiusi"] == len(c["curva"]) - 1
    assert d["stato"] == "NON SUPERATO" and all(v["ok"] for v in d["salute"]["voci"])


def test_parere_scritto_una_volta_e_poi_l_esito(scheda, tmp_path):
    s, tempo = scheda
    t = tempo[0] - 2 * M1
    x = dict(conto="live", inst="BTC-USDT-SWAP", lato=1, t=t, ingresso=100.0)
    assert s.posizione(**x)["scritto"] and not s.posizione(**x, sl=99.0)["scritto"]
    assert not s.posizione(**x | {"t": t - DAY})["scritto"]
    p = s.m.archivio.righe("SELECT * FROM pareri")[0]
    assert p["sl"] < 100 and p["atteso"] == 0.12
    c = sqlite3.connect(tmp_path / "scanner.db")
    c.execute("CREATE TABLE journal (id INTEGER PRIMARY KEY, account, inst, side, open_ts, close_ts, qty, pnl)")
    c.execute("INSERT INTO journal VALUES (1,'live','BTC-USDT-SWAP','long',?,?,2.0,?)", (t, t + H, 3 * p["rischio_px"]))
    c.commit(), c.close()
    s.esiti_pareri()
    v = s.dati()["tuoi"]["voci"]
    assert len(v) == 1 and v[0]["r"] == pytest.approx(1.5)


def test_il_server_risponde_solo_a_questo_pc(scheda):
    s, _ = scheda
    h = api.server(s, 0)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    u = f"http://127.0.0.1:{h.server_address[1]}"
    try:
        assert httpx.get(u + "/stato").json()["posti"] == 5
        assert httpx.get(u + "/stato", headers={"Host": "sito.cattivo"}).status_code == 403
        assert httpx.get(u + "/stato", headers={"Origin": "https://sito.cattivo"}).status_code == 403
        r = httpx.post(u + "/analizza", json={"inst": "BTC-USDT-SWAP", "lato": 1, "prezzo": 100, "sl": None, "tp": None})
        assert r.status_code == 400 and "stop" in r.json()["errore"]
        assert httpx.post(u + "/analizza", json={"inst": "BTC-USDT-SWAP", "lato": 1, "prezzo": 100, "sl": 99, "tp": None}).json()["netto"] == 0.12
        assert httpx.get(u + "/altro").status_code == 404
        with pytest.raises(OSError):
            api.server(s, h.server_address[1])
    finally:
        h.shutdown(), h.server_close()


def test_sa_se_il_padre_e_acceso():
    assert api._vivo(os.getpid()) and not api._vivo(2_000_000_000)
