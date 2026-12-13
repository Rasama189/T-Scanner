"""Pulizia oraria dell'order flow: toglie solo il vecchio, di ogni strumento, senza scorrere tutta la tabella."""
from backend.storage.db import DB

DAY = 86_400_000
NOW = 1_800_000_000_000


def fill(db):
    for inst in ("BTC-USDT-SWAP", "ETH-USDT-SWAP", "ZZZ-USDT-SWAP"):
        for d in (40, 31, 29.5, 3, 1, 0.1):
            ts = int(NOW - d * DAY)
            db.x("INSERT INTO of_trades(inst,ts,px,sz,side) VALUES(?,?,1,1,1)", (inst, ts))
            db.x("INSERT INTO of_fp1m(inst,t,px,b,s) VALUES(?,?,1,1,1)", (inst, ts))
            db.x("INSERT INTO of_orders(inst,ts,side,usd,sz) VALUES(?,?,1,100,1)", (inst, ts))
            db.x("INSERT INTO of_min(inst,t,trades,orders) VALUES(?,?,1,1)", (inst, ts))
            db.x("INSERT INTO of_book(inst,ts,step,data) VALUES(?,?,1,'{}')", (inst, ts))
            db.x("INSERT INTO liquidations(inst,ts,px,sz,pos_side) VALUES(?,?,1,1,'long')", (inst, ts))


def test_removes_only_old_rows(tmp_path):
    db = DB(tmp_path / "t.db")
    fill(db)
    n = db.prune_orderflow(30, now=NOW)
    for table, col in DB.OF_TABLES:
        left = sorted(r["d"] for r in db.q(f"SELECT ({NOW} - {col}) * 1.0 / {DAY} d FROM {table} WHERE inst='ETH-USDT-SWAP'"))
        want = [0.1, 1] if table == "of_book" else [0.1, 1, 3, 29.5]
        assert [round(x, 1) for x in left] == want, table
        assert db.q(f"SELECT COUNT(DISTINCT inst) n FROM {table}")[0]["n"] == 3
    assert n == 3 * (5 * 2 + 4)
    assert db.prune_orderflow(30, now=NOW) == 0  # seconda volta: niente da togliere


def test_uses_the_index(tmp_path):
    db = DB(tmp_path / "t.db")
    for table, col in DB.OF_TABLES:
        plan = " ".join(r["detail"] for r in db.q(
            f"EXPLAIN QUERY PLAN DELETE FROM {table} WHERE inst=? AND {col}>=? AND {col}<?", ("X", 0, 1)))
        assert "SEARCH" in plan and "SCAN" not in plan, (table, plan)
