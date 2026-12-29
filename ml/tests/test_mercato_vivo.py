import httpx
import numpy as np
import polars as pl
import pytest

from ml.dati import borsa, serie
from ml.giudice import candidati
from ml.tests.finti import T0, barre, quarti
from ml.vivo import mercato, okx, orari

M15, H, DAY = 900_000, 3_600_000, 86_400_000


class FintoOkx:
    """Risponde come OKX: più recenti prima, al massimo `limit`, l'ultima candela non conclusa."""

    def __init__(self, d: pl.DataFrame, adesso: int):
        self.d, self.adesso, self.chiamate, self.guasto = d, adesso, 0, False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.chiamate += 1
        if self.guasto:
            return httpx.Response(503)
        q = dict(req.url.params)
        x = self.d.filter(pl.col("ts") <= self.adesso)
        if "after" in q:
            x = x.filter(pl.col("ts") < int(q["after"]))
        x = x.tail(int(q.get("limit", 100))).reverse()
        righe = [[str(r["ts"]), *(str(r[k]) for k in ("o", "h", "l", "c", "vol")), "1", "1", "0" if r["ts"] + M15 > self.adesso else "1"] for r in x.iter_rows(named=True)]
        return httpx.Response(200, json={"code": "0", "data": righe, "msg": ""})


def client(finto, **k):
    return okx.Okx(httpx.Client(transport=httpx.MockTransport(finto), base_url=okx.API), pausa=0, **k)


def test_scarica_solo_candele_concluse_e_senza_buchi():
    d = quarti(9)
    adesso = d["ts"][-1] + 5 * 60_000
    f = FintoOkx(d, adesso)
    x = client(f).candele("BTC-USDT-SWAP", "15m", d["ts"][10], adesso)
    assert x["ts"].to_list() == d["ts"][10:-1].to_list() and x["c"].to_list() == d["c"][10:-1].to_list()
    assert f.chiamate == 3


def test_okx_non_risponde():
    f = FintoOkx(quarti(1), T0 + DAY)
    f.guasto = True
    with pytest.raises(okx.Errore):
        client(f).candele("BTC-USDT-SWAP", "15m", T0, T0 + DAY)


def test_mai_piu_di_cinque_richieste_ogni_due_secondi():
    ora = [0.0]
    r = okx.Ritmo(5, 2.0, orologio=lambda: ora[0], dormi=lambda s: ora.__setitem__(0, ora[0] + s))
    tempi = []
    for _ in range(16):
        r.aspetta()
        tempi.append(ora[0])
    assert all(b - a >= 2.0 - 1e-9 for a, b in zip(tempi, tempi[5:])) and tempi[4] == 0.0


def test_la_serie_viva_continua_l_archivio_e_recupera_dopo_un_guasto(tmp_path):
    d = quarti(12)
    f = FintoOkx(d, d["ts"][800] + 60_000)
    s = mercato.Serie(tmp_path, "BTC-USDT-SWAP", d[:600])
    s.aggiorna(client(f), f.adesso)
    assert s.d.equals(d[:800])
    f.adesso, f.guasto = d["ts"][900] + 60_000, True
    with pytest.raises(okx.Errore):
        s.aggiorna(client(f), f.adesso)
    assert s.d.height == 800
    f.guasto = False
    s.aggiorna(client(f), f.adesso)
    s.salva()
    assert mercato.Serie(tmp_path, "BTC-USDT-SWAP", d[:600]).d.equals(d[:900])  # anche dopo un riavvio


def test_i_segnali_con_poche_candele_sono_gli_stessi_di_tutto_lo_storico():
    b = barre(quarti(400, seme=3, vol=0.006))
    tutti = candidati.trova(b, "crypto")
    fine = b["15m"]["close_ts"][-1]
    da = fine - 12 * DAY
    recenti = pl.concat([candidati.trova(mercato.recenti({k: v.filter(pl.col("close_ts") <= t) for k, v in b.items()}), "crypto").filter(pl.col("t") == t)
                         for t in tutti.filter(pl.col("t") > da)["t"].unique().sort()])
    assert recenti.height > 5 and recenti.equals(tutti.filter(pl.col("t") > da))


