from backend.storage.orderflow import keep_largest


def test_keep_largest_caps_and_keeps_time_order():
    rows = [{"ts": i, "usd": u} for i, u in enumerate([5, 50, 1, 40, 30])]
    assert keep_largest(rows, 10) is rows
    assert keep_largest(rows, 3) == [{"ts": 1, "usd": 50}, {"ts": 3, "usd": 40}, {"ts": 4, "usd": 30}]


def test_merge_books_extends_live_book_with_full_book():
    from backend.storage.orderflow import merge_books
    ws = {"bids": {99.0: 1.0, 98.0: 2.0}, "asks": {101.0: 1.0, 102.0: 3.0}, "ts": 5}
    full = {"bids": {99.0: 9.0, 97.0: 4.0, 90.0: 5.0}, "asks": {101.0: 9.0, 103.0: 6.0}, "ts": 4}
    m = merge_books(ws, full)
    assert m["bids"] == {99.0: 1.0, 98.0: 2.0, 97.0: 4.0, 90.0: 5.0}  # vicino al prezzo vince il canale in diretta
    assert m["asks"] == {101.0: 1.0, 102.0: 3.0, 103.0: 6.0}
    assert merge_books(ws, None) is ws
