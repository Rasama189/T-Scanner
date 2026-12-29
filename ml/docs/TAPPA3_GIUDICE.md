# Tappa 3: il giudice alla prova

Generato il 2026-12-29 10:57.

Il giudice ha imparato dal passato e ha votato mesi che non aveva mai visto, blocco dopo blocco. I trade presi sono quelli del conto principale simulato: guadagno atteso di almeno 0,05 R, rischio 1%, al massimo 5 posizioni e una per asset. Costi e funding sempre inclusi. 1 R = quanto si rischia in un trade.

## Crypto

**NON SUPERATO: 2 criteri su 7.** Prova dal 01/08/2023 al 28/06/2026, 12 blocchi. Occasioni giudicate: 67.021. Con guadagno atteso di almeno 0,05 R: 8.162. Trade presi dal conto: 1.794.

| | Criterio | Esito | Com'è andata |
|---|---|---|---|
| 1 | Rendimento medio netto sopra zero, con certezza del 98,3% | ❌ no | media +0,058 R, intervallo da -0,127 R a +0,259 R |
| 2 | Positivo in almeno il 60% dei blocchi | ❌ no | positivo nel 58% dei blocchi |
| 3 | Positivo con costi × 1,5 | ❌ no | media -0,032 R |
| 4 | Meglio del 95% degli ingressi casuali | ❌ no | meglio del 94% delle simulazioni (in media -0,028 R) |
| 5 | Meglio di prendere tutti i segnali | ✅ sì | +0,058 R contro -0,012 R di tutti i segnali e -0,054 R dello stesso conto senza giudice |
| 6 | Probabilità dichiarata entro 5 punti dalla realtà | ✅ sì | dichiarava 31,2%, è successo 28,3% |
| 7 | Almeno 300 trade, nessun asset oltre il 30% del profitto, non negativo senza i 5 migliori | ❌ no | 1.794 trade; asset migliore 51% del profitto; senza i 5 migliori -7,6 R in tutto |

Il conto da 10.000 $ con rischio 1% finisce a **9.058 $**, calo massimo 73%. Lo stesso conto senza giudice, che prende i segnali come arrivano: 236 $.


**Sa scegliere?** Le occasioni di ogni blocco divise in cinque fasce secondo il voto del giudice, con quello che hanno reso davvero:

| Fascia | Occasioni | Prima dei costi | Netto medio |
|---|---|---|---|
| 1 (voto più basso) | 13.409 | +0,021 R | -0,132 R |
| 2 | 13.405 | +0,093 R | -0,045 R |
| 3 | 13.403 | +0,148 R | +0,015 R |
| 4 | 13.405 | +0,222 R | +0,083 R |
| 5 (voto più alto) | 13.399 | +0,186 R | +0,020 R |

Capacità di riconoscere i trade vincenti: 0,541 (0,5 = tirare a caso, 1 = perfetto).

**Blocco per blocco.** `b` dice quanto il modello si fida di ciò che ha imparato, misurato prima della prova: 0 = per niente, 1 = del tutto.

| Blocco | Prova | b | Trade presi | Netto medio presi | Tutti i segnali |
|---|---|---|---|---|---|
| 1 | 01/08/2023 – 01/11/2023 | 0,16 | 249 | -0,230 R | +0,092 R |
| 2 | 01/11/2023 – 01/02/2024 | 0,18 | 258 | -0,093 R | -0,175 R |
| 3 | 01/02/2024 – 01/05/2024 | 0,12 | 184 | +0,253 R | -0,073 R |
| 4 | 01/05/2024 – 01/08/2024 | 0,13 | 161 | +0,331 R | -0,050 R |
| 5 | 01/08/2024 – 01/11/2024 | 0,17 | 129 | -0,038 R | -0,014 R |
| 6 | 01/11/2024 – 01/02/2025 | 0,18 | 134 | +0,049 R | -0,003 R |
| 7 | 01/02/2025 – 01/05/2025 | 0,14 | 67 | +0,488 R | +0,025 R |
| 8 | 01/05/2025 – 01/08/2025 | 0,24 | 166 | -0,042 R | +0,003 R |
| 9 | 01/08/2025 – 01/11/2025 | 0,23 | 212 | +0,027 R | +0,112 R |
| 10 | 01/11/2025 – 01/02/2026 | 0,17 | 107 | +0,213 R | +0,083 R |
| 11 | 01/02/2026 – 01/05/2026 | 0,16 | 81 | -0,325 R | -0,171 R |
| 12 | 01/05/2026 – 28/06/2026 | 0,17 | 46 | +1,227 R | +0,031 R |

