import httpx
import pytest

from ml.dati import spreads


def client(*coppie):
    def f(r):
        assert r.url.params["instType"] == "FUTURES"
        return httpx.Response(200, json={"code": "0", "data": [
            {"instId": i, "bidPx": b, "askPx": a, "last": "100", "volCcy24h": "50", "ts": "1"} for i, b, a in coppie]})
    return httpx.Client(transport=httpx.MockTransport(f))


def test_mediana_e_prezzi_non_validi(tmp_path):
    X, Y, db = "A-USD_UM_XPERP-1", "B-USD_UM_XPERP-1", tmp_path / "s.db"
    for a in ("100.1", "100.3", "109"):
        spreads.sample(client((X, "99.9", a), (Y, "", "5"), ("Z-USD_UM_XPERP-1", "101", "100"), ("BTC-USD-260327", "1", "2")), db)
    m = spreads.medians(db)
    assert list(m) == [X] and m[X]["n"] == 3
    assert m[X]["spread_pct"] == pytest.approx(100 * 0.4 / 100.1) and m[X]["usd24h"] == 5000
