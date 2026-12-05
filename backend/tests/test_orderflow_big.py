from backend.storage.orderflow import keep_largest


def test_keep_largest_caps_and_keeps_time_order():
    rows = [{"ts": i, "usd": u} for i, u in enumerate([5, 50, 1, 40, 30])]
    assert keep_largest(rows, 10) is rows
    assert keep_largest(rows, 3) == [{"ts": 1, "usd": 50}, {"ts": 3, "usd": 40}, {"ts": 4, "usd": 30}]
