# Modulo ML, tappa 2 (candidati, variabili, esiti, regole): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** trasformare lo storico della tappa 1 in occasioni di trade con ciò che si sapeva in quel momento e con l'esito netto, pronte per il giudice della tappa 3.

**Architecture:** funzioni pure in `ml/giudice/` (candidati, variabili, regole, costi, blocchi) usate uguali su storico e dal vivo; `insieme.py` le applica a tutto l'archivio, una moneta o un mese alla volta. I segnali escono dalle funzioni dello scanner, importate senza modificarle. Gli esiti del periodo sigillato stanno in file a parte, che si aprono solo chiedendolo.

**Tech Stack:** Python 3.14, polars, numpy, pytest. LightGBM arriva nella tappa 3.

**Spec:** `docs/superpowers/specs/2026-12-28-modulo-ml-design.md` (sezioni 4, 5, 6, 7, 10, 11)

## Global Constraints

- Il modulo non importa mai `backend.config`, `backend.storage`, `backend.live`, `backend.okx.private`, `backend.okx.keys`. Nessun file dello scanner cambia.
- Ingresso: apertura della candela 1m successiva alla chiusura (Yahoo: candela oraria successiva).
- Stop: 2 × ATR(14) della candela di riferimento; può solo avvicinarsi. Stop e target nella stessa candela: conta lo stop.
- Uscita di controllo: stop a 2 ATR, chiusura dopo 48 ore senza nuovo miglior prezzo, massimo 10 giorni.
- Costi: 0,05% per lato + metà dello spread mediano per lato + 0,02% di slittamento per lato; stress × 1,5; funding a parte.
- Segnali a 15 minuti: candela di riferimento 1h. Massimo 60 variabili, senza nome dell'asset.
- Crypto: 18 mesi di allenamento, 2 di calibrazione, prove di 3 mesi, 11 giorni scartati, ultimi 6 mesi sigillati. Altri: 12 mesi e 3 sigillati.
- Nessuna statistica sugli esiti del periodo sigillato in rapporti, prove o messaggi.
- Massimo 25 GB in `data/ml/`; memoria del PC 16 GB, circa 5 liberi: si lavora a blocchi.

## Decisioni di questo piano

- **Sigillo:** crypto dal 2026-06-28, altri dal 2026-09-28. Fine dei dati 2026-12-27 16:00 UTC.
- **Profili:** trend_1h, revert_1h, soldiers_15m, orb_ny_15m, alphatrend_4h, trsi_crypto, trsi_stock, con i parametri predefiniti del codice. Fuori `ema_vwap_3m`: a 3 minuti i costi superano il movimento.
- **Altri asset, due serie distinte (`dati`):** `yahoo` (titolo, orario; giornaliero per trsi_stock) e `okx` (candele dello strumento negli orari di borsa di Yahoo, 24 ore su 24 per chi non ha storico).
- **Future Yahoo:** US500 e US100 fuori (SPY e QQQ dicono la stessa cosa con dati puliti), BZ fuori (alterna due scadenze ora per ora). Per gli altri, un salto fra chiusura e apertura oltre 3 volte l'ampiezza oraria mediana, senza pausa lunga, è uno stacco: i candidati che lo toccano (20 candele prima, o durante il trade) si scartano.
- **48 ore sugli altri asset con dati Yahoo:** sabato e domenica non contano.
- **Funding mancante** (crypto fino al 2022-01-16) e non crypto Yahoo: mediana giornaliera osservata, con segno; colonna `funding_stimato`.
- **Spread mancante** (moneta senza X-Perp): 75° percentile della sua classe.

## Review Focus

1. Moneta tolta dal listino a trade aperto: il trade si chiude all'ultimo prezzo, non resta aperto né sparisce (Task 4).
2. Buco di minuti proprio all'ingresso: oltre 5 minuti senza candela l'occasione si scarta (Task 4).
3. Moneta appena quotata o rientrata: le variabili lente sono vuote, mai calcolate sulla vita precedente (Task 1, 3).
4. Trade ancora aperto a fine dati: nessun esito inventato (Task 4).
5. Trade di azioni a cavallo del fine settimana: l'uscita può superare gli 11 giorni di scarto, il controllo di sovrapposizione usa l'istante di uscita vero (Task 5).

