# Modulo ML, tappa 1 (dati): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** scaricare e controllare lo storico di crypto e altri asset OKX, con un rapporto su copertura, buchi e asset senza storico.

**Architecture:** cartella `ml/` con ambiente proprio, separata dallo scanner. Un file Parquet per ogni giornata OKX (candele 1m, tutti i perpetual USDT), un file per titolo da Yahoo, un registro SQLite di ciò che è stato scaricato. Le candele più lunghe si ricavano sempre da quelle archiviate.

**Tech Stack:** Python 3.14, polars, httpx, PyYAML, pytest. Niente lightgbm in questa tappa.

**Spec:** `docs/superpowers/specs/2026-12-28-modulo-ml-design.md` (sezioni 6, 9, 10, 11)

## Global Constraints

- Il modulo non importa mai `backend.config`, `backend.storage`, `backend.live`, `backend.okx.private`, `backend.okx.keys`.
- Nessun file esistente dello scanner cambia in questa tappa, tranne `.gitignore` (`.venv-ml/`).
- Orari in UTC, millisecondi. Solo candele chiuse (`confirm = 1`). Buchi segnalati, mai riempiti.
- Tetto di 25 GB per `data/ml/`: oltre, si ferma e avvisa. Zip elaborati in memoria, mai lasciati su disco.
- Il codice sta in `ml/dati/`, non `ml/data/`: `.gitignore` esclude ogni cartella `data/`.
- Testi e commenti in italiano. Commit in italiano su `feature/ml`.

## Fatti verificati sui file OKX

- URL: `https://static.okx.com/cdn/okex/traderecords/{candlesticks|swaprates}/daily/{YYYYMMDD}/allswap-{candlesticks|fundingrates}-{YYYY-MM-DD}.zip`, un CSV dentro.
- Candele: `instrument_name,open,high,low,close,vol,vol_ccy,vol_quote,open_time,confirm`. Nei file vecchi `vol_ccy` e `vol_quote` valgono `None`.
- Funding: `instrument_name,funding_rate,funding_time`.
- Il file del giorno D copre da D-1 16:00 a D 15:59 UTC.
- Le monete rimosse ci sono: `LUNA-USDT-SWAP-OLD`, `SRM-USDT-SWAP#OLD#1668412990787`. Un nome senza suffisso può essere una moneta diversa da quella omonima vecchia.
- Compaiono strumenti di prova (`TEST002-USDT-SWAP`).

## Review Focus

1. Zip troncato o corrotto: la giornata resta da rifare, nessun Parquet a metà (Task 2).
2. PC spento o rete assente per ore: alla ripresa riparte da ciò che manca, senza segnare i giorni come assenti (Task 2).
3. Moneta rimossa e poi rinata con lo stesso nome: le due storie non si uniscono (Task 1).
4. Ora con minuti mancanti: la candela esce segnata incompleta, non come buona (Task 3).
5. Volume dei file vecchi in contratti senza valore noto: l'asset è escluso e contato nel rapporto, il valore non è inventato (Task 4).

---

### Task 1: Ambiente, impostazioni e nomi degli strumenti

**Files:** Create `ml/__init__.py`, `ml/requirements.txt`, `ml/config.yaml`, `ml/settings.py`, `ml/dati/__init__.py`, `ml/dati/names.py`, `ml/tests/__init__.py`, `ml/tests/test_isolamento.py`, `ml/tests/test_names.py`; Modify `.gitignore`

**Interfaces — Produces:**
- `settings.load(path=None) -> dict`; `settings.DATA: Path` = `data/ml`
- `names.parse(name: str) -> Name | None`, con `Name(key: str, base: str, old: bool)`; `None` se non è un perpetual USDT o è di prova
- `names.YAHOO: dict[str, str]`, `names.yahoo_symbol(base: str) -> str`

