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


def test_bin_book_wide_has_coarse_far_bins():
    from backend.storage.orderflow import bin_book_wide
    bk = {"bids": {99.9: 1.0, 95.0: 2.0, 94.1: 3.0, 80.0: 9.0}, "asks": {100.1: 1.0, 105.0: 4.0}, "ts": 1}
    out = bin_book_wide(bk, 0.1, near_pct=0.012, depth_pct=0.10, far_mult=5)
    assert out["fs"] == 0.5
    assert [p for p, _ in out["b"]] == [99.9]  # vicino: fasce fini
    assert out["fb"] == [[95.0, 2.0], [94.0, 3.0]]  # lontano: fasce da 0,5; 80 è oltre il 10%
    assert out["fa"] == [[105.0, 4.0]]
