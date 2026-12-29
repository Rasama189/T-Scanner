"""Ciò che la scheda vede: un oggetto solo con conti, trade, occasioni, criteri e salute. Più il server locale e l'avvio.

Il server risponde solo a questo PC (127.0.0.1): lo scanner fa da ponte verso il browser.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import polars as pl

from ml import settings
from ml.dati import bulk
from ml.giudice.conto import CAPITALE
from ml.vivo.conti import POSTI
from ml.vivo.motore import DAY, H1, M1, M15, Motore

CHIUSI, TENTATIVI = 40, 2  # tentativi sul giudice: segnali (tappa 3), idee proprie (tappa 5)
PROSSIMO = ("Il riallenamento non è ancora acceso. Ogni mese potrà studiare anche le occasioni nuove, e la versione nuova prenderà il posto della vecchia solo se fa "
            "meglio su mesi che nessuna delle due ha visto: per il primo confronto onesto servono almeno 3 mesi di dati nuovi.")
log = logging.getLogger("ml.api")


def candele(prima: list, percorso: pl.DataFrame, t0: int, fine: int, vivo: bool) -> list[list[float]]:
    """Candele da 15 minuti, o da un'ora per i trade lunghi, da un po' prima dell'ingresso a un po' dopo l'uscita."""
    durata = fine - t0
    passo = H1 if durata > 30 * H1 else M15
    d = pl.concat([pl.DataFrame(prima or [], schema=percorso.schema, orient="row"), percorso]).sort("ts")
    d = d.group_by(pl.col("ts") // passo * passo, maintain_order=True).agg(pl.col("o").first(), pl.col("h").max(), pl.col("l").min(), pl.col("c").last())
    dopo = fine if vivo else fine + max(8 * passo, durata // 8)
    return [list(r) for r in d.filter((pl.col("ts") >= t0 - max(16 * passo, durata // 5)) & (pl.col("ts") <= dopo)).rows()]


class Scheda:
    def __init__(self, m: Motore, consulente=None, scanner_db: Path = settings.ROOT / "data" / "scanner.db"):
        self.m, self.consulente, self.scanner_db = m, consulente, scanner_db
        self.storico = json.loads((m.root / "vivo" / "storico.json").read_text(encoding="utf-8"))
        self._fatti: dict[int, dict] = {}  # trade finiti del tutto: non cambiano più
        self._spazio = (0, 0.0)
        self._pronta: tuple[float, bytes] | None = None

    # -------------------------------------------------------------- pezzi
    def _trade(self, r: dict) -> dict:
        if r["id"] in self._fatti:
            return self._fatti[r["id"]]
        m, st, x = self.m, r["stato"], self.m.xp.get(r["asset"])
        p, t = m.archivio.percorso(r["id"]), st["controllo"]
        fine = r["uscita_ts"] or m.ora()
        rischio, primo = t["rischio"], m.archivio.righe("SELECT spinta FROM occasioni WHERE id=?", r["occasione"])
        prezzo = (x["bid"] + x["ask"]) / 2 if x else float(p["c"][-1]) if p.height else r["ingresso"]
        out = {"id": r["id"], "conto": r["conto"], "asset": r["asset"], "lato": r["lato"], "fonte": r["fonte"].split(":")[-1], "rif": r["rif"], "t0": r["t0"], "ingresso": r["ingresso"],
               "stop": r["ingresso"] - r["lato"] * rischio, "target0": r["ingresso"] + r["lato"] * primo[0]["spinta"] * rischio if st["usa_modello"] and primo else None,
               "rischio": r["rischio"], "valore": r["valore"], "atteso": r["atteso"], "prob": r["prob"], "motivi": r["motivi"],
               "decisioni": [{"t": d["t"], "residuo": d["residuo"], "target": r["ingresso"] + r["lato"] * d["target"] * rischio}
                             for d in m.archivio.righe("SELECT t, residuo, target FROM decisioni WHERE trade=? ORDER BY t", r["id"])],
               "candele": candele(r["prima"], p, r["t0"], fine, r["uscita_ts"] is None),
               "ora_r": r["r_netto"] if r["uscita_ts"] else r["lato"] * (prezzo - r["ingresso"]) / rischio,
               "uscita": {"t": r["uscita_ts"], "prezzo": r["uscita"], "motivo": r["motivo"], "r": r["r_netto"], "costi": r["r_costi"], "funding": r["r_funding"]} if r["uscita_ts"] else None,
               "controllo": {"t": r["c_ts"], "motivo": r["c_motivo"], "r": r["c_r"]} if r["c_ts"] else None, "ricostruito": bool(r["ricostruito"]), "usa_modello": st["usa_modello"]}
        if not out["uscita"] and not (out["candele"] and out["candele"][-1][0] >= r["t0"] // M15 * M15):
            out["candele"].append([r["t0"], r["ingresso"], *(f(r["ingresso"], prezzo) for f in (max, min)), prezzo])  # appena aperto
        if r["uscita_ts"] and r["c_ts"]:
            self._fatti[r["id"]] = out
        return out

    def _conto(self, nome: str) -> dict:
        r = self.m.archivio.righe("SELECT uscita_ts, r_netto * rischio AS usd FROM trade WHERE conto=? AND uscita_ts IS NOT NULL ORDER BY uscita_ts", nome)
        c, curva = CAPITALE, [[self.m.archivio.leggi("inizio"), CAPITALE]]
        for x in r:
            c += x["usd"]
            curva.append([x["uscita_ts"], round(c, 2)])
        return {"capitale": c, "iniziale": CAPITALE, "chiusi": len(r), "vinti": sum(x["usd"] > 0 for x in r), "curva": curva}

    def _occasioni(self) -> list[dict]:
        q = """SELECT o.t, o.asset, o.lato, o.fonte, o.atteso, o.prob, o.conto, o.motivo, t.id FROM occasioni o LEFT JOIN trade t ON t.occasione = o.id
               WHERE o.t > ? ORDER BY o.t DESC, o.atteso DESC"""
        return [r | {"fonte": r["fonte"].split(":")[-1]} for r in self.m.archivio.righe(q, self.m.ora() - DAY)]

    def _salute(self) -> list[dict]:
        m, adesso = self.m, self.m.ora()
        fino = m.pronto["crypto"]
        eta = (adesso - fino) // M1
        n = len(m.mercato.rango)
        if adesso - self._spazio[0] > H1:
            self._spazio = (adesso, bulk.used_bytes(m.root) / 1e9)
        v = [("Sto leggendo le candele per la prima volta: ci vuole qualche minuto" if not fino else f"Candele lette {'adesso' if eta < 1 else f'{eta} min fa'}", 0 <= eta <= 40),
             (f"{n} crypto e {len(m.mercato.classi)} fra azioni, indici e materie prime", n > 0)]
        v += [(f"Da riprovare: {k} ({g})", False) for k, g in list(m.guasti.items())[:3]]
        massimo = settings.load()["dati"]["max_gb"]
        v += [(f"Archivio {self._spazio[1]:.1f} GB su {massimo}".replace(".", ","), self._spazio[1] < massimo), (m.versioni["crypto"].info["nome"], True)]
        return [{"testo": t, "ok": bool(ok)} for t, ok in v]

    def _versioni(self) -> list[dict]:
        a, b = (self.m.versioni[g].info for g in ("crypto", "altri"))
        return [{"nome": a["nome"], "nata": a["nata"], "esempi": a["esempi"] + b["esempi"], "dal": a["dal"], "al": a["al"], "in_uso": True, "note": self.storico["note"]}]

    def dati(self) -> dict:
        m = self.m
        with m.blocco:
            aperti = m.archivio.righe("SELECT * FROM trade WHERE uscita_ts IS NULL ORDER BY t0 DESC")
            chiusi = [r for c in ("principale", "esplorazione") for r in m.archivio.righe("SELECT * FROM trade WHERE conto=? AND uscita_ts IS NOT NULL ORDER BY uscita_ts DESC LIMIT ?", c, CHIUSI)]
            sospeso = m.sospeso()
            pareri = m.archivio.righe("SELECT t, asset, lato, atteso, prob, esito_r AS r FROM pareri ORDER BY t DESC LIMIT 400")
            return {"ora": m.ora(), "inizio": m.archivio.leggi("inizio"), "stato": "SOSPESO" if sospeso else "NON SUPERATO", "perche_sospeso": sospeso, "posti": POSTI,
                    "conti": {c: self._conto(c) for c in ("principale", "esplorazione")}, "trade": [self._trade(r) for r in aperti + chiusi], "occasioni": self._occasioni(),
                    "storico": {"curva": self.storico["curva"]}, "casuali_vivo": m.casuali, "criteri": self.storico["criteri"], "tentativi": TENTATIVI,
                    "tuoi": {"esempio": False, "voci": pareri}, "versioni": self._versioni(), "prossimo": PROSSIMO, "calibrazione": self.storico["calibrazione"],
                    "importanza": self.storico["importanza"], "salute": {"voci": self._salute()}}

    def json(self) -> bytes:
        if not self._pronta or time.monotonic() - self._pronta[0] > 3:
            self._pronta = (time.monotonic(), json.dumps(self.dati(), ensure_ascii=False, separators=(",", ":")).encode())
        return self._pronta[1]

    # -------------------------------------------------------------- pareri
    def analizza(self, inst: str, lato: int, prezzo: float, sl: float | None, tp: float | None, rischio: float = 0.0, spread_pct: float | None = None) -> dict:
        if not self.m.pronto["crypto"]:
            raise ValueError("Il modulo si sta avviando: riprova fra qualche minuto.")
        x = self.m.xp.get(inst.split("-")[0])
        s = spread_pct if spread_pct is not None and 0 <= spread_pct < 5 else x["spread_pct"] if x else 0.1
        with self.m.blocco:
            return self.consulente.chiedi(self.m.mercato, self.m.ora(), inst, 1 if lato > 0 else -1, float(prezzo), sl and float(sl), tp and float(tp), float(rischio or 0), s)

    def posizione(self, conto: str, inst: str, lato: int, t: int, ingresso: float, sl: float | None = None, tp: float | None = None) -> dict:
        """Parere su una posizione appena aperta da Leo, scritto una volta sola e prima di sapere come va a finire."""
        if not 0 <= self.m.ora() - t + M1 <= 16 * M1:
            return {"scritto": False}
        lato, base = 1 if lato > 0 else -1, inst.split("-")[0]
        if not sl or lato * (ingresso - sl) <= 0:  # senza stop si usa quello del modulo
            with self.m.blocco:
                b, _ = self.consulente._barre(self.m.mercato, f"{base}-USDT-SWAP", self.m.ora())
            from ml.giudice.variabili import atr
            sl = ingresso * (1 - lato * 2 * float(atr(b["1h"])[-1] / b["1h"]["c"][-1]))
        tp = tp if tp and lato * (tp - ingresso) > 0 else None
        r = self.analizza(inst, lato, ingresso, sl, tp)
        i = self.m.archivio.parere(conto=conto, inst=inst, asset=base, lato=lato, t=t, ingresso=ingresso, sl=sl, tp=tp, rischio_px=abs(ingresso - sl), atteso=r["netto"], prob=r["prob"])
        return {"scritto": i is not None}

    def esiti_pareri(self) -> None:
        """Com'è finita, dal diario dello scanner (sola lettura)."""
        aperti = self.m.archivio.righe("SELECT * FROM pareri WHERE chiuso IS NULL")
        if not aperti or not self.scanner_db.exists():
            return
        c = sqlite3.connect(f"{self.scanner_db.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            for p in aperti:
                r = c.execute("SELECT pnl, qty, close_ts FROM journal WHERE account=? AND inst=? AND ABS(open_ts-?)<5000 AND side=? ORDER BY id LIMIT 1",
                              (p["conto"], p["inst"], p["t"], "long" if p["lato"] > 0 else "short")).fetchone()
                if r and r[1]:
                    self.m.archivio.esito_parere(p["id"], r[0] / (r[1] * p["rischio_px"]), r[2])
        finally:
            c.close()


# ------------------------------------------------------------------ server
def server(s: Scheda, porta: int) -> ThreadingHTTPServer:
    class Risponde(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a) -> None:
            pass

        def manda(self, codice: int, corpo: bytes) -> None:
            self.send_response(codice)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def fai(self, f) -> None:
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost") or self.headers.get("Origin"):
                return self.manda(403, b"{}")  # solo programmi di questo PC, mai pagine web
            try:
                x = f()
                self.manda(200, x if isinstance(x, bytes) else json.dumps(x, ensure_ascii=False).encode())
            except (ValueError, TypeError) as e:
                self.manda(400, json.dumps({"errore": str(e)}, ensure_ascii=False).encode())
            except Exception as e:
                log.exception("richiesta %s", self.path)
                self.manda(500, json.dumps({"errore": f"Il modulo ML ha avuto un problema: {type(e).__name__}"}, ensure_ascii=False).encode())

        def do_GET(self) -> None:
            if self.path == "/salute":
                return self.fai(lambda: {"ok": True, "pid": os.getpid()})
            self.fai(s.json) if self.path == "/stato" else self.manda(404, b"{}")

        def do_POST(self) -> None:
            corpo = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 20_000))
            f = {"/analizza": s.analizza, "/posizione": s.posizione}.get(self.path)
            self.fai(lambda: f(**json.loads(corpo))) if f else self.manda(404, b"{}")

    class Server(ThreadingHTTPServer):
        daemon_threads, allow_reuse_address = True, False  # su Windows il riuso permetterebbe due moduli insieme

    return Server(("127.0.0.1", porta), Risponde)


def _vivo(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not h:
        return False
    vivo = k.WaitForSingleObject(h, 0) == 0x102
    k.CloseHandle(h)
    return vivo


def avvia(padre: int = 0) -> int:
    """Il modulo intero: server, ciclo, e spegnimento insieme allo scanner."""
    from ml.vivo.parere import Consulente
    try:
        m = Motore()
        s = Scheda(m, Consulente.leggi())
    except FileNotFoundError as e:
        log.error("modulo non pronto: %s", e)
        return 4
    try:
        http = server(s, settings.load()["api_port"])
    except OSError:
        log.error("un altro modulo ML è già acceso")
        return 3
    threading.Thread(target=http.serve_forever, daemon=True).start()
    log.info("modulo ML acceso (pid %d)", os.getpid())
    ultimo_esito = 0.0
    while not padre or _vivo(padre):
        try:
            m.giro()
            if time.monotonic() - ultimo_esito > 120:
                ultimo_esito = time.monotonic()
                s.esiti_pareri()
        except Exception:
            log.exception("giro del modulo")
            time.sleep(10)
        time.sleep(1)
    log.info("lo scanner si è spento: mi spengo anch'io")
    with m.blocco:
        m.mercato.salva()
    m.archivio.chiudi()
    return 0