**Da dove vengono i trade presi:**

| Segnale | Trade | In utile | Netto medio |
|---|---|---|---|
| AlphaTrend 4h | 52 | 46% | +0,226 R |
| ORB New York 15m | 415 | 27% | +0,068 R |
| Ritorno al VWAP 1h | 196 | 28% | -0,072 R |
| 3 soldati/corvi 15m | 361 | 31% | +0,175 R |
| Trend 1h | 768 | 27% | +0,020 R |
| Triple RSI crypto 1g | 2 | 50% | +0,039 R |
| *Long* | 580 | 28% | +0,099 R |
| *Short* | 1214 | 28% | +0,039 R |

Sui soli asset che oggi passerebbero il filtro di volume e spread: 587 trade, netto medio +0,204 R (da -0,086 R a +0,529 R); tutti i segnali su quegli asset +0,136 R. Numero da non prendere per buono: sono gli asset più scambiati **oggi**, cioè anche quelli andati bene in passato.

Probabilità dichiarata contro realtà, nei trade presi:

| Dichiarata | Reale | Trade |
|---|---|---|
| 26% | 27% | 598 |
| 31% | 27% | 598 |
| 36% | 31% | 598 |

**Uscita del modello contro uscita di controllo**, su tutte le occasioni di prova: -0,012 R contro -0,097 R, differenza +0,085 R (da +0,036 R a +0,132 R). Batte quella di controllo: è quella usata qui.

Come esce il modello: stop 57%, modello 20%, fermo 12%, target 11%, tempo 0%, fuori listino 0%.

**Cosa guarda di più per decidere l'ingresso** (quota del suo ragionamento, non prova che funzioni):

- distanza di BTC (o SPY) dalla media a 200 ore: 9%
- volatilità di BTC (o SPY) rispetto al suo solito: 8%
- ATR in percentuale del prezzo: 8%
- movimento di BTC (o SPY) in 4 ore: 4%
- distanza dalla EMA 50 giornaliera: 4%
- quota di asset in salita nell'ultimo giorno, rispetto a metà: 4%
- movimento di BTC (o SPY) in un giorno: 4%
- movimento degli ultimi 7 giorni: 4%

## Azioni, ETF, indici e materie prime (prezzi Yahoo)

**NON SUPERATO: 3 criteri su 7.** Prova dal 01/04/2025 al 28/09/2026, 6 blocchi. Occasioni giudicate: 6.202. Con guadagno atteso di almeno 0,05 R: 59. Trade presi dal conto: 51.

| | Criterio | Esito | Com'è andata |
|---|---|---|---|
| 1 | Rendimento medio netto sopra zero, con certezza del 98,3% | ❌ no | media +0,188 R, intervallo da -0,512 R a +1,212 R |
| 2 | Positivo in almeno il 60% dei blocchi | ❌ no | positivo nel 17% dei blocchi |
| 3 | Positivo con costi × 1,5 | ✅ sì | media +0,117 R |
| 4 | Meglio del 95% degli ingressi casuali | ❌ no | meglio del 57% delle simulazioni (in media +0,130 R) |
| 5 | Meglio di prendere tutti i segnali | ✅ sì | +0,188 R contro -0,115 R di tutti i segnali e -0,147 R dello stesso conto senza giudice |
| 6 | Probabilità dichiarata entro 5 punti dalla realtà | ✅ sì | dichiarava 35,3%, è successo 37,3% |
| 7 | Almeno 300 trade, nessun asset oltre il 30% del profitto, non negativo senza i 5 migliori | ❌ no | 51 trade; asset migliore 151% del profitto; senza i 5 migliori -21,3 R in tutto |