- [ ] **Step 1:** prove che falliscono: `parse("BTC-USDT-SWAP") == Name("BTC-USDT-SWAP","BTC",False)`; `LUNA-USDT-SWAP-OLD` e `SRM-USDT-SWAP#OLD#1668412990787` hanno `old=True`, base `LUNA`/`SRM` e `key` diversa dal nome nuovo; `BTC-USD-SWAP`, `BTC-USDC-SWAP`, `TEST002-USDT-SWAP` danno `None`; `yahoo_symbol("XAU") == "GC=F"`, `yahoo_symbol("NVDA") == "NVDA"`, `yahoo_symbol("BRKB") == "BRK-B"`
- [ ] **Step 2:** prova di isolamento: analizza con `ast` tutti i file di `ml/` e fallisce se importano i moduli vietati nei Global Constraints
- [ ] **Step 3:** creare `.venv-ml`, installare `ml/requirements.txt`, scrivere il codice
- [ ] **Step 4:** `.venv-ml/Scripts/python -m pytest ml/tests -q`: tutto superato. Commit

### Task 2: Scaricamento a blocchi da OKX

**Files:** Create `ml/dati/registry.py`, `ml/dati/bulk.py`, `ml/tests/test_bulk.py`

**Interfaces — Produces:**
- `registry.Registry(path)`: `.set(kind, day, status, rows=0, insts=0, size=0, err="")`, `.status(kind, day) -> str | None`, `.rows(kind) -> list[dict]`. Stati: `ok`, `assente`, `errore`
- `bulk.url(kind, day: date) -> str`, con `kind` in `candele`, `funding`
- `bulk.parse_candles(raw: bytes) -> pl.DataFrame` colonne `key, ts, o, h, l, c, vol, vol_ccy` ordinate per `key, ts`
- `bulk.parse_funding(raw: bytes) -> pl.DataFrame` colonne `key, ts, rate`
- `bulk.day_path(kind, day) -> Path` = `data/ml/okx/{kind}/{YYYY-MM-DD}.parquet`
- `bulk.fetch_day(client, reg, kind, day, root) -> str` (stato)
- `bulk.run(kind, start, end, workers, max_gb) -> dict` dal più recente al più vecchio

- [ ] **Step 1:** prove con `httpx.MockTransport`, senza rete: il file vecchio con `None` si legge con `vol_ccy` nullo; `confirm=0`, USD, USDC e TEST esclusi; 404 dà `assente`; zip troncato dà `errore` e nessun Parquet; errore di rete dà `errore`, mai `assente`; un giorno `ok` con file presente non fa richieste; `errore` si riprova; duplicati (stessa key e ts) tenuti una volta; oltre `max_gb` `run` si ferma con `fermato="spazio"`
- [ ] **Step 2:** implementare. Scrittura su file `.tmp` e poi `os.replace`; dallo zip si legge solo il primo elemento, massimo 500 MB, senza estrarlo; 3 tentativi con attesa crescente
- [ ] **Step 3:** prove superate, poi 3 giornate vere (2022-05-03, 2024-06-03, 2026-11-03). Commit

### Task 3: Candele lunghe, buchi e anomalie

**Files:** Create `ml/dati/bars.py`, `ml/tests/test_bars.py`

**Interfaces — Produces:**
- `bars.load(root, start_ms, end_ms, keys=None) -> pl.DataFrame` (1m dalle giornate archiviate)
- `bars.resample(df, bar_ms) -> pl.DataFrame` colonne come 1m più `n` (minuti presenti) e `full: bool`, allineate a UTC
- `bars.problems(df) -> pl.DataFrame` colonne `key, gaps, missing, bad, jumps`: buchi, minuti mancanti, candele impossibili (massimo sotto minimo o fuori da apertura/chiusura, prezzo ≤ 0), salti oltre il 30% in un minuto

- [ ] **Step 1:** prove: 60 minuti danno una candela 1h esatta con `full=True`; 59 danno `full=False`; 1D inizia alle 00:00 UTC anche se il file inizia alle 16:00; un buco di 3 minuti dà `gaps=1, missing=3`; massimo sotto minimo dà `bad=1`
- [ ] **Step 2:** confronto con `backend.backtest.engine.aggregate` sulle stesse candele: OHLCV identici
- [ ] **Step 3:** implementare, prove superate, commit

### Task 4: Categorie, valore dei contratti e universo mensile

