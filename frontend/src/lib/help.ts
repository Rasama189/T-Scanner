// Guida degli indicatori: cos'è, come si legge, come usarlo con i profili segnale attivi, limiti.
// I numeri citati (soglie, periodi) sono quelli usati davvero dal programma.

export interface Help {
  title: string
  kind: 'prezzo' | 'registrato' | 'book' | 'stima' | 'sessione' | 'diretta'
  what: string
  read: string[]
  use: string[]
  limits?: string
}

export const KIND_LABEL: Record<Help['kind'], string> = {
  prezzo: 'Dalle candele',
  registrato: 'Dai trade registrati',
  book: 'Dal book registrato',
  stima: 'Stima',
  sessione: 'Dalla sessione',
  diretta: 'In tempo reale',
}

export const HELP: Record<string, Help> = {
  ema: {
    title: 'EMA',
    kind: 'prezzo',
    what: 'Media mobile esponenziale delle ultime N chiusure (9 di default, modificabile con “Modifica”). Dà più peso alle candele recenti (con 9 periodi ogni nuova chiusura pesa il 20%), quindi segue il prezzo da vicino. È calcolata come ta.ema di TradingView: stesso valore che vedi lì sugli stessi perpetual OKX.',
    read: [
      'La linea chiara sul grafico. Prezzo sopra l’EMA e EMA che sale: spinta rialzista di breve. Prezzo sotto e EMA che scende: spinta ribassista.',
      'Più il prezzo si allontana dall’EMA, più il movimento è “tirato”: spesso torna a toccarla.',
      'Un’EMA piatta e attraversata di continuo indica un mercato laterale: gli incroci lì valgono poco.',
    ],
    use: [
      'Trend 1h: il segnale nasce quando l’EMA9 attraversa il VWAP sulle candele da un’ora, con la candela che chiude oltre l’EMA9, il prezzo dal lato giusto dell’EMA200 e il VWAP inclinato nella stessa direzione.',
      'L’EMA lunga (200) fa da filtro di trend anche per il Ritorno al VWAP 1h: si comprano solo gli eccessi sotto il VWAP quando il prezzo è sopra l’EMA200, e si vendono quelli sopra quando è sotto.',
      'L’EMA non decide le uscite: il Trend 1h esce con lo stop mobile o con stop e target in ATR (come scegli nella scheda Profili), gli altri profili con stop e target propri.',
      'Con “Modifica” puoi cambiare i periodi della linea sul grafico (per esempio 21 o 50): i segnali dei profili restano calcolati con i loro periodi.',
    ],
    limits: 'Su candele molto ampie l’EMA reagisce in ritardo. Il valore della candela in formazione cambia finché la candela non chiude: lo scanner usa solo candele chiuse.',
  },
  vwap: {
    title: 'VWAP e bande',
    kind: 'sessione',
    what: 'Prezzo medio ponderato per i volumi da inizio sessione: per ogni candela si prende (apertura + massimo + minimo + chiusura) / 4 e lo si pesa con il suo volume. Riparte ogni giorno alle 00:00 UTC (01:00 in Italia, 02:00 con l’ora legale), come TradingView per le crypto.',
    read: [
      'La linea azzurra. È il “prezzo giusto” della giornata secondo chi ha scambiato: sopra il VWAP comandano i compratori, sotto i venditori.',
      'Nelle prime ore della sessione il VWAP si muove molto; più avanza la giornata, più diventa stabile e rispettato.',
      'Il prezzo che torna sul VWAP e rimbalza è un classico punto di ripartenza del trend.',
      'Bande (si accendono e spengono col pulsante “bande” accanto alla voce): linee a 1 e 2 deviazioni standard sopra e sotto il VWAP, sugli stessi prezzi e volumi. Tra −1σ e +1σ il prezzo è “normale” per la sessione; oltre ±2σ è tirato e spesso torna verso il VWAP; in un trend forte cammina lungo la banda ±1σ senza tornare al VWAP.',
    ],
    use: [
      'Trend 1h: l’altra metà del segnale (incrocio EMA9/VWAP), più la pendenza del VWAP sulle ultime 10 candele come filtro.',
      'ORB New York: il breakout del range d’apertura vale solo se chiude dal lato giusto del VWAP (sopra per i long, sotto per gli short).',
      'Ritorno al VWAP 1h: il VWAP è il target. Il segnale scatta quando una candela si allontana oltre 2 ATR dal VWAP e chiude girando verso di lui.',
      'Nelle prime ore dopo le 00:00 UTC il VWAP è ancora giovane: il Ritorno al VWAP non dà segnali nelle prime 2 ore della sessione.',
      'Un breakout dell’ORB New York nato già oltre +2σ è un ingresso tardivo: rischio di ritorno al VWAP prima del target.',
      'Con “Modifica” cambi in un’unica finestra la linea del VWAP e le bande (per esempio ±1,5σ e ±2,5σ) e accendi la terza banda, di partenza a ±3σ: il prezzo ci arriva di rado, quasi solo nei movimenti violenti.',
    ],
    limits: 'Riparte ogni giorno, quindi non compare con candele giornaliere e settimanali. Per i perpetual lineari di OKX il volume in contratti e quello in valuta base differiscono di una costante, quindi il VWAP è lo stesso in entrambi i casi.',
  },
  volume: {
    title: 'Volume',
    kind: 'prezzo',
    what: 'Quantità scambiata in ogni candela, in contratti OKX. Le barre in basso sul grafico sono verdi se la candela ha chiuso in rialzo, rosse se in ribasso.',
    read: [
      'Volume che cresce nella direzione del movimento: il movimento ha partecipazione.',
      'Rottura di un livello con volume basso: più probabile che sia falsa.',
      'Picco di volume dopo una lunga discesa o salita: spesso è esaurimento o assorbimento (vedi “Sforzo sul volume”).',
    ],
    use: [
      '3 soldati/corvi 15m e ORB New York vogliono un volume almeno 1,5 volte la media delle 20 candele precedenti sulla candela del segnale: senza volume il pattern o il breakout valgono poco.',
      'Nella lista segnali trovi anche il volume 24 ore della coppia: sotto qualche milione di dollari spread e slittamento mangiano buona parte del vantaggio misurato nel backtest.',
    ],
  },
  tradeMarks: {
    title: 'Trade eseguiti',
    kind: 'prezzo',
    what: 'Le tue operazioni sul conto che stai usando (Paper o Reale, e Replay durante il replay) segnate sul grafico della coppia, all’ora e al prezzo in cui sono avvenute.',
    read: [
      'Badge “Entry” al prezzo d’ingresso: verde se era un long (sotto il prezzo), rosso se era uno short (sopra il prezzo). Compare anche per la posizione ancora aperta.',
      'Badge “Exit” al prezzo d’uscita con il motivo (TP preso, SL preso, chiusa a mano, liquidata…) e il risultato netto dell’operazione: verde se positivo, rosso se negativo.',
      'Linea tratteggiata dall’ingresso all’uscita, verde o rossa secondo il risultato.',
    ],
    use: [
      'Rivedi dove sei entrato e uscito rispetto a VWAP, profili e livelli: è il modo più rapido per capire se gli stop erano nel posto giusto.',
    ],
    limits: 'Il risultato è quello del diario, al netto di commissioni e funding. Sul conto reale OKX non dice se a chiudere è stato lo stop o il target: il programma confronta il prezzo d’uscita con l’ultimo stop e target che ha visto su quella posizione; se non li ha visti (posizione aperta e chiusa a programma spento) lo deduce dal risultato, positivo = TP, negativo = SL. Si spegne da Indicatori → Trade eseguiti.',
  },
  markers: {
    title: 'Segnali, ingressi e uscite',
    kind: 'prezzo',
    what: 'Marcatori sul grafico ricalcolati sullo storico con le stesse regole dello scanner, più le tue posizioni seguite.',
    read: [
      'Freccia verde “L” sotto la candela: segnale long confermato. Freccia rossa “S” sopra: segnale short.',
      'Cerchio chiaro “Entrato”: candela in cui hai segnato l’ingresso.',
      'Quadrato giallo “Uscita”: candela che ha fatto scattare la regola d’uscita su una posizione seguita, anche se poi l’hai chiusa.',
    ],
    use: [
      'Il grafico mostra i segnali del profilo che lavora su quel timeframe: 15m per 3 soldati/corvi e ORB New York, 1h per Trend 1h e Ritorno al VWAP, 4h per AlphaTrend 4h, 1D per i Triple RSI. Stop e target suggeriti compaiono come linee tratteggiate.',
      'Scorri all’indietro per vedere come sono andati i segnali precedenti sulla stessa coppia: è il modo più rapido per capire se in quel momento il profilo funziona su quello strumento.',
      'Molti segnali alternati a breve distanza = mercato laterale: meglio aspettare.',
    ],
    limits: 'Le frecce compaiono solo sul timeframe del profilo (15m, 1h, 4h o 1D) e solo per i profili accesi. Sul 3m non ci sono più segnali.',
  },
  emaCloud: {
    title: 'EMA cloud',
    kind: 'prezzo',
    what: 'Due “nuvole”, ognuna è l’area fra due medie mobili esponenziali sulla chiusura: verde quando la media corta sta sopra la lunga, rossa quando sta sotto. La nuvola veloce (5 e 12 candele) segue i movimenti brevi, la lenta (34 e 50) la tendenza. Periodi, colori e riempimento si cambiano con “Modifica”.',
    read: [
      'Nuvola lenta verde e prezzo sopra: tendenza al rialzo. Rossa e prezzo sotto: al ribasso.',
      'Più la nuvola è larga, più la tendenza è forte; quando si stringe e cambia colore la tendenza sta girando.',
      'In tendenza i ritracciamenti tornano spesso dentro la nuvola veloce: è lì che si cerca l’ingresso, a favore della nuvola lenta.',
      'Nuvole sottili, intrecciate, che cambiano colore spesso: mercato laterale, i segnali di tendenza perdono affidabilità.',
    ],
    use: [
      'Da sola dà la direzione e la zona; il momento d’ingresso conviene confermarlo con il prezzo sul VWAP o su un livello del volume profile e con delta/CVD che smettono di spingere contro.',
      'Chiusura del prezzo dall’altra parte della nuvola lenta: la tendenza è finita, uscita per chi la seguiva.',
    ],
    limits: 'Calcolata sulle candele del timeframe del grafico caricate: le prime 50 candele dello storico non hanno ancora la nuvola lenta. Non è (ancora) un profilo dello scanner: non dà segnali né avvisi.',
  },
  hlAvg: {
    title: 'Canale medio',
    kind: 'prezzo',
    what: 'Due linee: la rossa è la media dei minimi delle ultime X candele, la verde è la media dei massimi. Insieme formano un canale attorno al prezzo. Si possono aggiungere una seconda media dei massimi e una seconda dei minimi (480 candele da 1h all’inizio, colori più chiari), ognuna con timeframe, periodi e colore suoi, da accendere o spegnere. Le etichette LONG e SHORT segnano le rotture delle prime due linee confermate dal volume. EXIT segna il ritorno del prezzo oltre la linea scelta per l’uscita, con un margine. Il rettangolo fra il prezzo di entrata e quello di uscita è verde se il trade ha guadagnato e rosso se ha perso, tolti i costi (0,07% per lato all’inizio, modificabili); finché il trade è aperto è grigio e arriva al prezzo di adesso. Con “Modifica” si scelgono il timeframe (quello del grafico, la sessione dalle 00:00 UTC o uno specifico, per esempio 4h su un grafico 15m), il numero di candele X (42 da 1h all’inizio), i colori e lo spessore.',
    read: [
      'Prezzo fra le due linee: si muove nella sua fascia abituale.',
      'Chiusure sopra la verde: il prezzo sta sopra la media dei massimi recenti, spinta al rialzo. Chiusure sotto la rossa: spinta al ribasso.',
      'LONG: il prezzo ha superato le prime due linee (senza aspettare la chiusura, oppure in chiusura se lo scegli in “Modifica”) e, su quella o entro le 2 successive, il volume ha superato la media delle 3 candele prima. Le seconde medie contano solo se in “Modifica” accendi “Le seconde medie filtrano i segnali”. L’etichetta sta sotto la candela che ha portato il volume.',
      'SHORT: lo stesso al contrario, sotto le linee; l’etichetta sta sopra la candela. I tre numeri, uguali per i due segnali, si cambiano con “Modifica”.',
      'Accanto a LONG, SHORT ed EXIT c’è il prezzo di entrata o di uscita: per l’entrata il primo prezzo dopo il segnale, per l’uscita al tocco il valore della linea. Non comprende commissioni e slippage. Con “Mostra le etichette” in “Modifica” si nascondono tutte: linee e rettangoli dei trade restano.',
      'Un’operazione alla volta: dopo un LONG o uno SHORT non compaiono altri segnali finché il trade non si chiude, a EXIT o allo SL.',
      'SL: ogni trade ha il suo stop loss, a 2 ATR (14 candele del grafico) dal prezzo di entrata: sotto per un LONG, sopra per uno SHORT. Il prezzo è scritto accanto all’entrata e la linea tratteggiata lo segna finché il trade è aperto. Se il prezzo lo tocca prima di EXIT, anche nelle candele iniziali protette, il trade si chiude lì e compare l’etichetta SL. Se il prezzo salta oltre lo stop vale il primo prezzo disponibile. Distanza e colore si cambiano da “Modifica”.',
      'Rientro: se dopo EXIT il prezzo è ancora oltre le linee, una delle candele dopo con volume sopra la media dà un nuovo LONG o SHORT nello stesso verso, senza un’altra rottura. Se intanto il prezzo torna fra le linee serve di nuovo una rottura. Si spegne da “Modifica”.',
      'EXIT: dopo un LONG il prezzo è sceso 0,7 ATR sotto la prima linea verde; dopo uno SHORT è salito 0,7 ATR sopra la prima linea rossa. Non serve aspettare la chiusura, tranne nelle prime 3 candele del trade: lì un picco non basta. Margine e candele si cambiano da “Modifica”. Con “Modifica” si può tornare all’uscita in chiusura o usare la seconda linea.',
      'Seconde medie con più periodi: mostrano il canale più lento, utile per capire se la rottura va a favore del movimento più ampio.',
      'Linee che si allontanano: candele più ampie, volatilità in aumento. Linee che si avvicinano: mercato più calmo.',
    ],
    use: [
      'X piccolo segue il prezzo da vicino e dà più incroci; X grande è più lento e più stabile.',
      'In tendenza la linea opposta al movimento (la rossa se si sale, la verde se si scende) si può guardare come zona di ritracciamento.',
    ],
    limits: 'La media comprende la candela in corso, quindi l’ultimo punto si muove finché la candela non chiude. Con un timeframe più corto di quello del grafico contano solo le candele chiuse. Con “Sessione” X non si usa e la linea riparte ogni giorno. I segnali compaiono solo sul grafico, con un ritardo di pochi minuti (la candela più corta su cui si segue il prezzo): non sono un profilo dello scanner, non mandano avvisi. Le regole iniziali sono state scelte per riprodurre 14 trade disegnati a mano su BTC 4h fra novembre e dicembre 2026: su quel periodo combaciano per costruzione. Su BTC 4h dal 2021 a fine 2026, le regole iniziali guadagnano poco, con tre anni su cinque in perdita; sul grafico 1h perdono.',
  },
  alphaTrend: {
    title: 'AlphaTrend',
    kind: 'prezzo',
    what: 'Indicatore di KivancOzbilgic (TradingView): una linea che fa da stop mobile. Con il momentum rialzista (MFI a 28 candele, calcolato su (massimo + minimo + chiusura) / 3 e pesato per i volumi, sopra 50) la linea sta sotto le candele, a 0,2 × ATR dal minimo, e può solo salire o restare ferma. Con il momentum ribassista sta sopra, a 0,2 × ATR dal massimo, e può solo scendere. L’ATR qui è la media semplice del true range, come nello script originale. Parametri predefiniti come il tuo TradingView; si cambiano con “Modifica”.',
    read: [
      'Linea azzurra = AlphaTrend; linea rossa = la stessa linea 2 candele prima. Riempimento verde quando AlphaTrend sale rispetto a 2 candele fa, rosso quando scende.',
      'BUY: la linea ricomincia a salire (supera il suo valore di 2 candele prima). SELL: ricomincia a scendere. I segnali si alternano sempre: dopo un BUY il prossimo è un SELL.',
      'Tratti piatti: il momentum ha girato ma il prezzo non ha ancora confermato (la linea non salta dall’altra parte del prezzo, aspetta). Sono le fasi di incertezza.',
      'I segnali sul grafico compaiono solo a candela chiusa: su TradingView quelli della candela in corso possono comparire e sparire (sono gli alert “Potential”).',
    ],
    use: [
      'Test su tutti i perpetual OKX (288 crypto e 256 azioni; giornaliero dal 2020, 4h dal dicembre 2024; parametri scelti sulla prima parte e verificati sull’ultima; commissioni 0,05% per lato, funding escluso).',
      'Con i tuoi parametri (0,2 e 28) e uscita quando la candela tocca le linee non c’è vantaggio sull’insieme delle crypto: profit factor 0,91 in verifica sul 4h e 0,90 sul giornaliero. BTC giornaliero, che andava bene, è un’eccezione.',
      'Variante migliore sul 4h: long e short, solo dal lato giusto dell’EMA200, moltiplicatore 1,0, periodo 42, uscita con stop mobile a 4 ATR. Profit factor 1,35 in selezione e 1,30 in verifica, 7 trimestri su 8 in utile, 170 crypto su 270 in utile; le varianti vicine (moltiplicatore 0,5–1,5) reggono allo stesso modo.',
      'Sul giornaliero regge long e short con uscita al segnale opposto (moltiplicatore 1,0, periodo 28): profit factor 2,23 in selezione e 1,12 in verifica (1,19 sulle 100 crypto più scambiate), ma con trimestri molto alterni e il 2026 in perdita fino all’ultimo trimestre.',
      'Solo long funziona nei mercati in salita e crolla in quelli in discesa: nel test vinceva fino a metà 2025 e perdeva dopo.',
      'Sulle azioni OKX (storico di meno di un anno) nessuna variante ha retto con continuità.',
    ],
    limits: 'Il profilo AlphaTrend 4h dello scanner usa la variante migliore del test (moltiplicatore 1,0, periodo 42, EMA200, stop mobile a 4 ATR) con in più un target a 8 ATR, che nel test non cambia il risultato medio; non i parametri del grafico: quelli del grafico si cambiano con “Modifica” e servono solo a guardare. Calcolato sulle candele OKX del timeframe del grafico: piccole differenze da TradingView sono possibili all’inizio dello storico caricato, finché la linea non si è assestata.',
  },
  ctx4h: {
    title: 'Contesto 4h',
    kind: 'prezzo',
    what: 'Una fascia sottile sul bordo basso del grafico che dice in che regime è lo strumento sulle candele da 4 ore, qualunque timeframe tu stia guardando. Usa le due regole del profilo AlphaTrend 4h: la chiusura rispetto all’EMA200 e il verso di AlphaTrend (moltiplicatore 1,0, periodo 42). In ogni istante vale l’ultima candela 4h già chiusa: la fascia cambia colore solo alle chiusure delle 00, 04, 08, 12, 16 e 20 UTC, mai a candela aperta.',
    read: [
      'Verde: chiusura 4h sopra l’EMA200 e AlphaTrend girato al rialzo. Rosso: chiusura sotto l’EMA200 e AlphaTrend girato al ribasso.',
      'Grigio: i due non concordano (per esempio prezzo ancora sopra l’EMA200 ma AlphaTrend già girato al ribasso). È la fase di passaggio o di laterale.',
      'Nessuna fascia: lo strumento ha meno di 200 candele da 4 ore (circa 33 giorni di storia) e l’EMA200 non esiste ancora.',
      'La scritta in basso a sinistra dice lo stato di adesso. La stessa informazione compare come etichetta “4h” su ogni segnale (verde = segnale a favore, rosso = contro, giallo = misto) e su ogni operazione del diario, riferita al momento dell’apertura.',
    ],
    use: [
      'È l’unica condizione che ha retto nei test: sui 10 perpetual principali (gennaio 2025 – dicembre 2026) AlphaTrend 4h con l’EMA200 ha reso in media +0,21R per operazione con commissioni, funding e slittamento; senza l’EMA200 il vantaggio sparisce (+0,03R).',
      'Non è un segnale e non è provato che aiuti sui timeframe corti: il filtro EMA200 applicato al 3m non aveva reso positiva la regola EMA9/VWAP. Serve a misurarlo sulle tue operazioni.',
      'Nel diario il riquadro “Contesto 4h all’apertura” divide le operazioni in a favore, contro e misto, con numero, netto e percentuale di vinte: dopo qualche decina di operazioni si vede se andare con il 4h ti rende di più.',
      'Per X-Perp e future in USD il contesto viene dal perpetual USDT della stessa moneta, che ha lo stesso andamento.',
    ],
    limits: 'Il vantaggio di AlphaTrend 4h è incerto anche sul suo timeframe: l’errore sulla media arriva a toccare lo zero e pochi trade molto grandi fanno tutto il profitto. Sulle azioni OKX nessuna variante ha retto. Il contesto si calcola sulle ultime 800 candele da 4 ore (circa 4 mesi): operazioni e segnali più vecchi restano senza etichetta.',
  },
  pivots: {
    title: 'Pivot swing',
    kind: 'prezzo',
    what: 'Segna le candele pivot degli swing: uno swing high è una candela col massimo più alto delle 5 candele prima e delle 5 dopo, uno swing low quella col minimo più basso. Funziona come ta.pivothigh e ta.pivotlow di TradingView; le candele a sinistra e a destra si cambiano con “Modifica”.',
    read: [
      'Triangolo rosso sopra la candela = swing high (massimo locale). Triangolo verde sotto = swing low (minimo locale). Accanto il prezzo del pivot.',
      'Linea tratteggiata piena: livello ancora intatto, arriva fino al bordo destro. Linea più tenue a puntini: livello già rotto, si ferma sulla candela che l’ha superato.',
      'Massimi e minimi via via più alti = struttura rialzista; più bassi = ribassista. La rottura dell’ultimo swing contrario segnala che la struttura sta cambiando.',
    ],
    use: [
      'Gli swing intatti sono livelli naturali per stop (sotto l’ultimo swing low per un long, sopra l’ultimo swing high per uno short) e per i target.',
      'Più candele a sinistra e a destra = solo gli swing importanti; meno = anche quelli piccoli.',
      'Nessun profilo dello scanner usa ancora i pivot: è uno strumento di lettura.',
    ],
    limits: 'Un pivot si conferma solo quando sono chiuse le candele a destra (5 di default): non compare sulla candela del massimo o del minimo ma qualche candela dopo, e non viene mai ridisegnato. Calcolato sulle candele caricate del timeframe del grafico.',
  },
  footprint: {
    title: 'Footprint',
    kind: 'registrato',
    what: 'Radiografia di ogni candela: quanto è stato scambiato a ogni livello di prezzo, separando chi ha comprato a mercato (aggressore in acquisto) da chi ha venduto a mercato. Si costruisce dai singoli trade di OKX.',
    read: [
      'Allarga le candele (trascina l’asse del tempo o usa la rotella): le celle compaiono quando c’è spazio, i numeri quando le candele sono larghe.',
      'Bid/Ask: in ogni colonna, casella rossa a sinistra = vendite a mercato, casella verde a destra = acquisti a mercato, per livello (intestazione VEND. / ACQ. in cima). Più la casella è accesa, più volume. La candela sta sul bordo sinistro della colonna e si ingrossa quando zoomi.',
      'Con il footprint visibile la heatmap resta attenuata sullo sfondo, per non coprire i numeri.',
      'Bordo giallo: il POC della candela, il livello con più volume.',
      'Bordo verde o rosso: squilibrio diagonale (3:1 di default, si cambia con “Modifica”) — gli acquisti a un livello superano di 3 volte le vendite al livello sotto (o viceversa). Più squilibri in fila = una parte domina.',
      'Modalità Volume: solo il totale per livello. Modalità Delta: acquisti meno vendite per livello, verde se prevalgono gli acquisti.',
    ],
    use: [
      'Sulla candela di un breakout dell’ORB New York o di un 3 soldati, squilibri in acquisto in fila (per un long) confermano che i compratori hanno spinto davvero; squilibri in vendita al massimo avvertono che qualcuno sta assorbendo.',
      'Nessun profilo usa il footprint in automatico: è un controllo visivo prima di premere “Entrato”.',
    ],
    limits: 'OKX non fornisce lo storico dei trade: il footprint esiste solo per i periodi registrati dal programma (lo vedi in alto a destra sul grafico). Il programma registra sempre la coppia aperta nel grafico, i preferiti, le posizioni seguite e quelle del conto Paper (fino a 40 coppie), finché è acceso. Le candele senza trade registrati restano candele normali, senza celle. Si disegna con candele da 3, 5, 15 e 30 minuti (con 1h e oltre le celle sarebbero illeggibili); con 30m serve molto zoom. Per X-Perp e future in USD i trade vengono dal perpetual USDT della stessa moneta (prezzi riportati in scala), perché sugli X-Perp si scambia poco: lo indica “dati da …” in alto sul grafico.',
  },
  volFootprint: {
    title: 'Volume footprint',
    kind: 'registrato',
    what: 'Accanto a ogni candela, un istogramma orizzontale del volume scambiato a ogni livello di prezzo dentro quella candela. Mostra dove si è concentrata l’attività, non solo quanto. Si costruisce dai singoli trade di OKX registrati dal programma, come il footprint bid/ask.',
    read: [
      'La candela diventa stretta e le barre partono dal suo lato destro: più lunga la barra, più volume a quel prezzo (lunghezza relativa alla barra più lunga della stessa candela).',
      'Colore della prevalenza: barra del colore rialzista dove gli acquisti a mercato superano le vendite, del colore ribassista dove prevalgono le vendite. Segue i colori delle candele scelti nelle Impostazioni.',
      'La barra più accesa è il POC della candela, il prezzo con più volume. Ingrandendo molto compare anche il volume delle barre principali.',
      'Le barre compaiono appena le candele hanno un minimo di spazio (meno zoom del footprint bid/ask). Si alterna con il footprint bid/ask: accendere uno spegne l’altro.',
    ],
    use: [
      'POC nella parte bassa di una candela di segnale long, con barre del colore rialzista: i compratori hanno lavorato vicino al minimo, buona conferma (al contrario per lo short).',
      'Molto volume al massimo di una candela long, con barre del colore ribassista: qualcuno vende in forza lì; spesso quel prezzo fa da resistenza e può essere un target più vicino di quello del profilo.',
      'È un controllo visivo: nessun profilo lo usa in automatico.',
    ],
    limits: 'Esiste solo per i periodi registrati (lo vedi in alto a destra sul grafico): le candele senza trade registrati restano candele normali. Si disegna con candele da 3, 5, 15 e 30 minuti (con 1h e oltre le celle sarebbero illeggibili); con 30m serve molto zoom. Per X-Perp e future in USD i trade vengono dal perpetual USDT della stessa moneta (prezzi riportati in scala), perché sugli X-Perp si scambia poco: lo indica “dati da …” in alto sul grafico.',
  },
  cvd: {
    title: 'Delta per candela e CVD',
    kind: 'registrato',
    what: 'Il delta è acquisti a mercato meno vendite a mercato in ogni candela. Il CVD (Cumulative Volume Delta) è la somma dei delta dall’inizio della sessione (azzerato alle 00:00 UTC). Sono nel pannello sotto il grafico: barre per il delta, linea gialla per il CVD.',
    read: [
      'Barra verde alta: in quella candela hanno dominato gli acquisti aggressivi. Rossa: le vendite.',
      'CVD che sale insieme al prezzo: il rialzo è sostenuto da acquisti reali.',
      'Prezzo che sale con CVD piatto o in discesa: il rialzo è fatto da poco volume o da venditori passivi che si ritirano, quindi è fragile (vedi Divergenze).',
    ],
    use: [
      'Per un breakout dell’ORB New York o un segnale Trend 1h long vuoi un delta positivo sulla candela del segnale e il CVD in salita nelle candele prima.',
      'Nel test sui trade OKX (BTC, ETH, SOL, 92 giorni) aggiungere la conferma del delta al breakout della sessione di New York non ha migliorato i risultati: usalo come controllo, non come regola.',
      'Durante una posizione seguita, un CVD che si gira contro di te è un avviso precoce, prima che scatti lo stop.',
    ],
    limits: 'Funziona su ogni timeframe, dai trade registrati. Le candele senza trade registrati restano vuote nel pannello. Per X-Perp e future in USD i trade vengono dal perpetual USDT della stessa moneta (prezzi riportati in scala), perché sugli X-Perp si scambia poco: lo indica “dati da …” in alto sul grafico.',
  },
  divergences: {
    title: 'Divergenze di delta',
    kind: 'registrato',
    what: 'Segnala quando prezzo e CVD vanno in direzioni opposte. Il programma cerca massimi e minimi “a pivot” (più alti/bassi delle 3 candele prima e dopo; il numero si cambia con “Modifica”) nella stessa sessione e li confronta con il CVD negli stessi punti.',
    read: [
      'Linea rossa tratteggiata sopra due massimi, “div. ribassista”: il prezzo ha fatto un massimo più alto ma il CVD un massimo più basso. Gli acquisti si stanno esaurendo.',
      'Linea verde sotto due minimi, “div. rialzista”: minimo più basso del prezzo con CVD più alto. Le vendite si stanno esaurendo.',
    ],
    use: [
      'Una divergenza contraria appena prima di un segnale (ribassista prima di un long) è un motivo per entrare più piccolo o aspettare.',
      'Da sola non basta: nel test sui trade OKX una strategia di sola divergenza di CVD, con target al VWAP, perdeva (profit factor 0,34 in verifica). Per questo non è un profilo.',
    ],
    limits: 'Un pivot è confermato solo 3 candele dopo (o quante ne hai scelte), quindi la divergenza compare con un po’ di ritardo. Serve il CVD registrato su entrambi i punti.',
  },
  bigTrades: {
    title: 'Big trades',
    kind: 'registrato',
    what: 'Bolle sul grafico per le esecuzioni grandi. Trade dello stesso lato nello stesso millisecondo vengono uniti, perché sono un unico ordine a mercato che ha “mangiato” più livelli.',
    read: [
      'Bolla verde: grande acquisto a mercato. Rossa: grande vendita. La grandezza è in proporzione all’importo in dollari, rispetto alla bolla più grande in vista: una da 1 milione è più piccola di una da 4 (l’importo è scritto dentro le più grandi, che per farcelo stare non scendono sotto una grandezza minima).',
      'La soglia è automatica per ogni coppia: conta come big trade l’1% delle esecuzioni più grandi delle ultime 3 ore (con pochi dati, una stima dal volume delle 24 ore). Così funziona sia su BTC sia sulle monete piccole. La soglia in uso è scritta in cima al Nastro; in Impostazioni → Order flow puoi passare a una soglia fissa.',
      'Zoomando indietro (candele strette) le bolle di ogni candela si uniscono in un solo cerchio: grande quanto il totale dei big trade, posto al loro prezzo medio, con la quota di acquisti e di vendite mostrata secondo lo stile scelto (anello, contorno, piena o torta). Zoomando avanti tornano le bolle singole.',
      'Con “Modifica” scegli soglia (multiplo di quella della coppia) o valore minimo in dollari, solo acquisti o solo vendite, colori, stile e grandezza.',
    ],
    use: [
      'Big trade a favore nella candela del segnale: qualcuno di grosso è entrato nella stessa direzione.',
      'Big trade contrari che non muovono il prezzo: c’è un compratore (o venditore) passivo che assorbe, spesso un livello che tiene.',
      'Nel test sui trade OKX seguire i big trade netti sull’1h con stop mobile è stato l’unico uso dell’order flow con un risultato positivo (profit factor 1,34 in verifica), ma su 3 coppie e pochi trade: non è un profilo, guardalo come conferma.',
    ],
    limits: 'Su ogni timeframe vedi le grandi esecuzioni registrate per lo strumento aperto, anche delle ore precedenti: dallo storico arrivano solo quelle sopra la soglia della coppia (al massimo le 3000 più grandi), quindi un filtro più basso della soglia non si può avere. Per X-Perp e future in USD i trade vengono dal perpetual USDT della stessa moneta (prezzi riportati in scala), perché sugli X-Perp si scambia poco: lo indica “dati da …” in alto sul grafico.',
  },
  icebergs: {
    title: 'Iceberg (stima)',
    kind: 'stima',
    what: 'Ordini nascosti che mostrano nel book solo una piccola parte e si ricaricano. Il programma li stima: se a un prezzo, entro 15 secondi, viene eseguito più di 2,5 volte la quantità massima mai visibile a quel prezzo, lì c’è probabilmente un iceberg.',
    read: [
      'Rombo giallo con “iceberg?” al prezzo stimato. Se gli aggressori compravano, l’iceberg è in vendita (resistenza); se vendevano, è in acquisto (supporto).',
    ],
    use: [
      'Un iceberg in vendita appena sopra un segnale long è un ostacolo vicino, prima del target a 2R del profilo: valuta di uscire prima.',
      'Un iceberg in acquisto sotto la tua entrata long è un riferimento per lo stop (subito sotto).',
    ],
    limits: 'È una stima: OKX non pubblica i singoli ordini (dati MBO), quindi possono esserci falsi positivi, soprattutto su coppie poco liquide. Gli iceberg si rilevano solo mentre il grafico è aperto e non vengono salvati: ricaricando la pagina ripartono da zero. Sugli X-Perp il book è quello dell’X-Perp ma i trade vengono dal perpetual USDT, molto più scambiato: lì la stima è poco affidabile.',
  },
  effort: {
    title: 'Sforzo sul volume (stima)',
    kind: 'stima',
    what: 'Candele con molto volume ma poco movimento: volume oltre 1,8 volte la media delle ultime 20 candele e range sotto 0,6 volte la media. Tanto sforzo, poco risultato: qualcuno sta assorbendo.',
    read: [
      'Cerchietto giallo sopra la candela.',
      'Dopo una salita: i venditori assorbono gli acquisti, possibile fine del rialzo. Dopo una discesa: i compratori assorbono, possibile minimo.',
    ],
    use: [
      'Una candela di sforzo contro la tua posizione aperta è un campanello d’allarme.',
      'Da sola non dà un vantaggio: nel test sui trade OKX l’assorbimento (volume alto, range stretto, delta contro la chiusura) era raro e in perdita. Usala come contesto, non come ingresso.',
    ],
    limits: 'Versione nostra dell’idea “effort vs result”, non una copia di indicatori proprietari.',
  },
  profile: {
    title: 'Volume profile di sessione',
    kind: 'sessione',
    what: 'Istogramma orizzontale sul lato destro: quanto volume è passato a ogni prezzo dall’inizio della sessione (00:00 UTC).',
    read: [
      'POC (barra gialla): il prezzo con più volume, il “magnete” della giornata.',
      'Value Area (barre più chiare, tra VAL e VAH): la zona dove è passato il 70% del volume. Fuori da quella zona il prezzo è considerato “caro” o “a sconto”.',
      'Zone con poco volume (barre corte): il prezzo tende ad attraversarle in fretta.',
    ],
    use: [
      'Target alternativi: un long del Trend 1h o dell’ORB New York che parte sotto il POC ha lì un primo obiettivo; uno che nasce già sopra VAH ha meno spazio.',
      'La regola classica dell’80% (aperto fuori dalla value area di ieri, rientro, target al lato opposto) nel test su 400 giorni e 10 coppie perdeva: non è un profilo.',
    ],
    limits: 'Dove mancano i trade registrati il volume di ogni candela è distribuito in modo uniforme tra massimo e minimo: il grafico lo segnala con “profilo stimato”.',
  },
  deltaProfile: {
    title: 'Delta profile',
    kind: 'registrato',
    what: 'Per ogni prezzo della sessione, acquisti a mercato meno vendite a mercato. Le barre partono da una linea centrale: verso destra (verde) prevalgono gli acquisti, verso sinistra (rosso) le vendite.',
    read: [
      'Livelli con delta molto positivo: lì i compratori hanno spinto con decisione.',
      'Delta molto negativo a un prezzo dove poi il prezzo è risalito: i venditori sono rimasti intrappolati, spesso quel livello diventa supporto.',
    ],
    use: [
      'Usalo insieme al volume profile: un POC con delta positivo è un supporto più solido per i long. È un controllo visivo, nessun profilo lo usa in automatico.',
    ],
    limits: 'Solo sui periodi con trade registrati.',
  },
  tpo: {
    title: 'TPO (Market Profile)',
    kind: 'sessione',
    what: 'Ogni periodo di 30 minuti della sessione riceve una lettera (A = 00:00–00:30 UTC, B = 00:30–01:00…). La lettera viene scritta a ogni prezzo toccato in quel periodo. Il risultato mostra quanto tempo il mercato ha passato a ogni prezzo.',
    read: [
      'Le prime due lettere (azzurre) formano l’initial balance.',
      'Righe lunghe: prezzi accettati, dove il mercato si è fermato a lungo.',
      'Lettere gialle: “single print”, prezzi toccati in un solo periodo. Sono movimenti rapidi e spesso vengono ricoperti più tardi.',
    ],
    use: [
      'Con “Modifica” puoi portare il periodo a 15 minuti per vedere il range d’apertura dell’ORB New York (30 minuti dalle 9:30 NY = due periodi da 15).',
      'I single print sopra o sotto il prezzo attuale sono possibili target: il prezzo tende a tornare a riempirli.',
    ],
    limits: 'Calcolato dalle candele, quindi con la loro risoluzione: compare con candele da 3 a 30 minuti (con 1h e oltre le mezz’ore non si distinguono).',
  },
  sessionStats: {
    title: 'Statistiche di sessione',
    kind: 'sessione',
    what: 'Riquadro in alto a sinistra e linee azzurre tratteggiate. Initial balance (IB) = massimo e minimo della prima ora di sessione (00:00–01:00 UTC; la durata si cambia con “Modifica”). Range = massimo e minimo del giorno. Chiusure su = percentuale di candele chiuse in rialzo. Estensione = di quante volte l’ampiezza dell’IB il prezzo è uscito sopra (↑) o sotto (↓).',
    read: [
      'Estensione bassa (sotto 1×) e prezzo dentro l’IB: giornata di equilibrio, laterale.',
      'Estensione oltre 1,5–2× da un lato: giornata di trend in quella direzione.',
      'Chiusure su molto sopra o sotto il 50%: la pressione dominante della giornata.',
    ],
    use: [
      'L’initial balance qui parte dalle 00:00 UTC. Nel test il breakout del range d’apertura funziona sulla sessione di New York (è il profilo ORB NY), non su quella UTC né su Londra: usa queste statistiche come contesto, non come segnale.',
      'Nelle giornate di trend (estensione oltre 1,5–2×) privilegia i segnali nella direzione dell’estensione; nelle giornate laterali i breakout falliscono più spesso.',
    ],
    limits: 'Servono candele non più lunghe dell’initial balance (con la prima ora: fino a 1h) e lo storico dall’inizio della sessione: con candele da 4 ore, giornaliere e settimanali non ci sono.',
  },
  heatmap: {
    title: 'Heatmap della liquidità',
    kind: 'book',
    what: 'Gli ordini in attesa nel book di OKX disegnati nel tempo: ogni colonna è un’istantanea del book, ogni rettangolo una fascia di prezzo. Copre fino al 10% sopra e sotto il prezzo: fasce fini fino all’1,2%, 5 volte più larghe oltre. Il book completo viene letto ogni 3 secondi e unito al canale in diretta. Colori termici: blu = poca quantità in attesa, poi azzurro, giallo, arancio, rosso e bianco per i blocchi più grandi (in “Modifica” puoi tornare ai colori Brace e regolare contrasto, soglia e opacità).',
    read: [
      'Strisce orizzontali calde (giallo, arancio, rosso) e continue: grossi ordini che restano lì, livelli che il mercato rispetta.',
      'Una striscia che sparisce appena il prezzo si avvicina: ordine finto o ritirato (“spoofing”), non fidarti.',
      'Una striscia che viene mangiata dal prezzo: il livello è stato rotto davvero.',
    ],
    use: [
      'Se tra l’ingresso e il target del profilo c’è una striscia calda contraria, è probabile che il prezzo si fermi lì: valuta un’uscita prima.',
      'Uno stop appena dietro una striscia che resiste da tempo è più protetto. È un controllo visivo: senza storico del book non si può testare né usare nei profili.',
    ],
    limits: 'Il programma salva un’istantanea ogni 5 secondi (più una al secondo in diretta) e solo per lo strumento aperto, e le tiene 2 giorni: la heatmap si riempie col tempo. All’apertura del grafico si caricano le ultime 6 ore registrate. OKX dà al massimo 5000 livelli per lato: sui mercati molto fitti (per esempio i perpetual USDT) arrivano a circa ±2–3% dal prezzo, non a ±10%. Lo storico registrato prima di questa versione copre solo pochi livelli vicino al prezzo. Con il footprint visibile resta attenuata.',
  },
  walls: {
    title: 'Muri di liquidità',
    kind: 'book',
    what: 'Grossi ordini in attesa che restano nel book. Il programma guarda lo stesso book della heatmap (fino a ±10% dal prezzo, a fasce di prezzo) e, per ogni lato, confronta la quantità di ogni fascia con la mediana delle altre: è un muro se supera 5 volte la mediana ed è rimasta lì, senza mai scendere sotto metà della soglia, da almeno 30 secondi. Fasce attaccate diventano un solo muro; restano i 3 più grandi per lato. Soglia, durata minima e numero si cambiano con “Modifica”.',
    read: [
      'Muro verde sotto il prezzo: grossi ordini in acquisto, possibile supporto. Muro rosso sopra: grossi ordini in vendita, possibile resistenza.',
      'La linea parte da quando il muro è comparso e arriva al bordo destro; se il muro occupa più fasce, la fascia è colorata leggermente. La scritta dice quanto vale in dollari e da quanto tempo è lì: più vecchio è, più è credibile.',
      'Nel DOM le righe che cadono dentro un muro sono in grassetto: stessa regola del grafico.',
    ],
    use: [
      'Evita di entrare in un long con un muro in vendita poco sopra: lo spazio fino al target è poco.',
      'Se un muro viene consumato con big trades, spesso il prezzo accelera nella stessa direzione.',
      'Un muro che sparisce appena il prezzo si avvicina era probabilmente finto (spoofing): la durata minima filtra quelli messi e tolti in pochi secondi, non quelli tolti all’ultimo.',
    ],
    limits: 'Solo per lo strumento aperto e da quando il programma registra il suo book: all’apertura si guardano le ultime 6 ore registrate. Oltre l’1,2% dal prezzo le fasce sono 5 volte più larghe, quindi lì un muro è meno preciso. OKX dà al massimo 5000 livelli per lato: sui mercati molto fitti il book arriva a circa ±2–3%.',
  },
  zones: {
    title: 'Zone di liquidità (stima)',
    kind: 'stima',
    what: 'Fasce di prezzo dove negli ultimi 30 minuti di heatmap (modificabile con “Modifica”) la quantità in attesa è stata in media oltre 3 volte la mediana. Sono le zone che il book ha difeso con costanza, non un singolo ordine.',
    read: [
      'Banda verde: zona difesa in acquisto. Banda rossa: zona difesa in vendita. Vengono mostrate le 6 più forti.',
    ],
    use: [
      'Buoni riferimenti per stop (dietro una zona a favore) e target (prima di una zona contraria), da confrontare con stop e target suggeriti dal profilo.',
    ],
    limits: 'Versione nostra dell’idea di “zone” dei software di order flow. Serve un po’ di storico della heatmap. Considera le fasce fini vicino al prezzo (entro circa l’1,2%).',
  },
  anchored: {
    title: 'Profilo ancorato',
    kind: 'sessione',
    what: 'Un volume profile calcolato solo sull’intervallo che scegli tu, e se ne possono mettere quanti vuoi (per esempio uno per giornata). Premi “Profilo ancorato” nella barra del grafico, scegli “Aggiungi profilo ancorato” e trascina sul grafico dall’inizio alla fine dell’intervallo. Le barre partono dall’inizio del loro intervallo, evidenziato sul grafico; se zoomando o scorrendo l’inizio esce a sinistra, restano fisse sul bordo sinistro del grafico. Più profili fissi sul bordo si sovrappongono: la parte di barre che hanno in comune (volume in almeno due profili allo stesso prezzo) ha un colore suo, che si cambia in “Modifica”, e le date si impilano in basso. Restano su tutti i timeframe e per ogni coppia (anche dopo un riavvio), finché non li rimuovi.',
    read: [
      'Come il volume profile: barra gialla = POC dell’intervallo, barre più lunghe = prezzi dove si è scambiato di più.',
      'Value area dell’intervallo: barre più marcate, con VAH (alto) e VAL (basso) tratteggiate e il loro prezzo. Contiene la stessa quota di volume del volume profile (VA in “Modifica” del Volume profile).',
      'Low volume node (LVN): valle del profilo fra due zone con più volume, colorata e con una linea orizzontale sul livello col volume minore. Soglia (% del POC) e colore si cambiano con “Modifica”; 0% li spegne.',
      'High volume node (HVN) fuori dalla value area: il picco di volume più alto sopra la VAH e quello sotto la VAL, solo se staccato dalla value area da una valle. Barra e linea orizzontale in un altro colore (azzurro di default), sul livello col volume maggiore del picco.',
    ],
    use: [
      'Ancoralo dall’apertura delle 9:30 di New York per vedere dove si concentra il volume dopo un breakout dell’ORB: se il prezzo ci torna, spesso trova supporto o resistenza.',
      'Ancoralo su una fase laterale per trovarne il centro di valore prima di una rottura.',
      'Gli LVN sono prezzi rifiutati: il prezzo tende ad attraversarli in fretta, oppure a reagire sul bordo. Utili come livelli per stop e target.',
      'Gli HVN fuori dalla value area sono zone di accettazione secondarie: il prezzo che ci arriva spesso rallenta o si ferma, quindi sono buoni target e possibili supporti o resistenze.',
    ],
    limits: 'Dove mancano i trade registrati il volume è stimato dalle candele (profilo più liscio, meno LVN). Gli LVN dipendono dallo zoom: i livelli sono larghi circa 5 pixel. Con più profili ognuno ha una tinta sua (il primo usa il colore delle barre scelto in “Modifica”, gli altri ruotano da lì), e le linee LVN e HVN arrivano fino alla fine del loro intervallo; con uno solo fino al bordo destro. Clic su un profilo (sulle sue barre o in un punto qualsiasi della sua zona evidenziata): “Sposta” (segue il mouse, clic per lasciarlo, Esc per annullare) o “Rimuovi”; trascinandolo lo sposti subito. “Rimuovi tutti i profili ancorati” dal pulsante della barra.',
  },
  dom: {
    title: 'DOM (scala prezzi)',
    kind: 'diretta',
    what: 'Il book di OKX in verticale, centrato sul prezzo attuale. Per ogni prezzo: Bid = quantità in attesa di comprare, Prezzo, Ask = quantità in attesa di vendere, Scambiato = volume eseguito a quel prezzo nella sessione (dai trade registrati). “Raggruppa” unisce 1, 2, 5 o 10 fasce per riga.',
    read: [
      'Sopra il prezzo trovi le offerte in vendita (Ask, rosse), sotto le richieste in acquisto (Bid, verdi). La riga tratteggiata è il prezzo attuale.',
      'Barre più lunghe = più quantità in attesa a quel prezzo. Righe in grassetto = dentro un muro di liquidità (stessa regola del grafico).',
      'Colonna Scambiato: dove si è scambiato di più oggi (come un volume profile in piccolo).',
      'Prezzo sottolineato: il tuo prezzo di ingresso. Prezzo giallo: un tuo ordine in attesa.',
    ],
    use: [
      'Clic su una casella Bid: ordine limite di acquisto a quel prezzo, con l’importo del ticket, sul conto scelto in alto (Paper o Reale). Clic su Ask: vendita limite. Sul conto Reale ogni ordine chiede conferma, e serve una chiave con il permesso Trade.',
      'Maiuscolo + clic: ordine stop a quel prezzo (per entrare in rottura o per uscire).',
      'Prima di un ingresso su segnale guarda se c’è un muro contrario a pochi tick: lascia poco spazio al trade.',
    ],
    limits: 'Solo in tempo reale e per lo strumento aperto nel grafico: OKX non fornisce lo storico del book, quindi nel replay il DOM non c’è. Mostra le 40 migliori quotazioni per lato. Il book è quello dello strumento aperto; la colonna Scambiato, per gli X-Perp, viene dal perpetual USDT della stessa moneta.',
  },
  tape: {
    title: 'Nastro (Time & Sales)',
    kind: 'diretta',
    what: 'L’elenco delle esecuzioni man mano che avvengono: ora, prezzo, quantità e importo in dollari. Trade dello stesso lato nello stesso millisecondo sono uniti in una riga, perché sono un unico ordine a mercato. Sopra l’elenco: velocità del nastro e bilancio acquisti/vendite.',
    read: [
      'Riga verde: qualcuno ha comprato a mercato. Riga rossa: ha venduto a mercato.',
      'Riga in grassetto con sfondo: big trade, cioè esecuzione sopra la soglia della coppia (scritta in cima al nastro, automatica o fissa).',
      'Velocità del nastro: esecuzioni al secondo nel periodo impostato (predefinito 10 secondi). Le barrette mostrano l’ultimo minuto, una per secondo; l’ultima è gialla.',
      'Barra Acq./Vend.: quanto è stato comprato e venduto a mercato nello stesso periodo. Verde lunga = pressione in acquisto.',
    ],
    use: [
      'Un breakout dell’ORB New York con nastro che accelera e barra verde dominante (per un long) ha più probabilità di partire subito.',
      'Nastro che rallenta molto dopo un movimento: il movimento perde forza, spesso arriva una pausa.',
      'Molti big trade contrari che non muovono il prezzo: qualcuno assorbe dall’altra parte.',
    ],
    limits: 'Solo in tempo reale per lo strumento aperto; all’apertura carica le ultime 400 esecuzioni registrate. Non disponibile nel replay. Per X-Perp e future in USD i trade vengono dal perpetual USDT della stessa moneta (prezzi riportati in scala), perché sugli X-Perp si scambia poco: lo indica “dati da …” in alto sul grafico.',
  },
  liquidations: {
    title: 'Liquidazioni',
    kind: 'diretta',
    what: 'Posizioni chiuse a forza da OKX perché il margine non bastava più. Arrivano dal canale pubblico delle liquidazioni di OKX, per tutti i perpetual, e il programma le salva sempre; all’apertura del grafico carica anche le ultime 100 dell’exchange. Ogni quadrato è una liquidazione al prezzo di fallimento della posizione. OKX non pubblica liquidazioni per X-Perp e future: per loro si usano quelle del perpetual USDT della stessa moneta.',
    read: [
      'Quadrato rosso: long liquidati, cioè vendite forzate. Quadrato verde: short liquidati, acquisti forzati. Il quadrato è in proporzione all’importo, rispetto alla liquidazione più grande in vista (scritto dentro i più grandi). Con “Modifica” scegli un importo minimo, solo un lato, colori e grandezza.',
      'Zoomando indietro si uniscono in un quadrato per candela; la tacca in basso mostra la quota del lato minoritario.',
      'Una fila di quadrati rossi in discesa è una cascata di liquidazioni: il prezzo scende perché i long vengono chiusi a forza, non per scelta.',
    ],
    use: [
      'Una cascata di long liquidati spesso segna la fine della discesa: è il contesto in cui il Ritorno al VWAP e i Triple RSI comprano l’eccesso.',
      'Un segnale nella stessa direzione della cascata (short durante liquidazioni di long) arriva spesso tardi: attenzione al rimbalzo.',
    ],
    limits: 'OKX pubblica le liquidazioni in forma riassunta (al massimo una al secondo per coppia), quindi i totali sono indicativi.',
  },
  oi: {
    title: 'Open interest',
    kind: 'diretta',
    what: 'Il valore totale dei contratti aperti sulla coppia, in dollari, da OKX (un punto ogni 5 minuti, l’ultimo aggiornato in diretta). Sta in un pannello sotto il grafico; in basso a sinistra un riquadro confronta l’ultima ora di open interest (in quantità di moneta, così non sale solo perché sale il prezzo) con il prezzo e scrive cosa significa.',
    read: [
      'Prezzo su e OI su: entrano nuove posizioni long, il rialzo ha “benzina”.',
      'Prezzo su e OI giù: il rialzo viene dagli short che chiudono, è più fragile.',
      'Prezzo giù e OI su: entrano nuovi short, pressione in vendita.',
      'Prezzo giù e OI giù: escono i long (anche liquidati), il ribasso si sta sfogando.',
    ],
    use: [
      'Prendi i breakout (ORB New York, Trend 1h) quando prezzo e open interest salgono insieme: entrano posizioni nuove.',
      'Un segnale long con OI in calo (solo short che chiudono) merita un target più vicino. È un controllo visivo: OKX dà solo circa 60 giorni di storico orario, non abbastanza per testarlo.',
    ],
    limits: 'Lo storico copre le ultime 24 ore (288 punti da 5 minuti), poi si allunga finché il grafico resta aperto. Per X-Perp e future in USD è l’open interest del perpetual USDT della stessa moneta.',
  },
  vwapBands: {
    title: 'Bande del VWAP',
    kind: 'sessione',
    what: 'Linee a 1 e 2 deviazioni standard sopra e sotto il VWAP di sessione, calcolate sugli stessi prezzi (ohlc4) e volumi del VWAP. Misurano quanto il prezzo si è allontanato dal suo prezzo medio della giornata.',
    read: [
      'Tra −1σ e +1σ (zona azzurrina): prezzo “normale” per la sessione.',
      'Oltre ±2σ: prezzo tirato, spesso torna verso il VWAP.',
      'In un trend forte il prezzo cammina lungo la banda +1σ (o −1σ) senza tornare al VWAP.',
    ],
    use: [
      'Il Ritorno al VWAP 1h compra (o vende) quando il prezzo esce di oltre 2 ATR dal VWAP: di solito è oltre la banda ±2σ.',
      'Un breakout dell’ORB New York nato già oltre +2σ è un ingresso tardivo: rischio di ritorno al VWAP prima del target.',
      'Con “Modifica” puoi spostare le bande (per esempio ±1,5σ e ±3σ).',
    ],
    limits: 'Come il VWAP, ripartono ogni giorno: con candele giornaliere e settimanali non compaiono.',
  },
  prevDay: {
    title: 'Livelli di ieri',
    kind: 'sessione',
    what: 'Massimo, minimo, VWAP finale e profilo (POC, VAH, VAL) della sessione precedente (00:00–24:00 UTC), riportati come linee sulla sessione di oggi.',
    read: [
      'Max e min di ieri: livelli che il mercato guarda tutti, spesso fanno da resistenza e supporto.',
      'VWAP di ieri e POC di ieri: prezzi “di equilibrio” della giornata precedente, il prezzo ci torna spesso.',
      'Aprire sopra il VAH di ieri e restarci è segno di forza; tornare dentro la Value Area di ieri spesso porta fino al POC.',
    ],
    use: [
      'Usali come target alternativi: un long che parte sotto il POC di ieri ha un primo obiettivo lì, spesso prima del target a 2R del profilo.',
      'Uno stop appena oltre il max o il min di ieri è protetto da un livello che tutti vedono.',
    ],
    limits: 'Il profilo di ieri è esatto solo dove i trade erano registrati; altrove è stimato dalle candele. Servono almeno 12 ore di candele di ieri sul grafico, quindi non compaiono con candele giornaliere e settimanali.',
  },
}
