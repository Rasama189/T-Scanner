"""Disegni sul grafico (linee orizzontali, trendline, rettangoli, Fibonacci) e avvisi quando il prezzo tocca una linea.

Le linee sono salvate per coppia in tempo (ms) e prezzo, quindi valgono su ogni timeframe.
I rettangoli (zone di prezzo e tempo) hanno colore e opacità e nessun avviso.
I ritracciamenti di Fibonacci hanno i loro livelli (valore, colore, acceso o spento) e nessun avviso.
Un avviso scatta una volta sola: quando il prezzo tocca o attraversa la linea l'avviso si spegne
e la dashboard mostra notifica e suono. Si riattiva dal grafico.
"""
from __future__ import annotations

import logging
import re
import time
import uuid

from backend.hub import hub
from backend.okx.market import market
from backend.storage.db import db
from backend.supervise import keep

log = logging.getLogger("drawings")

KINDS = ("hline", "trend", "rect", "fib")
RECT_OPACITY = 0.2  # riempimento predefinito dei rettangoli
FIB_OPACITY = 0.12  # riempimento predefinito fra i livelli di Fibonacci
FIB_EXT = ("none", "left", "right", "both")
FIB_MAX_LEVELS = 24
KEY = "drawings"
_HEX = re.compile(r"^#[0-9a-f]{6}$")


def now_ms() -> int:
    return int(time.time() * 1000)


def line_price(d: dict, ts: int) -> float | None:
    """Prezzo della linea all'istante ts. La trendline continua verso destra oltre il secondo punto."""
    if d["kind"] == "hline":
        return d["price"]
    if d["kind"] != "trend":
        return None  # rettangoli e Fibonacci non hanno avvisi
    (t1, p1), (t2, p2) = d["p1"], d["p2"]
    if t1 == t2:
        return None
    if t2 < t1:
        (t1, p1), (t2, p2) = (t2, p2), (t1, p1)
    if ts < t1:
        return None  # prima dell'inizio la linea non c'è
    return p1 + (p2 - p1) * (ts - t1) / (t2 - t1)


def touched(prev: float, cur: float, line_prev: float, line_cur: float) -> bool:
    """Il prezzo ha toccato la linea tra due ticker: era da una parte (o sopra) e ora è dall'altra (o sopra)."""
    a = prev - line_prev
    b = cur - line_cur
    return a == 0 or b == 0 or (a > 0) != (b > 0)


