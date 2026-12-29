"""Nomi degli strumenti: perpetual USDT di OKX (anche rimossi) e simboli Yahoo degli asset non crypto."""
from __future__ import annotations

import re
from typing import NamedTuple

# monete rimosse: LUNA-USDT-SWAP-OLD, SRM-USDT-SWAP#OLD#1668412990787
_SWAP = re.compile(r"^(?P<base>[A-Z0-9]+)-USDT-SWAP(?P<old>-OLD|#OLD#\d+)?$")
_TEST = re.compile(r"^TEST(\d*|[A-Z])$")
RENAME_MS = 1_692_547_200_000  # 2023-08-20 16:00 UTC: da qui in poi i file OKX non usano più i nomi #OLD#


class Name(NamedTuple):
    key: str   # nome completo: una moneta rimossa e una nuova omonima restano due serie diverse
    base: str
    old: bool


def parse(name: str) -> Name | None:
    m = _SWAP.match(name)
    if not m or _TEST.match(m["base"]):
        return None
    return Name(name, m["base"], m["old"] is not None)


def series(name: str) -> str:
    """Il nome con cui lo stesso contratto prosegue. MATIC-USDT-SWAP#OLD#<data> con una data di rimozione successiva al
    cambio dei nomi è la prima parte di MATIC-USDT-SWAP; una moneta rimossa prima resta una serie a sé."""
    head, _, removed = name.partition("#OLD#")
    return head if removed.isdigit() and int(removed) >= RENAME_MS else name


YAHOO = {
    # materie prime: future continui
    "XAU": "GC=F", "XAG": "SI=F", "XPT": "PL=F", "XPD": "PA=F", "XCU": "HG=F", "CL": "CL=F", "BZ": "BZ=F",
    # indici
    "US500": "ES=F", "US100": "NQ=F",
    # azioni con un nome diverso su Yahoo
    "BRKB": "BRK-B", "SAMSUNG": "005930.KS", "SKHYNIX": "000660.KS", "SOFTBANK": "9984.T", "XIAOMI": "1810.HK",
    "MINIMAX": "0100.HK", "ZHIPU": "2513.HK",
}


def yahoo_symbol(base: str) -> str:
    return YAHOO.get(base, base)
