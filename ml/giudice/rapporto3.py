"""Rapporto della tappa 3 in italiano semplice, scritto in ml/docs/TAPPA3_GIUDICE.md. Solo periodo visibile."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

from ml import settings
from ml.giudice import blocchi, conto, criteri, orizzonti, variabili as V, verdetto
from ml.giudice.prova import cartella
from ml.giudice.rapporto import NOMI, _n

TITOLI = {"crypto": "Crypto", "altri": "Azioni, ETF, indici e materie prime (prezzi Yahoo)"}
P = lambda v, dec=0: f"{_n(v * 100, dec)}%"
R = lambda v: f"{_n(v, 3, True)} R"
D = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%d/%m/%Y")


def spiega(c: criteri.Criterio) -> str:
    """Cosa è successo, in parole, per ogni criterio."""
    v = c.valore
    if "trade" in v and v["trade"] == 0:
        return "nessun trade preso"
    return {1: lambda: f"media {R(v['media'])}, intervallo da {R(v['basso'])} a {R(v['alto'])}",
            2: lambda: f"positivo nel {P(v['quota'])} dei blocchi", 3: lambda: f"media {R(v['media'])}",
            4: lambda: f"meglio del {P(v['battuti'])} delle simulazioni (in media {R(v['media_casuali'])})",
            5: lambda: f"{R(v['media'])} contro {R(v['tutti'])} di tutti i segnali e {R(v['senza_giudice'])} dello stesso conto senza giudice",
            6: lambda: f"dichiarava {P(v['dichiarata'], 1)}, è successo {P(v['reale'], 1)}",
            7: lambda: f"{_n(v['trade'], 0)} trade; asset migliore {'–' if v['quota_asset'] == float('inf') else P(v['quota_asset'])} del profitto; senza i 5 migliori {_n(v['senza_migliori'], 1, True)} R in tutto"}[c.numero]()


def _liquidi(presi: pl.DataFrame, tutti: pl.DataFrame) -> str:
    a, z = criteri.intervallo(presi["r_netto"].to_numpy(), presi["t"].to_numpy(), criteri.FIDUCIA)
    return (f", netto medio {R(presi['r_netto'].mean())} (da {R(a)} a {R(z)}); tutti i segnali su quegli asset {R(tutti['r_netto'].mean())}. "
            "Numero da non prendere per buono: sono gli asset più scambiati **oggi**, cioè anche quelli andati bene in passato.")


def _gruppo(v: dict, info: list[dict], info_uscita: list[dict]) -> list[str]:
    d, p, u, g = v["prova"], v["presi"], v["uscite"], v["gruppo"]
    b = blocchi.schema(g)
    n = sum(c.passa for c in v["criteri"])
    L = [f"## {TITOLI[g]}", "", f"**{'SUPERATO' if v['superato'] else 'NON SUPERATO'}: {n} criteri su 7.** Prova dal {D(b[0].prova[0])} al {D(b[-1].prova[1])}, "
         f"{len(b)} blocchi. Occasioni giudicate: {_n(d.height, 0)}. Con guadagno atteso di almeno 0,05 R: {_n(v['accettate'].height, 0)}. Trade presi dal conto: {_n(p.height, 0)}.", "",
         "| | Criterio | Esito | Com'è andata |", "|---|---|---|---|"]
    L += [f"| {c.numero} | {c.nome} | {'✅ sì' if c.passa else '❌ no'} | {spiega(c)} |" for c in v["criteri"]]
    if p.height:
        L += ["", f"Il conto da 10.000 $ con rischio 1% finisce a **{_n(conto.curva(p)['capitale'].last(), 0)} $**, calo massimo {P(conto.calo_massimo(conto.curva(p)['capitale']))}. "
              f"Lo stesso conto senza giudice, che prende i segnali come arrivano: {_n(v['capitale_libero'], 0)} $.", ""]
    L += ["", "**Sa scegliere?** Le occasioni di ogni blocco divise in cinque fasce secondo il voto del giudice, con quello che hanno reso davvero:", "",
          "| Fascia | Occasioni | Prima dei costi | Netto medio |", "|---|---|---|---|"]
    L += [f"| {f}{' (voto più basso)' if f == 1 else ' (voto più alto)' if f == 5 else ''} | {_n(k, 0)} | {R(l)} | {R(r)} |" for f, k, l, r in v["fasce"].iter_rows()]
    L += ["", f"Capacità di riconoscere i trade vincenti: {_n(v['auc'], 3)} (0,5 = tirare a caso, 1 = perfetto).", "",
          "**Blocco per blocco.** `b` dice quanto il modello si fida di ciò che ha imparato, misurato prima della prova: 0 = per niente, 1 = del tutto.", "",
          "| Blocco | Prova | b | Trade presi | Netto medio presi | Tutti i segnali |", "|---|---|---|---|---|---|"]
    for k, x in enumerate(b):
        mio = p.filter(pl.col("blocco") == k)
        L.append(f"| {k + 1} | {D(x.prova[0])} – {D(x.prova[1])} | {_n(info[k]['b'])} | {mio.height} | {R(mio['r_netto'].mean()) if mio.height else '–'} | {R(d.filter(pl.col('blocco') == k)['r_netto'].mean())} |")
    if p.height:
        L += ["", "**Da dove vengono i trade presi:**", "", "| Segnale | Trade | In utile | Netto medio |", "|---|---|---|---|"]
        for (f,), x in sorted(p.partition_by("fonte", as_dict=True).items()):
            L.append(f"| {NOMI[f.split(':')[1]]} | {x.height} | {P((x['r_netto'] > 0).mean())} | {R(x['r_netto'].mean())} |")
        for nome, x in (("Long", p.filter(pl.col("lato") > 0)), ("Short", p.filter(pl.col("lato") < 0))):
            if x.height:
                L.append(f"| *{nome}* | {x.height} | {P((x['r_netto'] > 0).mean())} | {R(x['r_netto'].mean())} |")
        liq = p.filter(pl.col("asset").str.split("-").list.first().is_in(v["liquidi"]))
        L += ["", f"Sui soli asset che oggi passerebbero il filtro di volume e spread: {liq.height} trade" + (_liquidi(liq, d.filter(pl.col("asset").str.split("-").list.first().is_in(v["liquidi"]))) if liq.height else ".")]
        if v["prob_fasce"] is not None:
            L += ["", "Probabilità dichiarata contro realtà, nei trade presi:", "", "| Dichiarata | Reale | Trade |", "|---|---|---|"]
            L += [f"| {P(a)} | {P(r)} | {k} |" for a, r, k in v["prob_fasce"].iter_rows()]
    L += ["", f"**Uscita del modello contro uscita di controllo**, su tutte le occasioni di prova: {R(u['modello'])} contro {R(u['controllo'])}, differenza {R(u['differenza'])} "
          f"(da {R(u['basso'])} a {R(u['alto'])}). " + ("Batte quella di controllo: è quella usata qui." if u["usa_modello"] else "Non la batte con certezza: qui si usa quella di controllo, come da progetto."), "",
          "Come esce il modello: " + ", ".join(f"{m} {P(k / d.height)}" for m, k in d["m_motivo"].value_counts(sort=True).iter_rows()) + "."]
    if v["okx"] is not None and v["okx"].height:
        o = conto.simula(v["okx"])
        L += ["", f"**Sui prezzi veri degli strumenti OKX, 2026** (solo informativo): {_n(v['okx'].height, 0)} occasioni, {o.height} trade presi"
              + (f", netto medio {R(o['r_netto'].mean())}" if o.height else "") + f"; tutti i segnali {R(v['okx']['r_netto'].mean())}."]
    conta = pl.DataFrame([i["importanza"] for i in info]).mean().unpivot().sort("value", descending=True).head(8)
    L += ["", "**Cosa guarda di più per decidere l'ingresso** (quota del suo ragionamento, non prova che funzioni):", ""]
    L += [f"- {V.DESCRIZIONI[c]}: {P(x)}" for c, x in conta.iter_rows()]
    return L + [""]


def _orizzonti(root: Path) -> list[str]:
    L = ["## Quanto si può prevedere la direzione", "", "Domanda secca, senza trade: fra N minuti il prezzo sarà più su o più giù? «Pareggio» è la quota da indovinare per ripagare i costi operando ogni volta: oltre il 100% vuol dire che non basterebbe indovinare sempre. "
         "Il costo è la media di tutte le monete dell'universo, molte con spread largo; su BTC ed ETH è circa un terzo.", ""]
    for g in ("crypto", "altri"):
        L += [f"**{TITOLI[g]}**", "", "| Orizzonte | Indovinate | Intervallo | Pareggio | 10% più sicure | Pareggio di quelle | Guadagno prima dei costi | Costo |", "|---|---|---|---|---|---|---|---|"]
        for r in orizzonti.misura(root, g).iter_rows(named=True):
            L.append(f"| {r['minuti']} min | {P(r['indovinate'], 1)} | {P(r['basso'], 1)} – {P(r['alto'], 1)} | {P(r['pareggio'], 1)} | {P(r['indovinate_sicure'], 1)} | {P(r['pareggio_sicure'], 1)} | "
                     f"{P(r['cattura'], 3)}; più sicure {P(r['cattura_sicure'], 3)} | {P(r['costo'], 2)} |")
        L.append("")
    return L


def report(root: Path = settings.DATA) -> str:
    v = {g: verdetto.calcola(g, root) for g in ("crypto", "altri")}
    L = ["# Tappa 3: il giudice alla prova", "", f"Generato il {datetime.now():%Y-%m-%d %H:%M}.", "",
         "Il giudice ha imparato dal passato e ha votato mesi che non aveva mai visto, blocco dopo blocco. I trade presi sono quelli del conto principale simulato: "
         "guadagno atteso di almeno 0,05 R, rischio 1%, al massimo 5 posizioni e una per asset. Costi e funding sempre inclusi. 1 R = quanto si rischia in un trade.", ""]
    for g in ("crypto", "altri"):
        L += _gruppo(v[g], *(json.loads((cartella(root, g) / f"{f}.json").read_text(encoding="utf-8")) for f in ("ingressi", "giudizi")))
    return "\n".join(L + _orizzonti(root) + controlli(root)) + LIMITI


def controlli(root: Path) -> list[str]:
    k = json.loads((root / "giudice" / "controlli.json").read_text(encoding="utf-8"))
    si = lambda x: "sì" if x else "NO"
    m = {g: k[g]["mescolati"] for g in ("crypto", "altri")}
    return ["## Controlli sui dati veri", "",
            f"- **Esiti mescolati.** Tutta la catena rifatta su esiti rimescolati: correlazione {_n(m['crypto']['correlazione'], 3, True)} sulle crypto e {_n(m['altri']['correlazione'], 3, True)} sugli altri; "
            f"occasioni accettate {P(m['crypto']['accettate'], 1)} e {P(m['altri']['accettate'], 1)}. La correlazione deve stare intorno a zero: se no, ci sarebbe un errore. Le poche accettate sono rumore.",
            f"- **Futuro cambiato.** Esiti assurdi da un blocco in poi: le previsioni precedenti restano identiche (crypto {si(k['crypto']['futuro'][0])}, altri {si(k['altri']['futuro'][0])}).",
            f"- **Momenti a trade aperto.** {k['momenti'][0]} rifatti con le sole candele già chiuse: differenza massima {k['momenti'][1]:.0e}.",
            f"- **Uscite del modello.** {k['uscite'][0]} su {k['uscite'][1]} identiche, rifatte minuto per minuto con le regole che userà dal vivo.",
            f"- **Conto simulato.** Mai oltre 5 posizioni, mai due sullo stesso asset, capitale che torna con la somma degli utili: {si(all(k['conto']))}.",
            f"- **Ripetibile.** Tutti i modelli rifatti da zero danno gli stessi esiti: {si(k['ripetibile'])}.",
            "- **Mesi sigillati mai aperti.**" if not (root / "sigillo_aperto.txt").exists() else "- **Mesi sigillati: aperti**, vedi `data/ml/sigillo_aperto.txt`.", ""]


LIMITI = """
## Da tenere a mente

- **Il margine è piccolo rispetto al caso.** L'intervallo del criterio 1 dice quanto il risultato può dipendere dalla fortuna: finché comprende lo zero, un guadagno non è dimostrato.
- **Il conto simulato è severo ma non perfetto:** lo stop si considera eseguito al suo prezzo più lo slittamento, e nei crolli l'esecuzione vera è peggiore (0,08-0,13 R nel minuto dello stop, misurato nella tappa 2). Il target si considera preso appena il prezzo lo tocca.
- Gli ingressi casuali non hanno il limite delle 5 posizioni: servono solo a confrontare il momento scelto.
- I profili dello scanner sono stati scelti anche guardando gli anni 2024-2026: i segnali di quegli anni partono avvantaggiati.
- Le azioni sono quelle che OKX ha quotato nel 2026, quindi scelte col senno di poi: i long del passato sembrano migliori del vero.
- Il filtro di volume e spread usa la fotografia di una sera di dicembre 2026: nel passato gli X-Perp non esistevano.
- Con i prezzi Yahoo i trade si seguono ora per ora.
- Per la direzione a 5 e 15 minuti il modello usa le stesse variabili orarie del giudice, senza libro ordini né scambi: misura cosa si può prevedere **con questi dati**, non in assoluto.
"""