def test_candele_di_borsa_dai_quarti_uguali_a_quelle_dai_minuti():
    r = np.random.default_rng(2)
    n = 3 * 1440
    c = 100 + np.cumsum(r.normal(0, 0.05, n))
    o = np.concatenate([[100.0], c[:-1]])
    m1 = pl.DataFrame({"ts": T0 + np.arange(n) * 60_000, "o": o, "h": np.maximum(o, c) + 0.01, "l": np.minimum(o, c) - 0.01, "c": c, "vol": np.ones(n)})
    s = pl.DataFrame({"da": [T0 + 52 * M15 + k * DAY for k in range(3)], "a": [T0 + 78 * M15 + k * DAY for k in range(3)]})
    q = m1.group_by(pl.col("ts") // M15 * M15, maintain_order=True).agg(pl.col("o").first(), pl.col("h").max(), pl.col("l").min(), pl.col("c").last(), pl.col("vol").sum())
    for ms in (M15, H):
        assert borsa.da_minuti(q, s, ms).equals(borsa.da_minuti(m1, s, ms))


def test_sedute_dalla_risposta_di_yahoo():
    g = lambda k: T0 // 1000 + k * 86400
    js = lambda ts, periodi: {"chart": {"result": [{"timestamp": ts, "meta": {"tradingPeriods": [[{"start": a, "end": z}] for a, z in periodi]}}]}}
    adesso = T0 + DAY + 16 * H
    x = js([g(0) + 52200, g(0) + 55800, g(1) + 52200], [(g(0) + 52200, g(0) + 75600), (g(1) + 52200, g(1) + 75600), (g(2) + 52200, g(2) + 75600)])
    s = orari.sedute(x, "azioni", adesso)
    assert s.rows() == [(T0 + 52_200_000, T0 + 75_600_000), (T0 + DAY + 52_200_000, T0 + DAY + 75_600_000)]
    assert orari.aperta(s, adesso) and not orari.aperta(s, T0 + DAY + 22 * H) and not orari.aperta(s, T0 + 5 * DAY)


def test_un_giorno_di_festa_non_e_una_seduta():
    x = {"chart": {"result": [{"timestamp": [], "meta": {"tradingPeriods": [[{"start": T0 // 1000, "end": T0 // 1000 + 20000}]]}}]}}
    assert orari.sedute(x, "azioni", T0 + H).is_empty()


def test_materie_prime_aperte_finche_arrivano_candele():
    def risposta(ts):
        q = {k: [100.0] * len(ts) for k in ("open", "high", "low", "close")} | {"volume": [5.0] * (len(ts) - 1) + [0.0]}
        return {"chart": {"result": [{"timestamp": ts, "meta": {}, "indicators": {"quote": [q]}}]}}
    ore = [T0 // 1000 + k * 3600 for k in range(5)]
    adesso = T0 + 4 * H + 30 * 60_000
    s = orari.sedute(risposta([*ore, adesso // 1000]), "materie", adesso)  # l'ultimo punto è il prezzo di adesso, non una candela
    assert s.rows() == [(T0, T0 + 5 * H)] and orari.aperta(s, adesso)
    tardi = T0 + 9 * H
    assert not orari.aperta(orari.sedute(risposta(ore), "materie", tardi), tardi)
    pausa = [*ore, T0 // 1000 + 7 * 3600]
    assert orari.sedute(risposta(pausa), "materie", T0 + 7 * H + 60_000)["da"].to_list() == [T0, T0 + 7 * H]


def test_universo_del_mese_dai_volumi_giornalieri():
    mese = T0 // DAY * DAY
    righe = lambda v, giorni: pl.DataFrame({"ts": [mese - (k + 1) * DAY for k in range(giorni)][::-1], "usd": [float(v)] * giorni})
    u = mercato.classifica({"A": righe(5, 120), "B": righe(9, 120), "NUOVA": righe(99, 40), "C": righe(1, 120)}, mese, top=2)
    assert u == {"B": 1, "A": 2}


def test_materie_prime_allo_scoccare_dell_ora():
    """La candela nuova arriva dopo qualche minuto: la borsa è ancora aperta, a meno che chiuda sempre a quell'ora."""
    def risposta(ts):
        q = {k: [100.0] * len(ts) for k in ("open", "high", "low", "close")} | {"volume": [5.0] * len(ts)}
        return {"chart": {"result": [{"timestamp": ts, "meta": {}, "indicators": {"quote": [q]}}]}}
    giorno = lambda g, fine: [T0 // 1000 + g * 86400 + k * 3600 for k in range(fine)]
    poco_dopo = lambda ora: T0 + 2 * DAY + ora * H + 60_000
    ts = giorno(0, 22) + giorno(1, 22)
    aperta = lambda ora: orari.aperta(orari.sedute(risposta(ts + giorno(2, ora)), "materie", poco_dopo(ora)), poco_dopo(ora))
    assert aperta(20) and not aperta(22)
    tardi = T0 + 2 * DAY + 20 * H + 40 * 60_000  # dopo 40 minuti senza candele è chiusa davvero
    assert not orari.aperta(orari.sedute(risposta(ts + giorno(2, 20)), "materie", tardi), tardi)
