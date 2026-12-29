# Modulo ML "giudice unico": progetto

2026-12-28 · stato: **approvato da Leo il 28 dicembre 2026**. I criteri della sezione 7 sono bloccati.

Parte da `SPEC_modulo_ML_scanner.md` (documento di Leo) e la sostituisce dove dice altro. Le scelte segnate **[Leo]** sono sue; **[mia]** sono proposte da correggere liberamente.

## 1. Cosa vuole Leo e perché

Un modulo dentro lo scanner, parallelo a quello attuale, che apre e chiude trade **in paper** da solo, ne registra il percorso e impara. Leo vuole **vedere e capire** ogni decisione, con una grafica piacevole.

- **[Leo]** Due conti paper: *principale* (opera solo se il guadagno atteso supera i costi) ed *esplorazione* (opera comunque).
- **[Leo]** Impara anche dai segnali dello scanner e dai suoi trade manuali.
- **[Leo]** Stop loss a 2 ATR per ora. Take profit e uscite anticipate li decide il modello.
- **[Leo]** Un giudice unico valuta segnali, idee proprie e trade di Leo con lo stesso metro.
- **[Leo]** Opera su tutti gli asset OKX, non solo crypto. I dati mancanti si reperiscono gratis.

**Non obiettivi:** ordini reali, chiavi di trading, reti neurali, trade a 5-15 minuti, modifica dei profili attuali.

**Sarebbe un fallimento anche se funzionasse:** numeri che sembrano affidabili e non lo sono; criteri ritoccati dopo aver visto i risultati; uno scanner più lento o instabile; una scheda che mostra cosa succede ma non perché.

## 2. Fatti misurati il 28 dicembre 2026

- Costo di andata e ritorno 0,14%. Operando sempre, la direzione da indovinare per il pareggio è 95-103% a 5 min, 76-81% a 15 min, 63-65% a 1 ora, 56-57% a 4 ore.
- X-Perp aperti: 274 (171 crypto, 96 azioni/ETF/indici, 7 materie prime), tutti nati dal 30 marzo 2026. Oltre 1 milione di dollari al giorno: 26. Oltre 100 mila: 78. Fotografia di un solo momento.
- OKX pubblica file giornalieri con tutti i perpetual: candele 1m trovate dal 3 settembre 2021 (non a giugno 2021), funding e scambi singoli. La giornata dei file inizia alle 16:00 UTC.
- Il funding via REST copre circa 3 mesi. Gli X-Perp pagano funding, disponibile via REST ma non sul canale WebSocket usato dallo scanner.
- Yahoo Finance: 87 dei 103 asset non crypto a candele orarie, in gran parte da gennaio 2024, più 10 anni di giornaliero (verificato su NVDA).
- Fonti scartate: Dukascopy non raggiungibile da questo PC; Stooq chiede una verifica anti-bot; Binance ha azioni e metalli solo da dicembre 2025. Alpaca richiede un conto: riserva, solo se Leo vuole aprirlo.
- Scanner acceso circa il 59% del tempo dal 13 al 27 dicembre.

## 3. Strade considerate

| Strada | Pro | Contro |
|---|---|---|
| Solo filtro sui segnali | Semplice, meno rischio di illudersi | Non trova niente di nuovo |
| Solo idee proprie | Libero | La più difficile, ignora ciò che Leo chiede |
| **Giudice unico (scelta di Leo)** | Un solo metro, si vede quale fonte guadagna | Più lavoro, più prove da tenere sotto controllo |

Si costruisce a tappe: prima i segnali, poi le idee proprie, infine i trade manuali.

## 4. Come ragiona

### Candidato
Ogni occasione è un *candidato*: asset, direzione, istante, candela di riferimento (1h, 4h, 1 giorno) e fonte (`segnale:<profilo>`, `idea`, `leo`). I segnali a 15 minuti usano la candela da 1h per lo stop **[mia]**: a 15 minuti i costi pesano troppo.

### Le due domande
1. **All'ingresso:** quanto rende in media questo trade, netto, in multipli del rischio (R)? In più: probabilità di chiudere in utile e ampiezza prevista del movimento a favore.
2. **A ogni chiusura di candela, a trade aperto:** da qui in poi, conviene restare o chiudere?

Cambia rispetto alla specifica: non si prevede "su o giù tra N minuti" ma "questo trade, con questo stop, guadagna dopo i costi?". È la domanda che serve per operare. La prevedibilità a 5, 15, 60 e 240 minuti viene misurata una volta, nel rapporto della tappa 3.

