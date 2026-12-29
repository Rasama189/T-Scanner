"""Scanner Crypto OKX EMA9/VWAP — server locale (FastAPI) e dashboard su http://localhost:8000."""
from __future__ import annotations

import asyncio
import os
import logging
import sys
import time
import webbrowser
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from backend.config import FRONTEND_DIST, clean_chart, clean_filters, clean_okx, config
from backend.hub import hub, local_request_ok
from backend.indicators.core import ema_series, evaluate_series, vwap_series
from backend.news.service import news
from backend.okx.market import market
from backend.okx.rest import BAR_MS, rest
from backend.paper.account import PaperError
from backend.paper.engine import paper
from backend.paper.replay import replay
import backend.backtest.service  # noqa: F401  comandi "backtest" per la dashboard
from backend.drawings import drawings  # comandi "drawing_*": linee sul grafico e avvisi
from backend.live import service as okx  # conto OKX reale: comandi okx_* e instradamento degli ordini
from backend.live import journal as real_journal  # diario e metriche del conto reale, separati dal paper
from backend.live.okx_account import okx_real
from backend import ml_ponte  # modulo ML: processo a parte, comandi ml_*
from backend.scanner.engine import scanner
from backend.scanner.triple_rsi import TRSI_PROFILES, daily_rows, signals as trsi_signals
from backend.scanner.profiles import LEVEL_PROFILES, LIB_PROFILES, clean_profiles, lib_signals, soldiers_signals, trend_signals

CHART_BARS = {"3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m", "1H": "1H", "4H": "4H", "1D": "1Dutc",
              "1W": "1Wutc"}
from backend.storage.db import db
from backend.storage.orderflow import BIG_HIST_MAX, fp_step, keep_largest, recorder, scale_footprint, scale_px, scale_rows

from logging.handlers import RotatingFileHandler

from backend.config import DATA_DIR
from backend.supervise import forever, keep, restarts

LOG_DIR = DATA_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
_fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
logging.basicConfig(level=logging.INFO, format=_fmt, handlers=[
    logging.StreamHandler(sys.stdout),
    # registro su file: 5 file da 5 MB, il più vecchio si cancella da solo
    RotatingFileHandler(LOG_DIR / "scanner.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8"),
])
STARTED = int(time.time() * 1000)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("main")
PORT = 8000


def now_ms() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------- avvio
async def boot():
    paper.load()
    market.start_public()
    market.listeners_state.append(lambda ok: hub.push("connection", {"connected": ok, "ts": now_ms()}))
    await paper.start()
    forever("registrazione order flow", recorder.run)
    forever("book completo per la heatmap", recorder.full_book_loop)
    keep(recorder.backfill())  # una volta sola: aggregati dello storico già registrato
    forever("stato", status_loop)
    forever("registrazione trade preferiti", trade_watch_loop)
    forever("manutenzione oraria", housekeeping)
    ml_ponte.start()
    market.allowed = okx.cached_allowed()  # solo gli strumenti tradabili dal conto reale, se noti
    okx.universe_listeners.append(refresh_universe)
    while True:
        try:
            await market.load_instruments()
            break
        except Exception as e:
            log.warning("elenco strumenti non disponibile (%s), nuovo tentativo tra 10 s", e)
            hub.push("status", {**scanner.status(), "error": f"OKX non raggiungibile: {e}"})
            await asyncio.sleep(10)
    insts = list(market.instruments)
    keep(okx.start())  # conto OKX reale: serve l'elenco strumenti per convertire i contratti
    log.info("strumenti nello scanner: %d", len(insts))
    await market.refresh_vol24h()
    await market.start_candles(insts)
    _candles_started.set()
    await scanner.resume_tracking()
    for inst in config["favorites"]:
        if market.spec(inst):
            await market.need_ticker(inst, "favorite", True)
    drawings.start()  # avvisi sulle linee disegnate: ticker in diretta per le coppie con un avviso attivo
    forever("scanner", scanner.run)
    await scanner.warm(insts)
    log.info("riscaldamento completato: %d strumenti pronti", len(scanner.ind))


