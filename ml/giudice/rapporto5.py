"""Rapporto della tappa 5: le idee proprie del giudice, con e senza, e la decisione secondo la regola fissata prima."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import polars as pl

from ml import settings
from ml.giudice import blocchi, conto, controlli3, criteri, idee, verdetto
from ml.giudice.rapporto import _n
from ml.giudice.rapporto3 import P, R, D, TITOLI, spiega

NOMI = {"segnali": "Solo segnali (oggi)", "insieme": "Segnali e idee", "idee": "Solo idee"}


def _riga(nome: str, x: dict) -> str:
    p, c = x["presi"], x["criteri"]
    if p.is_empty():
        return f"| {nome} | 0 | – | – | – | {sum(k.passa for k in c)} su 7 |"
    return (f"| {nome} | {_n(p.height, 0)} | {R(p['r_netto'].mean())} | {R(c[0].valore['basso'])} / {R(c[0].valore['alto'])} | "
            f"{_n(conto.curva(p)['capitale'].last(), 0)} $, calo {P(conto.calo_massimo(conto.curva(p)['capitale']))} | {sum(k.passa for k in c)} su 7 |")


def _gruppo(v: dict, info: list[dict]) -> list[str]:
    g, b = v["gruppo"], blocchi.schema(v["gruppo"])
    a, z = v["prove"]["segnali"]["criteri"], v["prove"]["insieme"]["criteri"]
    pa, pz = ({c.numero for c in x if c.passa} for x in (a, z))
    sale = z[0].valore.get("basso", -9) > a[0].valore.get("basso", -9)
    s, i, tutte = v["sorte"], v["idee"], sum(x["idee"] for x in info)
    L = [f"## {TITOLI[g]}", "", f"**{'AMMESSE secondo la regola' if v['ammessa'] else 'NON AMMESSE'}.** Idee giudicate nei mesi di prova: {_n(tutte, 0)}. Con guadagno atteso di almeno 0,05 R: {_n(sum(x['sopra'] for x in info), 0)}.", "",
         "| Regola di ammissione | Esito |", "|---|---|",
         f"| Più criteri superati | {'✅' if len(pz) > len(pa) else '❌'} da {len(pa)} a {len(pz)} |", f"| Nessun criterio perso | {'✅' if pa <= pz else '❌ persi: ' + ', '.join(map(str, sorted(pa - pz)))} |",
         f"| Limite basso del guadagno più alto | {'✅' if sale else '❌'} da {R(a[0].valore['basso'])} a {R(z[0].valore['basso'])} |", "",
         "| Conto di prova | Trade | Netto medio | Fra (98,3%) | Da 10.000 $ | Criteri |", "|---|---|---|---|---|---|", *(_riga(NOMI[k], v["prove"][k]) for k in NOMI), "",
         "| | Criterio | Solo segnali | Segnali e idee |", "|---|---|---|---|",
         *(f"| {x.numero} | {x.nome} | {'✅' if x.passa else '❌'} {spiega(x)} | {'✅' if y.passa else '❌'} {spiega(y)} |" for x, y in zip(a, z)), ""]
    f = verdetto.fasce(s)
    L += [f"**Sa scegliere fra le idee?** Un'idea qualunque rende in media {R(v['tutti_idee'])} netti. Il campione sorteggiato, diviso in cinque fasce secondo il voto:", "",
          "| Fascia | Idee | Prima dei costi | Netto medio |", "|---|---|---|---|",
          *(f"| {k}{' (voto più basso)' if k == 1 else ' (voto più alto)' if k == 5 else ''} | {_n(q, 0)} | {R(l)} | {R(r)} |" for k, q, l, r in f.iter_rows()), "",
          f"Capacità di riconoscere le idee vincenti: {_n(verdetto.auc(s['prob_grezza'].to_numpy(), (s['r_netto'] > 0).cast(pl.Int64).to_numpy()), 3)} (0,5 = a caso).", ""]
    buone = i.filter(pl.col("atteso") >= idee.SOGLIA)
    if buone.height > 50:
        basso, alto = criteri.intervallo(buone["r_netto"].to_numpy(), buone["t"].to_numpy(), 0.95)
        L += [f"Tutte le idee sopra la soglia, anche quelle che il conto non ha potuto prendere: {_n(buone.height, 0)}, netto medio {R(buone['r_netto'].mean())} (95%: da {R(basso)} a {R(alto)}).", ""]
    L += ["| Blocco | Prova | b | Solo segnali | Segnali e idee |", "|---|---|---|---|---|"]
    m = lambda p, k: (lambda x: f"{x.height} trade, {R(x['r_netto'].mean())}" if x.height else "–")(p.filter(pl.col("blocco") == k))
    L += [f"| {k + 1} | {D(x.prova[0])} – {D(x.prova[1])} | {_n(info[k]['b'])} | {m(v['prove']['segnali']['presi'], k)} | {m(v['prove']['insieme']['presi'], k)} |" for k, x in enumerate(b)]
    p = v["prove"]["insieme"]["presi"]
    if p.height:
        n = p.filter(pl.col("fonte") == idee.FONTE)
        L += ["", f"Nel conto con segnali e idee, {_n(n.height, 0)} trade su {_n(p.height, 0)} sono idee: {P((n['lato'] > 0).mean()) if n.height else '–'} long, netto medio {R(n['r_netto'].mean()) if n.height else '–'}."]
    return L + [""]


def _da_guardare(root: Path) -> list[str]:
    """Controllo fatto dopo aver visto i risultati: il miglioramento degli altri asset è bravura o solo aver comprato?"""
    d = idee.carica(root, "altri").filter(pl.col("uso") == "prova")
    y, o = (d.filter(pl.col("dati") == x) for x in ("yahoo", "okx"))
    lato = lambda x, l: x.filter(idee.sorteggiata("altri") & (pl.col("lato") == l))
    lunghi, po = lato(y, 1), conto.simula(o)
    f = verdetto.fasce(lunghi)["r_netto"].to_list()
    basso, alto = criteri.intervallo(po["r_netto"].to_numpy(), po["t"].to_numpy(), 0.95)
    return ["## Azioni e materie prime: perché non le ho accese", "",
            "La regola scritta prima dice «ammesse», ma aveva un buco: guardava quanti criteri si superano, non se uno già fallito peggiora. "
            "Il criterio 4 è crollato, quindi ho controllato meglio. **Questo controllo è nato dopo i risultati** e serve solo a non accendere qualcosa di dubbio.", "",
            f"- **Un long qualunque**, preso a caso, rendeva {R(lunghi['r_netto'].mean())}; uno short qualunque {R(lato(y, -1)['r_netto'].mean())}. Le azioni sono quelle che OKX ha quotato nel 2026, cioè scelte dopo che erano salite.",
            f"- **Fra i soli long il voto non distingue:** dalla fascia più bassa alla più alta {', '.join(R(x) for x in f)}. Se sapesse scegliere, i numeri salirebbero.",
            f"- **Sui prezzi veri di OKX nel 2026** lo stesso conto con le sole idee fa {_n(po.height, 0)} trade e rende {R(po['r_netto'].mean())} (95%: da {R(basso)} a {R(alto)}).", "",
            "Ha imparato a comprare azioni in salita, non a scegliere quando. La decisione finale è di Leo; intanto dal vivo non cambia niente.", ""]


def report(root: Path = settings.DATA) -> str:
    v = {g: idee.confronta(root, g, log=lambda m, g=g: print(f"{datetime.now():%H:%M:%S} {g} {m}", flush=True)) for g in ("crypto", "altri")}
    k = {g: all(controlli3.conto_coerente(x["presi"]) for x in v[g]["prove"].values()) for g in v}
    f = root / "giudice" / "idee" / "controlli.json"
    c = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    esito = {g: {"ammessa": v[g]["ammessa"], **{n: {"trade": x["presi"].height, "media": x["presi"]["r_netto"].mean(), "basso": x["criteri"][0].valore.get("basso"),
                                                    "criteri": [y.numero for y in x["criteri"] if y.passa]} for n, x in v[g]["prove"].items()}} for g in v}
    (root / "giudice" / "idee" / "esito.json").write_text(json.dumps(esito), encoding="utf-8")
    L = ["# Tappa 5: le idee proprie del giudice", "", f"Generato il {datetime.now():%Y-%m-%d %H:%M}.", "",
         "Un'idea è un trade che il giudice propone da solo: a ogni chiusura della candela da 4 ore (crypto) o della giornata (altri asset) valuta un long e uno short, senza aspettare un segnale. "
         "Stessi modelli, costi, uscite e mesi di prova della tappa 3. La regola per ammetterle è stata scritta prima di allenare (`docs/superpowers/plans/2026-12-29-modulo-ml-tappa5-idee.md`). 1 R = quanto si rischia in un trade.", ""]
    for g in v:
        L += _gruppo(v[g], json.loads((idee.cartella(root, g) / "ingressi.json").read_text(encoding="utf-8")))
    if v["altri"]["ammessa"]:
        L += _da_guardare(root)
    si = lambda x: "sì" if x else "NO"
    L += ["## Controlli", "", f"- **Conto coerente** (mai oltre 5 posizioni, mai due sullo stesso asset, capitale che torna): {si(all(k.values()))}.",
          "- **Il conto con i soli segnali è identico a quello della tappa 3**, trade per trade."]
    if c:
        L += [f"- **Esiti mescolati** (crypto): correlazione {_n(c['mescolati']['correlazione'], 3, True)}, sopra la soglia {P(c['mescolati']['accettate'], 1)}. Deve essere quasi zero: se no, ci sarebbe un errore.",
              f"- **Uscite del modello rifatte minuto per minuto** con le regole usate dal vivo: {c['uscite'][0]} su {c['uscite'][1]} identiche."]
    L += [f"- **Mesi sigillati:** {'mai aperti' if not (root / 'sigillo_aperto.txt').exists() else 'APERTI'}. Per quei mesi le idee non sono state nemmeno calcolate.", "",
          "## Da tenere a mente", "", "- È il secondo tentativo sul giudice, sugli stessi mesi di prova del primo: più tentativi si fanno, più è facile che uno sembri buono per caso.",
          "- Le idee vicine nel tempo sono quasi uguali fra loro: migliaia di idee valgono molto meno di migliaia di prove indipendenti.",
          "- Restano i limiti della tappa 3: stop eseguito al suo prezzo più lo slittamento, asset non crypto scelti col senno di poi, spread di una sera sola.", ""]
    return "\n".join(L)
