# Modulo ML, tappa 3 (giudice, uscita del modello, orizzonti): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** allenare il giudice sulle occasioni della tappa 2, farlo decidere solo su mesi che non ha visto e dire se supera i 7 criteri bloccati.

**Architecture:** per ogni blocco di `blocchi.schema` si allenano i modelli sul passato e si prevede la prova; le previsioni finiscono in un file, e tutto il resto (uscita, conto, criteri, rapporto) lavora su quelle. Uscita del modello e conto sono funzioni pure, con le stesse regole di `regole.Trade`.

**Tech Stack:** Python 3.14, polars, numpy, LightGBM 4.7, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-modulo-ml-design.md` (sezioni 4, 5, 7, 10, 11)

**Scritto prima di allenare qualunque modello su esiti veri.** Le scelte qui sotto non si cambiano dopo aver visto i risultati; ogni variante è un nuovo esperimento in `ml/docs/ESPERIMENTI.md`.

## Global Constraints

- I 7 criteri della sezione 7 e lo schema dei blocchi non cambiano. Costi e funding sempre inclusi.
- Il modulo non importa `backend.config`, `backend.storage`, `backend.live`, `backend.okx.private`, `backend.okx.keys`. Nessun file dello scanner cambia.
- Principale: guadagno atteso netto ≥ 0,05 R, rischio 1%, 5 posizioni, una per asset, valore totale ≤ 3 volte il capitale, 10.000 $.
- TP: 75° percentile del movimento a favore previsto, ricalcolato a candela chiusa. Uscita del modello: guadagno residuo atteso negativo, costo di uscita escluso.
- LightGBM, uno per le crypto e uno per gli altri. Massimo 60 variabili, senza nome dell'asset.
- 8 thread su 16, blocchi di memoria sotto 3 GB: PC e scanner restano usabili.

## Decisioni di questo piano

- **Sigillo:** si apre solo se tutti e 7 i criteri passano sul periodo visibile, come dice il documento di Leo. Altrimenti resta chiuso, così serve ancora per una versione migliore.
- **Parametri LightGBM, uguali per tutti i modelli:** 300 alberi, passo 0,03, 15 foglie, almeno l'1% delle righe per foglia, metà delle variabili per albero, 70% delle righe, L2 10, media di 3 semi. Nessuna ricerca dei parametri.
- **Prudenza sulle previsioni:** previsione = media dell'allenamento + b × (scarto dalla media), con b fra 0 e 1 misurato solo su previsioni fuori campione: 3 pieghe in avanti dentro l'allenamento più i 2 mesi di calibrazione. Se il modello non sa distinguere, b va a 0 e il giudice non apre.
- **Probabilità:** logistica a 2 parametri (Platt) sulle stesse previsioni fuori campione. Se si usa l'uscita del modello, solo sui 2 mesi di calibrazione, con i suoi esiti.
- **Quale uscita:** quella del modello solo se, su tutte le occasioni di prova, la differenza media con quella di controllo ha l'intervallo al 95% (settimane) sopra zero.
- **Trade "presi":** quelli del conto principale simulato. A parità di istante prima il guadagno atteso più alto. Un trade che supera il limite di 3 volte il capitale si salta.
- **Filtro di liquidità:** gli X-Perp nascono nel 2026, quindi volumi e spread del passato non esistono. Il verdetto usa tutte le monete dell'universo con i loro costi; a parte si mostra il risultato sulle sole monete che oggi lo supererebbero.
- **Altri asset:** si allena su Yahoo e OKX insieme; il verdetto è sui prezzi Yahoo (6 blocchi), i prezzi OKX del 2026 si mostrano a parte per non contare due volte lo stesso titolo.
- **Criterio 2:** un blocco senza trade conta come non positivo. **Criterio 4:** per ogni trade preso, 20 ingressi a caso nello stesso blocco, stesso asset, lato, candela di riferimento e uscita; ognuna delle 200 simulazioni ne pesca uno per trade. **Criterio 5:** meglio sia della media di tutti i segnali di prova sia dello stesso conto che prende i segnali come arrivano (20 ordini casuali). **Criterio 6:** scarto sull'insieme dei trade presi, come nel documento di Leo; le fasce si mostrano.
- **Orizzonti:** crypto a 5, 15, 60, 240 minuti dalle variabili orarie, una riga ogni 4 ore per moneta; altri asset 60 e 240 minuti di borsa aperta (Yahoo è orario, 5 e 15 non misurabili). Direzione su/giù, stesso schema e stessi parametri.

## Review Focus

1. Blocco in cui il giudice non apre niente: conta come non positivo, niente divisioni per zero (Task 4).
2. Due segnali sullo stesso asset nello stesso istante, o un'uscita nello stesso minuto di un ingresso: un solo trade, posto già libero (Task 4).
3. Previsione del TP già sotto il prezzo attuale: si esce all'apertura successiva, mai a un prezzo mai visto (Task 2).
4. Fonte mai vista in allenamento o variabile vuota: il giudice risponde comunque (Task 1).
5. Ingressi casuali vicino al sigillo: nessun esito che finisca dopo (Task 4).

---

### Task 1: I modelli

**Files:** Create `ml/giudice/modello.py`, `ml/tests/test_modello.py`; Modify `ml/requirements.txt`

**Interfaces — Produces:**
- `modello.matrice(d, colonne) -> np.ndarray` float32; `fonte`, `rif`, `classe` come codici fissi, valori ignoti NaN
- `modello.allena(X, y, colonne, obiettivo="regression"|"binary"|"quantile") -> Modello` con `.prevedi(X) -> np.ndarray`, `.importanza() -> dict[str, float]`
- `modello.pieghe(t, uscita, n=4) -> list[tuple[np.ndarray, np.ndarray]]`: in avanti, con gli 11 giorni di scarto
- `modello.Stima(colonne)`: `.allena(al, ca, esito)`, `.prevedi(d)` già ristretta; attributi `media`, `b`, `fuori` (previsioni grezze ed esiti fuori campione)
- `modello.platt(x, y) -> tuple[float, float]`, `modello.applica_platt(p, x)`

- [ ] **Step 1:** prove: legame vero ritrovato fuori campione con b > 0,5; esiti mescolati → |previsione − media| medio < 0,03 e correlazione < 0,05; stessa risposta a due allenamenti uguali; fonte ignota e variabili vuote danno un numero; nelle pieghe nessun esito di allenamento finisce dopo l'inizio della piega; Platt riporta entro 1 punto probabilità storte
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 2: L'uscita del modello

**Files:** Create `ml/giudice/uscita.py`, `ml/tests/test_uscita.py`; Modify `ml/giudice/esiti.py` (estrarre il calcolo di costi e funding)

**Interfaces — Produces:**
- `uscita.segui(p, i0, lato, atr, decisioni, residuo, target_r, primo_target, orologio=None) -> (j, ts, prezzo, motivo) | None`: `decisioni` istanti, `residuo` guadagno residuo atteso, `target_r` target in R dall'ingresso, tutti lunghi uguali
- `uscita.esiti(cand, p, funding, costo_lato, giudizi, ...) -> pl.DataFrame` stessa forma di `esiti.ESITI`

- [ ] **Step 1:** prove: uguale a `regole.Trade` passo passo su 400 percorsi casuali; mai dopo l'uscita di controllo; target sotto il prezzo attuale → esce all'apertura; senza decisioni e con target lontano coincide con `esiti.controllo`; target e chiusura fatti a mano con costi e funding
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 3: La prova in avanti

**Files:** Create `ml/giudice/prova.py`, `ml/tests/test_prova.py`

**Interfaces — Produces:**
- `prova.ingressi(d, gruppo) -> (previsioni, modelli)`: per ogni riga di prova `id, blocco, atteso, prob, spinta` (75° percentile di `mfe_r`)
- `prova.tenuta_piena(root, gruppo)`: tutte le chiusure di candela dei trade di calibrazione e prova, non una su quattro, in `data/ml/giudice/<gruppo>/tenuta/`
- `prova.uscite(root, gruppo) -> pl.DataFrame` esiti con l'uscita del modello per calibrazione e prova

- [ ] **Step 1:** prove: togliere tutte le righe dalla prova in poi non cambia le previsioni del blocco; ogni riga di prova è prevista una volta sola; nessuna lettura del sigillo
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 4: Conto, ingressi casuali, criteri

**Files:** Create `ml/giudice/conto.py`, `ml/giudice/casuali.py`, `ml/giudice/criteri.py`, `ml/tests/test_conto.py`, `ml/tests/test_criteri.py`

**Interfaces — Produces:**
- `conto.simula(d, soglia=0.05, posti=5, leva=3.0, rischio=0.01, capitale=10_000.0) -> pl.DataFrame` trade presi con `quota, utile, capitale`; `conto.calo_massimo(capitale) -> float`
- `casuali.pesca(root, gruppo, presi, quanti=20) -> pl.DataFrame` esiti degli ingressi a caso, con `per` = id del trade
- `criteri.intervallo(r, t, livello) -> (basso, alto)` ricampionando settimane; `criteri.valuta(presi, blocchi, tutti, conto_senza_giudice, casuali) -> list[Criterio(nome, passa, valore, soglia)]`

- [ ] **Step 1:** prove: conto fatto a mano con 6 occasioni (posti, stesso asset, stesso istante, uscita nello stesso minuto, limite 3×); ogni criterio con un caso che passa e uno che non passa; zero trade → tutti non superati, nessun errore; intervallo più largo se i trade di una settimana si muovono insieme; ingressi casuali dentro il blocco e chiusi prima del sigillo
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 5: Gli orizzonti

**Files:** Create `ml/giudice/orizzonti.py`, `ml/tests/test_orizzonti.py`

**Interfaces — Produces:** `orizzonti.costruisci(root, gruppo)`, `orizzonti.misura(root, gruppo) -> pl.DataFrame` per orizzonte: righe, quota indovinata, intervallo, quota nel 10% più sicuro, movimento catturato, costo

- [ ] **Step 1:** prove: rendimento a 5 e 60 minuti a mano, dal primo prezzo dopo la chiusura; vuoto se mancano le candele; niente oltre il sigillo
- [ ] **Step 2:** fallire, implementare, passare, commit

### Task 6: Esecuzione, controlli, rapporto

**Files:** Create `ml/giudice/rapporto3.py`, `ml/docs/TAPPA3_GIUDICE.md`; Modify `ml/__main__.py` (comandi `giudice`, `rapporto3`), `ml/docs/ESPERIMENTI.md`

- [ ] **Step 1:** eseguire tutto; controlli sui dati veri: esiti mescolati attraverso l'intera catena, 96 uscite rifatte con `Trade`, previsioni rifatte tagliando il futuro, somma del conto rifatta a mano
- [ ] **Step 2:** rapporto in italiano semplice con i 7 criteri per gruppo, b per blocco, cosa conta di più, orizzonti, limiti; annotare gli esperimenti
- [ ] **Step 3:** se tutti i criteri passano aprire il sigillo una volta e aggiungere il risultato; altrimenti lasciarlo chiuso
- [ ] **Step 4:** tutte le prove di `ml/` e dello scanner, revisione finale, commit. **Stop: attendere l'ok di Leo per la tappa 4.**