def favorites_state() -> list[dict]:
    """Per ogni preferito: prezzo, variazione da 00:00 UTC, EMA9/VWAP dell'ultima candela chiusa, ultimo segnale."""
    out = []
    for inst in config["favorites"]:
        tk = market.tickers.get(inst)
        st = scanner.ind.get(inst)
        ema = vwap = close = None
        if st and st.candles:
            close, ema, vwap = st.candles[-1][4], st.ema[-1], st.vwap[-1]
        sig = db.q("SELECT id, ts, side, price FROM signals WHERE inst=? AND confirmed=1 ORDER BY ts DESC LIMIT 1", (inst,))
        out.append({"inst": inst, "last": tk["last"] if tk else close, "open24h": tk.get("open24h") if tk else None,
                    "close": close, "ema": ema, "vwap": vwap, "vol24h": market.vol24h.get(inst),
                    "last_signal": sig[0] if sig else None, "listed": market.spec(inst) is not None})
    return out


async def trade_watch_loop():
    """Footprint senza buchi per le coppie che contano: preferiti, posizioni seguite e posizioni paper."""
    while True:
        try:
            if market.public and market.instruments:
                wanted = set(config["favorites"]) | {t["inst"] for t in scanner.tracked()}
                wanted |= set(paper.accounts["live"].positions) if "live" in paper.accounts else set()
                await market.sync_trade_watch(wanted)
        except Exception as e:
            log.warning("registrazione trade: %s", e)
        await asyncio.sleep(10)


async def status_loop():
    while True:
        await asyncio.sleep(5)
        hub.push("status", scanner.status())
        if config["favorites"]:
            hub.push("favorites", favorites_state())
        # P&L teorico delle posizioni seguite: prezzi aggiornati
        tr = scanner.tracked()
        if tr:
            hub.push("prices", {t["inst"]: market.tickers.get(t["inst"]) for t in tr})


_universe_lock = asyncio.Lock()
_candles_started = asyncio.Event()


async def refresh_universe():
    """Ricarica l'elenco degli strumenti: candele e scanner seguono quelli entrati e usciti."""
    await _candles_started.wait()  # all'avvio: prima le candele dell'universo iniziale
    async with _universe_lock:
        added, removed = await market.load_instruments()
        if removed:
            await market.stop_candles(removed)
            scanner.drop(removed)
        if added:
            await market.start_candles(added)
        if added or removed:
            log.info("universo dello scanner: %d strumenti (+%d, -%d)", len(market.instruments), len(added), len(removed))
            hub.push("instruments", market.all_specs())
            hub.push("status", scanner.status())
        if added:
            await market.refresh_vol24h()
            await scanner.warm(added)


