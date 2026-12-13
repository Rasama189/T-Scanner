"""Database SQLite locale: segnali, posizioni seguite, conto paper, diario, registrazioni order flow."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from backend.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER NOT NULL,            -- apertura della candela che ha generato il segnale (ms)
  close_ts INTEGER NOT NULL,      -- chiusura candela (ms)
  inst TEXT NOT NULL,
  side TEXT NOT NULL,
  confirmed INTEGER NOT NULL,
  price REAL, ema REAL, vwap REAL, vol24h REAL,
  news TEXT
);
CREATE INDEX IF NOT EXISTS ix_signals_ts ON signals(ts);
CREATE TABLE IF NOT EXISTS tracked (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  signal_id INTEGER,
  inst TEXT NOT NULL,
  side TEXT NOT NULL,
  entry_px REAL NOT NULL,
  entry_ts INTEGER NOT NULL,
  candle_ts INTEGER NOT NULL,     -- candela di riferimento: l'uscita si controlla sulle successive
  exit_signal_ts INTEGER,
  exit_signal_px REAL,
  paper_pos INTEGER DEFAULT 0,
  status TEXT DEFAULT 'open',
  closed_ts INTEGER, closed_px REAL
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS journal (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account TEXT NOT NULL,
  inst TEXT, side TEXT,
  entry_px REAL, exit_px REAL, qty REAL,
  open_ts INTEGER, close_ts INTEGER,
  fees REAL, funding REAL, pnl REAL,
  signal_id INTEGER, reason TEXT
);
CREATE TABLE IF NOT EXISTS of_trades (
  inst TEXT NOT NULL, ts INTEGER NOT NULL, px REAL NOT NULL, sz REAL NOT NULL, side INTEGER NOT NULL
);
-- indice che contiene tutte le colonne: footprint e big trades del grafico si leggono senza toccare la tabella
-- (con milioni di trade registrati su BTC l'indice solo su (inst, ts) faceva superare i 20 s al grafico)
DROP INDEX IF EXISTS ix_oft;
CREATE INDEX IF NOT EXISTS ix_oft_cover ON of_trades(inst, ts, px, sz, side);
-- aggregati dei trade registrati, aggiornati a ogni salvataggio: il grafico li legge al posto dei singoli trade
-- (raggruppare milioni di trade a ogni apertura del grafico costava 5-10 s su BTC)
-- footprint per minuto e fascia di prezzo (fascia ~0,001% del prezzo, multiplo del tick)
CREATE TABLE IF NOT EXISTS of_fp1m (
  inst TEXT NOT NULL, t INTEGER NOT NULL, px REAL NOT NULL, b REAL NOT NULL, s REAL NOT NULL,
  PRIMARY KEY (inst, t, px)
) WITHOUT ROWID;
-- ordini a mercato (fill con stesso millisecondo e lato), solo da 50 USDT in su: big trades e soglia automatica
CREATE TABLE IF NOT EXISTS of_orders (
  inst TEXT NOT NULL, ts INTEGER NOT NULL, side INTEGER NOT NULL, usd REAL NOT NULL, sz REAL NOT NULL,
  PRIMARY KEY (inst, ts, side)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_ord_usd ON of_orders(inst, usd);
-- trade e ordini per minuto (conteggi senza rileggere i trade)
CREATE TABLE IF NOT EXISTS of_min (
  inst TEXT NOT NULL, t INTEGER NOT NULL, trades INTEGER NOT NULL, orders INTEGER NOT NULL,
  PRIMARY KEY (inst, t)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS of_book (
  inst TEXT NOT NULL, ts INTEGER NOT NULL, step REAL NOT NULL, data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ofb ON of_book(inst, ts);
CREATE TABLE IF NOT EXISTS liquidations (
  inst TEXT NOT NULL, ts INTEGER NOT NULL, px REAL NOT NULL, sz REAL NOT NULL, pos_side TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_liq ON liquidations(inst, ts, px, sz);
-- istantanee periodiche del conto paper (storico del saldo e dell'equity nelle Metriche)
CREATE TABLE IF NOT EXISTS equity_hist (
  account TEXT NOT NULL, ts INTEGER NOT NULL, balance REAL NOT NULL, equity REAL NOT NULL,
  PRIMARY KEY (account, ts)
) WITHOUT ROWID;
-- candele storiche scaricate per il backtest (solo confermate)
CREATE TABLE IF NOT EXISTS bt_candles (
  inst TEXT NOT NULL, bar TEXT NOT NULL, ts INTEGER NOT NULL,
  o REAL NOT NULL, h REAL NOT NULL, l REAL NOT NULL, c REAL NOT NULL, vol REAL NOT NULL,
  PRIMARY KEY (inst, bar, ts)
) WITHOUT ROWID;
"""


