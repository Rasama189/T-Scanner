"""Il ponte con il modulo ML: se il modulo è spento, rotto o assente lo scanner va avanti come prima."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend import ml_ponte as P


@pytest.fixture
def modulo(monkeypatch):
    viste = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _manda(self, codice, x):
            b = json.dumps(x).encode()
            self.send_response(codice)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._manda(200, {"stato": "NON SUPERATO"})

        def do_POST(self):
            x = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            viste.append((self.path, x))
            self._manda(*((400, {"errore": "Manca lo stop loss"}) if self.path == "/analizza" and not x["sl"] else (200, {"netto": 0.1, "scritto": True})))
    h = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    monkeypatch.setattr(P, "URL", f"http://127.0.0.1:{h.server_address[1]}")
    yield viste
    h.shutdown()


def test_stato_e_analisi_passano(modulo):
    assert asyncio.run(P.cmd_ml_stato())["stato"] == "NON SUPERATO"
    r = asyncio.run(P.cmd_ml_analizza(inst="BTC-USDT-SWAP", lato=1, prezzo=100.0, sl=98.0, tp=104.0, rischio=50))
    assert r["netto"] == 0.1 and modulo[-1][1]["sl"] == 98.0
    with pytest.raises(ValueError, match="stop"):
        asyncio.run(P.cmd_ml_analizza(inst="BTC-USDT-SWAP", lato=1, prezzo=100.0, sl=None, tp=None, rischio=0))


def test_modulo_spento_lo_dice(monkeypatch):
    monkeypatch.setattr(P, "URL", "http://127.0.0.1:9")
    with pytest.raises(ValueError, match="spento|avviando"):
        asyncio.run(P.cmd_ml_stato())


def test_avvisa_solo_delle_posizioni_nuove(modulo):
    pos = lambda inst, t, **k: {"inst": inst, "side": "long", "entry": 100.0, "qty": 1.0, "sl": None, "tp": None, "open_ts": t, **k}
    ora = 1_000_000_000_000
    v = P.Posizioni()
    asyncio.run(v.guarda({"live": [pos("A-USDT-SWAP", ora - 5_000)], "okx_real": [pos("B-USD_UM_XPERP-1", ora - 3_600_000)]}, ora))
    assert [x[1]["inst"] for x in modulo] == ["A-USDT-SWAP"]  # quella vecchia non ha più senso giudicarla
    asyncio.run(v.guarda({"live": [pos("A-USDT-SWAP", ora - 5_000)]}, ora + 5_000))
    assert len(modulo) == 1
    asyncio.run(v.guarda({"live": [pos("A-USDT-SWAP", ora - 5_000), pos("C-USDT-SWAP", ora, side="short", sl=110.0)]}, ora + 9_000))
    assert modulo[-1] == ("/posizione", {"conto": "live", "inst": "C-USDT-SWAP", "lato": -1, "t": ora, "ingresso": 100.0, "sl": 110.0, "tp": None})


def test_se_il_modulo_non_risponde_riprova(monkeypatch, modulo):
    buono = P.URL
    p, ora = {"live": [{"inst": "A", "side": "long", "entry": 1.0, "sl": None, "tp": None, "open_ts": 1_000_000}]}, 1_010_000
    v = P.Posizioni()
    monkeypatch.setattr(P, "URL", "http://127.0.0.1:9")
    asyncio.run(v.guarda(p, ora))
    monkeypatch.setattr(P, "URL", buono)
    asyncio.run(v.guarda(p, ora + 5_000))
    assert len(modulo) == 1


def test_acceso_solo_se_c_e_tutto_e_se_leo_vuole(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "ROOT", tmp_path)
    assert P.pronto() is None  # niente cartella ml: come se non esistesse
    (tmp_path / "ml").mkdir()
    (tmp_path / "ml" / "config.yaml").write_text("enabled: true", encoding="utf-8")
    assert P.pronto() is None  # manca il suo Python
    for q in ("Scripts/python.exe", "bin/python"):
        (tmp_path / ".venv-ml" / q).parent.mkdir(parents=True)
        (tmp_path / ".venv-ml" / q).write_text("")
    assert P.pronto() is not None
    (tmp_path / "ml" / "config.yaml").write_text("enabled: false", encoding="utf-8")
    assert P.pronto() is None
    (tmp_path / "ml" / "config.yaml").write_text(": : rotto [", encoding="utf-8")
    assert P.pronto() is None


def test_riparte_da_solo_ma_non_a_raffica():
    a = P.Attesa()
    assert [a.dopo(2.0) for _ in range(6)] == [5, 10, 20, 40, 80, 160] and max(a.dopo(2.0) for _ in range(9)) == 600
    assert a.dopo(3_600.0) == 5  # ha lavorato a lungo: si riparte da capo


def test_legge_le_posizioni_paper_e_reali_senza_toccarle(monkeypatch):
    from types import SimpleNamespace
    from backend.live import okx_account
    from backend.paper.account import Position
    from backend.paper.engine import paper
    p = Position("A-USDT-SWAP", "long", 1.0, 100.0, 1, "isolated", 100.0, 5, sl=99.0)
    monkeypatch.setitem(paper.accounts, "live", SimpleNamespace(positions={"A-USDT-SWAP": p}))
    vera = {"inst": "B-USD_UM_XPERP-1", "side": "short", "entry": 10.0, "qty": 2.0, "sl": None, "tp": None, "open_ts": 7}
    monkeypatch.setattr(okx_account.okx_real, "positions", {"x": vera})
    monkeypatch.setattr(okx_account.okx_real, "pos_sltp", lambda inst: [{"sl": 11.0, "tp": None}])
    r = P.posizioni_aperte()
    assert (r["live"][0]["sl"], r["live"][0]["open_ts"]) == (99.0, 5) and r["okx_real"][0]["sl"] == 11.0 and vera["sl"] is None
