import numpy as np

from ml.giudice import criteri, rapporto3
from ml.tests.test_criteri import presi


def test_ogni_criterio_ha_una_spiegazione_anche_senza_trade():
    for p in (presi(), presi().clear(), presi(media=-0.5)):
        for c in criteri.valuta(p, 10, -0.07, -0.08, np.full(200, -0.1)):
            t = rapporto3.spiega(c)
            assert t and "nan" not in t and "inf" not in t
    assert rapporto3.spiega(criteri.valuta(presi().clear(), 10, 0, 0, np.empty(0))[0]) == "nessun trade preso"
