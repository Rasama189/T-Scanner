# Esperimenti del modulo ML

Ogni prova va annotata qui, anche se fallita: data, ipotesi, modifica, esito. Il numero di tentativi compare nella scheda.

| N. | Data | Ipotesi | Modifica | Esito |
|---|---|---|---|---|
| 1 | 2026-12-29 | Il giudice sceglie i segnali crypto che guadagnano dopo i costi | Prima versione, regole fissate nel piano prima di allenare; uscita del modello, scelta dalla regola fissata prima | **Non superato, 2 criteri su 7.** +0,058 R a trade (da -0,127 a +0,259), 1.794 trade. Meglio del 94% degli ingressi casuali: ne serviva il 95% |
| 2 | 2026-12-29 | Lo stesso su azioni, ETF, indici e materie prime | Come sopra; uscita di controllo | **Non superato, 3 criteri su 7.** Quasi sempre non apre: 51 trade in 18 mesi |
| 3 | 2026-12-29 | L'uscita del modello batte quella di controllo | Target al 75° percentile e chiusura se restare non conviene | **Crypto sì:** +0,085 R a trade (da +0,036 a +0,132). **Altri no** |
| 4 | 2026-12-29 | La direzione a 5, 15, 60, 240 minuti si può prevedere | Misura unica, variabili orarie | Crypto 52-53%, azioni 51%: lontano dal pareggio a ogni orizzonte |
| 5 | 2026-12-29 | “Analizza il trade”: con stop e target qualunque si può stimare probabilità e rendimento | Modello a parte, regole fissate nel piano della tappa 4; istanti a caso, prova in avanti sugli stessi blocchi | **Probabilità affidabili** (crypto: scarto massimo 3 punti; altri: 6 punti). Momenti migliori riconosciuti **sulle crypto, un po'** (+0,14 R contro −0,16 R prima dei costi), **sugli altri no**: lì il popup conta solo i costi. Dopo i costi la media resta negativa ovunque |
| 6 | 2026-12-29 | Idee proprie del giudice sulle crypto: long e short a ogni chiusura delle 4 ore, senza segnale | Modelli della tappa 3 allenati sulle idee; regola di ammissione scritta prima (piano della tappa 5) | **Non ammesse.** Il conto passa da +0,058 a +0,031 R a trade, limite basso da −0,127 a −0,136. Criteri da 2 a 3 su 7. Le 348 idee prese rendono −0,089 R |
| 7 | 2026-12-29 | Lo stesso su azioni, ETF, indici e materie prime, a ogni chiusura di giornata | Come sopra | **Ammesse dalla regola, lasciate spente da Leo (29/12/2026).** Criteri da 3 a 4 su 7, ma battono solo il 6% degli ingressi a caso: 92% long su azioni scelte col senno di poi. Sui prezzi OKX 2026 −0,02 R. La regola aveva un buco: non guardava se un criterio già fallito peggiora |

**Versione 1 (29/12/2026), in uso dal vivo.** Stessi modelli e parametri dell'esperimento 1 e 2, allenati su tutto il periodo visibile. Non è una prova nuova: il verdetto resta NON SUPERATO.

Tentativi sul giudice: 2 per gruppo (segnali, idee). Nessun parametro è stato cambiato dopo aver visto i risultati. Mesi sigillati mai aperti.

**Idee nate da questi risultati, non ancora provate.** Gli stessi mesi non possono confermarle: servono i mesi sigillati o il conto dal vivo.

- Sugli asset oggi più scambiati i trade presi hanno reso di più (+0,204 R, da -0,086 a +0,529), ma quegli asset sono scelti col senno di poi.
- Le occasioni con il voto più basso perdono in modo netto anche su periodi mai visti: il giudice potrebbe servire più per scartare che per scegliere.
