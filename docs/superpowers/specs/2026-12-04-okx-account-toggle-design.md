# Interruttore Paper / OKX Reale — design

Data: 2026-12-04 · Stato: in approvazione

## Perché

Leo vuole iniziare a operare sul suo conto OKX vero direttamente dallo scanner, con lo stesso ticket, le stesse
linee sul grafico e gli stessi pannelli che oggi usa sul paper. Vuole passare in un attimo tra paper e conto OKX.
Voleva provare prima sul demo trading di OKX, ma sul suo conto OKX Europa il demo non esiste (né in app né sul sito).
Percorso sostitutivo scelto: **prima una chiave reale in sola lettura** (si verifica tutto tranne l'invio degli ordini),
poi permesso Trade e prime prove fatte da Leo con un tetto minuscolo.

## Obiettivi

- Un interruttore a due posizioni nella barra in alto: **Paper / Reale**.
- Ticket, ordine rapido dal grafico, DOM, linee degli ordini/SL/TP sul grafico e pannello posizioni/ordini lavorano
  sul conto scelto.
- Sul conto OKX funziona tutto quello che fa il paper: mercato, limite, stop market, stop limit, SL/TP agganciati
  all'ordine o alla posizione, spostare ordini/SL/TP trascinando la linea, annullare, pareggio, chiudi metà,
  chiudi tutto; saldo, disponibile, margine usato, posizioni con PnL, prezzo di liquidazione.
- Aggiornamenti in tempo reale dal WebSocket privato OKX (approccio scelto, vedi sotto).
- Il conto **Reale** è impossibile da non notare.

## Non obiettivi (v1)

- Diario, Metriche e "Entrato automatico" (tracking dei segnali) per i conti OKX: restano solo per il paper.
  La cronologia vera è quella di OKX. (Possibile seguito.)
- Spot, futures a scadenza, opzioni: solo i perpetual SWAP lineari che lo scanner già usa.
- Modalità posizione long/short (hedge): solo modalità **net**.
- Replay: resta sempre sul conto replay paper, l'interruttore non lo tocca.

## Anti-obiettivi (sarebbe un fallimento anche se funziona)

- Un ordine reale partito senza che Leo si accorgesse di essere sul Reale.
- Le chiavi API che finiscono su GitHub, nei log, nel browser o vengono lette da Claude.
- Un ordine più grande del tetto impostato.
- Claude che piazza ordini reali durante i test.

## Decisioni di Leo

1. **Demo prima** — non possibile (niente demo su OKX Europa). Sostituto: **chiave reale in sola lettura prima**,
   poi Trade con tetto 5–10 USDT per le prime prove di Leo. Interruttore a due posizioni Paper / Reale.
2. **Leva e margine come nel paper**: si usano `paper.leverage` (1–10) e `paper.margin_mode` delle Impostazioni.
   Prima di ogni ordine lo scanner allinea leva e modalità su OKX per quella coppia.
3. **Conferma solo per gli ordini nuovi sul Reale**. Trascinare linee, annullare, chiudere, pareggio: senza conferma.
   
4. **Chiavi scritte da Leo nello scanner**, nel dialogo "Collega account" (oggi disattivato in Metriche).
5. **Collegamento in tempo reale** (WebSocket privato) — vedi Approcci.

## Approcci considerati

| | Approccio | Pro | Contro |
|---|---|---|---|
| **1 (scelto)** | Ordini via REST firmato, stato da WebSocket privato OKX (`account`, `positions`, `orders`, `orders-algo`), rilettura completa via REST a ogni (ri)connessione | Eseguiti e SL scattati visibili subito, notifiche come nel paper | Più codice: login firmato, riconnessione |
| 2 | Solo REST, polling ogni 2 s | Semplice | Fino a 2 s di ritardo, consuma i limiti di frequenza |
| 3 | Libreria ccxt | Meno codice di firma | Dipendenza grossa, nasconde contratti e ordini condizionati; il progetto ha già il suo client OKX |

## Sola lettura

- Se la chiave reale non ha il permesso Trade (rilevato da `okx_test` / primo errore di permesso), il conto Reale
  funziona per **guardare** (saldo, posizioni, ordini, aggiornamenti) ma ticket, ordine rapido, DOM e azioni sono
  disattivati con la scritta "Chiave in sola lettura". È la fase in cui Claude verifica il collegamento con i dati
  veri senza alcun rischio.
- Il supporto demo (intestazione `x-simulated-trading`) resta nel livello di firma, nascosto, nel caso OKX lo
  attivi per l'EEA in futuro; non compare nell'interfaccia.

## Sicurezza (proposta accettata nella conversazione)

- **Indicatore**: con Reale attivo, bordo rosso attorno a tutta la finestra, barra in alto
  "CONTO REALE · soldi veri", pulsanti del ticket rossi pieni con scritto "REALE". Il saldo nella barra in alto mostra il saldo del conto scelto con l'etichetta giusta.
- **Tetto per ordine**: nuova impostazione `okx.max_order_usdt` (valore nozionale = quantità × prezzo). Applicata
  **nel backend** a ogni ordine nuovo sul Reale che apre o aumenta una posizione (gli ordini solo-riduzione e le
  chiusure non sono limitati). Oltre il tetto: errore, l'ordine non parte. *Scelta del builder:* valore iniziale
  10 USDT, modificabile da Leo nelle Impostazioni.
- **Conferma**: sul Reale ogni ordine nuovo (Ticket, ordine rapido dal grafico, DOM) apre un dialogo con coppia,
  lato, tipo, quantità, prezzo/trigger, valore in USDT, leva e margine, SL/TP. Il backend rifiuta gli ordini
  `okx_real` senza `confirmed: true` (seconda barriera).
- **Riavvio in Paper**: la scelta del conto non viene salvata; a ogni apertura della pagina si parte da Paper.
- **Reale disattivato** nell'interruttore finché la chiave non è presente e il collegamento non è riuscito.

## Chiavi API

- Leo crea su OKX le chiavi con permessi **Lettura + Trade**, **mai Prelievo**, legate al suo IP. Il dialogo
  lo ricorda con un testo.
- File `data/okx_keys.json` (la cartella `data/` è già in `.gitignore`), **separato** da `config.json` così
  `config.public()` non può mai includerle per errore:
  `{"real": {"key", "secret", "passphrase"}}`.
  *Scelta del builder:* i valori sono **cifrati con Windows DPAPI** (legati all'utente Windows di Leo, via ctypes,
  nessuna dipendenza nuova). Il file in chiaro non contiene mai le chiavi, quindi nessuno strumento che legge
  file (Claude compreso) le vede; il programma le decifra solo in memoria. Claude non apre comunque mai il file.
- Comandi hub: `okx_keys_set(env, key, secret, passphrase)`, `okx_keys_delete(env)`,
  `okx_link_status()` → `{real: {set, connected, can_trade, error, acct_ok, pos_mode}}`,
  `okx_test(env)` (legge saldo e configurazione del conto, nessun ordine).
- Il browser riceve solo "chiave presente" e lo stato; i campi del dialogo si svuotano dopo il salvataggio.
  Le chiavi non compaiono mai nei log (né nei messaggi d'errore).
- Il server ascolta solo su `127.0.0.1` (già così), quindi le chiavi viaggiano solo dentro il PC.

## Host OKX

- Conti EEA (Leo): REST `https://eea.okx.com`. Fonte: FAQ API EEA di OKX.
- Demo: non disponibile per EEA; il livello di firma sa comunque aggiungere `x-simulated-trading: 1` (testato).
- WebSocket privato: host EEA (reale e demo) da verificare dal builder sulla documentazione OKX; tenerli in
  costanti in `backend/config.py`. I dati di mercato pubblici restano su `www.okx.com` come oggi.

## Come funziona (backend)

- `backend/okx/private.py`: firma (`OK-ACCESS-SIGN` = base64(HMAC-SHA256(secret, ts + METHOD + path?query + body))),
  timestamp ISO in UTC con millisecondi, intestazioni, client REST privato (con limiti di frequenza) e WebSocket
  privato (login firmato, ping, riconnessione, iscrizione a `account`, `positions`, `orders`, `orders-algo`
  per `instType=SWAP`).
- `backend/live/okx_account.py` (`OkxAccount`, istanza `real`): tiene lo stato ricevuto da OKX e
  produce lo **stesso snapshot del paper** (`name, balance, equity, available, used_margin, day_pnl, positions, orders`),
  con quantità in valuta base. Push sullo stesso canale `paper` con `name = okx_real`.
- I comandi esistenti `order`, `cancel`, `modify`, `sltp`, `position_action` passano a `OkxAccount` quando
  `account` è `okx_real`. Il paper non cambia.
- **Quantità**: contratti = qty / `ctVal`, arrotondati per difetto a `lotSz`; sotto `minSz` → errore chiaro.
  Nei pannelli: qty base = contratti × `ctVal`.
- **Mappatura ordini**:
  - mercato / limite → `POST /api/v5/trade/order` (`tdMode` = margine scelto, modalità net senza `posSide`),
    con SL/TP in `attachAlgoOrds` (`slTriggerPx`/`slOrdPx=-1`, `tpTriggerPx`/`tpOrdPx=-1`).
  - stop market / stop limit → `POST /api/v5/trade/order-algo` `ordType=trigger` (`orderPx=-1` o il limite),
    con SL/TP in `attachAlgoOrds`. *Scelta del builder:* se OKX non accetta SL/TP agganciati a un trigger, sui
    conti OKX quella combinazione viene **rifiutata** con un messaggio chiaro (niente SL/TP "da piazzare dopo",
    che lascerebbe una posizione reale senza stop se lo scanner è chiuso).
  - SL/TP della posizione: come nel paper, **uno SL e un TP per posizione**, implementati come algo
    `conditional`/`oco` di chiusura intera della posizione (`closeFraction=1`, segue la dimensione). *Scelta del
    builder:* un ordine nuovo con SL/TP parte con `attachAlgoOrds` (protetto da OKX subito, anche a scanner chiuso);
    quando l'ordine è eseguito lo scanner piazza prima lo SL/TP di posizione con quei prezzi e **solo dopo** annulla
    gli SL/TP agganciati (mai un momento senza stop). Se la posizione ne aveva già uno, quello nuovo lo sostituisce
    (come `_execute` del paper). Modifica, trascinamento e pareggio: amend se possibile, altrimenti piazza il nuovo
    e poi annulla il vecchio.
  - `modify` → `amend-order` (prezzo limite) o `amend-algos` (trigger).
  - `cancel` → `cancel-order` o `cancel-algos`; gli id nello snapshot portano il tipo (es. `o:123`, `a:456`).
  - chiudi tutto → `close-position`; chiudi metà → mercato `reduceOnly` metà contratti (arrotondati a `lotSz`);
    pareggio → SL della posizione al prezzo medio; annulla ordini → tutti gli ordini e algo della coppia.
- **Leva/margine**: prima di ogni ordine che apre/aumenta, se la leva o la modalità in cache per la coppia sono
  diverse dalle Impostazioni → `set-leverage`. Se OKX rifiuta (es. posizione aperta in un'altra modalità),
  l'ordine non parte e l'errore si vede.
- **Configurazione conto** (letta da `okx_test` e alla connessione): livello conto (lo spot semplice non può
  operare sui perpetual → messaggio chiaro), modalità posizione. Se è "long/short", il dialogo lo dice e offre
  "Passa a net" (solo senza posizioni e ordini aperti).
- **Ordini fatti fuori dallo scanner** (app/sito OKX), decisione di Leo: **lo scanner li gestisce tutti**. Compaiono
  nel pannello ordini e sul grafico; "Annulla ordini" annulla tutti gli ordini e algo della coppia; impostare,
  spostare o portare in pareggio lo SL/TP di posizione sostituisce gli SL/TP di posizione esistenti sulla coppia
  (anche quelli messi dall'app). Se sulla coppia ci sono più TP o SL parziali, il pannello li mostra come ordini
  normali, ciascuno trascinabile e annullabile.
- **Eventi**: eseguiti e chiusure dal WebSocket → stesse notifiche/toast del paper (`paper_event`), con il nome
  del conto. Errori OKX tradotti in italiano dove noti (margine insufficiente, quantità, ecc.).

## Come funziona (frontend)

- Nuovo stato `trading: 'paper' | 'okx_real'` nello store (non salvato). Un selettore unico
  `activeAccount(s)` = `replay` se il replay è attivo, altrimenti `live` per Paper o il conto OKX: sostituisce i
  ~6 punti che oggi calcolano `replay.active ? 'replay' : 'live'` (Chart, AccountPanel, Ticket, Dom, Positions).
- TopBar: interruttore Paper / Reale; saldo e P&L del conto scelto.
- Dialogo "Collega account": campi chiave/segreto/passphrase, "Salva", "Prova collegamento",
  "Elimina"; dopo il salvataggio solo "chiave presente ✓".
- Dialogo di conferma ordine reale (componente unico usato da Ticket, grafico e DOM).
- Classe `acct-real` su `body` per bordo e barra.

## Test e verifica

- Test backend (pytest, nessuna chiamata di rete): firma con vettore noto, intestazioni (demo header presente solo
  sul demo), host EEA, conversione qty → contratti e arrotondamenti, mappatura di ogni tipo d'ordine nel corpo JSON,
  tetto dell'ordine, rifiuto `okx_real` senza `confirmed`, chiavi assenti da `public()`/`okx_link_status`.
- Test con un finto server OKX (risposte e messaggi WebSocket registrati) per ordini, SL/TP, chiusure, errori.
- Verifica nel browser integrato con la **chiave reale in sola lettura** inserita da Leo: interruttore, bordo rosso,
  saldo/posizioni/ordini veri, aggiornamenti in tempo reale, pulsanti d'ordine disattivati, dialogo di conferma
  (aperto e annullato). **Claude non invia mai ordini reali**; le prime prove d'ordine le fa Leo con tetto 5–10 USDT.
- Commit e push su `main` (Rasama189/T-Scanner), riavvio dello scanner con il metodo WMI.

## Lasciato al builder

- Host del WebSocket privato EEA (reale/demo) e dettagli esatti dei campi OKX: verificarli sulla documentazione.
- Struttura interna dei file, gestione dei limiti di frequenza, aspetto dei dialoghi (coerente con lo stile esistente).
- Valore iniziale del tetto: 10 USDT (Leo lo alza quando si fida).