### Regole del trade
- Ingresso al primo prezzo disponibile dopo la chiusura (storico: apertura della candela 1m successiva; orario Yahoo: apertura della candela successiva).
- **Stop:** 2 × ATR(14) della candela di riferimento. Può solo avvicinarsi, mai allontanarsi.
- **Take profit:** 75° percentile del movimento a favore previsto. Si ricalcola solo a candela chiusa.
- **Uscita del modello:** se il guadagno residuo atteso è negativo. Il costo di uscita non entra nel confronto, perché si paga comunque.
- **Uscita di controllo:** stop a 2 ATR e chiusura dopo 48 ore senza nuovo miglior prezzo, massimo 10 giorni. Ogni trade registra anche questo esito. Se l'uscita del modello non la batte nello storico, il conto principale usa quella di controllo.
- Se stop e target cadono nella stessa candela, conta lo stop.

### Conti **[mia]**

| | Principale | Esplorazione |
|---|---|---|
| Capitale iniziale | 10.000 $ | 10.000 $ |
| Rischio a trade | 1% | 0,25% |
| Posizioni insieme | 5, una per asset | 5, una per asset |
| Cosa apre | Guadagno atteso netto ≥ 0,05 R | Candidati scartati dal principale, scelti a caso |
| Asset | Volume 24h ≥ 1 milione $, spread ≤ 0,06% | Volume 24h ≥ 100 mila $, spread ≤ 0,25% |

Valore totale delle posizioni di un conto: massimo 3 volte il capitale. Azioni ed ETF: nuovi ingressi solo a borsa aperta. La scelta casuale nell'esplorazione è voluta: dà un campione onesto.

## 5. Come impara

- Impara dall'esito di **tutti** i candidati, anche quelli non operati. Gli esiti si ricalcolano dalle candele, quindi anche per le ore a PC spento.
- **Segnali:** le funzioni in `backend/scanner/profiles.py` e `triple_rsi.py` si applicano allo storico. I loro parametri sono stati scelti in gran parte su dati 2024-2026: il rapporto mostra separati i periodi precedenti.
- **Trade di Leo:** a ogni apertura (reale o paper) il giudice scrive il suo parere prima dell'esito, in sola lettura. Sotto i 400 trade non entrano nell'allenamento. Poi si prova se migliorano le previsioni, e si usano solo in quel caso.
- **Riallenamento mensile.** Il modello nuovo sostituisce il vecchio solo se rende di più sugli ultimi 3 mesi, mai visti da nessuno dei due, senza peggiorare la calibrazione. Le versioni vecchie restano.
- **Modelli:** LightGBM, uno per le crypto e uno per gli altri asset. Massimo 60 variabili, dai gruppi della sezione 6 della specifica, più tipo di asset, borsa aperta/chiusa e fonte. Niente nome dell'asset. "Perché": contributi interni di LightGBM.

## 6. Dati

| Asset | Fonte per imparare | Profondità |
|---|---|---|
| Crypto | File giornalieri OKX, perpetual USDT, candele 1m e funding | Dal 2021-09 |
| Azioni, ETF, indici, materie prime | Yahoo: orario e giornaliero del titolo sottostante | Orario circa 3 anni, giornaliero fino a 10 |
| Tutti, dal 2026 | Candele OKX dello strumento stesso | Dalla quotazione |
| Senza storico pubblico (es. Anthropic, OpenAI) | Solo OKX | Mesi |

- **Universo crypto:** a ogni mese le 40 più scambiate nei 30 giorni precedenti, quotate da almeno 90. Si verifica nella tappa 1 se i file contengono anche le monete poi rimosse.
- **Limiti degli asset non crypto**, da scrivere nei rapporti: il titolo tratta poche ore al giorno e il perpetual sempre; i volumi non sono confrontabili; i future su materie prime hanno salti di scadenza; Yahoo è un servizio non ufficiale per uso personale e può smettere.
- **Dal vivo i non crypto usano le candele OKX**, limitate agli orari di borsa e costruite con lo stesso calendario di Yahoo. La tappa 1 confronta le due fonti sui mesi 2026 in comune: gli asset che divergono restano fuori dal principale.
- **Asset senza storico:** il principale li esclude finché non hanno 6 mesi di dati OKX. L'esplorazione può operarli.
- **Funding storico** dei non crypto non disponibile: si usa la mediana osservata su OKX, dichiarata come stima.
- **Costi:** 0,05% per lato, più metà dello spread mediano misurato per quell'X-Perp, più 0,02% di slittamento. Prova di stress × 1,5.
- **Qualità:** candele chiuse, orari UTC, buchi segnalati e mai riempiti, scaricamento che riprende da dove era.
- **Spazio:** circa 11 GB da scaricare a file (stima da 5 campioni), elaborati uno alla volta e poi cancellati. Tetto di 25 GB in `data/ml/`. Oltre, si ferma e avvisa.
- **Delta reale** dai file degli scambi: tappa 6, solo se migliora i criteri.

