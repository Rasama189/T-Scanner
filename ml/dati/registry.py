"""Registro di ciò che è stato scaricato: serve a riprendere da dove si era rimasti e al rapporto sulla qualità."""
from __future__ import annotations

import sqlite3
import threading
import time
from datetime import date
from pathlib import Path

SCHEMA = """CREATE TABLE IF NOT EXISTS giorni (
  tipo TEXT NOT NULL, giorno TEXT NOT NULL, stato TEXT NOT NULL,   -- ok | assente | errore
  righe INTEGER, strumenti INTEGER, byte INTEGER, errore TEXT, ts INTEGER,
  PRIMARY KEY (tipo, giorno)) WITHOUT ROWID"""


class Registry:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute(SCHEMA)

    def set(self, kind: str, day: date, status: str, rows: int = 0, insts: int = 0, size: int = 0, err: str = "") -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO giorni VALUES(?,?,?,?,?,?,?,?)",
                              (kind, day.isoformat(), status, rows, insts, size, err[:300], int(time.time() * 1000)))

    def status(self, kind: str, day: date) -> str | None:
        with self.lock:
            r = self.conn.execute("SELECT stato FROM giorni WHERE tipo=? AND giorno=?", (kind, day.isoformat())).fetchone()
        return r["stato"] if r else None

    def rows(self, kind: str) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute("SELECT * FROM giorni WHERE tipo=? ORDER BY giorno", (kind,))]
