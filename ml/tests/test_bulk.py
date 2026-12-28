import io
import zipfile
from datetime import date

import httpx
import polars as pl
import pytest

from ml.dati import bulk
from ml.dati.registry import Registry

G = date(2022, 5, 3)
T0 = 1_651_507_200_000  # 2022-05-02 16:00 UTC, inizio del file del 3 maggio
TESTA = "instrument_name,open,high,low,close,vol,vol_ccy,vol_quote,open_time,confirm\n"


def zippa(csv: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("dati.csv", csv)
    return b.getvalue()


def riga(nome="BTC-USDT-SWAP", ts=T0, ccy="87.07", confirm=1):
    return f"{nome},38698.599999999998544808,38728.1,38675.2,38720.9,8707,{ccy},None,{ts},{confirm}\n"


@pytest.fixture
def reg(tmp_path):
    return Registry(tmp_path / "ml.db")


def client(rispondi):
    return httpx.Client(transport=httpx.MockTransport(rispondi))


@pytest.fixture(autouse=True)
def senza_attese(monkeypatch):
    monkeypatch.setattr(bulk.time, "sleep", lambda s: None)


def test_indirizzi():
    assert bulk.url("candele", G) == ("https://static.okx.com/cdn/okex/traderecords/candlesticks/daily/20220503/"
                                      "allswap-candlesticks-2022-05-03.zip")
    assert bulk.url("funding", G).endswith("/swaprates/daily/20220503/allswap-fundingrates-2022-05-03.zip")


def test_file_vecchio_senza_volume_in_valuta():
    d = bulk.parse_candles((TESTA + riga(ccy="None")).encode())
    assert d.columns == ["key", "ts", "o", "h", "l", "c", "vol", "vol_ccy"]
    assert d["vol_ccy"][0] is None and d["vol"][0] == 8707 and d["o"][0] == pytest.approx(38698.6)


def test_righe_escluse_e_duplicati():
    csv = TESTA + riga() + riga() + riga("BTC-USD-SWAP") + riga("BTC-USDC-SWAP") + riga(
        "TEST002-USDT-SWAP") + riga("LUNA-USDT-SWAP-OLD")
    d = bulk.parse_candles(csv.encode())
    assert d.select("key", "ts").rows() == [("BTC-USDT-SWAP", T0), ("LUNA-USDT-SWAP-OLD", T0)]


def test_candele_segnate_non_concluse_si_tengono():
    """Dal 2/9/2023 al 18/7/2024 OKX segna confirm=0 su candele complete, uguali allo storico ufficiale."""
    d = bulk.parse_candles((TESTA + riga(confirm=0) + riga(ts=T0 + 60_000, confirm=1)).encode())
    assert d["ts"].to_list() == [T0, T0 + 60_000]


@pytest.mark.parametrize("prima", [0, 1])
def test_se_ci_sono_tutte_e_due_vince_la_conclusa(prima):
    conclusa, aperta = riga(), riga(confirm=0).replace("38720.9", "38700.0")
    d = bulk.parse_candles((TESTA + (aperta + conclusa if prima == 0 else conclusa + aperta)).encode())
    assert d["c"].to_list() == [38720.9]


def test_funding():
    d = bulk.parse_funding(b"instrument_name,funding_rate,funding_time\nBTC-USDT-SWAP,0.0001,1651507200000\nBTC-USD-SWAP,0.1,1\n")
    assert d.rows() == [("BTC-USDT-SWAP", 1651507200000, 0.0001)]


def test_giorno_buono_non_si_riscarica(tmp_path, reg):
    n = []
    c = client(lambda r: n.append(1) or httpx.Response(200, content=zippa(TESTA + riga())))
    assert bulk.fetch_day(c, reg, "candele", G, tmp_path) == "ok"
    assert pl.read_parquet(bulk.day_path("candele", G, tmp_path)).height == 1
    assert bulk.fetch_day(c, reg, "candele", G, tmp_path) == "ok"
    assert len(n) == 1


def test_giorno_segnato_ok_ma_file_sparito_si_riscarica(tmp_path, reg):
    c = client(lambda r: httpx.Response(200, content=zippa(TESTA + riga())))
    bulk.fetch_day(c, reg, "candele", G, tmp_path)
    bulk.day_path("candele", G, tmp_path).unlink()
    assert bulk.fetch_day(c, reg, "candele", G, tmp_path) == "ok"
    assert bulk.day_path("candele", G, tmp_path).exists()


def test_404_vuol_dire_assente(tmp_path, reg):
    assert bulk.fetch_day(client(lambda r: httpx.Response(404)), reg, "candele", G, tmp_path) == "assente"


def test_zip_troncato_e_poi_riuscito(tmp_path, reg):
    buono = zippa(TESTA + riga())
    assert bulk.fetch_day(client(lambda r: httpx.Response(200, content=buono[:60])), reg, "candele", G, tmp_path) == "errore"
    assert list(tmp_path.rglob("*.parquet")) == [] and list(tmp_path.rglob("*.tmp")) == []
    assert bulk.fetch_day(client(lambda r: httpx.Response(200, content=buono)), reg, "candele", G, tmp_path) == "ok"


def test_rete_assente_non_vuol_dire_giorno_assente(tmp_path, reg):
    def giu(r):
        raise httpx.ConnectError("rete assente")
    assert bulk.fetch_day(client(giu), reg, "candele", G, tmp_path) == "errore"
    assert reg.status("candele", G) == "errore"


def test_file_senza_righe_utili_e_un_errore(tmp_path, reg):
    c = client(lambda r: httpx.Response(200, content=zippa(TESTA + riga("BTC-USD-SWAP"))))
    assert bulk.fetch_day(c, reg, "candele", G, tmp_path) == "errore"


def test_run_dal_piu_recente_e_si_ferma_per_spazio(tmp_path, reg):
    visti = []
    c = client(lambda r: visti.append(r.url.path[-14:-4]) or httpx.Response(200, content=zippa(TESTA + riga())))
    r = bulk.run("candele", date(2022, 5, 1), G, workers=1, max_gb=1, root=tmp_path, reg=reg, client=c)
    assert visti == ["2022-05-03", "2022-05-02", "2022-05-01"] and r["ok"] == 3 and r["fermato"] is None
    r = bulk.run("candele", date(2022, 4, 1), G, workers=1, max_gb=0, root=tmp_path, reg=reg, client=c)
    assert r["fermato"] == "spazio" and len(visti) == 3
