"""Il diario del modulo (`data/ml/vivo/ml.db`): occasioni giudicate, trade, percorso minuto per minuto, decisioni, pareri."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

import polars as pl

from ml.giudice.conto import CAPITALE

SCHEMA = """
CREATE TABLE IF NOT EXISTS occasioni (id INTEGER PRIMARY KEY, t INTEGER NOT NULL, asset TEXT NOT NULL, key TEXT NOT NULL, lato INTEGER NOT NULL,
  fonte TEXT NOT NULL, rif TEXT NOT NULL, prezzo REAL, atteso REAL, prob REAL, spinta REAL, motivo TEXT, conto TEXT, variabili TEXT,
  UNIQUE (asset, t, fonte, lato));
CREATE TABLE IF NOT EXISTS trade (id INTEGER PRIMARY KEY, conto TEXT NOT NULL, occasione INTEGER, asset TEXT NOT NULL, inst TEXT NOT NULL, key TEXT NOT NULL,
  classe TEXT, lato INTEGER, fonte TEXT, rif TEXT, t0 INTEGER, ingresso REAL, atr REAL, costo_lato REAL, rischio REAL, valore REAL, atteso REAL, prob REAL,
  motivi TEXT, prima TEXT, stato TEXT, uscita_ts INTEGER, uscita REAL, motivo TEXT, r_lordo REAL, r_costi REAL, r_funding REAL, r_netto REAL,
  c_ts INTEGER, c_motivo TEXT, c_r REAL, ricostruito INTEGER DEFAULT 0, versione TEXT);
CREATE TABLE IF NOT EXISTS percorso (trade INTEGER, ts INTEGER, o REAL, h REAL, l REAL, c REAL, PRIMARY KEY (trade, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS decisioni (trade INTEGER, t INTEGER, residuo REAL, target REAL, PRIMARY KEY (trade, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pareri (id INTEGER PRIMARY KEY, conto TEXT, inst TEXT, asset TEXT, lato INTEGER, t INTEGER, ingresso REAL, sl REAL, tp REAL,
  rischio_px REAL, atteso REAL, prob REAL, esito_r REAL, chiuso INTEGER, UNIQUE (conto, inst, t));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE INDEX IF NOT EXISTS occasioni_t ON occasioni (t);
"""
_JSON = ("motivi", "prima", "stato", "variabili")


class Archivio:
    def __init__(self, p: Path):
        p.parent.mkdir(parents=True, exist_ok=True)
        self.c = sqlite3.connect(p, check_same_thread=False, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.executescript(SCHEMA)
        self.blocco = threading.RLock()

    def chiudi(self) -> None:
        self.c.close()

    def righe(self, sql: str, *a) -> list[dict]:
        with self.blocco:
            return [{k: json.loads(r[k]) if k in _JSON and r[k] else r[k] for k in r.keys()} for r in self.c.execute(sql, a)]

    def _metti(self, tab: str, ignora: bool, v: dict) -> int | None:
        v = {k: json.dumps(x, ensure_ascii=False) if k in _JSON else x for k, x in v.items()}
        with self.blocco:
            r = self.c.execute(f"INSERT {'OR IGNORE ' if ignora else ''}INTO {tab} ({','.join(v)}) VALUES ({','.join('?' * len(v))})", list(v.values()))
            return r.lastrowid if r.rowcount else None

    def occasione(self, **v) -> int | None:
        """Id della nuova occasione, None se era già scritta."""
        return self._metti("occasioni", True, v)

    def trade(self, **v) -> int:
        return self._metti("trade", False, v)

    def parere(self, **v) -> int | None:
        """Un parere si scrive una volta sola: il secondo sullo stesso trade non cambia il primo."""
        return self._metti("pareri", True, v)

    def _cambia(self, tab: str, id_: int, v: dict) -> None:
        v = {k: json.dumps(x, ensure_ascii=False) if k in _JSON else x for k, x in v.items()}
        with self.blocco:
            self.c.execute(f"UPDATE {tab} SET {','.join(f'{k}=?' for k in v)} WHERE id=?", [*v.values(), id_])

    def aggiorna(self, id_: int, **v) -> None:
        self._cambia("trade", id_, v)

    def decidi(self, id_: int, motivo: str, conto: str | None) -> None:
        self._cambia("occasioni", id_, {"motivo": motivo, "conto": conto})

    def esito_parere(self, id_: int, r: float, quando: int) -> None:
        self._cambia("pareri", id_, {"esito_r": r, "chiuso": quando})

    def candele(self, trade: int, d: pl.DataFrame) -> None:
        with self.blocco:
            self.c.execute("BEGIN")
            self.c.executemany("INSERT OR REPLACE INTO percorso VALUES (?,?,?,?,?,?)", [(trade, *r) for r in d.select("ts", "o", "h", "l", "c").rows()])
            self.c.execute("COMMIT")

    def percorso(self, trade: int) -> pl.DataFrame:
        with self.blocco:
            r = [tuple(x) for x in self.c.execute("SELECT ts,o,h,l,c FROM percorso WHERE trade=? ORDER BY ts", (trade,))]
        return pl.DataFrame(r, schema={"ts": pl.Int64, "o": pl.Float64, "h": pl.Float64, "l": pl.Float64, "c": pl.Float64}, orient="row")

    def decisioni(self, trade: int, nuove: list[tuple[int, float, float]]) -> None:
        with self.blocco:
            self.c.executemany("INSERT OR IGNORE INTO decisioni VALUES (?,?,?,?)", [(trade, *x) for x in nuove])

    def da_seguire(self) -> list[dict]:
        """Trade aperti, o chiusi dal modello ma non ancora dall'uscita di controllo."""
        return self.righe("SELECT * FROM trade WHERE uscita_ts IS NULL OR c_ts IS NULL ORDER BY id")

    def capitale(self, conto: str) -> float:
        return CAPITALE + float(self.righe("SELECT COALESCE(SUM(r_netto * rischio), 0) x FROM trade WHERE conto=? AND uscita_ts IS NOT NULL", conto)[0]["x"])

    def leggi(self, k: str, altrimenti=None):
        r = self.righe("SELECT v FROM kv WHERE k=?", k)
        return json.loads(r[0]["v"]) if r else altrimenti

    def scrivi(self, k: str, v) -> None:
        with self.blocco:
            self.c.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))