class DB:
    def __init__(self, path: Path = DB_PATH):
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        # colonne aggiunte dopo la prima versione
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(signals)")}
        if "mtf" not in cols:
            self.conn.execute("ALTER TABLE signals ADD COLUMN mtf TEXT")
        # profili segnale: quale regola ha generato il segnale, su che timeframe, con quali stop e target
        for col, ddl in (("profile", "TEXT DEFAULT 'ema_vwap_3m'"), ("bar", "TEXT DEFAULT '3m'"), ("stop", "REAL"),
                         ("target", "REAL")):
            if col not in cols:
                self.conn.execute(f"ALTER TABLE signals ADD COLUMN {col} {ddl}")
        # contesto 4h (backend/scanner/context.py): +1 rialzo, -1 ribasso, 0 misto, NULL se non si poteva dire
        if "ctx4h" not in cols:
            self.conn.execute("ALTER TABLE signals ADD COLUMN ctx4h INTEGER")
        # diario del conto reale: chiave dell'operazione su OKX, per non salvarla due volte
        jcols = {r[1] for r in self.conn.execute("PRAGMA table_info(journal)")}
        if "ctx4h" not in jcols:  # contesto 4h all'apertura dell'operazione
            self.conn.execute("ALTER TABLE journal ADD COLUMN ctx4h INTEGER")
        if "ext_id" not in jcols:
            self.conn.execute("ALTER TABLE journal ADD COLUMN ext_id TEXT")
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_journal_ext ON journal(ext_id) WHERE ext_id IS NOT NULL")
        tcols = {r[1] for r in self.conn.execute("PRAGMA table_info(tracked)")}
        for col, ddl in (("profile", "TEXT DEFAULT 'ema_vwap_3m'"), ("stop", "REAL"), ("target", "REAL"),
                         ("exit_reason", "TEXT"), ("real_pos", "INTEGER DEFAULT 0")):
            if col not in tcols:
                self.conn.execute(f"ALTER TABLE tracked ADD COLUMN {col} {ddl}")
        # posizioni aperte senza segnale dello scanner: prima prendevano la regola EMA9 del vecchio profilo 3m e
        # davano avvisi d'uscita che con la loro strategia non c'entrano; ora sono "manual", senza avvisi
        self.conn.execute("""UPDATE tracked SET profile='manual', exit_signal_ts=NULL, exit_signal_px=NULL, exit_reason=NULL
                             WHERE status='open' AND signal_id IS NULL AND COALESCE(profile,'ema_vwap_3m')='ema_vwap_3m'""")
        self.lock = threading.RLock()

    def q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            return cur.lastrowid

    def many(self, sql: str, rows: list[tuple]) -> None:
        if not rows:
            return
        with self.lock:
            self.conn.execute("BEGIN")
            self.conn.executemany(sql, rows)
            self.conn.execute("COMMIT")

    # --- kv json ---
    def get(self, k: str, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r[0]["v"]) if r else default

    def set(self, k: str, v) -> None:
        self.x("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    # tabelle dell'order flow: (nome, colonna del tempo); tutte hanno un indice che parte da (inst, tempo)
    OF_TABLES = (("of_trades", "ts"), ("of_fp1m", "t"), ("of_orders", "ts"), ("of_min", "t"), ("of_book", "ts"),
                 ("liquidations", "ts"))
    PRUNE_STEP = 3_600_000  # un'ora di dati per volta: ogni cancellazione dura poco

    def prune_orderflow(self, days: int, now: int | None = None) -> int:
        """Toglie l'order flow più vecchio di `days` giorni (il book oltre i 2 giorni). Restituisce le righe tolte.

        Si cancella strumento per strumento e un'ora alla volta, seguendo l'indice (inst, tempo): ogni passo tiene il
        database per pochi millesimi. Prima un'unica DELETE per tabella scorreva tutti i trade registrati (decine di
        milioni, oltre 30 s anche senza niente da togliere) tenendo il database: lo scanner si fermava ogni ora."""
        now = now if now is not None else int(time.time() * 1000)
        cutoff = now - days * 86_400_000
        total = 0
        for table, col in self.OF_TABLES:
            # fotografie del book: solo gli ultimi giorni (la heatmap ne mostra poche ore, e da ±10% pesano)
            cut = max(cutoff, now - 2 * 86_400_000) if table == "of_book" else cutoff
            for inst in self._insts(table):
                with self.lock:
                    lo = self.conn.execute(f"SELECT MIN({col}) FROM {table} WHERE inst=?", (inst,)).fetchone()[0]
                while lo is not None and lo < cut:
                    hi = min(cut, lo + self.PRUNE_STEP)
                    with self.lock:
                        total += self.conn.execute(f"DELETE FROM {table} WHERE inst=? AND {col}>=? AND {col}<?",
                                                   (inst, lo, hi)).rowcount
                    lo = hi
                    time.sleep(0.002)  # fra un passo e l'altro passano le letture e scritture del resto del programma
        return total

    def _insts(self, table: str) -> list[str]:
        """Strumenti presenti in una tabella, saltando di strumento in strumento lungo l'indice (senza leggere le righe)."""
        out: list[str] = []
        with self.lock:
            cur = self.conn.execute(f"SELECT MIN(inst) FROM {table}").fetchone()[0]
            while cur is not None:
                out.append(cur)
                cur = self.conn.execute(f"SELECT MIN(inst) FROM {table} WHERE inst>?", (cur,)).fetchone()[0]
        return out


db = DB()