Il conto da 10.000 $ con rischio 1% finisce a **10.902 $**, calo massimo 12%. Lo stesso conto senza giudice, che prende i segnali come arrivano: 3.126 $.


**Sa scegliere?** Le occasioni di ogni blocco divise in cinque fasce secondo il voto del giudice, con quello che hanno reso davvero:

| Fascia | Occasioni | Prima dei costi | Netto medio |
|---|---|---|---|
| 1 (voto più basso) | 1.243 | -0,068 R | -0,318 R |
| 2 | 1.241 | -0,037 R | -0,225 R |
| 3 | 1.240 | +0,115 R | -0,035 R |
| 4 | 1.241 | +0,197 R | +0,060 R |
| 5 (voto più alto) | 1.237 | +0,097 R | -0,055 R |

Capacità di riconoscere i trade vincenti: 0,585 (0,5 = tirare a caso, 1 = perfetto).

**Blocco per blocco.** `b` dice quanto il modello si fida di ciò che ha imparato, misurato prima della prova: 0 = per niente, 1 = del tutto.

| Blocco | Prova | b | Trade presi | Netto medio presi | Tutti i segnali |
|---|---|---|---|---|---|
| 1 | 01/04/2025 – 01/07/2025 | 0,00 | 0 | – | -0,097 R |
| 2 | 01/07/2025 – 01/10/2025 | 0,08 | 0 | – | -0,148 R |
| 3 | 01/10/2025 – 01/01/2026 | 0,25 | 51 | +0,188 R | -0,112 R |
| 4 | 01/01/2026 – 01/04/2026 | 0,00 | 0 | – | -0,256 R |
| 5 | 01/04/2026 – 01/07/2026 | 0,00 | 0 | – | +0,286 R |
| 6 | 01/07/2026 – 28/09/2026 | 0,09 | 0 | – | -0,370 R |

**Da dove vengono i trade presi:**

| Segnale | Trade | In utile | Netto medio |
|---|---|---|---|
| Ritorno al VWAP 1h | 3 | 33% | -0,655 R |
| Trend 1h | 48 | 38% | +0,241 R |
| *Long* | 36 | 44% | +0,623 R |
| *Short* | 15 | 20% | -0,856 R |

Sui soli asset che oggi passerebbero il filtro di volume e spread: 8 trade, netto medio -0,335 R (da -0,949 R a +0,507 R); tutti i segnali su quegli asset -0,110 R. Numero da non prendere per buono: sono gli asset più scambiati **oggi**, cioè anche quelli andati bene in passato.

**Uscita del modello contro uscita di controllo**, su tutte le occasioni di prova: -0,200 R contro -0,115 R, differenza -0,085 R (da -0,208 R a +0,029 R). Non la batte con certezza: qui si usa quella di controllo, come da progetto.

Come esce il modello: modello 85%, stop 13%, target 1%, fermo 1%, tempo 0%.

**Sui prezzi veri degli strumenti OKX, 2026** (solo informativo): 6.653 occasioni, 2 trade presi, netto medio -1,114 R; tutti i segnali -0,184 R.

**Cosa guarda di più per decidere l'ingresso** (quota del suo ragionamento, non prova che funzioni):

- distanza di BTC (o SPY) dalla media a 200 ore: 6%
- quanto si muove insieme a BTC (o SPY), 168 ore: 5%
- volatilità di BTC (o SPY) rispetto al suo solito: 4%
- ATR in percentuale del prezzo: 4%
- distanza dalla EMA 50 giornaliera: 4%
- movimento degli ultimi 30 giorni: 4%
- distanza dal bordo della zona più scambiata dietro: 3%
- distanza dal prezzo più scambiato degli ultimi 5 giorni: 3%

## Quanto si può prevedere la direzione

