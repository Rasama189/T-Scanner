import json
from datetime import date

import httpx

from ml.dati import contracts

VECCHIO = json.dumps([{"instrument_id": "LUNA-USDT-SWAP", "contract_val": "0.1", "is_inverse": "false"},
                      {"instrument_id": "BTC-USD-SWAP", "contract_val": "100", "is_inverse": "true"}])
NUOVO = json.dumps([{"instId": "LUNA-USDT-SWAP", "ctVal": "1", "ctMult": "1", "ctType": "linear"},
                    {"instId": "PEPE-USDT-SWAP", "ctVal": "10", "ctMult": "1000", "ctType": "linear"},
                    {"instId": "ROTTA-USDT-SWAP", "ctVal": "", "ctMult": "1", "ctType": "linear"},
                    {"instId": "BTC-USD-SWAP", "ctVal": "100", "ctMult": "1", "ctType": "inverse"}])


def test_i_due_formati():
    assert contracts.parse_snapshot(VECCHIO.encode()) == {"LUNA-USDT-SWAP": 0.1}
    assert contracts.parse_snapshot(NUOVO.encode()) == {"LUNA-USDT-SWAP": 1.0, "PEPE-USDT-SWAP": 10_000.0}


def test_quali_fotografie():
    nomi = ["data/okex.swap.2021-09-07.json", "data/okex.swap.2021-09-08.json", "data/okx.SWAP.2021-09-18.json",
            "data/okx.SWAP.json", "data/okx.SPOT.2021-10-01.json", "data/okx.SWAP.2024-01-01.json"]
    assert contracts.pick(nomi) == {date(2021, 9, 7): nomi[0], date(2021, 9, 18): nomi[2]}


def test_scarica_e_salva(tmp_path):
    def rispondi(r):
        if "api.github.com" in r.url.host:
            return httpx.Response(200, json={"truncated": False, "tree": [{"path": "data/okex.swap.2021-09-07.json"},
                                                                          {"path": "data/okx.SWAP.2022-03-07.json"}]})
        return httpx.Response(200, content=(VECCHIO if "okex" in r.url.path else NUOVO).encode())
    d = contracts.refresh(httpx.Client(transport=httpx.MockTransport(rispondi)), tmp_path)
    assert d.filter(d["inst"] == "LUNA-USDT-SWAP").sort("day")["ct_val"].to_list() == [0.1, 1.0]
    assert contracts.load(tmp_path).equals(d)
