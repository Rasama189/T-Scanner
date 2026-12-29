# Tappa 5: le idee proprie del giudice

Generato il 2026-12-29 19:57.

Un'idea è un trade che il giudice propone da solo: a ogni chiusura della candela da 4 ore (crypto) o della giornata (altri asset) valuta un long e uno short, senza aspettare un segnale. Stessi modelli, costi, uscite e mesi di prova della tappa 3. La regola per ammetterle è stata scritta prima di allenare (`docs/superpowers/plans/2026-12-29-modulo-ml-tappa5-idee.md`). 1 R = quanto si rischia in un trade.

## Crypto

**NON AMMESSE.** Idee giudicate nei mesi di prova: 508.200. Con guadagno atteso di almeno 0,05 R: 4.492.

| Regola di ammissione | Esito |
|---|---|
| Più criteri superati | ✅ da 2 a 3 |
| Nessun criterio perso | ✅ |
| Limite basso del guadagno più alto | ❌ da -0,127 R a -0,136 R |

| Conto di prova | Trade | Netto medio | Fra (98,3%) | Da 10.000 $ | Criteri |
|---|---|---|---|---|---|
| Solo segnali (oggi) | 1.794 | +0,058 R | -0,127 R / +0,259 R | 9.058 $, calo 73% | 2 su 7 |
| Segnali e idee | 1.857 | +0,031 R | -0,136 R / +0,213 R | 6.617 $, calo 71% | 3 su 7 |
| Solo idee | 546 | +0,061 R | -0,162 R / +0,343 R | 11.828 $, calo 52% | 4 su 7 |

| | Criterio | Solo segnali | Segnali e idee |
|---|---|---|---|
| 1 | Rendimento medio netto sopra zero, con certezza del 98,3% | ❌ media +0,058 R, intervallo da -0,127 R a +0,259 R | ❌ media +0,031 R, intervallo da -0,136 R a +0,213 R |
| 2 | Positivo in almeno il 60% dei blocchi | ❌ positivo nel 58% dei blocchi | ❌ positivo nel 50% dei blocchi |
| 3 | Positivo con costi × 1,5 | ❌ media -0,032 R | ❌ media -0,049 R |
| 4 | Meglio del 95% degli ingressi casuali | ❌ meglio del 94% delle simulazioni (in media -0,028 R) | ✅ meglio del 96% delle simulazioni (in media -0,052 R) |
| 5 | Meglio di prendere tutti i segnali | ✅ +0,058 R contro -0,012 R di tutti i segnali e -0,054 R dello stesso conto senza giudice | ✅ +0,031 R contro -0,012 R di tutti i segnali e -0,054 R dello stesso conto senza giudice |
| 6 | Probabilità dichiarata entro 5 punti dalla realtà | ✅ dichiarava 31,2%, è successo 28,3% | ✅ dichiarava 33,0%, è successo 29,8% |
| 7 | Almeno 300 trade, nessun asset oltre il 30% del profitto, non negativo senza i 5 migliori | ❌ 1.794 trade; asset migliore 51% del profitto; senza i 5 migliori -7,6 R in tutto | ❌ 1.857 trade; asset migliore 119% del profitto; senza i 5 migliori -42,8 R in tutto |

**Sa scegliere fra le idee?** Un'idea qualunque rende in media -0,027 R netti. Il campione sorteggiato, diviso in cinque fasce secondo il voto:

| Fascia | Idee | Prima dei costi | Netto medio |
|---|---|---|---|
| 1 (voto più basso) | 12.678 | -0,018 R | -0,092 R |
| 2 | 12.671 | +0,003 R | -0,065 R |
| 3 | 12.671 | +0,035 R | -0,031 R |
| 4 | 12.671 | +0,076 R | +0,011 R |
| 5 (voto più alto) | 12.667 | +0,117 R | +0,040 R |

Capacità di riconoscere le idee vincenti: 0,522 (0,5 = a caso).

Tutte le idee sopra la soglia, anche quelle che il conto non ha potuto prendere: 4.492, netto medio -0,078 R (95%: da -0,258 R a +0,136 R).

