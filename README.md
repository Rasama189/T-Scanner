# T-Scanner

A trading scanner with real time data indicator and heatmap — scanner OKX EMA9 × VWAP con order flow e paper trading.

Programma locale che scansiona tutti i perpetual OKX in USDT e USDC su candele a 3 minuti, segnala gli incroci EMA9/VWAP confermati dalla chiusura, mostra le news di ogni candidato e offre paper trading con grafico e strumenti di order flow. Nessun ordine arriva mai all'exchange.

La specifica completa è in [SPEC.md](SPEC.md).

## Avvio

**Windows:** doppio clic su `avvio.bat`. La prima volta crea l'ambiente Python e installa le dipendenze (un paio di minuti), poi apre da solo il browser su <http://localhost:8000>. Per fermare il programma chiudi la finestra nera.

**Mac:** `./avvio.sh` dal Terminale (la prima volta: `chmod +x avvio.sh`).

Serve Python 3.11 o superiore. Node.js serve solo se cancelli `frontend/dist` e vuoi ricompilare la dashboard.

All'avvio il programma scarica lo storico di ogni strumento per scaldare EMA e VWAP (circa un minuto per oltre 500 perpetual): la barra in alto mostra "Riscaldamento N/M" finché non è pronto.

## Accensione, spegnimento, stabilità

- **`avvio.bat`** (doppio clic): acceso con una finestra di testo che mostra cosa fa. Chiudendo la finestra si spegne.
- **`avvio-silenzioso.vbs`** (doppio clic): acceso in background, senza finestre, e apre la dashboard. Resta acceso finché non lo spegni.
- **Spegnere:** ⚙ Impostazioni → Programma → "Spegni il programma", oppure doppio clic su `ferma.bat`. Prima di chiudere salva il conto paper.
- **Avvio automatico con Windows:** doppio clic su `avvio-automatico-attiva.bat` (lo toglie `avvio-automatico-disattiva.bat`). Lo scanner parte da solo, in background, a ogni accesso, senza aprire la dashboard: la trovi su http://localhost:8000.

Cosa lo rende stabile:
- se il programma si chiude per un errore, il lanciatore lo riavvia da solo dopo 5 secondi; uno spegnimento voluto invece non viene annullato;
- ogni parte che lavora in background (scansione, registrazione, conto paper, manutenzione) se va in errore lo scrive nel registro e riparte da sola, senza fermare il resto. In Impostazioni → Programma vedi da quanto è acceso e quanti errori ha recuperato;
- non si possono avviare due copie insieme: un secondo avvio apre solo la dashboard di quella già accesa;
- la dashboard si ricollega da sola, e le connessioni a OKX si riaprono da sole dopo una caduta di rete;
- registro dettagliato in `data/logs/scanner.log` (massimo 5 file da 5 MB, i vecchi si cancellano da soli).

Il programma lavora solo finché il PC è acceso e non in sospensione.

## News

Gratuite e senza chiavi: Google News più i feed RSS di CoinDesk, Cointelegraph, Decrypt, The Block e CryptoSlate. Restano solo i titoli delle ultime 24 ore che nominano la moneta, per nome completo (preso da CoinGecko, es. SOL → Solana) o per ticker in maiuscolo.

## Come si usa

