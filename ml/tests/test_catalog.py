from ml.dati.catalog import parse


def d(i, cat="1", state="live"):
    return {"instId": i, "state": state, "instCategory": cat, "ctVal": "0.01", "lotSz": "1", "listTime": "5"}


def test_tipi_di_asset():
    c = parse([d("BTC-USDT-SWAP"), d("BTC-USD-SWAP"), d("NVDA-USDT-SWAP", "3"), d("X-USDT-SWAP", state="suspend")],
              [d("XAU-USD_UM_XPERP-310502", "4"), d("BTC-USD-260327")])
    assert c.select("base", "kind", "cat").rows() == [("BTC", "swap", "crypto"), ("NVDA", "swap", "azioni"),
                                                      ("XAU", "xperp", "materie")]
