import numpy as np
import pytest

from ml.giudice import regole
from ml.giudice.regole import Trade

M, H, DAY = 60_000, 3_600_000, 86_400_000
T0 = 1_700_006_400_000  # mercoledì 15 novembre 2023, 00:00 UTC


def test_stop_a_due_atr_sui_due_lati():
    assert Trade(1, T0, 100, 1).stop == 98 and Trade(-1, T0, 100, 1).stop == 102
    u = Trade(1, T0, 100, 1).candela(T0, 100, 100.5, 97.9, 98.2)
    assert (u.ts, u.prezzo, u.motivo) == (T0 + M, 98, "stop")
    assert Trade(-1, T0, 100, 1).candela(T0, 100, 102, 99, 99).prezzo == 102


def test_apertura_oltre_lo_stop_si_paga_l_apertura():
    t = Trade(1, T0, 100, 1)
    assert t.candela(T0, 100, 100.1, 99.9, 100) is None
    u = t.candela(T0 + M, 96, 97, 95, 96)
    assert (u.ts, u.prezzo, u.motivo) == (T0 + M, 96, "stop")


def test_stop_e_target_nella_stessa_candela_conta_lo_stop():
    t = Trade(1, T0, 100, 1)
    t.decidi(target=103)
    assert t.candela(T0, 100, 104, 97, 103).motivo == "stop"


def test_target_e_apertura_oltre_il_target():
    t = Trade(-1, T0, 100, 1)
    t.decidi(target=97)
    assert t.candela(T0, 100, 100.2, 96.5, 97).prezzo == 97
    t = Trade(-1, T0, 100, 1)
    t.decidi(target=97)
    assert t.candela(T0, 96, 96.2, 95.5, 96).prezzo == 96


def test_lo_stop_si_avvicina_soltanto():
    t = Trade(1, T0, 100, 1)
    t.decidi(stop=99)
    assert t.stop == 99
    t.decidi(stop=97)
    assert t.stop == 99
    s = Trade(-1, T0, 100, 1)
    s.decidi(stop=103)
    assert s.stop == 102


def test_la_chiusura_decisa_dal_modello_vale_dalla_candela_dopo():
    t = Trade(1, T0, 100, 1)
    t.candela(T0, 100, 101, 99.5, 101)
    t.decidi(chiudi=True)
    u = t.candela(T0 + M, 100.7, 101, 100, 100)
    assert (u.prezzo, u.motivo) == (100.7, "modello")


def test_48_ore_senza_un_nuovo_miglior_prezzo():
    t = Trade(1, T0, 100, 1)
    assert t.candela(T0, 100, 100, 100, 100) is None
    assert t.candela(T0 + 10 * H, 100, 100.5, 100, 100.2, T0 + 11 * H) is None  # record
    assert t.candela(T0 + 58 * H, 100, 100.5, 100, 100) is None  # 47 ore, stesso massimo: non è un record
    u = t.candela(T0 + 59 * H, 100.1, 100.2, 100, 100)
    assert (u.prezzo, u.motivo) == (100.1, "fermo")


def test_massimo_10_giorni():
    t, u = Trade(1, T0, 100, 1), None
    for k in range(11):
        u = t.candela(T0 + k * DAY, 100 + k, 100.9 + k, 100 + k, 100.5 + k, T0 + (k + 1) * DAY)
        if u:
            break
    assert k == 10 and (u.prezzo, u.motivo) == (110, "tempo")


def test_il_fine_settimana_non_conta():
    f = regole.senza_fine_settimana
    ven, lun = T0 + 2 * DAY + 20 * H, T0 + 5 * DAY + 14 * H  # venerdì 20:00, lunedì 14:00
    assert f(lun) - f(ven) == 18 * H
    assert f(T0 + 4 * DAY) - f(T0 + 3 * DAY + H) == 0  # sabato e domenica
    assert np.array_equal(f(np.array([ven, lun])), np.array([f(ven), f(lun)]))
    t = Trade(1, ven, 100, 1, orologio=f)
    assert t.candela(lun, 100, 100, 100, 100) is None and Trade(1, ven, 100, 1).candela(lun, 100, 100, 100, 100).motivo == "fermo"


def test_un_atr_non_valido_si_rifiuta():
    for a in (0, -1, float("nan")):
        with pytest.raises(ValueError):
            Trade(1, T0, 100, a)