---

### Task 1: Serie di candele

**Files:** Create `ml/dati/serie.py`, `ml/dati/borsa.py`, `ml/tests/test_serie.py`, `ml/tests/test_borsa.py`

**Interfaces — Produces** (ogni serie ha `ts, close_ts, o, h, l, c, vol`, ordinata):
- `serie.costruisci(root) -> None`: candele 15m di tutte le monete dell'universo in `serie/15m/<primo giorno>.parquet`, blocchi di 30 giorni; un blocco presente non si rifà
- `serie.vite(df) -> list[pl.DataFrame]`: spezza dove manca più di un giorno
- `serie.allunga(df, bar_ms) -> pl.DataFrame` da 15m a 1h, 4h, 1d allineate a UTC
- `serie.crypto(root, key, da_ms, a_ms) -> pl.DataFrame` 15m
- `borsa.pulisci(df, cat) -> pl.DataFrame`: via le candele fuori dalla griglia oraria della seduta
- `borsa.stacchi(df) -> list[int]`: istanti degli stacchi dei future
- `borsa.sedute(df, cat) -> pl.DataFrame` `da, a`: intervalli aperti (azioni: ultima candela di 30 minuti)
- `borsa.da_minuti(m1, sedute, bar_ms) -> pl.DataFrame`: candele OKX dentro le sedute, contate dall'apertura
- `borsa.giorni(h1) -> pl.DataFrame`: giornaliere dalle orarie per data UTC, almeno 3 ore

- [ ] **Step 1:** prove: 1h da 15m uguale a 1h da 1m (minuti senza scambi compresi); interruzione di 2 giorni divide in due vite, una di 3 ore no; candela delle 18:00 dopo le 16:30 scartata; stacco trovato a +2,5% e non per il lunedì; candele da 1h dentro la seduta 14:30-21:00 partono a 14:30 e l'ultima chiude alle 21:00
- [ ] **Step 2:** vederle fallire, implementare, vederle passare, commit

### Task 2: Candidati

**Files:** Create `ml/giudice/__init__.py`, `ml/giudice/candidati.py`, `ml/tests/test_candidati.py`

**Interfaces — Produces:**
- `candidati.PROFILI: dict[str, tuple[str, str, tuple[str, ...]]]` = profilo → (candela del segnale, candela di riferimento, classi)
- `candidati.trova(barre: dict[str, pl.DataFrame], classe: str) -> pl.DataFrame` `t (chiusura), lato (±1), fonte, rif, prezzo`
- `candidati.nell_universo(c, key, universo) -> pl.DataFrame`: solo i mesi in cui la moneta era fra le 40

- [ ] **Step 1:** prove: i segnali coincidono uno a uno con `trend_signals`, `lib_signals`, `soldiers_signals`, `triple_rsi.signals`; `t` è la chiusura; troncare le candele non cambia i segnali precedenti; trsi_stock solo alle azioni, alphatrend_4h e trsi_crypto solo alle crypto; mese fuori universo escluso
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 3: Variabili

**Files:** Create `ml/giudice/variabili.py`, `ml/tests/test_variabili.py`

**Interfaces — Produces:**
- `variabili.INGRESSO: list[str]`, `variabili.TENUTA: list[str]` (ingresso + stato del trade), ognuna ≤ 60; `variabili.DESCRIZIONI: dict[str, str]` in italiano per tutte
- `variabili.tavola(barre) -> pl.DataFrame` valori senza segno per candela; `variabili.profilo(h1) -> pl.DataFrame` POC, VAH, VAL dei 5 giorni attivi precedenti
- `variabili.mercato(guida_h1, tutte_h1) -> pl.DataFrame`: guida BTC o SPY, quota di asset in salita
- `variabili.calcola(q, barre, mercato, funding, rango, classe) -> pl.DataFrame`: `q` ha `t, lato, rif, fonte`; ogni gruppo si aggancia all'ultima candela con `close_ts <= t`
- `variabili.STORIA_GIORNI = 400`: storia che basta dal vivo

Le grandezze con una direzione si moltiplicano per il lato ("a favore"), le distanze sono in ATR di riferimento.

