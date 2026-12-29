"""Ponte fra lo scanner e il modulo ML (cartella `ml/`, processo separato su 127.0.0.1:8001).

Lancia il modulo, lo fa ripartire se si ferma, porta le sue risposte alla dashboard e gli dice quando Leo apre una
posizione. Non gli dà mai chiavi e non accetta ordini da lui. Se il modulo manca o si rompe, lo scanner non se ne accorge.
"""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

import httpx
import yaml

from backend.hub import hub

log = logging.getLogger("ml")
ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8001"
FRESCA_MS = 14 * 60_000
SPENTO = "Il modulo ML è spento o si sta avviando: riprova fra un minuto."


# ---------------------------------------------------------------- richieste
async def _chiedi(metodo: str, dove: str, corpo: dict | None = None, attesa: float = 30):
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(attesa, connect=2), trust_env=False) as c:
            r = await c.request(metodo, URL + dove, json=corpo)
        js = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise ValueError(SPENTO if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)) else "Il modulo ML non ha risposto in tempo: riprova.") from None
    if r.status_code != 200:
        raise ValueError(js.get("errore") or "Il modulo ML ha rifiutato la richiesta")
    return js


@hub.command("ml_stato")
async def cmd_ml_stato():
    try:
        return await _chiedi("GET", "/stato")
    except ValueError as e:
        if str(e) == SPENTO and pronto() is None:
            raise ValueError("Il modulo ML è spento: per accenderlo serve «enabled: true» in ml/config.yaml.") from None
        raise


@hub.command("ml_analizza")
async def cmd_ml_analizza(inst: str, lato: int, prezzo: float, sl: float | None = None, tp: float | None = None, rischio: float = 0, spread_pct: float | None = None):
    return await _chiedi("POST", "/analizza", {"inst": inst, "lato": lato, "prezzo": prezzo, "sl": sl, "tp": tp, "rischio": rischio, "spread_pct": spread_pct}, attesa=60)


# ---------------------------------------------------------------- posizioni di Leo
class Posizioni:
    """Avvisa il modulo una volta per ogni posizione nuova, paper o reale: il parere va scritto prima dell'esito."""

    def __init__(self):
        self.viste: set[tuple] = set()

    async def guarda(self, conti: dict[str, list[dict]], adesso: int) -> None:
        for conto, posizioni in conti.items():
            for p in posizioni:
                k = (conto, p["inst"], p["side"], int(p.get("open_ts") or 0))
                if k in self.viste:
                    continue
                if adesso - k[3] <= FRESCA_MS:
                    try:
                        await _chiedi("POST", "/posizione", {"conto": conto, "inst": p["inst"], "lato": 1 if p["side"] == "long" else -1, "t": k[3],
                                                             "ingresso": p["entry"], "sl": p.get("sl"), "tp": p.get("tp")}, attesa=60)
                    except ValueError as e:
                        if str(e) != SPENTO and "avviando" not in str(e) and "in tempo" not in str(e):
                            log.info("parere su %s non scritto: %s", p["inst"], e)
                            self.viste.add(k)
                        continue  # si riprova finché la posizione è fresca
                self.viste.add(k)


def posizioni_aperte() -> dict[str, list[dict]]:
    """Posizioni paper e reali come sono adesso, solo lette."""
    from backend.live.okx_account import okx_real
    from backend.paper.engine import paper
    out = {"live": [asdict(p) for p in paper.accounts["live"].positions.values()] if "live" in paper.accounts else [], "okx_real": []}
    for p in list(okx_real.positions.values()):
        a = okx_real.pos_sltp(p["inst"])
        livello = lambda k: p.get(k) or next((x[k] for x in a if x[k]), None)
        out["okx_real"].append({**p, "sl": livello("sl"), "tp": livello("tp")})
    return out


async def _posizioni_loop():
    v = Posizioni()
    while True:
        await asyncio.sleep(5)
        await v.guarda(posizioni_aperte(), int(time.time() * 1000))


# ---------------------------------------------------------------- processo
def pronto() -> list[str] | None:
    """Comando per lanciare il modulo, None se manca o se è spento nelle sue impostazioni."""
    try:
        cfg = yaml.safe_load((ROOT / "ml" / "config.yaml").read_text(encoding="utf-8"))
        py = next((p for q in ("Scripts/python.exe", "bin/python") if (p := ROOT / ".venv-ml" / q).exists()), None)
        return [str(py), "-m", "ml", "vivo", "--padre", str(os.getpid())] if py and cfg.get("enabled") is True else None
    except (OSError, yaml.YAMLError, AttributeError):
        return None


class Attesa:
    """Quanto aspettare prima di rilanciare: sempre di più se continua a fermarsi subito."""

    def __init__(self):
        self.s = 5

    def dopo(self, durata: float) -> int:
        if durata > 600:
            self.s = 5
        s, self.s = self.s, min(self.s * 2, 600)
        return s


_processo: subprocess.Popen | None = None


def acceso() -> bool:
    return _processo is not None and _processo.poll() is None


async def _processo_loop():
    global _processo
    a = Attesa()
    while True:
        cmd = pronto()
        if cmd is None:
            await asyncio.sleep(60)
            continue
        inizio = time.monotonic()
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0  # prima viene lo scanner
        _processo = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        log.info("modulo ML avviato (pid %d)", _processo.pid)
        while _processo.poll() is None:
            await asyncio.sleep(2)
        attesa = a.dopo(time.monotonic() - inizio)
        log.warning("modulo ML fermo (codice %s): riparte tra %d s, dettagli in data/ml/ml.log", _processo.returncode, attesa)
        await asyncio.sleep(attesa)


def start():
    from backend.supervise import forever
    forever("modulo ML", _processo_loop)
    forever("posizioni per il modulo ML", _posizioni_loop)