## 7. Come si giudica

**Crypto:** primo allenamento 18 mesi, poi blocchi di prova di 3 mesi, ognuno preceduto da 2 mesi di calibrazione. Ultimi 6 mesi sigillati, da aprire una sola volta. Tra i blocchi si scartano 11 giorni.
**Altri asset:** stesso schema con 12 mesi iniziali e 3 mesi sigillati. Lo storico orario è corto: il verdetto è separato e più incerto.

Criteri, **bloccati con l'approvazione di questo documento**. Vanno superati tutti:

1. Rendimento medio netto per trade sopra zero, con intervallo di confidenza al 98,3% (tre prove principali, blocchi settimanali).
2. Positivo in almeno il 60% dei blocchi.
3. Positivo con costi × 1,5.
4. Meglio del 95% di 200 simulazioni con ingressi casuali: stessi asset, frequenza, direzioni e uscita.
5. Meglio di "prendi tutti i segnali senza giudice".
6. Scarto massimo di 5 punti tra probabilità dichiarata e frequenza reale, nei trade presi.
7. Almeno 300 trade, nessun asset oltre il 30% del profitto, ancora non negativo senza i 5 trade migliori.

Sono severi ma raggiungibili: con circa 3 anni di prove sulle crypto, il criterio 1 fa passare una strategia ottima (Sharpe 2) circa 88 volte su 100; con i 14 mesi della specifica erano 37.

**Il periodo sigillato non è del tutto vergine:** i profili dello scanner sono stati scelti anche su quei mesi. La prova decisiva è il paper dal vivo: almeno 90 giorni e 100 trade.

**Stati:** IN TEST, NON SUPERATO, IN OSSERVAZIONE, VALIDATO, SOSPESO. A differenza della specifica i conti paper operano in ogni stato tranne SOSPESO, con lo stato sempre in vista. SOSPESO scatta con dati vecchi di oltre 2 candele o scarto di calibrazione oltre 10 punti sugli ultimi 200 esiti: niente nuovi ingressi, ma i trade aperti restano seguiti con stop e uscita di controllo.

## 8. La scheda, pensata per capire

Pulsante "Modulo ML" nella barra in alto; pannello a tutto schermo con lo stile dello scanner (DESIGN.md). Ogni schermata risponde a una domanda.

| Vista | Domanda | Cosa mostra |
|---|---|---|
| **Adesso** | Cosa sta facendo? | Una frase in italiano, i trade aperti dei due conti, quante occasioni ha valutato e perché ha scartato le altre |
| **Storia del trade** | Perché è entrato, cosa ha fatto? | Prezzo dall'ingresso, SL, TP e i suoi spostamenti, ventaglio previsto, note nel punto in cui ha deciso; bilancia dei motivi a favore e contro |
| **Sta funzionando?** | Guadagna davvero? | Capitale netto dei due conti contro ingressi casuali; criteri con superato/non superato |
| **Tu e il modello** | Chi aveva ragione? | Ogni trade di Leo con il parere scritto prima e l'esito |
| **Cosa ha imparato** | Sta migliorando? | Diario delle versioni in parole semplici, probabilità dichiarata contro realtà, cosa conta di più |

Regole: prima la frase, poi il grafico, poi i numeri. Soldi e R insieme ("+12 $ attesi, 0,12 R"). Direzione con testo oltre al colore. Spiegazione a comparsa sui termini tecnici. Mai "sicuro" o "garantito". Se non opera, dice perché. Dati di salute (ritardi, buchi, spazio) in una riga in basso. Prima di costruirla, Leo approva un'anteprima cliccabile.

## 9. Come è fatto