def clean_levels(raw) -> list[dict]:
    """Livelli di Fibonacci: valore (0 = secondo punto, 1 = primo), colore, acceso o spento."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("Servono i livelli di Fibonacci")
    if len(raw) > FIB_MAX_LEVELS:
        raise ValueError(f"Al massimo {FIB_MAX_LEVELS} livelli di Fibonacci")
    out = []
    for x in raw:
        try:
            v = float(x["v"])
            color = str(x["color"]).lower()
        except (TypeError, KeyError, ValueError):
            raise ValueError("Livello di Fibonacci non valido")
        if not -20 <= v <= 20:  # esclude anche i valori non numerici (nan)
            raise ValueError("I livelli di Fibonacci vanno da -20 a 20")
        if not _HEX.match(color):
            raise ValueError("Colore non valido")
        out.append({"v": round(v, 4), "color": color, "on": bool(x.get("on", True))})
    return out


def clean(d: dict) -> dict:
    """Valida un disegno arrivato dal browser."""
    kind = d.get("kind")
    if kind not in KINDS:
        raise ValueError("Tipo di disegno sconosciuto")
    color = str(d.get("color") or "#f0b43c").lower()
    if not _HEX.match(color):
        raise ValueError("Colore non valido")
    out = {"id": str(d.get("id") or uuid.uuid4().hex[:12]), "kind": kind, "color": color,
           "alert": bool(d.get("alert", True)), "fired_ts": d.get("fired_ts"), "fired_px": d.get("fired_px"),
           "created": int(d.get("created") or now_ms())}
    if kind == "hline":
        p = float(d["price"])
        if not p > 0:
            raise ValueError("Prezzo non valido")
        out["price"] = p
    else:
        p1 = [int(d["p1"][0]), float(d["p1"][1])]
        p2 = [int(d["p2"][0]), float(d["p2"][1])]
        if p1[0] == p2[0]:
            raise ValueError({"trend": "I due punti della trendline devono stare su candele diverse",
                              "rect": "Il rettangolo deve coprire almeno due candele"}.get(
                                  kind, "I due punti di Fibonacci devono stare su candele diverse"))
        if not (p1[1] > 0 and p2[1] > 0):
            raise ValueError("Prezzo non valido")
        if kind == "rect" and p1[1] == p2[1]:
            raise ValueError("Il rettangolo deve avere due prezzi diversi")
        if kind == "fib" and p1[1] == p2[1]:
            raise ValueError("Fibonacci deve avere due prezzi diversi")
        out["p1"], out["p2"] = p1, p2
    if kind == "fib":
        out["levels"] = clean_levels(d.get("levels"))
        out["ext"] = d.get("ext") if d.get("ext") in FIB_EXT else "none"
        out["reverse"] = bool(d.get("reverse", False))
        out["prices"] = bool(d.get("prices", True))
    if kind in ("rect", "fib"):
        try:
            op = float(d.get("opacity", RECT_OPACITY if kind == "rect" else FIB_OPACITY))
        except (TypeError, ValueError):
            raise ValueError("Opacità non valida")
        out["opacity"] = round(min(1.0, max(0.0, op)), 3)
        out["alert"] = False  # niente avvisi su rettangoli e Fibonacci
        out["fired_ts"] = out["fired_px"] = None
    if out["alert"]:
        out["fired_ts"] = out["fired_px"] = None  # riattivato
    return out


class Drawings:
    def __init__(self):
        self.items: dict[str, list[dict]] = db.get(KEY, {}) or {}
        self.last: dict[str, tuple[int, float]] = {}  # inst -> (ts, prezzo) del ticker precedente

    def save(self) -> None:
        self.items = {k: v for k, v in self.items.items() if v}
        db.set(KEY, self.items)

    def start(self) -> None:
        market.listeners_ticker.append(self._on_ticker)
        for inst in self.items:
            keep(self._watch(inst))

    def armed(self, inst: str) -> bool:
        return any(d["alert"] for d in self.items.get(inst, []))

    async def _watch(self, inst: str) -> None:
        """Ticker in diretta per le coppie con almeno un avviso attivo, anche se non sono aperte nel grafico."""
        on = self.armed(inst)
        if on and market.spec(inst):
            await market.need_ticker(inst, "alert", True)
        elif not on:
            self.last.pop(inst, None)
            if inst in market.ticker_needs:
                await market.need_ticker(inst, "alert", False)

    def list(self, inst: str) -> list[dict]:
        return self.items.get(inst, [])

    def _changed(self, inst: str) -> None:
        self.save()
        hub.push("drawings", {"inst": inst, "items": self.list(inst)})
        keep(self._watch(inst))

    def upsert(self, inst: str, d: dict) -> dict:
        d = clean(d)
        arr = self.items.setdefault(inst, [])
        old = next((x for x in arr if x["id"] == d["id"]), None)
        if old:
            arr[arr.index(old)] = d
        else:
            arr.append(d)
        # linea spostata o riattivata: il confronto riparte dal prossimo ticker, così non scatta subito
        self.last.pop(inst, None)
        self._changed(inst)
        return d

    def delete(self, inst: str, id: str) -> None:
        self.items[inst] = [x for x in self.items.get(inst, []) if x["id"] != id]
        self._changed(inst)

    def _on_ticker(self, inst: str, t: dict) -> None:
        arr = self.items.get(inst)
        if not arr:
            return
        ts, px = int(t.get("ts") or now_ms()), float(t["last"])
        prev = self.last.get(inst)
        self.last[inst] = (ts, px)
        if not prev:
            return
        fired = []
        for d in arr:
            if not d["alert"]:
                continue
            lp, lc = line_price(d, prev[0]), line_price(d, ts)
            if lp is None or lc is None:
                continue
            if touched(prev[1], px, lp, lc):
                d["alert"] = False
                d["fired_ts"], d["fired_px"] = ts, px
                fired.append({**d, "line_px": lc})
        if fired:
            self._changed(inst)
            for d in fired:
                log.info("avviso linea %s %s a %s", inst, d["kind"], px)
                hub.push("drawing_alert", {"inst": inst, "drawing": d, "px": px, "ts": ts})


drawings = Drawings()


@hub.command("drawings")
async def cmd_drawings(inst: str):
    return drawings.list(inst)


@hub.command("drawing_save")
async def cmd_drawing_save(inst: str, drawing: dict):
    return drawings.upsert(inst, drawing)


@hub.command("drawing_delete")
async def cmd_drawing_delete(inst: str, id: str):
    drawings.delete(inst, id)
    return True