- **Preferiti.** Tocca la stella accanto a una coppia (nei segnali, accanto al nome nel grafico o nella ricerca strumenti). La scheda con la stella nella colonna sinistra mostra per ogni preferito prezzo, variazione da 00:00 UTC, se l'ultima chiusura è sopra o sotto il VWAP, la distanza EMA9/VWAP e l'ultimo segnale. Scrivendo nella ricerca di quella scheda puoi aggiungerne di nuovi. I preferiti sono salvati nel programma.
- **Guida degli indicatori.** Nel menu "Indicatori" ogni voce ha un tasto **?**: spiega cos'è, come si legge, come usarlo con i profili segnale e i limiti. Con le frecce passi da un indicatore all'altro.
- **Colonna sinistra · Segnali.** "Attivi" mostra i segnali dell'ultima candela chiusa; restano attivi fino alla chiusura successiva, poi passano nello "Storico". Clic su una riga: lo strumento si apre nel grafico con le sue news. Nello storico puoi mostrare anche gli incroci *non confermati* (registrati ma senza segnale).
- **In posizione (in cima alla colonna sinistra).** Ogni trade paper che apri (ticket, DOM o tasto destro sul grafico) diventa "Entrato" da solo e la coppia resta fissa in cima alla colonna sinistra, qualunque scheda sia aperta, con P&L in USDT e in percentuale. Quando la posizione si chiude (a mano, stop, target o liquidazione) esce da sola e finisce nel diario. Se inverti da long a short, il tracking si chiude e riparte sul nuovo lato. "Uscito" su un trade paper lo chiude a mercato.
- **Entrato.** Apre una finestrella con prezzo e orario precompilati e l'opzione per aprire anche la posizione paper. Da lì lo strumento passa in "Posizioni seguite" (colonna destra) con P&L teorico; a ogni chiusura lo scanner controlla l'uscita e ti avvisa con suono, notifica e riga evidenziata. "Uscito" chiude il tracking e salva nel diario.
- **Il tamburo** (barra in alto) scorre come la carta di un sismografo: le tacche lunghe sono le chiusure a 3 minuti, lo stilo giallo è l'ora attuale, le tacche doppie sotto la linea segnano le chiusure che hanno prodotto segnali. A destra il conto alla rovescia.
- **Grafico.** Candele 3m (15m, 1h, 4h solo per visualizzazione), EMA9, VWAP di sessione, marcatori di segnali/ingressi/uscite. Menu "Indicatori" per footprint (bid/ask, volume, delta), delta e CVD, divergenze, big trades, iceberg, sforzo, volume profile con POC e Value Area 70%, delta profile, TPO, statistiche di sessione, heatmap della liquidità, muri e zone. "Profilo ancorato": trascina sul grafico per un profilo su quell'intervallo.
- **Ordini sul grafico, stile TradingView.** Ogni posizione ha la sua etichetta sulla linea d'ingresso: "−" per chiuderla (secondo clic per confermare), lato Long/Short, quantità e P&L in diretta. Sopra e sotto ci sono le etichette "TP" e "SL": trascinale fuori per mettere target e stop, oppure cliccale per una proposta (stop a 1,5 volte il range medio, target a 2 volte il rischio). Stop e target hanno la loro etichetta con il guadagno o la perdita in USDT a quel prezzo e il "−" per toglierli; si spostano trascinando l'etichetta o la linea. La zona tra ingresso e target è verde, quella fino allo stop è rossa. Gli ordini in attesa hanno la stessa etichetta, con il "−" per annullarli. Senza posizione, tasto destro → "Stop/Target del prossimo ordine qui".
- **Dimensione a rischio fisso.** Nel ticket, "Dimensione → Rischio": scrivi quanto vuoi perdere se il prezzo arriva allo stop (o scegli 0,25–2% del conto) e la quantità viene calcolata da sola, commissioni comprese.
- **Ordini dal grafico.** Tasto destro sul grafico: compra/vendi limite o stop a quel prezzo, sposta stop loss o target. Le linee di stop, target e ordini si **trascinano** col mouse.
- **Colonna destra.** Ticket (mercato, limite, stop, stop limite, SL/TP, leva 1–10x, isolato/cross), DOM (clic = ordine limite, Maiusc+clic = stop), Nastro con velocità delle esecuzioni. Sotto: posizioni seguite, posizioni paper con azioni rapide (pareggio, chiudi metà, annulla ordini, chiudi tutto), ordini in attesa e Diario con statistiche, curva del capitale ed esportazione CSV.
- **Replay.** Pulsante "Replay": scegli strumento, data e velocità (1x = una candela al secondo, 2x, 5x, 10x, o passo a passo) e rivivi lo storico fino a oggi, su qualunque timeframe, come se fosse in diretta: stessi indicatori, segnali dei profili accesi, contesto 4h e open interest, senza mai vedere il futuro. Gli ordini (ticket, tasto destro, linee trascinabili) vanno su un conto di replay separato, con le date simulate nel diario e nelle metriche. "Pausa sui segnali" ferma la riproduzione quando un profilo dà un segnale, "Usa nel ticket" ne copia stop e target. Footprint, delta, big trades e liquidazioni ci sono solo per i periodi in cui lo scanner era acceso e registrava (si conservano 30 giorni); il book passato non esiste, quindi DOM e nastro restano spenti.

## Cose da sapere