```
scanner (:8000)  <--comandi ml_*--  ponte  --HTTP-->  modulo ML (127.0.0.1:8001, processo separato)
scanner.db  --sola lettura: segnali, posizioni seguite, diario-->  modulo ML  -->  data/ml/
OKX pubblico, Yahoo  ------------------------------------------>  modulo ML
```

- Cartella `ml/`, ambiente Python proprio `.venv-ml` (polars, lightgbm, scikit-learn, numpy, fastapi, httpx, websockets): le librerie nuove non toccano quelle dello scanner. Installarle richiede l'ok di Leo, dato con questo documento.
- Archivio in `data/ml/` (già escluso da git): Parquet per lo storico, `ml.db` SQLite per candidati, giudizi, trade, percorso minuto per minuto, versioni, esperimenti, qualità.
- Riusa senza modificarli `backend/paper/account.py` (conto simulato, ricostruzione del percorso), `backtest/engine.py`, `backtest/strategies.py`, `indicators/core.py`, `scanner/profiles.py`, `scanner/triple_rsi.py`. Non importa `backend.config` né `backend.storage.db`: all'import scrivono sui file dello scanner.
- Prezzi per i trade aperti da una propria connessione WebSocket pubblica. Candele via REST da 20 secondi dopo la chiusura, massimo 5 richieste ogni 2 secondi, così scanner e modulo insieme restano sotto i limiti OKX.
- **PC spento:** al riavvio ricostruisce dalle candele 1m cosa è successo ai trade aperti, segnati "ricostruito". Nessun ingresso su occasioni più vecchie di 15 minuti.
- **Avvio:** `avvio.bat` lancia il modulo se `ml/config.yaml` ha `enabled: true`. Il modulo si riavvia da solo e si spegne con lo scanner.
- **File esistenti toccati (5):** `backend/main.py`, `avvio.bat`, `frontend/src/App.tsx`, `TopBar.tsx`, `lib/store.ts`. Ponte e scheda sono file nuovi.
- **Aggiornamento del 29/12/2026 (tappa 4):** il modulo lo lancia e lo sorveglia lo scanner (`backend/ml_ponte.py`), non `avvio.bat`. I prezzi dei trade arrivano dalle candele da 1 minuto via REST, non da una WebSocket: così dal vivo e dopo uno spegnimento il calcolo è lo stesso. Aggiunto “Analizza il trade” nel menu del tasto destro (`Chart.tsx`), chiesto da Leo.
- Ramo git `feature/ml`; si unisce a `main` solo con l'ok di Leo.

## 10. Prove automatiche

1. Futuro tagliato: variabili identiche cancellando tutto ciò che segue.
2. Esiti mescolati: il vantaggio sparisce.
3. Storico e dal vivo danno le stesse variabili.
4. Nessuna sovrapposizione tra allenamento, calibrazione e prova.
5. Trade calcolati a mano, long e short, con costi e funding.
6. A modulo spento, rotto o cancellato lo scanner funziona come prima.
7. Il modulo non contiene né importa codice per ordini reali o chiavi (`backend.live`, `okx.private`, `okx.keys`).
8. Ricostruzione dopo uno spegnimento uguale al percorso seguito dal vivo.

## 11. Tappe

Alla fine di ognuna: prove superate, riepilogo semplice, stop e ok di Leo.

| Tappa | Contenuto | Finita quando |
|---|---|---|
| 1 | Dati crypto e altri asset, controllo qualità | Rapporto su copertura, buchi, asset senza storico |
| 2 | Candidati, variabili, esiti, regole del trade | Prove 1-5 superate |
| 3 | Giudice sui segnali, uscita del modello, misura degli orizzonti | Rapporto con tutti i criteri, per crypto e altri asset |
| 4 | Due conti dal vivo e scheda | Il modulo opera da solo in paper e Leo capisce ogni trade |
| 5 | Idee proprie del modello | Entrano solo se migliorano i criteri |
| 6 | Trade manuali (da 400) e delta reale | Entrano solo se migliorano i criteri |

Se la tappa 3 fallisce si discute prima di proseguire. La tappa 4 può partire comunque, con stato NON SUPERATO: serve a vedere e a misurare, non a guadagnare.

Ogni prova, anche fallita, va in `ml/docs/ESPERIMENTI.md`; il numero di tentativi compare nella scheda.

## 12. Lasciato a chi costruisce

Elenco esatto delle variabili, parametri di LightGBM (fissati prima delle prove), schema delle tabelle, forma delle risposte API, corrispondenza dei nomi OKX/Yahoo, componenti React.