| Blocco | Prova | b | Solo segnali | Segnali e idee |
|---|---|---|---|---|
| 1 | 01/08/2023 – 01/11/2023 | 0,09 | 249 trade, -0,230 R | 231 trade, -0,157 R |
| 2 | 01/11/2023 – 01/02/2024 | 0,06 | 258 trade, -0,093 R | 255 trade, -0,144 R |
| 3 | 01/02/2024 – 01/05/2024 | 0,03 | 184 trade, +0,253 R | 184 trade, +0,253 R |
| 4 | 01/05/2024 – 01/08/2024 | 0,01 | 161 trade, +0,331 R | 161 trade, +0,331 R |
| 5 | 01/08/2024 – 01/11/2024 | 0,05 | 129 trade, -0,038 R | 129 trade, -0,038 R |
| 6 | 01/11/2024 – 01/02/2025 | 0,12 | 134 trade, +0,049 R | 136 trade, +0,036 R |
| 7 | 01/02/2025 – 01/05/2025 | 0,11 | 67 trade, +0,488 R | 65 trade, +0,567 R |
| 8 | 01/05/2025 – 01/08/2025 | 0,14 | 166 trade, -0,042 R | 168 trade, -0,045 R |
| 9 | 01/08/2025 – 01/11/2025 | 0,19 | 212 trade, +0,027 R | 206 trade, -0,117 R |
| 10 | 01/11/2025 – 01/02/2026 | 0,24 | 107 trade, +0,213 R | 139 trade, +0,083 R |
| 11 | 01/02/2026 – 01/05/2026 | 0,21 | 81 trade, -0,325 R | 138 trade, -0,320 R |
| 12 | 01/05/2026 – 28/06/2026 | 0,14 | 46 trade, +1,227 R | 45 trade, +1,299 R |

Nel conto con segnali e idee, 348 trade su 1.857 sono idee: 41% long, netto medio -0,089 R.

## Azioni, ETF, indici e materie prime (prezzi Yahoo)

**AMMESSE secondo la regola.** Idee giudicate nei mesi di prova: 80.024. Con guadagno atteso di almeno 0,05 R: 6.127.

| Regola di ammissione | Esito |
|---|---|
| Più criteri superati | ✅ da 3 a 4 |
| Nessun criterio perso | ✅ |
| Limite basso del guadagno più alto | ✅ da -0,512 R a -0,106 R |

| Conto di prova | Trade | Netto medio | Fra (98,3%) | Da 10.000 $ | Criteri |
|---|---|---|---|---|---|
| Solo segnali (oggi) | 51 | +0,188 R | -0,512 R / +1,212 R | 10.902 $, calo 12% | 3 su 7 |
| Segnali e idee | 352 | +0,039 R | -0,106 R / +0,206 R | 11.200 $, calo 16% | 4 su 7 |
| Solo idee | 330 | +0,082 R | -0,067 R / +0,252 R | 12.788 $, calo 16% | 5 su 7 |

| | Criterio | Solo segnali | Segnali e idee |
|---|---|---|---|
| 1 | Rendimento medio netto sopra zero, con certezza del 98,3% | ❌ media +0,188 R, intervallo da -0,512 R a +1,212 R | ❌ media +0,039 R, intervallo da -0,106 R a +0,206 R |
| 2 | Positivo in almeno il 60% dei blocchi | ❌ positivo nel 17% dei blocchi | ✅ positivo nel 67% dei blocchi |
| 3 | Positivo con costi × 1,5 | ✅ media +0,117 R | ✅ media +0,017 R |
| 4 | Meglio del 95% degli ingressi casuali | ❌ meglio del 57% delle simulazioni (in media +0,130 R) | ❌ meglio del 6% delle simulazioni (in media +0,141 R) |
| 5 | Meglio di prendere tutti i segnali | ✅ +0,188 R contro -0,115 R di tutti i segnali e -0,147 R dello stesso conto senza giudice | ✅ +0,039 R contro -0,050 R di tutti i segnali e -0,147 R dello stesso conto senza giudice |
| 6 | Probabilità dichiarata entro 5 punti dalla realtà | ✅ dichiarava 35,3%, è successo 37,3% | ✅ dichiarava 41,3%, è successo 42,3% |
| 7 | Almeno 300 trade, nessun asset oltre il 30% del profitto, non negativo senza i 5 migliori | ❌ 51 trade; asset migliore 151% del profitto; senza i 5 migliori -21,3 R in tutto | ❌ 352 trade; asset migliore 51% del profitto; senza i 5 migliori -9,2 R in tutto |