**Files:** Create `ml/dati/catalog.py`, `ml/dati/universe.py`, `ml/tests/test_universe.py`

**Interfaces — Produces:**
- `catalog.refresh(client) -> pl.DataFrame` salvato in `data/ml/catalogo.parquet`: `inst, base, kind ("swap"|"xperp"), cat ("crypto"|"azioni"|"materie"), ct_val, lot, list_ms`
- `universe.contract_values(root) -> dict[str, float]` = mediana di `vol_ccy/vol` per key, dalle giornate che la contengono; se manca, `ct_val` del catalogo solo per key non `old`
- `universe.daily_usd(root, ctv) -> pl.DataFrame` `key, day, usd`
- `universe.monthly(daily, top=40, lookback=30, min_age=90) -> pl.DataFrame` `month, key, rank, usd`, e `universe.unknown(root, ctv) -> list[str]`

- [ ] **Step 1:** prove: il mese usa solo i 30 giorni precedenti il suo inizio (un picco di volume dentro il mese non cambia nulla); asset con meno di 90 giorni esclusi; valore del contratto ignoto: escluso e presente in `unknown`; azioni e materie prime escluse dall'universo crypto
- [ ] **Step 2:** implementare, prove superate, commit

### Task 5: Yahoo per gli asset non crypto

**Files:** Create `ml/dati/yahoo.py`, `ml/tests/test_yahoo.py`

**Interfaces — Produces:**
- `yahoo.parse(js: dict) -> pl.DataFrame` `ts, o, h, l, c, vol`, senza righe nulle e senza l'ultima candela se ancora aperta
- `yahoo.fetch(client, base, bar: "1h"|"1d") -> tuple[pl.DataFrame | None, str]`: prova `730d` e, se 422, `max` poi `1y`, `6mo`, `3mo`, `1mo`
- `yahoo.run(bases) -> dict[str, dict]`, file in `data/ml/yahoo/{bar}/{base}.parquet`

- [ ] **Step 1:** prove con risposte finte: righe `null` scartate; 422 passa all'intervallo più corto; 404 dà `None` e il motivo; candela aperta esclusa; un nuovo scaricamento unisce, non cancella le candele più vecchie già salvate
- [ ] **Step 2:** implementare (3 richieste insieme al massimo), prove superate, scaricamento vero dei 103 asset, commit

### Task 6: Spread degli X-Perp

**Files:** Create `ml/dati/spreads.py`, `ml/tests/test_spreads.py`

**Interfaces — Produces:** `spreads.sample(client, db) -> int` (una fotografia di tutti gli X-Perp: `ts, inst, bid, ask, last, usd24h` in `data/ml/spread.db`), `spreads.medians(db) -> dict[str, dict]` (`spread_pct`, `n`, `usd24h`)

- [ ] **Step 1:** prove: mediana su 3 campioni; strumenti senza bid o ask saltati; valori scambiati (ask sotto bid) saltati
- [ ] **Step 2:** implementare, prove superate, commit

### Task 7: Comandi, scaricamento completo e rapporto

**Files:** Create `ml/__main__.py`, `ml/dati/quality.py`, `ml/tests/test_quality.py`, `ml/docs/TAPPA1_DATI.md`, `ml/docs/ESPERIMENTI.md`

**Interfaces — Produces:** `python -m ml scarica|yahoo|catalogo|spread|rapporto`; `quality.compare(yahoo_1h, okx_1m) -> dict` con `n`, `corr` dei rendimenti orari e `scarto_pct` mediano dei prezzi; `quality.report() -> str` in Markdown

- [ ] **Step 1:** prove: serie identiche danno `corr=1` e `scarto=0`; sotto 100 ore in comune il risultato è "troppo pochi dati"; il rapporto elenca giorni assenti, in errore, asset senza storico e con contratto ignoto
- [ ] **Step 2:** implementare; avviare lo scaricamento completo dal 2021-09-01 in background
- [ ] **Step 3:** a scaricamento finito, scrivere `TAPPA1_DATI.md`, rieseguire tutte le prove di `ml/` e dello scanner, commit. **Stop: attendere l'ok di Leo per la tappa 2.**
