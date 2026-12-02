# Scanner Crypto OKX EMA9/VWAP – Specifiche di progetto

2026-12-01 · @Leo

## Panoramica

Un programma da avviare sul PC di Leo che scansiona tutti i perpetual OKX in USDT e USDC su candele a 3 minuti e segnala gli incroci EMA9/VWAP. Mostra le news di ogni candidato e offre paper trading con grafico e strumenti di order flow. Tutte le funzioni vanno consegnate insieme: nessun rilascio a fasi.

**Nel progetto (v1):**
- Scanner su tutti i perpetual OKX quotati in USDT e USDC, con segnali di acquisto/vendita e di uscita.
- News per ogni candidato: titolo, fonte, orario e link (nessun riassunto per ora).
- Tasto "Entrato" che fa seguire la posizione allo scanner fino al segnale di uscita.
- Paper trading integrato stile TradingView, con impostazioni configurabili, diario e replay.
- Strumenti di order flow ispirati a DeepCharts (footprint, delta/CVD, volume profile, heatmap, DOM, big trades).
- Dashboard web locale, aperta nel browser del PC.

**Rimandato a versioni successive:**
- Azioni USA ed europee (servono fornitori di dati a pagamento: Alpaca ~99 $/mese per gli USA, Twelve Data ~99 $/mese per l'Europa).
- Riassunti delle news in italiano tramite IA (API Anthropic).
- Ordini reali sull'exchange: il programma dà solo segnali e simula operazioni.

**Come usare questo documento:** è la specifica da passare a Claude Code. Conviene salvarlo nella cartella del progetto come `SPEC.md` e chiedere a Claude Code di leggerlo prima di scrivere codice, seguendo il piano a fine documento.

## Strategia

I segnali nascono dall'incrocio tra EMA9 e VWAP di sessione su candele a 3 minuti, valutato solo sull'ultima candela chiusa. I valori devono coincidere con quelli di TradingView sugli stessi strumenti OKX.

**Indicatori**

| 

Indicatore | 

Parametri | 

Calcolo |
| 

EMA | 

9 periodi, sorgente close | 

Come `ta.ema` di TradingView: alpha = 2 / (9 + 1) |
| 

VWAP | 

Ancorato alla sessione, sorgente (O+H+L+C)/4 | 

Somma(prezzo × volume) / somma(volume) dall'inizio della sessione |
| 

Timeframe | 

3 minuti | 

Candele OKX `3m`, solo quelle chiuse (`confirm = 1`) |
- **Sessione:** riparte ogni giorno alle 00:00 UTC (01:00 ora italiana, 02:00 con l'ora legale), come TradingView per le crypto.
- **Volume per il VWAP:** il volume in contratti/valuta base fornito da OKX. Da verificare in fase di test che il risultato coincida con TradingView.
- **Riscaldamento EMA:** scaricare almeno 200 candele storiche per strumento all'avvio, così il valore iniziale non influisce.

**Regole**

| 

Segnale | 

Condizione sull'ultima candela chiusa |
| 

Acquisto (long) | 

EMA9 incrocia il VWAP dal basso verso l'alto **e** la candela chiude sopra l'EMA9 |
| 

Vendita (short) | 

EMA9 incrocia il VWAP dall'alto verso il basso **e** la candela chiude sotto l'EMA9 |
| 

Uscita da long | 

Una candela successiva all'ingresso chiude sotto l'EMA9 |
| 

Uscita da short | 

Una candela successiva all'ingresso chiude sopra l'EMA9 |
- **Incrocio:** stessa logica di `ta.crossover` / `ta.crossunder` di TradingView (candela precedente da un lato, candela attuale dall'altro).
- **Incrocio senza conferma:** nessun segnale. Viene solo registrato nel log come "non confermato", utile per valutare in seguito se la conferma serve.
- **Uscita:** viene controllata solo per le posizioni segnate con il tasto "Entrato" (vedi sezione Scanner).

## Dati e fonti

Tutti i dati di mercato arrivano dalle API pubbliche di OKX (v5) e le news da CryptoPanic: nessun costo e nessuna chiave per i prezzi.

| 

Dato | 

Fonte OKX | 

Uso |
| 

Elenco strumenti | 

REST `GET /api/v5/public/instruments?instType=SWAP`, filtrati per regola di settlement/quotazione USDT e USDC, stato `live` | 

Universo dello scanner, aggiornato ogni ora |
| 

Candele storiche 3m | 

REST `market/candles` e `market/history-candles` | 

Riscaldamento indicatori, replay, grafico |
| 

Candele live 3m | 

WebSocket business, canale `candle3m` | 

Scanner e grafico |
| 

Trade singoli | 

WebSocket public, canale `trades` (prezzo, quantità, lato aggressore) | 

Footprint, delta, CVD, big trades, Time & Sales |
| 

Book ordini | 

WebSocket public, canale `books` (fino a 400 livelli) | 

Heatmap della liquidità, DOM, muri |
| 

Ticker, funding, open interest | 

WebSocket public, canali `tickers`, `funding-rate`, `open-interest` | 

Info nel pannello strumento |
- **Limiti:** rispettare i rate limit documentati da OKX. Le sottoscrizioni WebSocket vanno distribuite su più connessioni se gli strumenti sono molti, con riconnessione automatica e ping ogni 25 secondi.
- **Trade e book solo sullo strumento aperto nel grafico:** sottoscriverli per centinaia di coppie insieme appesantirebbe troppo il PC.
- **Storico order flow:** OKX non fornisce lo storico completo dei trade e del book. Footprint e heatmap si costruiscono da quando il programma è acceso e vanno salvati su disco per accumulare storico.

**News**
- **CryptoPanic API gratuita:** serve un token gratuito e la dicitura "Powered by CryptoPanic" nella sezione news. Filtro per la valuta base dello strumento (es. `SOL` da `SOL-USDT-SWAP`), ultime 24 ore.
- **Riserva:** Google News RSS con il nome della moneta, se CryptoPanic non restituisce nulla.
- **Mostrato:** titolo, fonte, orario, link e, se presente, il sentiment di CryptoPanic.

**Da verificare: cosa può negoziare un utente italiano.** Da utente dello Spazio Economico Europeo, Leo accede a OKX Europe. I derivati sono offerti come "X-Perps", su un elenco di strumenti più ristretto di quello globale e con leva massima 10x (fonte). L'API pubblica globale elenca anche perpetual non negoziabili dall'Italia: vedi i punti aperti.

## Scanner e tracking delle posizioni

Ogni 3 minuti, alla chiusura della candela, lo scanner valuta tutti gli strumenti e pubblica i nuovi segnali. Le posizioni segnate con "Entrato" restano sotto controllo finché non scatta l'uscita.

**Ciclo di scansione**
- Alla chiusura di ogni candela 3m (minuti :00, :03, :06… UTC) aggiorna EMA9 e VWAP di ogni strumento con la candela chiusa.
- Applica le regole d'ingresso. Ogni segnale contiene: orario, strumento, direzione, prezzo di chiusura, EMA9, VWAP, volume 24h.
- Per ogni nuovo segnale cerca le news e le allega alla riga.
- Mostra il segnale in cima alla lista "Segnali", con notifica del browser e suono.
- Un segnale è "attivo" solo fino alla chiusura della candela successiva, poi passa nello storico.
- Se una candela non arriva (disconnessione), la recupera via REST prima di calcolare.

**Tasto "Entrato"**
- Ogni segnale ha il tasto "Entrato". Premendolo si apre una finestrella con prezzo e orario di ingresso (precompilati) e l'opzione "Apri anche la posizione in paper trading".
- Da quel momento lo strumento passa nella lista "Posizioni seguite", con P&L teorico in tempo reale.
- A ogni candela chiusa controlla la regola di uscita. Quando scatta: notifica, suono e riga evidenziata con "Segnale di uscita".
- Il tasto "Uscito" chiude il tracking e salva l'operazione nel diario.
- Gli strumenti senza "Entrato" non vengono seguiti.
- Le posizioni seguite si salvano su disco e sopravvivono al riavvio del programma.

**Filtri**

Nessun filtro nella v1. La dashboard prevede comunque un pannello filtri vuoto (volume minimo, solo USDT/solo USDC, solo long/solo short), pronto per aggiungerli in seguito.

## Paper trading

Un conto virtuale per esercitarsi sui prezzi reali di OKX, con ordini direttamente dal grafico come su TradingView. Nessun ordine arriva mai all'exchange.

**Impostazioni (tasto ⚙ nella dashboard)**

| 

Impostazione | 

Valori | 

Predefinito |
| 

Saldo iniziale | 

Qualsiasi importo in USDT | 

10.000 USDT |
| 

Leva | 

1x–10x, il massimo offerto da OKX Europe agli utenti italiani | 

1x |
| 

Modalità margine | 

Isolato o cross | 

Isolato |
| 

Commissioni maker / taker | 

Percentuali modificabili | 

Livello base OKX, da verificare sul sito |
| 

Funding | 

Applica il funding rate reale dello strumento alle posizioni aperte | 

Attivo |
| 

Esecuzione ordini a mercato | 

Al miglior prezzo del book (bid/ask), non all'ultimo prezzo | 

Attivo |
| 

Reset conto | 

Azzera saldo, posizioni e storico | 

– |

**Ordini e gestione**
- Tipi di ordine: a mercato, limite, stop market, stop limite.
- Stop loss e take profit collegati alla posizione (OCO), impostabili all'apertura o dopo.
- Linee di ingresso, stop e target trascinabili sul grafico. Il prezzo di liquidazione stimato è visibile quando la leva è sopra 1x.
- Azioni rapide: breakeven, chiudi metà, chiudi tutto, cancella ordini.
- Pannello posizioni: dimensione, prezzo medio, margine, P&L realizzato e non, prezzo di liquidazione.

**Diario e statistiche**
- Ogni operazione chiusa viene salvata con: strumento, direzione, ingresso, uscita, durata, commissioni, P&L, segnale di origine (se aperta da "Entrato").
- Statistiche: win rate, profit factor, P&L medio vinto e perso, drawdown massimo, curva del capitale.
- Esportazione in CSV.

**Replay**
- Riproduce le candele storiche di uno strumento dalla data scelta, a velocità 1x, 2x, 5x, 10x o candela per candela.
- Durante il replay il paper trading funziona normalmente, su un conto di replay separato da quello live.
- EMA9, VWAP e segnali si ricalcolano come in tempo reale. Footprint e heatmap sono disponibili solo per i periodi registrati mentre il programma era acceso.

## Order flow (ispirato a DeepCharts)

Il grafico del paper trading mostra, oltre a EMA9 e VWAP, gli strumenti di order flow di DeepCharts che si possono ricostruire con i dati gratuiti di OKX. Ogni strumento si attiva o disattiva dal menu indicatori. Nomi e grafica sono nostri: è un'ispirazione, non una copia.

| 

Strumento | 

Stato | 

Note di implementazione |
| 

Bid/Ask Footprint | 

Incluso | 

Volume aggressore in acquisto e in vendita per livello di prezzo dentro ogni candela, dal canale `trades` |
| 

Volume Footprint | 

Incluso | 

Volume totale per livello di prezzo |
| 

Delta Footprint | 

Incluso | 

Acquisti meno vendite per livello |
| 

Delta per candela e CVD | 

Incluso | 

Pannello sotto il grafico; CVD azzerato a inizio sessione |
| 

Divergenze di delta | 

Incluso | 

Segnala quando prezzo e CVD fanno massimi/minimi in direzioni opposte |
| 

Volume Profile di sessione | 

Incluso | 

Con POC, Value Area 70%, VWAP |
| 

Profilo ancorato | 

Incluso | 

Su un intervallo scelto trascinando sul grafico |
| 

Delta Profile | 

Incluso | 

Delta per livello di prezzo sull'intervallo |
| 

TPO | 

Incluso | 

Lettere per periodo da 30 minuti, single print, initial balance |
| 

Big Trades | 

Incluso | 

Bolle sui trade sopra una soglia impostabile |
| 

Time & Sales | 

Incluso | 

Nastro delle esecuzioni, grandi trade evidenziati |
| 

Speed of Tape | 

Incluso | 

Trade al secondo, periodo impostabile (predefinito 10) |
| 

Heatmap della liquidità | 

Incluso | 

Dal canale `books`, colore per quantità in attesa a ogni prezzo nel tempo |
| 

DOM | 

Incluso | 

Scala prezzi con bid, ask e volume scambiato; ordini paper cliccando sui livelli |
| 

Muri di liquidità | 

Incluso | 

Livelli con quantità molto sopra la media del book |
| 

Statistiche di sessione | 

Incluso | 

Initial balance (prima ora), range del giorno, % chiusure al rialzo, estensione del range |
| 

Iceberg ed esecuzioni aggregate | 

Approssimato | 

Stima da ricariche ripetute allo stesso prezzo; OKX non fornisce dati per singolo ordine (MBO) |
| 

Indicatori proprietari (Effort, Zones, Flow…) | 

Approssimato | 

Versioni nostre: sforzo sul volume (volume alto, range stretto) e zone di liquidità |
| 

GEX / gamma | 

Escluso | 

Richiede dati opzioni, non disponibili per la gran parte delle crypto |
| 

Trade copier | 

Escluso | 

Serve a copiare ordini su conti reali, non ha senso in paper trading |

**Limite:** tutto ciò che dipende da `trades` e `books` esiste solo per lo strumento aperto nel grafico e solo da quando il programma lo registra.

## Architettura tecnica

Un programma Python gira sul PC, si collega a OKX e alle fonti di news, salva tutto in un database locale e serve la dashboard nel browser.

I dati entrano da sinistra. La dashboard riceve aggiornamenti e invia comandi (ordini, "Entrato", impostazioni) sulla stessa connessione WebSocket.

| 

Parte | 

Tecnologia |
| 

Backend | 

Python 3.11+, FastAPI, uvicorn, tutto asincrono |
| 

Connessione OKX | 

`websockets` e `httpx` (asincroni) |
| 

Calcoli | 

numpy |
| 

Database | 

SQLite in un file locale, nessuna installazione |
| 

Frontend | 

React + Vite + TypeScript |
| 

Grafico | 

TradingView Lightweight Charts (open source) + canvas personalizzato per footprint, heatmap e profili |
| 

Comunicazione | 

WebSocket tra programma e browser |

**Struttura delle cartelle**
```
scanner-okx/
  SPEC.md              questo documento
  README.md            guida d'uso in italiano
  avvio.bat / avvio.sh avvio con doppio clic
  backend/
    main.py            server FastAPI e WebSocket verso il browser
    okx/               client REST, WebSocket, elenco strumenti
    indicators/        EMA, VWAP, footprint, CVD, profili
    scanner/           regole, segnali, posizioni seguite
    paper/             motore ordini, conto, diario, replay
    news/              CryptoPanic, Google News RSS
    storage/           database SQLite e registrazione order flow
    tests/
  frontend/
    src/components/    segnali, grafico, ticket, DOM, diario, impostazioni
    src/chart/         livelli grafici di order flow
  data/                database e registrazioni (fuori da git)
```

- **Avvio:** un doppio clic su `avvio.bat` (Windows) o `avvio.sh` (Mac) avvia il programma e apre `http://localhost:8000`.
- **Spazio su disco:** le registrazioni di trade e book crescono nel tempo. Nelle impostazioni c'è quanti giorni conservarle (predefinito 30).
- **Configurazione:** impostazioni e token CryptoPanic in un file `config` locale, mai nel codice.

## Interfaccia della dashboard

Una sola pagina web locale, in italiano e con tema scuro, divisa in tre zone: segnali a sinistra, grafico al centro, conto e posizioni a destra.

**Barra superiore**
- Stato connessione OKX (verde/rosso), numero di strumenti scansionati, orario della prossima chiusura 3m con conto alla rovescia.
- Saldo paper, P&L del giorno, tasto ⚙ Impostazioni.

**Colonna sinistra – Segnali**
- Tab "Attivi" e "Storico". Ogni riga mostra strumento, direzione (verde long, rosso short), orario, prezzo, distanza EMA/VWAP e il numero di news trovate.
- Clic sulla riga: apre lo strumento nel grafico e le news sotto. Tasto "Entrato" sulla riga.
- Ricerca per strumento.

**Centro – Grafico**
- Candele 3m (con possibilità di cambiare timeframe solo per la visualizzazione), EMA9, VWAP, marcatori dei segnali passati.
- Menu indicatori per accendere footprint, profili, heatmap, CVD e gli altri strumenti di order flow.
- Ordini paper dal grafico, linee trascinabili, comandi replay.
- Sotto il grafico: news dello strumento selezionato (titolo, fonte, orario, link).

**Colonna destra – Conto**
- Ticket d'ordine (tipo, quantità, leva, stop, target), DOM e Time & Sales a schede.
- Posizioni seguite ("Entrato") con P&L e avviso di uscita, posizioni paper aperte, ordini in attesa.
- Tab "Diario" con statistiche e curva del capitale.

**Notifiche**

Notifica del browser e suono per: nuovo segnale, segnale di uscita su posizione seguita, stop o target paper eseguito, disconnessione. Ogni tipo si può disattivare dalle impostazioni.

## Piano di sviluppo con Claude Code

Il programma si consegna completo, ma Claude Code lo costruisce in passi verificabili, nell'ordine sotto. Ogni passo si chiude con i suoi test prima di passare al successivo.
- **Struttura del progetto:** cartelle, dipendenze, avvio con un solo comando, pagina vuota della dashboard.
- **Indicatori:** EMA9 e VWAP di sessione con test su dati di esempio, poi confronto manuale con TradingView su 3 strumenti.
- **Connessione OKX:** elenco strumenti, candele storiche e live, riconnessione automatica.
- **Scanner e segnali:** regole d'ingresso e uscita, lista segnali, notifiche.
- **News:** CryptoPanic + Google News RSS allegati ai segnali.
- **"Entrato" e posizioni seguite**, salvate su database.
- **Grafico:** candele, EMA9, VWAP, marcatori dei segnali.
- **Paper trading:** impostazioni, ordini, SL/TP, linee trascinabili, diario, statistiche.
- **Order flow:** trade e book live, footprint, delta/CVD, profili, heatmap, DOM, big trades, statistiche di sessione.
- **Replay.**
- **Rifinitura:** gestione errori, prestazioni con tutti gli strumenti, guida d'uso in italiano (`README.md`).

**Criteri di accettazione**
- EMA9 e VWAP coincidono con TradingView (OKX perpetual, 3m) entro lo 0,05% su almeno 3 strumenti per una giornata intera.
- I segnali compaiono entro 10 secondi dalla chiusura della candela per tutti gli strumenti.
- Ogni segnale di ingresso e di uscita corrisponde a quanto si vede sul grafico TradingView.
- Il programma resta acceso 24 ore senza bloccarsi e si riconnette da solo dopo una caduta di rete.
- Posizioni seguite, conto paper e diario si conservano dopo un riavvio.
- Il P&L paper include commissioni e funding ed è corretto su esempi calcolati a mano.
- Footprint e CVD coincidono con la somma dei trade registrati.
- Si avvia con un solo comando (o doppio clic) e la dashboard si apre da sola nel browser.

**Punti aperti**
- **Universo degli strumenti:** scansionare tutti i perpetual globali di OKX o solo quelli negoziabili da OKX Europe? Verificare dall'account di Leo quali strumenti vede e se l'API pubblica europea li elenca.
- **Sistema operativo del PC** (Windows o Mac), per lo script di avvio.
- **Commissioni reali** del livello di Leo su OKX, da inserire come predefinite.
- **Token CryptoPanic** gratuito da creare.
- **Unità di volume per il VWAP** (contratti o valuta base) da confermare nel test con TradingView.

**Sviluppi futuri**
- Riassunti delle news in italiano con l'API di Anthropic.
- Azioni USA (Alpaca) ed europee (Twelve Data).
- Filtri sui segnali e backtest della strategia sullo storico.
- Notifiche su Telegram.