**Sa scegliere fra le idee?** Un'idea qualunque rende in media -0,050 R netti. Il campione sorteggiato, diviso in cinque fasce secondo il voto:

| Fascia | Idee | Prima dei costi | Netto medio |
|---|---|---|---|
| 1 (voto più basso) | 3.221 | -0,073 R | -0,144 R |
| 2 | 3.219 | -0,020 R | -0,077 R |
| 3 | 3.217 | +0,008 R | -0,042 R |
| 4 | 3.219 | +0,043 R | -0,002 R |
| 5 (voto più alto) | 3.216 | +0,056 R | +0,016 R |

Capacità di riconoscere le idee vincenti: 0,519 (0,5 = a caso).

Tutte le idee sopra la soglia, anche quelle che il conto non ha potuto prendere: 3.725, netto medio +0,013 R (95%: da -0,106 R a +0,142 R).

| Blocco | Prova | b | Solo segnali | Segnali e idee |
|---|---|---|---|---|
| 1 | 01/04/2025 – 01/07/2025 | 0,55 | – | 45 trade, +0,001 R |
| 2 | 01/07/2025 – 01/10/2025 | 0,57 | – | 19 trade, +0,775 R |
| 3 | 01/10/2025 – 01/01/2026 | 0,66 | 51 trade, +0,188 R | 74 trade, -0,127 R |
| 4 | 01/01/2026 – 01/04/2026 | 0,58 | – | 62 trade, +0,172 R |
| 5 | 01/04/2026 – 01/07/2026 | 0,71 | – | 68 trade, +0,146 R |
| 6 | 01/07/2026 – 28/09/2026 | 0,80 | – | 84 trade, -0,143 R |

Nel conto con segnali e idee, 314 trade su 352 sono idee: 92% long, netto medio +0,083 R.

## Azioni e materie prime: perché non le ho accese

La regola scritta prima dice «ammesse», ma aveva un buco: guardava quanti criteri si superano, non se uno già fallito peggiora. Il criterio 4 è crollato, quindi ho controllato meglio. **Questo controllo è nato dopo i risultati** e serve solo a non accendere qualcosa di dubbio.

- **Un long qualunque**, preso a caso, rendeva +0,064 R; uno short qualunque -0,164 R. Le azioni sono quelle che OKX ha quotato nel 2026, cioè scelte dopo che erano salite.
- **Fra i soli long il voto non distingue:** dalla fascia più bassa alla più alta +0,052 R, +0,059 R, +0,103 R, +0,051 R, +0,057 R. Se sapesse scegliere, i numeri salirebbero.
- **Sui prezzi veri di OKX nel 2026** lo stesso conto con le sole idee fa 208 trade e rende -0,020 R (95%: da -0,189 R a +0,169 R).

Ha imparato a comprare azioni in salita, non a scegliere quando. La decisione finale è di Leo; intanto dal vivo non cambia niente.

## Controlli

- **Conto coerente** (mai oltre 5 posizioni, mai due sullo stesso asset, capitale che torna): sì.
- **Il conto con i soli segnali è identico a quello della tappa 3**, trade per trade.
- **Esiti mescolati** (crypto): correlazione +0,009, sopra la soglia 0,0%. Deve essere quasi zero: se no, ci sarebbe un errore.
- **Uscite del modello rifatte minuto per minuto** con le regole usate dal vivo: 96 su 96 identiche.
- **Mesi sigillati:** mai aperti. Per quei mesi le idee non sono state nemmeno calcolate.

## Da tenere a mente

- È il secondo tentativo sul giudice, sugli stessi mesi di prova del primo: più tentativi si fanno, più è facile che uno sembri buono per caso.
- Le idee vicine nel tempo sono quasi uguali fra loro: migliaia di idee valgono molto meno di migliaia di prove indipendenti.
- Restano i limiti della tappa 3: stop eseguito al suo prezzo più lo slittamento, asset non crypto scelti col senno di poi, spread di una sera sola.
