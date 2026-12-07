"""Configurazione locale: impostazioni utente e token, salvate in data/config.json (mai nel codice)."""
from __future__ import annotations

import copy
import json
import math
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
CONFIG_PATH = DATA_DIR / "config.json"
DB_PATH = DATA_DIR / "scanner.db"
FRONTEND_DIST = ROOT / "frontend" / "dist"

OKX_REST = "https://www.okx.com"
OKX_WS_PUBLIC = "wss://ws.okx.com:443/ws/v5/public"  # la porta 8443 viene dismessa da OKX
OKX_WS_BUSINESS = "wss://ws.okx.com:443/ws/v5/business"
# conto reale (EEA, OKX Europa): le chiamate con chiave devono andare sull'host europeo
OKX_PRIV_REST = "https://eea.okx.com"
# canale privato EEA (documentazione my.okx.com): porta 443, la 8443 è dismessa da OKX
OKX_WS_PRIVATE = ["wss://wseea.okx.com/ws/v5/private"]

DEFAULTS: dict = {
    "quote_ccys": ["USDT", "USDC"],
    "excluded_instruments": [],
    "favorites": [],
    "paper": {
        "initial_balance": 10000.0,
        "leverage": 1,
        "margin_mode": "isolated",  # isolated | cross
        "maker_fee": 0.02,  # percentuale
        "taker_fee": 0.05,  # percentuale
        "funding": True,
        "market_at_book": True,
        "maint_margin": 0.5,  # percentuale, stima per il prezzo di liquidazione
    },
    "okx": {
        "max_order_usdt": 10.0,  # tetto per ordine sul conto reale (valore nozionale), controllato dal backend
    },
    "notifications": {
        "new_signal": True,
        "exit_signal": True,
        "paper_fill": True,
        "disconnect": True,
        "line_alert": True,  # il prezzo ha toccato una linea disegnata sul grafico
        "sound": True,
    },
    "orderflow": {
        "retention_days": 30,
        "big_trade_usd": 50000,
        "big_trade_auto": True,  # soglia calcolata per ogni coppia dai suoi trade
        "tape_speed_seconds": 10,
    },
    "chart": {
        # colori delle candele (esadecimali #rrggbb), scelti nelle Impostazioni
        "up_body": "#5cc98a",
        "down_body": "#f05d46",
        "up_wick": "#5cc98a",
        "down_wick": "#f05d46",
        "up_border": "#5cc98a",
        "down_border": "#f05d46",
    },
    # profili segnale: ognuno si accende e si spegne dalla dashboard (vedi backend/scanner/profiles.py)
    "profiles": {
        "ema_vwap_3m": {"enabled": False},  # tolto dalla dashboard: nessun vantaggio dopo le commissioni
        "trend_1h": {"enabled": True, "ema_len": 9, "sides": "both", "exit": "trail", "trail_atr": 2.0,
                     "atr_stop": 1.5, "atr_target": 3.0, "trend_len": 200, "vwap_slope": True},
        "soldiers_15m": {"enabled": True, "sides": "both", "body_atr": 0.6, "wick_max": 0.5, "context": "none",
                         "r_target": 2.0, "rvol_min": 1.5},
        # libreria di strategie (backend/scanner/profiles.py, LIB_PROFILES): accese solo quelle che hanno retto
        "orb_ny_15m": {"enabled": True, "sides": "both"},
        "revert_1h": {"enabled": True, "sides": "both"},
        "alphatrend_4h": {"enabled": True, "sides": "both"},
        # Triple RSI giornaliero, solo long (backend/scanner/triple_rsi.py)
        "trsi_crypto": {"enabled": True},
        "trsi_stock": {"enabled": True},
    },
    # filtri comuni a tutti i profili. min_vol24h: volume scambiato nelle 24 ore, in dollari (0 = spento)
    "filters": {"min_vol24h": 150_000},
}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_chart(patch: dict) -> dict:
    """Tiene solo i colori noti e validi (#rrggbb, minuscoli); un valore non valido è un errore."""
    out = {}
    for k, v in (patch or {}).items():
        if k not in DEFAULTS["chart"]:
            continue
        if not isinstance(v, str) or not _HEX.match(v):
            raise ValueError(f"Colore non valido: {v!r}")
        out[k] = v.lower()
    return out


def clean_filters(patch: dict) -> dict:
    """Filtri comuni: solo il volume minimo delle 24 ore, numero ≥ 0 (0 = spento)."""
    out = {}
    if "min_vol24h" in (patch or {}):
        try:
            v = float(patch["min_vol24h"])
        except (TypeError, ValueError):
            v = float("nan")
        if not math.isfinite(v) or v < 0:
            raise ValueError("Volume minimo non valido: serve un numero da 0 in su")
        out["min_vol24h"] = v
    return out


def passes_min_vol(vol24h: float | None, filters: dict) -> bool:
    """True se lo strumento supera il volume minimo. Un volume non ancora letto non fa scartare il segnale."""
    m = float((filters or {}).get("min_vol24h") or 0)
    return m <= 0 or vol24h is None or vol24h >= m


def clean_okx(patch: dict) -> dict:
    """Impostazioni del conto OKX: solo il tetto per ordine, numero ≥ 0."""
    out = {}
    if "max_order_usdt" in (patch or {}):
        try:
            v = float(patch["max_order_usdt"])
        except (TypeError, ValueError):
            raise ValueError("Tetto per ordine non valido") from None
        if v < 0 or v != v:
            raise ValueError("Il tetto per ordine non può essere negativo")
        out["max_order_usdt"] = v
    return out


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path: Path = CONFIG_PATH):
        self.path = path
        self._lock = threading.Lock()
        self.data = copy.deepcopy(DEFAULTS)
        if path.exists():
            try:
                self.data = _merge(DEFAULTS, json.loads(path.read_text(encoding="utf-8")))
                self.data.pop("cryptopanic_token", None)  # CryptoPanic tolto il 2026-12-05
            except Exception:
                pass
        self.save()

    def save(self) -> None:
        with self._lock:
            self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")

    def update(self, patch: dict) -> dict:
        self.data = _merge(self.data, patch)
        self.save()
        return self.data

    def public(self) -> dict:
        """Impostazioni da mandare al browser."""
        return copy.deepcopy(self.data)

    def __getitem__(self, k):
        return self.data[k]


config = Config()