- [ ] **Step 1:** prove: futuro tagliato, uguaglianza esatta; ultimi 400 giorni contro storia intera entro 1e-4; long e short sullo stesso istante hanno i valori con segno opposti; prezzi × 1000 danno gli stessi valori; ATR ed EMA uguali a quelli dello scanner; una candela che chiude un millisecondo dopo `t` non entra; ogni variabile ha una descrizione, nessuna contiene il nome dell'asset
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 4: Regole, costi, esiti

**Files:** Create `ml/giudice/costi.py`, `ml/giudice/regole.py`, `ml/giudice/esiti.py`, `ml/tests/test_regole.py`, `ml/tests/test_esiti.py`

**Interfaces — Produces:**
- `costi.lato_pct(spread_pct, cfg) -> float`; `costi.spread_per_base(root) -> tuple[dict[str, float], dict[str, float]]` (per asset, riserva per classe)
- `regole.Trade(lato, t0, prezzo, atr, orologio=None)`: `.candela(ts, o, h, l, c, fine) -> Uscita | None`, `.decidi(target=None, stop=None, chiudi=False)`; `Uscita(ts, prezzo, motivo)`; `chiudi` esegue all'apertura della candela successiva
- `esiti.controllo(p: Percorso, i0, lato, atr) -> dict` versione veloce sugli array, stesso risultato di `Trade`
- `esiti.calcola(cand, percorso, funding, costo_lato, fine_dati) -> tuple[pl.DataFrame, pl.DataFrame]`: esiti (`uscita_ts, motivo, r_lordo, r_costi, r_funding, r_netto, r_stress, mfe_r, mae_r, ore`) e righe di tenuta (una per chiusura della candela di riferimento: stato attuale e `r_residuo`, `mfe_residuo`)

- [ ] **Step 1:** prove calcolate a mano: long in stop con costi e funding; short a tempo; gap oltre lo stop all'apertura; stop e target nella stessa candela; lo stop non si allontana; 48 ore senza nuovo massimo; 10 giorni; fuori listino; a fine dati nessun esito; ingresso con buco oltre 5 minuti scartato; `Trade` e `controllo` uguali su 300 percorsi casuali; `r_residuo` + valore attuale = esito lordo e funding finali
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 5: Blocchi, sigillo e prova degli esiti mescolati

**Files:** Create `ml/giudice/blocchi.py`, `ml/tests/test_blocchi.py`

**Interfaces — Produces:** `blocchi.schema(classe) -> list[Blocco]` (`allena, calibra, prova` come intervalli in ms), `blocchi.dividi(df, blocco) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]` su `t` e `uscita_ts`

- [ ] **Step 1:** prove: nessun trade di allenamento finisce dopo l'inizio della calibrazione, né uno di calibrazione dopo l'inizio della prova, anche con uscite a 14 giorni; niente dopo il sigillo; 18 e 12 mesi iniziali; con esiti legati a una variabile una regressione semplice la ritrova fuori campione, con esiti mescolati la correlazione sta sotto 0,05
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 6: Insieme completo e rapporto

**Files:** Create `ml/giudice/insieme.py`, `ml/giudice/rapporto.py`, `ml/tests/test_insieme.py`, `ml/docs/TAPPA2_OCCASIONI.md`; Modify `ml/__main__.py`

**Interfaces — Produces:** `insieme.costruisci(root) -> None`, `insieme.leggi(classe, cosa="ingressi"|"tenuta", sigillo=False) -> pl.DataFrame`; comandi `occasioni` e `rapporto2`

- [ ] **Step 1:** prova: `leggi` senza `sigillo=True` non restituisce mai righe con `t` o `uscita_ts` dopo il sigillo
- [ ] **Step 2:** implementare, generare tutto, controllare sui dati veri: futuro tagliato e storico = dal vivo su un campione, esiti mescolati, 20 trade rifatti con `Trade`, segnali di dicembre confrontati con quelli salvati dallo scanner
- [ ] **Step 3:** rapporto in italiano semplice, tutte le prove di `ml/` e dello scanner, revisione finale, commit. **Stop: attendere l'ok di Leo per la tappa 3.**