Domanda secca, senza trade: fra N minuti il prezzo sarà più su o più giù? «Pareggio» è la quota da indovinare per ripagare i costi operando ogni volta: oltre il 100% vuol dire che non basterebbe indovinare sempre. Il costo è la media di tutte le monete dell'universo, molte con spread largo; su BTC ed ETH è circa un terzo.

**Crypto**

| Orizzonte | Indovinate | Intervallo | Pareggio | 10% più sicure | Pareggio di quelle | Guadagno prima dei costi | Costo |
|---|---|---|---|---|---|---|---|
| 5 min | 53,1% | 52,5% – 53,7% | 127,4% | 58,4% | 114,1% | 0,012%; più sicure 0,034% | 0,40% |
| 15 min | 52,8% | 52,3% – 53,3% | 98,9% | 57,5% | 89,7% | 0,008%; più sicure 0,022% | 0,40% |
| 60 min | 52,8% | 52,4% – 53,3% | 76,5% | 57,2% | 72,8% | 0,016%; più sicure 0,037% | 0,40% |
| 240 min | 52,4% | 51,8% – 53,1% | 63,3% | 56,7% | 61,9% | 0,040%; più sicure 0,185% | 0,40% |

**Azioni, ETF, indici e materie prime (prezzi Yahoo)**

| Orizzonte | Indovinate | Intervallo | Pareggio | 10% più sicure | Pareggio di quelle | Guadagno prima dei costi | Costo |
|---|---|---|---|---|---|---|---|
| 60 min | 50,9% | 50,0% – 51,7% | 76,0% | 51,2% | 74,8% | 0,017%; più sicure 0,010% | 0,42% |
| 240 min | 50,6% | 49,4% – 51,7% | 60,5% | 50,5% | 59,6% | 0,012%; più sicure 0,179% | 0,42% |

## Controlli sui dati veri

- **Esiti mescolati.** Tutta la catena rifatta su esiti rimescolati: correlazione +0,004 sulle crypto e -0,003 sugli altri; occasioni accettate 2,4% e 0,0%. La correlazione deve stare intorno a zero: se no, ci sarebbe un errore. Le poche accettate sono rumore.
- **Futuro cambiato.** Esiti assurdi da un blocco in poi: le previsioni precedenti restano identiche (crypto sì, altri sì).
- **Momenti a trade aperto.** 96 rifatti con le sole candele già chiuse: differenza massima 8e-07.
- **Uscite del modello.** 96 su 96 identiche, rifatte minuto per minuto con le regole che userà dal vivo.
- **Conto simulato.** Mai oltre 5 posizioni, mai due sullo stesso asset, capitale che torna con la somma degli utili: sì.
- **Ripetibile.** Tutti i modelli rifatti da zero danno gli stessi esiti: sì.
- **Mesi sigillati mai aperti.**

## Da tenere a mente

- **Il margine è piccolo rispetto al caso.** L'intervallo del criterio 1 dice quanto il risultato può dipendere dalla fortuna: finché comprende lo zero, un guadagno non è dimostrato.
- **Il conto simulato è severo ma non perfetto:** lo stop si considera eseguito al suo prezzo più lo slittamento, e nei crolli l'esecuzione vera è peggiore (0,08-0,13 R nel minuto dello stop, misurato nella tappa 2). Il target si considera preso appena il prezzo lo tocca.
- Gli ingressi casuali non hanno il limite delle 5 posizioni: servono solo a confrontare il momento scelto.
- I profili dello scanner sono stati scelti anche guardando gli anni 2024-2026: i segnali di quegli anni partono avvantaggiati.
- Le azioni sono quelle che OKX ha quotato nel 2026, quindi scelte col senno di poi: i long del passato sembrano migliori del vero.
- Il filtro di volume e spread usa la fotografia di una sera di dicembre 2026: nel passato gli X-Perp non esistevano.
- Con i prezzi Yahoo i trade si seguono ora per ora.
- Per la direzione a 5 e 15 minuti il modello usa le stesse variabili orarie del giudice, senza libro ordini né scambi: misura cosa si può prevedere **con questi dati**, non in assoluto.
