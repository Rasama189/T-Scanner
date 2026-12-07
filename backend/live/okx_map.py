"""Mappatura pura tra il formato del paper (quantità in valuta base) e quello di OKX (contratti, stringhe).

Nessun I/O: tutto testabile senza rete.
"""
from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

SCANNER_PREFIX = "sc"  # clOrdId degli ordini nati nello scanner


def _d(x) -> Decimal:
    return Decimal(str(x))


def _fmt(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _step(x: float, step: float) -> str:
    """Arrotonda per difetto al multiplo di `step` e restituisce la stringa senza zeri superflui."""
    st = _d(step)
    return _fmt((_d(x) / st).to_integral_value(rounding=ROUND_DOWN) * st)


def px(x: float | None, inst: dict) -> str | None:
    """Prezzo arrotondato al tick (per difetto)."""
    return None if x is None else _step(x, inst["tickSz"])


def _f(v, default=0.0) -> float:
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _fn(v) -> float | None:
    return None if v in (None, "", "-1") else _f(v)


def to_contracts(qty: float, inst: dict) -> str:
    c = _d(qty) / _d(inst["ctVal"])
    lot = _d(inst["lotSz"])
    c = (c / lot).to_integral_value(rounding=ROUND_DOWN) * lot
    if c <= 0 or c < _d(inst["minSz"]):
        min_base = _fmt(_d(inst["minSz"]) * _d(inst["ctVal"]))
        raise ValueError(f"Quantità troppo piccola: minimo {min_base} {inst.get('base', '')}".rstrip())
    return _fmt(c)


def to_base(sz, inst: dict) -> float:
    return float(_d(_f(sz)) * _d(inst["ctVal"]))


def _attach(inst: dict, sl: float | None, tp: float | None) -> list[dict]:
    a: dict = {}
    if sl:
        a.update({"slTriggerPx": px(sl, inst), "slOrdPx": "-1"})
    if tp:
        a.update({"tpTriggerPx": px(tp, inst), "tpOrdPx": "-1"})
    return [a] if a else []


def order_body(inst: dict, side: str, type_: str, qty: float, price: float | None, reduce_only: bool,
               sl: float | None, tp: float | None, td_mode: str, cl_ord_id: str,
               trigger: float | None = None) -> tuple[str, dict]:
    if side not in ("buy", "sell"):
        raise ValueError("Lato non valido")
    if type_ in ("limit", "stop_limit") and not price:
        raise ValueError("Prezzo limite mancante")
    if type_ in ("stop_market", "stop_limit") and not trigger:
        raise ValueError("Prezzo di attivazione mancante")
    b: dict = {"instId": inst["instId"], "tdMode": td_mode, "side": side, "sz": to_contracts(qty, inst)}
    if reduce_only:
        b["reduceOnly"] = True
    att = _attach(inst, sl, tp)
    if att:
        # dopo l'esecuzione l'SL/TP agganciato diventa un algo con questo algoClOrdId: così lo scanner lo ritrova
        att[0]["attachAlgoClOrdId"] = cl_ord_id + "a"
        b["attachAlgoOrds"] = att
    if type_ in ("market", "limit"):
        b["ordType"] = type_
        b["clOrdId"] = cl_ord_id
        if type_ == "limit":
            b["px"] = px(price, inst)
        return "/api/v5/trade/order", b
    if type_ in ("stop_market", "stop_limit"):
        b.update({"ordType": "trigger", "triggerPx": px(trigger, inst), "triggerPxType": "last",
                  "orderPx": px(price, inst) if type_ == "stop_limit" else "-1", "algoClOrdId": cl_ord_id})
        return "/api/v5/trade/order-algo", b
    raise ValueError("Tipo d'ordine non valido")


def position_sltp_body(inst: dict, td_mode: str, pos_side_dir: str, sl: float | None, tp: float | None,
                       cl_ord_id: str) -> dict:
    """SL/TP dell'intera posizione (segue la dimensione): oco con entrambi, conditional con uno."""
    if not sl and not tp:
        raise ValueError("Serve almeno SL o TP")
    b: dict = {"instId": inst["instId"], "tdMode": td_mode, "side": "sell" if pos_side_dir == "long" else "buy",
               "ordType": "oco" if (sl and tp) else "conditional", "closeFraction": "1", "reduceOnly": True,
               "algoClOrdId": cl_ord_id}
    b.update(_attach(inst, sl, tp)[0])
    return b


def parse_position(p: dict, inst: dict) -> dict:
    pos = _f(p.get("pos"))
    margin = _f(p.get("margin")) or _f(p.get("imr"))
    return {
        "inst": p["instId"], "side": "long" if pos > 0 else "short", "qty": abs(to_base(pos, inst)),
        "entry": _f(p.get("avgPx")), "leverage": _f(p.get("lever"), 1.0), "mode": p.get("mgnMode") or "isolated",
        "margin": margin, "mark": _f(p.get("markPx")) or _f(p.get("avgPx")), "upnl": _f(p.get("upl")),
        "liq": _fn(p.get("liqPx")) or None, "open_ts": int(_f(p.get("cTime"))),
        "fees": -_f(p.get("fee")), "funding": -_f(p.get("fundingFee")), "realized": _f(p.get("realizedPnl")),
        "sl": None, "tp": None, "signal_id": None, "contracts": abs(pos), "pos_id": str(p.get("posId") or ""),
        "parts": [],
    }


def merge_positions(parts: list[dict]) -> dict | None:
    """Più posizioni separate sullo stesso strumento (OKX "Split Position": ogni ingresso resta a sé) viste come una:
    quantità netta, prezzo medio pesato, margine e P&L sommati. OKX calcola rischio e liquidazione sull'insieme.
    Le singole restano in "parts", dalla più vecchia."""
    if not parts:
        return None
    if len(parts) == 1:
        return {**parts[0], "parts": []}
    sign = lambda p: 1 if p["side"] == "long" else -1
    net = sum(sign(p) * p["qty"] for p in parts)
    if abs(net) < 1e-12:
        return None
    side = "long" if net > 0 else "short"
    same = [p for p in parts if p["side"] == side]
    big = max(same, key=lambda p: p["qty"])
    tot = sum(p["qty"] for p in same)
    return {**big, "side": side, "qty": abs(net), "contracts": abs(sum(sign(p) * p["contracts"] for p in parts)),
            "entry": sum(p["entry"] * p["qty"] for p in same) / tot, "pos_id": "",
            "margin": sum(p["margin"] for p in parts), "upnl": sum(p["upnl"] for p in parts),
            "fees": sum(p["fees"] for p in parts), "funding": sum(p["funding"] for p in parts),
            "realized": sum(p["realized"] for p in parts), "open_ts": min(p["open_ts"] for p in parts),
            "parts": [{k: p[k] for k in ("pos_id", "side", "qty", "contracts", "entry", "upnl", "open_ts")}
                      for p in sorted(parts, key=lambda p: p["open_ts"])]}


def parse_order(o: dict, inst: dict) -> dict:
    return {
        "id": "o:" + o["ordId"], "inst": o["instId"], "side": o["side"],
        "type": "market" if o.get("ordType") == "market" else "limit",
        "qty": to_base(o.get("sz"), inst), "px": _fn(o.get("px")), "trigger": None,
        "reduce_only": str(o.get("reduceOnly")).lower() == "true", "ts": int(_f(o.get("cTime"))),
        "triggered": False, "scanner": str(o.get("clOrdId") or "").startswith(SCANNER_PREFIX),
    }


def parse_algo(a: dict, inst: dict) -> dict:
    kind = a.get("ordType")
    base = {"id": "a:" + a["algoId"], "inst": a["instId"], "side": a["side"], "ts": int(_f(a.get("cTime"))),
            "reduce_only": str(a.get("reduceOnly")).lower() == "true", "triggered": False,
            "scanner": str(a.get("algoClOrdId") or "").startswith(SCANNER_PREFIX),
            "position_sltp": False, "kind": kind, "cl_id": a.get("algoClOrdId") or "", "sl": _fn(a.get("slTriggerPx")), "tp": _fn(a.get("tpTriggerPx")),
            "qty": to_base(a.get("sz"), inst) if a.get("sz") else 0.0}
    if kind == "trigger":
        opx = _fn(a.get("orderPx"))
        base.update({"type": "stop_limit" if opx else "stop_market", "trigger": _fn(a.get("triggerPx")), "px": opx})
        return base
    if kind in ("conditional", "oco") and str(a.get("closeFraction")) == "1":
        base.update({"type": "position_sltp", "position_sltp": True, "trigger": None, "px": None})
        return base
    # SL/TP parziale (messo dall'app): ordine normale con il suo prezzo di attivazione
    trig = base["tp"] if base["tp"] and not base["sl"] else base["sl"] or base["tp"]
    base.update({"type": "stop_market", "trigger": trig, "px": None})
    return base


SETTLE_CCYS = ("USDT", "USDC", "USD")


def account_totals(bal: dict) -> dict:
    """Saldo per i derivati: USDT, USDC e USD sommati (valgono ~1 dollaro); le altre monete restano fuori.
    ccy è la moneta con il valore più alto, quella in cui il saldo viene mostrato (USDT se il conto è vuoto)."""
    dets = [d for d in bal.get("details") or [] if d.get("ccy") in SETTLE_CCYS]
    eq = sum(_f(d.get("eq")) for d in dets)
    top = max(dets, key=lambda d: _f(d.get("eq")), default=None)
    return {"ccy": top["ccy"] if top and _f(top.get("eq")) > 0 else "USDT",
            "balance": sum(_f(d.get("cashBal")) for d in dets),
            "equity": eq,
            "available": sum(_f(d.get("availEq")) or _f(d.get("availBal")) for d in dets),
            "used_margin": sum(_f(d.get("imr")) or _f(d.get("frozenBal")) for d in dets)}


ERRORI = {
    "51008": "Margine insufficiente sul conto OKX",
    "51121": "Quantità non multipla del lotto minimo",
    "51000": "Parametro dell'ordine non valido",
    "51004": "Leva oltre il limite consentito per questa dimensione",
    "50111": "Chiave API non valida",
    "50113": "Firma non valida: controlla segreto e passphrase",
    "50105": "Passphrase errata",
    "50120": "Chiave in sola lettura: abilita il permesso Trade su OKX",
    "50121": "Chiave in sola lettura: abilita il permesso Trade su OKX",
    "50110": "Indirizzo IP non autorizzato per questa chiave",
    "59000": "Impossibile cambiare modalità con posizioni o ordini aperti",
    "51010": "Operazione non disponibile con il livello attuale del conto",
}


def err_text(code: str, msg: str) -> str:
    t = ERRORI.get(str(code))
    return f"{t} (OKX {code})" if t else f"OKX {code}: {msg}"
