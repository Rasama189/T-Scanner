import httpx
import polars as pl
import pytest

from ml.dati import yahoo

H = 3_600_000


@pytest.fixture(autouse=True)
def senza_attese(monkeypatch):
    monkeypatch.setattr(yahoo.time, "sleep", lambda s: None)


def risposta(ts, c, fine=None):
    q = {k: list(c) for k in ("open", "high", "low", "close")} | {"volume": [1] * len(c)}
    return {"chart": {"error": None, "result": [{"meta": {"longName": "Prova"}, "timestamp": ts,
                                                  "indicators": {"quote": [q]}}]}}


def test_righe_nulle_e_candela_aperta_fuori():
    js = risposta([3600, 7200, 10800], [1.0, None, 3.0])
    d = yahoo.parse(js, "1h", now_ms=10800_000 + H - 1)
    assert d["ts"].to_list() == [3600_000] and d.columns == ["ts", "o", "h", "l", "c", "vol"]
    assert yahoo.parse(js, "1h", now_ms=10800_000 + H)["ts"].to_list() == [3600_000, 10800_000]


def test_quotata_da_poco_prova_intervalli_piu_corti():
    visti = []

    def f(r):
        visti.append(r.url.params["range"])
        return httpx.Response(200, json=risposta([3600], [1.0])) if r.url.params["range"] == "6mo" else httpx.Response(422, json={})
    d, why = yahoo.fetch(httpx.Client(transport=httpx.MockTransport(f)), "NBIS", "1h")
    assert d.height == 1 and visti == ["730d", "1y", "6mo"]


def test_simbolo_inesistente():
    d, why = yahoo.fetch(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404, json={}))), "OPENAI", "1h")
    assert d is None and "404" in why


def test_rete_assente_e_un_errore_non_un_asset_senza_storico():
    def giu(r):
        raise httpx.ConnectError("giù")
    d, why = yahoo.fetch(httpx.Client(transport=httpx.MockTransport(giu)), "NVDA", "1h")
    assert d is None and why.startswith("errore")


def test_unione_non_cancella_le_candele_vecchie(tmp_path):
    f = lambda ts, c: pl.DataFrame({"ts": ts, "o": c, "h": c, "l": c, "c": c, "vol": c})
    yahoo.save(f([1, 2], [1.0, 1.0]), "NVDA", "1h", tmp_path)
    yahoo.save(f([2, 3], [1.001, 9.0]), "NVDA", "1h", tmp_path)
    d = pl.read_parquet(yahoo.path("NVDA", "1h", tmp_path))
    assert d["ts"].to_list() == [1, 2, 3] and d["c"].to_list() == [1.0, 1.001, 9.0]


def test_uno_split_fa_ripartire_la_serie(tmp_path):
    f = lambda ts, c: pl.DataFrame({"ts": ts, "o": c, "h": c, "l": c, "c": c, "vol": c})
    yahoo.save(f([1, 2, 3], [100.0, 100.0, 100.0]), "NVDA", "1h", tmp_path)
    yahoo.save(f([2, 3, 4], [10.0, 10.0, 10.0]), "NVDA", "1h", tmp_path)  # prezzi rettificati 10 a 1
    assert pl.read_parquet(yahoo.path("NVDA", "1h", tmp_path))["ts"].to_list() == [2, 3, 4]