async def housekeeping():
    while True:
        await asyncio.sleep(3600)
        try:
            await refresh_universe()
            await market.refresh_vol24h()
            await asyncio.to_thread(db.prune_orderflow, int(config["orderflow"]["retention_days"]))
        except Exception as e:
            log.warning("aggiornamento orario: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    keep(boot())
    yield
    paper.save()


app = FastAPI(title="Scanner OKX EMA9/VWAP", lifespan=lifespan)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await hub.handle(ws)


@app.get("/api/journal.csv")
async def journal_csv(account: str = "live"):
    if account not in ("live", "replay", "okx_real"):
        raise HTTPException(400, "Conto sconosciuto")
    return PlainTextResponse(paper.journal_csv(account), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="diario-{account}.csv"'})


# ---------------------------------------------------------------- comandi dal browser
@hub.command("health")
async def cmd_health():
    return {"started": STARTED, "uptime_s": int(time.time() - STARTED / 1000), "restarts": restarts,
            "connected": market.connected, "ready": len(scanner.ind), "instruments": len(market.instruments)}


@hub.command("shutdown")
async def cmd_shutdown():
    """Spegnimento pulito dalla dashboard: salva il conto e chiude (il lanciatore non lo riavvia)."""
    keep(_shutdown())
    return {"ok": True}


async def _shutdown():
    log.info("spegnimento richiesto dalla dashboard")
    paper.save()
    hub.push("shutdown", {"ts": now_ms()})
    await asyncio.sleep(0.5)
    os._exit(0)


@app.post("/api/shutdown")
async def http_shutdown(request: Request):
    if not local_request_ok(request.headers.get("origin"), request.headers.get("host")):
        return PlainTextResponse("vietato", status_code=403)
    keep(_shutdown())
    return {"ok": True}


@hub.command("state")
async def cmd_state():
    return {
        "status": scanner.status(),
        "settings": config.public(),
        "instruments": market.all_specs(),
        "active": scanner.signals(active_only=True),
        "history": scanner.signals(limit=300),
        "tracked": scanner.tracked(),
        "prices": {t["inst"]: market.tickers.get(t["inst"]) for t in scanner.tracked()},
        "paper": {**{k: a.snapshot() for k, a in paper.accounts.items()}, **okx.snapshots()},
        "okx_status": await okx.cmd_okx_link_status(),
        "replay": replay.info(),
        "favorites": favorites_state(),
    }


@hub.command("favorite")
async def cmd_favorite(inst: str, on: bool = True):
    favs = [f for f in config["favorites"] if f != inst]
    if on:
        if not market.spec(inst):
            raise ValueError(f"Strumento non disponibile: {inst}")
        favs.append(inst)
    config.update({"favorites": favs})
    await market.need_ticker(inst, "favorite", on)
    hub.push("settings", config.public())
    hub.push("favorites", favorites_state())
    return favs


@hub.command("signals")
async def cmd_signals(include_unconfirmed: bool = False, before: int | None = None, limit: int = 300):
    return scanner.signals(limit=limit, include_unconfirmed=include_unconfirmed, before=before)


@hub.command("chart")
async def cmd_chart(inst: str, bar: str = "3m", count: int = 1000, focus: bool = True):
    for _ in range(60):  # subito dopo l'avvio l'elenco degli strumenti arriva in un attimo: aspettalo
        if market.instruments:
            break
        await asyncio.sleep(0.5)
    spec = market.spec(inst)
    if not spec:
        raise ValueError(f"Strumento non disponibile: {inst}")
    if bar not in CHART_BARS:
        raise ValueError(f"Timeframe non supportato: {bar}")
    okx_bar = CHART_BARS[bar]  # giornaliero e settimanale allineati a UTC come il resto
    if focus:
        await market.set_focus(inst)
        await market.set_chart_bar(inst, bar, okx_bar)
    # order flow (trade, footprint, big trade, liquidazioni, open interest): per X-Perp e future in USD dal perpetual
    # USDT della stessa moneta, che ha volumi e storico registrato; prezzi riportati in scala sul grafico
    src = market.of_source(inst)
    # open interest e liquidazioni da OKX non dipendono dalle candele: partono subito, in parallelo
    oi_task = asyncio.create_task(_oi_history(src))
    liq_task = asyncio.create_task(_fetch_liquidations(src))
    if not scanner.h4_fresh(inst):  # contesto 4h: se le candele 4h mancano arrivano dopo, senza rallentare il grafico
        keep(scanner.push_ctx(inst, fetch=True))
    cs = await rest.candles_range(inst, okx_bar, count)
    closed = [c for c in cs if c["confirm"]]
    rows = [[c["ts"], c["o"], c["h"], c["l"], c["c"], c["vol"]] for c in closed]
    ema = ema_series([r[4] for r in rows])
    vw = vwap_series(rows)
    marks = await _chart_marks(bar, spec, rows)
    forming = [c for c in cs if not c["confirm"]]
    start = closed[0]["ts"] if closed else now_ms() - 86_400_000
    # footprint storico per candela del grafico, fino a 30m (oltre le celle non si leggono)
    k = market.of_ratio(inst)
    if src != inst and k == 1.0:  # appena aperto: il rapporto dai prezzi REST, se i ticker non sono ancora arrivati
        try:
            ta, tb = await asyncio.gather(rest.ticker(inst), rest.ticker(src))
            r = float(ta["last"]) / float(tb["last"])
            k = r if 0.9 < r < 1.1 else 1.0
        except Exception as e:
            log.warning("rapporto prezzi %s/%s: %s", inst, src, e)
    # oltre i 30m le celle non si disegnano, ma delta, CVD, divergenze e profili usano gli stessi trade registrati:
    # prezzi in fasce più larghe per non mandare al browser migliaia di livelli per candela
    coarse = _fp_coarse(bar, src, closed[-1]["c"] / k if closed else 0)
    fp = await asyncio.to_thread(recorder.footprint, src, start, now_ms() + 1, BAR_MS[bar], coarse)
    heat = await asyncio.to_thread(recorder.heatmap, inst, max(start, now_ms() - 6 * 3_600_000), now_ms() + 1)
    tk = market.tickers.get(inst)
    big_thr = await _big_threshold(src)
    return {
        "inst": inst, "bar": bar, "candles": closed + forming, "ema": ema, "vwap": vw, "markers": marks,
        "instrument": spec, "ticker": tk, "footprint": scale_footprint(fp, k), "heatmap": heat,
        "of_source": src if src != inst else None, "of_ratio": k,
        "trades": scale_rows(await asyncio.to_thread(recorder.recent_trades, src, 400), k),
        "coverage": await asyncio.to_thread(recorder.coverage, src),
        "liquidations": scale_rows(await _liquidations(src, start, liq_task), k),
        "oi_history": await oi_task,
        "ctx4h": scanner.ctx_segments(inst),
        # posizioni seguite di questo strumento (anche chiuse) per i marcatori Entrato / Uscita
        "tracked": [t for t in scanner.tracked(include_closed=True)
                    if t["inst"] == inst and t["entry_ts"] >= start],
        "big_threshold": big_thr,
        "big_auto": bool(config["orderflow"].get("big_trade_auto", True)),
        # il grafico disegna solo i big trade sopra la soglia (quelli più piccoli erano MB di dati inutili), su ogni
        # timeframe; sui timeframe lunghi restano i BIG_HIST_MAX più grandi, così le bolle non coprono il grafico
        "big": scale_px(keep_largest(await asyncio.to_thread(recorder.big_trades, src, start, now_ms() + 1,
                                                             max(100.0, big_thr)), BIG_HIST_MAX), k),
    }


def _mark(m: dict, pid: str) -> dict:
    return {"ts": m["ts"], "side": m["side"], "price": m["price"], "confirmed": True, "profile": pid,
            "stop": m.get("stop"), "target": m.get("target")}


async def _chart_marks(bar: str, spec: dict, rows: list[list[float]]) -> list[dict]:
    """Segnali dei profili accesi sul timeframe del grafico, calcolati sulle candele chiuse date."""
    marks = []
    if bar == "3m" and scanner.enabled("ema_vwap_3m"):
        marks = [m for m in evaluate_series(rows) if m["confirmed"]]
    elif bar == "15m" and scanner.enabled("soldiers_15m"):
        marks = [_mark(m, "soldiers_15m") for m in soldiers_signals(rows, config["profiles"].get("soldiers_15m", {}))]
    elif bar == "1H" and scanner.enabled("trend_1h"):
        marks = [_mark(m, "trend_1h") for m in trend_signals(rows, config["profiles"].get("trend_1h", {}))]
    # Triple RSI sul giornaliero, se lo strumento è della categoria del profilo (crypto o azioni)
    if bar == "1D":
        cat = spec.get("category", "1")
        for pid, d in TRSI_PROFILES.items():
            if d["category"] == cat and scanner.enabled(pid):
                marks += [_mark(m, pid) for m in trsi_signals(pid, daily_rows(pid, rows))]
    # profili della libreria sullo stesso timeframe del grafico
    for pid, d in LIB_PROFILES.items():
        if d["bar"] == bar and scanner.enabled(pid):
            marks += [_mark(m, pid)
                      for m in await asyncio.to_thread(lib_signals, pid, rows, config["profiles"].get(pid, {}))]
    marks.sort(key=lambda m: m["ts"])
    return marks


def _fp_coarse(bar: str, src: str, fallback_px: float) -> float:
    """Fascia di prezzo del footprint sui timeframe oltre i 30m (0 = livelli pieni)."""
    if BAR_MS[bar] <= 1_800_000:
        return 0.0
    ref_px = float((market.tickers.get(src) or {}).get("last") or fallback_px or 0)
    if ref_px <= 0:
        return 0.0
    return fp_step(ref_px, float((market.spec(src) or {}).get("tickSz") or 0) or ref_px * 1e-6) * (
        10 if BAR_MS[bar] <= 4 * 3_600_000 else 50)


async def _big_threshold(src: str) -> float:
    if config["orderflow"].get("big_trade_auto", True):
        return await asyncio.to_thread(recorder.auto_big_threshold, src, market.vol24h.get(src), now_ms())
    return float(config["orderflow"]["big_trade_usd"])


# il replay usa le stesse funzioni del grafico in diretta: stessi segnali, stesse soglie
replay.marks_fn = _chart_marks
replay.coarse_fn = _fp_coarse
replay.threshold_fn = _big_threshold
replay.h4_key = scanner._h4_key

MORE_WARM = 300  # candele in più prima del blocco richiesto: servono agli indicatori dei profili per i segnali


@hub.command("chart_more")
async def cmd_chart_more(inst: str, bar: str, before: int, count: int = 600):
    """Candele più vecchie di `before` per lo stesso grafico (si chiede scorrendo a sinistra), con segnali, footprint,
    big trade, liquidazioni e posizioni seguite di quel tratto. `done` dice che lo storico di OKX finisce qui."""
    spec = market.spec(inst)
    if not spec:
        raise ValueError(f"Strumento non disponibile: {inst}")
    if bar not in CHART_BARS:
        raise ValueError(f"Timeframe non supportato: {bar}")
    count = max(1, min(int(count), 1500))
    cs = [c for c in await rest.candles_range(inst, CHART_BARS[bar], count + MORE_WARM, end=int(before))
          if c["confirm"] and c["ts"] < before]
    done = len(cs) < count + MORE_WARM
    chunk = cs if done else cs[-count:]
    if not chunk:
        return {"inst": inst, "bar": bar, "candles": [], "markers": [], "footprint": [], "big": [], "liquidations": [],
                "tracked": [], "done": True}
    start = chunk[0]["ts"]
    rows = [[c["ts"], c["o"], c["h"], c["l"], c["c"], c["vol"]] for c in cs]
    marks = [m for m in await _chart_marks(bar, spec, rows) if m["ts"] >= start]
    src = market.of_source(inst)
    k = market.of_ratio(inst)
    fp = await asyncio.to_thread(recorder.footprint, src, start, before, BAR_MS[bar],
                                 _fp_coarse(bar, src, chunk[-1]["c"] / k))
    big_thr = await _big_threshold(src)
    big = await asyncio.to_thread(recorder.big_trades, src, start, before, max(100.0, big_thr))
    liqs = [r for r in await asyncio.to_thread(recorder.liquidations, src, start) if r[0] < before]
    return {
        "inst": inst, "bar": bar, "candles": chunk, "markers": marks, "done": done,
        "footprint": scale_footprint(fp, k), "big": scale_px(keep_largest(big, BIG_HIST_MAX), k),
        "liquidations": scale_rows(liqs, k),
        "tracked": [t for t in scanner.tracked(include_closed=True)
                    if t["inst"] == inst and start <= t["entry_ts"] < before],
    }


@hub.command("bars")
async def cmd_bars(inst: str, bar: str, before: int, count: int = 300):
    """Candele chiuse prima di `before`, solo i numeri [ts, h, l, c, vol, o]: servono agli indicatori del grafico calcolati
    su un altro timeframe, anche a 1 minuto. `done` dice che lo storico di OKX finisce qui."""
    if not market.spec(inst):
        raise ValueError(f"Strumento non disponibile: {inst}")
    okx_bar = "1m" if bar == "1m" else CHART_BARS.get(bar)
    if not okx_bar:
        raise ValueError(f"Timeframe non supportato: {bar}")
    count = max(1, min(int(count), 1500))
    cs = await rest.candles_range(inst, okx_bar, count, end=int(before))
    return {"bars": [[c["ts"], c["h"], c["l"], c["c"], c["vol"], c["o"]] for c in cs if c["confirm"] and c["ts"] < before], "done": len(cs) < count}


async def _fetch_liquidations(inst: str) -> None:
    """Le ultime 100 liquidazioni da OKX (coprono anche i periodi a programma spento), salvate con le registrate."""
    try:
        ct = (market.spec(inst) or {}).get("ctVal", 1.0)
        fresh = await rest.liquidations(inst)
        await asyncio.to_thread(db.many, "INSERT OR IGNORE INTO liquidations(inst,ts,px,sz,pos_side) VALUES(?,?,?,?,?)",
                                [(inst, r[0], r[1], r[2] * ct, r[3]) for r in fresh])
    except Exception as e:
        log.warning("liquidazioni %s: %s", inst, e)


async def _liquidations(inst: str, start: int, fetch: asyncio.Task | None = None) -> list[list]:
    """Liquidazioni registrate + le ultime 100 da OKX."""
    await (fetch if fetch is not None else _fetch_liquidations(inst))
    return await asyncio.to_thread(recorder.liquidations, inst, start)


async def _oi_history(inst: str) -> list[list]:
    try:
        return await rest.open_interest_history(inst, "5m", 288)
    except Exception as e:
        log.warning("open interest %s: %s", inst, e)
        return []


@hub.command("info")
async def cmd_info(inst: str):
    f = market.funding.get(inst)
    if not f:
        try:
            d = await rest.funding_rate(inst)
            f = {"rate": float(d.get("fundingRate") or 0), "next": int(d.get("fundingTime") or 0)}
        except Exception:
            f = None
    oi = market.oi.get(market.of_source(inst))
    if not oi:
        try:
            d = await rest.open_interest(market.of_source(inst))
            oi = {"oi": float(d.get("oiCcy") or 0), "ts": int(d.get("ts") or 0)}
        except Exception:
            oi = None
    return {"funding": f, "oi": oi, "ticker": market.tickers.get(inst), "vol24h": market.vol24h.get(inst)}


@hub.command("news")
async def cmd_news(inst: str, force: bool = False):
    items = await news.for_currency(inst.split("-")[0], force)
    return {"items": items, "error": news.last_error if not items else None}


@hub.command("enter")
async def cmd_enter(inst: str, side: str, entry_px: float, entry_ts: int | None = None, signal_id: int | None = None,
                    paper_usd: float | None = None):
    if paper_usd:
        await fresh_ticker(inst)
    t = await scanner.enter(inst, side, float(entry_px), int(entry_ts or now_ms()), signal_id, paper_pos=bool(paper_usd))
    if paper_usd:
        tk = market.tickers.get(inst) or {"last": entry_px}
        qty = float(paper_usd) / tk["last"]
        # segnale con stop e target (Trend 1h): li porta anche sulla posizione paper; con lo stop mobile il
        # target può mancare e lo stop loss paper segue lo stop a ogni chiusura dell'ora (scanner.update_trails)
        sl = t.get("stop") if t.get("profile") in LEVEL_PROFILES else None
        tp = t.get("target") if t.get("profile") in LEVEL_PROFILES else None
        if sl is not None:
            d = 1 if side == "long" else -1
            if not (d * (tk["last"] - sl) > 0 and (tp is None or d * (tp - tk["last"]) > 0)):
                sl = tp = None  # il prezzo è già oltre uno dei livelli: niente ordini automatici, resta l'avviso
        try:
            paper.place("live", inst, "buy" if side == "long" else "sell", "market", qty, sl=sl, tp=tp,
                        signal_id=signal_id)
        except PaperError as e:
            db.x("UPDATE tracked SET paper_pos=0 WHERE id=?", (t["id"],))
            hub.push("tracked", scanner.tracked())
            raise ValueError(f"Posizione seguita, ma ordine paper rifiutato: {e}")
    return t


@hub.command("exit_tracked")
async def cmd_exit_tracked(id: int, px: float | None = None):
    rows = db.q("SELECT * FROM tracked WHERE id=?", (id,))
    if rows and rows[0].get("real_pos") and rows[0]["inst"] in okx_real.positions:
        # segue una posizione del conto reale: "Uscito" non chiude soldi veri, l'elenco si aggiorna da solo
        raise ValueError("È una posizione del conto reale: chiudila dal pannello Posizioni (Reale) o su OKX, "
                         "qui esce da sola")
    if rows and rows[0]["paper_pos"] and rows[0]["inst"] in paper.accounts["live"].positions:
        # collegata a una posizione paper: "Uscito" chiude il trade a mercato e il tracking si chiude da sé
        inst = rows[0]["inst"]
        tk = market.tickers.get(inst)
        _paper_call(lambda: paper.accounts["live"].close_position(
            inst, 1.0, tk["bid"] if tk else None, tk["ask"] if tk else None, "uscito"))
        paper.push("live")
        for _ in range(20):
            await asyncio.sleep(0.05)
            row = db.q("SELECT status, closed_px, entry_px, side FROM tracked WHERE id=?", (id,))[0]
            if row["status"] == "closed":
                break
        px_ = row["closed_px"] or row["entry_px"]
        return {"ok": True, "pnl_pct": (px_ / row["entry_px"] - 1) * (1 if row["side"] == "long" else -1), "paper": True}
    return await scanner.exit(id, px)


def _paper_call(fn):
    try:
        return fn()
    except PaperError as e:
        raise ValueError(str(e))


async def fresh_ticker(inst: str, max_age_ms: int = 5000):
    """Prezzo aggiornato prima di un'esecuzione paper: se la coppia non è in diretta il ticker in memoria può essere vecchio."""
    tk = market.tickers.get(inst)
    if tk and now_ms() - int(tk.get("ts") or 0) <= max_age_ms:
        return tk
    try:
        d = await rest.ticker(inst)
        last = float(d["last"])
        tk = {**(tk or {}), "last": last, "bid": float(d.get("bidPx") or last), "ask": float(d.get("askPx") or last),
              "ts": int(d.get("ts") or now_ms()), "open24h": float(d.get("sodUtc0") or 0)}
        market.tickers[inst] = tk
        paper.accounts["live"].marks[inst] = last
    except Exception as e:
        log.warning("ticker aggiornato %s: %s", inst, e)
    await market.need_ticker(inst, "paper", True)  # da qui in poi in diretta
    return tk


@hub.command("order")
async def cmd_order(account: str, inst: str, side: str, type: str, qty: float, px: float | None = None,
                    trigger: float | None = None, reduce_only: bool = False, sl: float | None = None,
                    tp: float | None = None, confirmed: bool = False):
    if okx.is_okx(account):
        return await okx.order(inst, side, type, qty, px, trigger, reduce_only, sl, tp, confirmed)
    if account == "replay":
        if replay.inst != inst:
            raise ValueError("Nel replay si opera solo sullo strumento in riproduzione")
        last = paper.accounts["replay"].marks.get(inst)
        return _paper_call(lambda: paper.place(account, inst, side, type, qty, px, trigger, reduce_only, sl, tp,
                                               bid=last, ask=last))
    await fresh_ticker(inst)
    return _paper_call(lambda: paper.place(account, inst, side, type, qty, px, trigger, reduce_only, sl, tp))


@hub.command("cancel")
async def cmd_cancel(account: str, order_id: int | str | None = None, inst: str | None = None):
    if okx.is_okx(account):
        return await okx.cancel(order_id, inst)
    n = paper.acc(account).cancel(order_id, inst)
    paper._dirty = True
    paper.push(account)
    return {"cancelled": n}


@hub.command("modify")
async def cmd_modify(account: str, order_id: int | str, px: float | None = None, trigger: float | None = None):
    if okx.is_okx(account):
        return await okx.modify(order_id, px, trigger)
    _paper_call(lambda: paper.acc(account).modify(order_id, px, trigger))
    paper._dirty = True
    paper.push(account)
    return {"ok": True}


@hub.command("sltp")
async def cmd_sltp(account: str, inst: str, sl: float | None = None, tp: float | None = None,
                   clear_sl: bool = False, clear_tp: bool = False):
    if okx.is_okx(account):
        return await okx.sltp(inst, sl, tp, clear_sl, clear_tp)
    _paper_call(lambda: paper.acc(account).set_sltp(inst, sl, tp, clear_sl, clear_tp))
    paper._dirty = True
    paper.push(account)
    return {"ok": True}


@hub.command("position_action")
async def cmd_position_action(account: str, inst: str, action: str, pos_id: str = ""):
    if okx.is_okx(account):
        return await okx.position_action(inst, action, pos_id)
    acc = paper.acc(account)
    tk = (await fresh_ticker(inst)) if account == "live" else None
    bid = tk["bid"] if tk else acc.marks.get(inst)
    ask = tk["ask"] if tk else acc.marks.get(inst)
    if action == "breakeven":
        _paper_call(lambda: acc.breakeven(inst))
    elif action == "half":
        _paper_call(lambda: acc.close_position(inst, 0.5, bid, ask, "chiusura metà"))
    elif action == "close":
        _paper_call(lambda: acc.close_position(inst, 1.0, bid, ask, "chiusura manuale"))
    elif action == "cancel_orders":
        acc.cancel(inst=inst)
    else:
        raise ValueError("Azione sconosciuta")
    paper._dirty = True
    paper.push(account)
    return {"ok": True}


@hub.command("paper_reset")
async def cmd_paper_reset(account: str):
    paper.reset(account)
    return paper.accounts[account].snapshot()


@hub.command("journal")
async def cmd_journal(account: str = "live"):
    if account == "okx_real":
        await okx.sync_journal()
    await scanner.fill_ctx()  # contesto 4h delle operazioni chiuse da poco
    keep(scanner.fill_ctx(fetch=True))  # strumenti che lo scanner non segue: candele da OKX, poi il diario si ricarica
    if account == "tracked":
        rows = db.q("SELECT * FROM journal WHERE account='tracked' ORDER BY close_ts DESC LIMIT 1000")
        return {"trades": rows, "stats": None}
    if account == "okx_real":  # diario del conto reale, separato dal paper
        return real_journal.journal()
    return paper.journal(account)


@hub.command("account_metrics")
async def cmd_account_metrics(account: str = "live"):
    if account == "okx_real":  # metriche del conto reale, solo dalle sue operazioni
        await okx.sync_journal()
        return await asyncio.to_thread(real_journal.metrics, okx_real)
    if account not in ("live", "replay"):
        raise ValueError("Conto sconosciuto")
    return await asyncio.to_thread(paper.metrics, account)


@hub.command("settings")
async def cmd_settings(patch: dict):
    patch = dict(patch)
    if "paper" in patch:
        p = patch["paper"]
        if "leverage" in p:
            p["leverage"] = max(1, min(10, int(p["leverage"])))
        if "margin_mode" in p and p["margin_mode"] not in ("isolated", "cross"):
            raise ValueError("Modalità margine non valida")
    if "chart" in patch:
        patch["chart"] = clean_chart(patch["chart"])
    if "okx" in patch:
        patch["okx"] = clean_okx(patch["okx"])
    if "profiles" in patch:
        patch["profiles"] = clean_profiles(patch["profiles"])
    if "filters" in patch:
        patch["filters"] = clean_filters(patch["filters"])
    config.update(patch)
    if "profiles" in patch or "filters" in patch:  # profilo acceso/spento o filtro cambiato: i segnali attivi cambiano subito
        hub.push("active", scanner.signals(active_only=True))
    for a in paper.accounts.values():
        a.settings = config["paper"]
    hub.push("settings", config.public())
    return config.public()


@hub.command("replay_start")
async def cmd_replay_start(inst: str, start_ts: int, speed: float = 1.0, bar: str = "3m", reset: bool = False):
    if not market.spec(inst):
        raise ValueError(f"Strumento non disponibile: {inst}")
    return await replay.start(inst, start_ts, speed, bar, reset)


@hub.command("replay_chart")
async def cmd_replay_chart():
    return await replay.chart()


@hub.command("replay_control")
async def cmd_replay_control(action: str, value: float | str | bool | None = None):
    return await replay.control(action, value)


@hub.command("replay_stop")
async def cmd_replay_stop():
    return await replay.stop()


# ---------------------------------------------------------------- frontend
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    async def spa(path: str):
        f = FRONTEND_DIST / path
        if path and f.is_file():
            return FileResponse(f)
        # mai in cache: dopo ogni aggiornamento il browser deve prendere la pagina che punta ai file nuovi
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})


def _port_in_use() -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", PORT))
            return False
        except OSError:
            return True


def main():
    open_browser = "--no-browser" not in sys.argv
    if _port_in_use():
        # già acceso: non ne avvio un secondo, apro solo la dashboard
        log.info("il programma è già acceso su http://localhost:%d", PORT)
        if open_browser:
            webbrowser.open(f"http://localhost:{PORT}")
        sys.exit(0)
    if open_browser:
        import threading
        threading.Timer(2.0, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    log.info("avvio su http://localhost:%d (registro in %s)", PORT, LOG_DIR / "scanner.log")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
    sys.exit(3)  # uvicorn è uscito da solo: codice di errore, il lanciatore lo riavvia


if __name__ == "__main__":
    main()
