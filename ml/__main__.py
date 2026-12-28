"""Comandi del modulo ML: python -m ml scarica"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import date, datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler

from ml import settings
from ml.dati import bulk
from ml.dati.registry import Registry

PASSES, PAUSE = 60, 300  # giri di recupero e attesa fra uno e l'altro: copre anche ore senza rete


def _log() -> None:
    settings.DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=[
        RotatingFileHandler(settings.DATA / "ml.log", maxBytes=3_000_000, backupCount=2, encoding="utf-8")])
    logging.getLogger("httpx").setLevel(logging.WARNING)


def scarica(start: date, end: date) -> int:
    cfg = settings.load()["dati"]
    reg, client = Registry(settings.DATA / "registro.db"), bulk.make_client()
    left = 0
    for n in range(PASSES):
        left = 0
        for kind in ("funding", "candele"):
            r = bulk.run(kind, start, end, cfg["connessioni"], cfg["max_gb"], reg=reg, client=client)
            print(kind, r, flush=True)
            if r["fermato"]:
                return 2
            left += r["errore"]
        if not left:
            return 0
        time.sleep(PAUSE)
    return 1 if left else 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="ml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scarica", help="storico OKX: candele 1m e funding")
    p.add_argument("--da", type=date.fromisoformat, default=None)
    p.add_argument("--a", type=date.fromisoformat, default=None)
    a = ap.parse_args()
    _log()
    if a.cmd == "scarica":
        yesterday = datetime.now(timezone.utc).date() - timedelta(1)
        return scarica(a.da or settings.load()["dati"]["inizio"], a.a or yesterday)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
