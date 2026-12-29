# Modulo ML, tappa 4: due conti dal vivo, scheda, "Analizza il trade"

**Goal:** il modulo opera da solo in paper su crypto e altri asset, Leo vede e capisce ogni trade e può chiedere un parere sul proprio col tasto destro.

**Architecture:** processo separato `python -m ml vivo` (127.0.0.1:8001), lanciato e sorvegliato dallo scanner tramite `backend/ml_ponte.py`. Un ciclo aggiorna le candele a ogni quarto d'ora, trova le occasioni con lo stesso codice dello storico, le giudica e aggiorna i trade sulle candele da 1 minuto con `regole.Trade`. La scheda React approvata riceve un solo oggetto (`DatiML`).

**Spec:** `docs/superpowers/specs/2026-12-28-modulo-ml-design.md` (sezioni 4, 5, 7, 8, 9, 10). Anteprima approvata da Leo il 29/12/2026, con due richieste: vale anche per gli altri asset; "Analizza il trade" col tasto destro dopo aver messo rischio, SL e TP.

## Vincoli
- Solo dati pubblici, nessuna chiave, nessun ordine. Mai importare `backend.config/storage/live/okx.private/okx.keys` da `ml/`.
- Mesi sigillati (crypto dal 28/06/2026, altri dal 28/09/2026) mai usati per allenare o misurare.
- Criteri e soglie della sezione 4 e 7 invariati. Massimo 5 richieste OKX ogni 2 secondi.
- A modulo spento, rotto o cancellato lo scanner funziona come prima.

## Decisioni prese qui (prima di vedere risultati)
1. **Versione 1:** stessi modelli e parametri della tappa 3, allenati su tutto il periodo visibile, calibrati sugli ultimi 2 mesi visibili. Niente nuova prova: il verdetto resta quello della tappa 3.
2. **Uscita:** crypto con quella del modello. Altri asset: il principale usa quella di controllo (la tappa 3 non ha dimostrato che il modello aiuti), l'esplorazione quella del modello, così si raccolgono prove.
3. **Prezzi dei trade:** candele 1m dell'X-Perp via REST, passate a `regole.Trade` una alla volta. Sostituisce la WebSocket prevista: dal vivo e ricostruzione dopo uno spegnimento sono lo stesso codice. I prezzi mostrati arrivano dai ticker, ogni 10 secondi.
4. **Segnali e variabili:** candele del perpetual USDT, come nello storico. ATR in percentuale, riportato sul prezzo dell'X-Perp.
5. **Universo:** crypto = le 40 più scambiate del mese che hanno un X-Perp; altri = tutti i 103. Fuori dal principale: BZ, SOFTBANK, US100, US500, XPT (divergono da Yahoo) e chi ha meno di 6 mesi di dati.
6. **Esplorazione:** fra gli scartati ne pesca 1 su 10, con un sorteggio che dipende solo dall'occasione (ripetibile).
7. **Ingressi a caso dal vivo:** da 10 trade chiusi, 20 istanti a caso per trade negli ultimi 30 giorni e dopo, stessa direzione e uscita di controllo su candele 15m, 200 simulazioni.
8. **SOSPESO:** candele più vecchie di 2 quarti d'ora, o scarto di calibrazione oltre 10 punti sugli ultimi 200 trade chiusi.
9. **Riallenamento mensile:** non in questa tappa. Serve prima un periodo nuovo che nessuna versione abbia visto (3 mesi). La scheda lo dice.
10. **"Analizza il trade":** il giudice conosce solo stop a 2 ATR, quindi serve un modello suo. Impara da istanti a caso, lato a caso, SL fra 0,5 e 12 ATR orari e TP fra 0,5 e 30, seguiti sulle candele fino a SL, TP o 10 giorni. Due stime: probabilità di chiudere in utile (con Platt) e guadagno lordo in R (con `Stima`, quindi tirato verso la media se non sa distinguere). I costi si tolgono a parte, con spread e distanza dello stop veri. Prova in avanti sugli stessi blocchi, scritta in `ml/docs/TAPPA4_ANALISI.md`. Il popup mostra sempre anche cosa farebbe il caso, SL/(SL+TP).
11. **Parere sui trade di Leo:** lo stesso modello, con i suoi SL e TP (senza SL: 2 ATR orari). Lo scanner avvisa il modulo a ogni nuova posizione, paper o reale; il parere si scrive una volta sola.

## Review Focus
- PC spento con trade aperti: al riavvio il percorso si ricostruisce e il trade non perde uscite. Prova: `test_conti::test_ricostruzione_uguale_al_vivo`.
- Occasione vista dopo 15 minuti: nessun ingresso. `test_conti::test_troppo_tardi`.
- OKX non risponde o risponde a metà: niente buchi riempiti, il giro dopo recupera, stato SOSPESO se dura. `test_mercato_vivo`.
- SL dal lato sbagliato o mancante nell'analisi: errore chiaro. `test_analisi`.
- Modulo spento: la scheda e il popup lo dicono, lo scanner resta su. `backend/tests/test_ml_ponte.py`.

## Compiti
1. `ml/vivo/modelli.py`: `allena_versione(root, gruppo)`, `Versione.leggi(dir)` con `ingresso(d)`, `tenuta(d)`; `ml/vivo/perche.py`: `motivi(stima, riga)` la cui somma dà l'atteso. Comando `python -m ml versione`.
2. `ml/vivo/analisi.py`: `esito_sl_tp(...)`, `campioni(...)`, `prova(...)`, `allena(...)`, `analizza(...)`. Comando `python -m ml analisi`.
3. `ml/vivo/okx.py` (client limitato), `ml/vivo/orari.py` (borsa aperta), `ml/vivo/mercato.py` (candele vive, universo, mercato).
4. `ml/vivo/archivio.py` (`ml.db`), `ml/vivo/conti.py` (decisione, apertura, percorso), `ml/vivo/motore.py` (ciclo).
5. `ml/vivo/api.py` (oggetto `DatiML`, server HTTP locale), comando `python -m ml vivo`.
6. `backend/ml_ponte.py`: lancia e sorveglia il processo, comandi `ml_stato`, `ml_analizza`, avviso delle posizioni nuove. Una riga in `backend/main.py`.
7. Frontend: `components/ml/Modulo.tsx` (pannello), `Analisi.tsx` (popup), pulsante in `TopBar.tsx`, voce nel menu di `Chart.tsx`.
8. Controlli: variabili dal vivo uguali allo storico; prova di un giro vero; spegnimento e ripartenza; tutte le prove; scanner acceso.
