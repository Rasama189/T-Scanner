import pytest

from backend.drawings import clean, line_price, touched


def test_hline_price_is_constant():
    assert line_price({"kind": "hline", "price": 100.0}, 123) == 100.0


def test_trend_extends_right_and_not_before_start():
    d = {"kind": "trend", "p1": [1000, 100.0], "p2": [2000, 110.0]}
    assert line_price(d, 1500) == pytest.approx(105.0)
    assert line_price(d, 3000) == pytest.approx(120.0)  # oltre il secondo punto continua
    assert line_price(d, 500) is None
    # punti in ordine inverso: stessa linea
    assert line_price({"kind": "trend", "p1": [2000, 110.0], "p2": [1000, 100.0]}, 3000) == pytest.approx(120.0)


@pytest.mark.parametrize("prev,cur,hit", [(99, 101, True), (101, 99, True), (99, 100, True), (100, 100.5, True),
                                          (98, 99.5, False), (101, 102, False)])
def test_touched_on_flat_line(prev, cur, hit):
    assert touched(prev, cur, 100, 100) is hit


def test_touched_on_rising_line():
    # il prezzo resta fermo ma la trendline sale e lo raggiunge
    assert touched(105, 105, 104, 106)
    assert not touched(105, 105, 100, 101)


def test_rect_has_opacity_and_no_alert():
    d = clean({"kind": "rect", "p1": [1000, 10], "p2": [5000, 12], "color": "#5CC98A", "alert": True, "opacity": 0.35})
    assert d["opacity"] == 0.35 and d["alert"] is False and d["color"] == "#5cc98a"
    assert clean({"kind": "rect", "p1": [1000, 10], "p2": [5000, 12], "opacity": 7})["opacity"] == 1.0
    assert clean({"kind": "rect", "p1": [1000, 10], "p2": [5000, 12]})["opacity"] == 0.2
    assert line_price(d, 3000) is None  # nessun avviso sul rettangolo
    with pytest.raises(ValueError):
        clean({"kind": "rect", "p1": [1000, 10], "p2": [1000, 12]})
    with pytest.raises(ValueError):
        clean({"kind": "rect", "p1": [1000, 10], "p2": [5000, 10]})
    with pytest.raises(ValueError):
        clean({"kind": "rect", "p1": [1000, 10], "p2": [5000, 12], "opacity": "tanta"})


FIB = {"kind": "fib", "p1": [1000, 100], "p2": [5000, 200],
       "levels": [{"v": 0, "color": "#787B86", "on": True}, {"v": 0.61803, "color": "#089981"}, {"v": 1, "color": "#787b86", "on": False}]}


def test_fib_keeps_levels_and_has_no_alert():
    d = clean({**FIB, "alert": True, "fired_ts": 1, "ext": "right", "reverse": 1, "opacity": 0.3})
    assert d["levels"] == [{"v": 0.0, "color": "#787b86", "on": True}, {"v": 0.618, "color": "#089981", "on": True},
                           {"v": 1.0, "color": "#787b86", "on": False}]
    assert (d["ext"], d["reverse"], d["prices"], d["opacity"]) == ("right", True, True, 0.3)
    assert d["alert"] is False and d["fired_ts"] is None and line_price(d, 3000) is None
    assert clean(FIB)["opacity"] == 0.12 and clean({**FIB, "ext": "sopra"})["ext"] == "none"
    assert clean(d) == d  # risalvarlo non cambia niente


@pytest.mark.parametrize("bad", [{"levels": []}, {"levels": "0.5"}, {"levels": [{"v": "x", "color": "#ffffff"}]},
                                 {"levels": [{"v": float("nan"), "color": "#ffffff"}]}, {"levels": [{"v": 99, "color": "#ffffff"}]},
                                 {"levels": [{"v": 0.5, "color": "rosso"}]}, {"levels": [{"v": 0.5, "color": "#ffffff"}] * 25},
                                 {"p2": [1000, 200]}, {"p2": [5000, 100]}])
def test_fib_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        clean({**FIB, **bad})


def test_clean_validates_and_rearms():
    d = clean({"kind": "hline", "price": "50.5", "color": "#A855F7", "alert": True, "fired_ts": 1, "fired_px": 2})
    assert d["price"] == 50.5 and d["color"] == "#a855f7" and d["fired_ts"] is None and d["id"]
    with pytest.raises(ValueError):
        clean({"kind": "circle"})
    with pytest.raises(ValueError):
        clean({"kind": "trend", "p1": [1, 10], "p2": [1, 11]})
    with pytest.raises(ValueError):
        clean({"kind": "hline", "price": 1, "color": "red"})