- **Orari.** Il grafico e la dashboard mostrano l'ora italiana; la sessione del VWAP riparte alle 00:00 UTC (01:00, o 02:00 con l'ora legale), come TradingView.
- **Volume per il VWAP.** Per i perpetual lineari di OKX il volume in contratti e quello in valuta base differiscono per una costante (`ctVal`), quindi il VWAP risulta identico in entrambi i casi: il punto aperto della specifica si chiude da sé. Resta da fare il confronto manuale con TradingView su 3 strumenti.
- **Order flow.** OKX non fornisce lo storico di trade e book: footprint, delta, CVD, heatmap e big trades esistono solo per lo strumento aperto nel grafico e solo da quando il programma lo registra (in basso a sinistra sul grafico vedi da quando). Le registrazioni si conservano per i giorni impostati (predefinito 30) in `data/scanner.db`.
- **Liquidazioni.** Il programma registra le liquidazioni forzate di tutti i perpetual (canale pubblico OKX) e all'apertura del grafico carica anche le ultime 100. Quadrati rossi = long liquidati, verdi = short liquidati.
- **Open interest.** Pannello sotto il grafico e riquadro che confronta l'ultima ora di open interest con il prezzo, con la lettura (nuovi long, chiusura di short…).
- **Bande del VWAP e livelli di ieri.** ±1σ e ±2σ attorno al VWAP; massimo, minimo, VWAP, POC, VAH e VAL della sessione precedente.
- **15m e 1h nei segnali.** Ogni segnale mostra due etichette: se su 15 minuti e su 1 ora chiusura ed EMA9 stanno dalla parte del segnale rispetto al VWAP (verde = a favore, rosso = contro, giallo = misto).
- **Big trades.** La soglia è automatica per ogni coppia (l'1% delle esecuzioni più grandi delle ultime 3 ore), così le bolle compaiono anche sulle monete piccole. La soglia in uso è scritta in cima al Nastro; in Impostazioni → Order flow puoi tornare a una soglia fissa.
- **Stime.** Iceberg, zone di liquidità, sforzo e prezzo di liquidazione sono stime: OKX non fornisce dati per singolo ordine.
- **Universo.** Lo scanner segue tutti i perpetual globali. Puoi escludere quelli non negoziabili da OKX Europe in Impostazioni → Universo.
- **Commissioni.** I valori predefiniti (maker 0,02%, taker 0,05%) sono il livello base OKX: verifica il tuo livello e aggiornali nelle impostazioni.

## Modulo ML (solo paper)

Un processo a parte che giudica i segnali dello scanner e opera **da solo con soldi finti** su due conti: *principale* (apre solo se il guadagno atteso copre i costi) ed *esplorazione* (pesca a caso fra gli scartati, per controllo). Segue le 40 crypto più scambiate del mese e 103 fra azioni, ETF, indici e materie prime. Non ha chiavi e non può inviare ordini.

- **Pulsante "Modulo ML"** in alto: cosa sta facendo, la storia di ogni trade con i motivi, se sta funzionando, cosa pensa dei tuoi trade, cosa ha imparato.
- **"Analizza il trade"**: metti stop e target nel ticket (o su una posizione aperta), poi tasto destro sul grafico. Mostra quante volte un trade così chiude in utile, quanto pesano i costi e perché. È una media sul passato, non un consiglio.
- **Accenderlo e spegnerlo**: `enabled: true` o `false` in `ml/config.yaml`, poi riavvia lo scanner. Parte e si spegne con lo scanner; se si ferma per un errore riparte da solo. Registro in `data/ml/ml.log`.
- **Stato attuale: NON SUPERATO.** Nella prova storica il guadagno non si distingue dalla fortuna ([rapporto](ml/docs/TAPPA3_GIUDICE.md)). Serve a vedere e misurare, non è una base per usare soldi veri.

Al primo uso: `python -m venv .venv-ml`, `.venv-ml\Scripts\pip install -r ml\requirements.txt`, poi i dati (`python -m ml scarica`, `catalogo`, `contratti`, `yahoo`, `spread`, `occasioni`, `giudice`) e i modelli (`versione`, `analisi`).

## Struttura

```
backend/       server FastAPI, client OKX, indicatori, scanner, paper trading, replay, news, SQLite
frontend/      dashboard React + Vite + TypeScript (compilata in frontend/dist)
ml/            modulo ML: dati, giudice, conti paper (ambiente .venv-ml)
data/          database, configurazione e registrazioni (creata al primo avvio)
```

Test: `.venv\Scripts\python -m pytest backend\tests` e `.venv-ml\Scripts\python -m pytest ml\tests`

Controllo dei calcoli di order flow (profilo, Value Area, CVD, TPO, sforzo): in `frontend/` esegui `node --experimental-strip-types scripts/check-orderflow.ts`

Sviluppo della dashboard: avvia il programma, poi in `frontend/` esegui `npm run dev` e apri <http://localhost:5173>.

## Problemi comuni

- **"OKX scollegato" fisso:** controlla la connessione. Il programma prova IPv4 e IPv6 in parallelo e si ricollega da solo.
- **Nessun suono:** i browser bloccano l'audio finché non clicchi una volta nella pagina.
- **Notifiche del browser:** si attivano dalle Impostazioni → Notifiche; compaiono quando la dashboard è in un'altra scheda.
