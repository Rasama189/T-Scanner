# Modulo ML, tappa 5: idee proprie del modello

**Goal:** il giudice propone da solo dei trade, senza aspettare un segnale dello scanner. Entrano nei conti solo se migliorano i criteri della sezione 7.

**Spec:** `docs/superpowers/specs/2026-12-28-modulo-ml-design.md`, sezioni 4, 7, 10, 11.

**Scritto e salvato su git prima di allenare qualunque modello di questa tappa.**

## Regole fissate prima dei risultati
1. **Cos'è un'idea.** A ogni chiusura della candela di riferimento, per ogni asset seguibile, due candidati: long e short, fonte `idea`. Crypto: candela da 4 ore, solo nei mesi in cui la moneta era fra le 40 più scambiate. Altri asset: candela da 1 giorno. Motivo della scelta: con lo stop a 2 ATR di candele lunghe i costi pesano meno. Nessun'altra durata viene provata.
2. **Regole del trade** invariate: stop 2 ATR, uscita di controllo, uscita del modello sulle crypto e di controllo sugli altri (esito della tappa 3), costi e funding uguali.
3. **Modelli.** Stessi tipi, parametri, variabili, prudenza `b` e blocchi della tappa 3, ma allenati sulle idee. Quelli dei segnali restano quelli della tappa 3, senza modifiche. Per imparare si usa un'idea ogni 8 (crypto) e una ogni 4 (altri), sorteggiate con l'id: idee vicine sono quasi uguali. In prova si giudicano **tutte**.
4. **Conto di prova.** Lo stesso conto principale simulato riceve segnali e idee insieme: soglia 0,05 R, rischio 1%, 5 posti, uno per asset, 3 volte il capitale, precedenza al voto più alto.
5. **Regola di ammissione, per gruppo (crypto, altri).** Le idee entrano solo se il conto con segnali e idee, rispetto al conto con i soli segnali:
   - supera **più criteri** dei 7;
   - **non perde** nessun criterio già superato;
   - ha il **limite basso** dell'intervallo del criterio 1 più alto.
   Tutte e tre, altrimenti restano fuori anche dall'esplorazione.
6. **Criterio 4 (caso):** per ogni trade preso, ingressi a caso con lo stesso asset, lato, blocco, candela e uscita. **Criterio 5:** meglio di tutti i segnali, di tutte le idee sorteggiate e dello stesso conto senza giudice (soli segnali).
7. **Un solo tentativo per gruppo.** Nessun ritocco dopo i risultati. Tutto in `ml/docs/ESPERIMENTI.md`, il numero di tentativi sale nella scheda.
8. **Mesi sigillati chiusi.** Se un gruppo superasse tutti e 7 i criteri non li apro da solo: si aprono una volta sola, quindi lo decide Leo.
9. Si riportano anche le sole idee e le idee senza segnali, solo come informazione: non decidono.

## Compiti
1. `ml/giudice/idee.py`: `trova(barre, classe, universo)`, `sorteggiata(id, gruppo)`, costruzione e prova per gruppo, `ammessa(prima, dopo)`. Prove in `ml/tests/test_idee.py`: nessuna idea su candele non chiuse, due lati per chiusura, sorteggio ripetibile, regola di ammissione, id che non si confondono con quelli dei segnali.
2. `casuali.pesca_col_modello` accetta la cartella dei modelli e quella di lavoro.
3. Comando `python -m ml idee [--gruppo] [--passo]`, rapporto `ml/docs/TAPPA5_IDEE.md`.
4. Controlli: esiti mescolati, uscite rifatte minuto per minuto, conto coerente, stesso conto dei soli segnali identico alla tappa 3.
5. Decisione: se ammesse, si aggiungono al ciclo dal vivo; se no, il codice resta spento e la scheda racconta il tentativo.
