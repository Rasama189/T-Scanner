// Parametri modificabili degli indicatori del grafico (pulsante "Modifica" nella lista Indicatori).
// I valori vivono negli indicatori salvati nel browser; qui c'è la copia corrente letta dai calcoli.

interface BaseParams {
  emaLen: number
  bandK1: number
  bandK2: number
  bandK3: number
  vaPct: number
  tpoMin: number
  ibMin: number
  divK: number
  effortN: number
  effortVol: number
  effortRange: number
  wallsK: number
  wallsSec: number
  wallsTop: number
  zonesMin: number
  zonesMult: number
  iceMult: number
  iceSec: number
  atMult: number
  atPeriod: number
  ecFast1: number
  ecFast2: number
  ecSlow1: number
  ecSlow2: number
  hlLen: number
  hlTf: number
  hlHi2: number
  hlHi2Tf: number
  hlHi2Len: number
  hlLo2: number
  hlLo2Tf: number
  hlLo2Len: number
  hlSig: number
  hlSigS: number
  hlSigAfter: number
  hlVolLen: number
  hlVolMult: number
  hlExit: number
  hlExitOn: number
  hlLabels: number
  hlPrices: number
  hlExitTouch: number
  hlAgain: number
  hlMargin: number
  hlGrace: number
  hlSlow: number
  hlSl: number
  hlSlAtr: number
  hlEntryLive: number
  hlArea: number
  hlAreaAlpha: number
  hlFee: number
  atNoVol: number
  atSignals: number
  lvnPct: number
  lvnColor: string
  hvnPct: number
  hvnColor: string
  pvLeft: number
  pvRight: number
  pvLines: number
  pvPrice: number
  pvHighColor: string
  pvLowColor: string
  bigMult: number
  bigMinUsd: number
  bigBuys: number
  bigSells: number
  bigLabels: number
  bigBuyColor: string
  bigSellColor: string
  bigStyle: number
  bigFill: number
  bigLine: number
  bigSize: number
}

/** Aspetto e filtri di ogni indicatore (colori #rrggbb, stili linea 0 continua · 1 tratteggiata · 2 punteggiata, sì/no 1/0). */
export const STYLE_DEFAULTS = {
  emaColor: '#ede4d1', emaWidth: 1, emaStyle: 0,
  vwapColor: '#8db9da', vwapWidth: 2, vwapStyle: 0,
  volUpColor: '#5cc98a', volDnColor: '#f05d46', volAlpha: 28, volHeight: 16,
  mkSignals: 1, mkEntries: 1, mkExits: 1, mkLongColor: '#5cc98a', mkShortColor: '#f05d46', mkEntryColor: '#ede4d1', mkExitColor: '#f0b43c', mkSize: 1,
  atColor: '#8db9da', atLagColor: '#f05d46', atUpColor: '#5cc98a', atDnColor: '#f05d46', atFill: 16, atWidth: 2,
  ecUpColor: '#5cc98a', ecDnColor: '#f05d46', ecFastFill: 22, ecSlowFill: 14, ecShowFast: 1, ecShowSlow: 1, ecLines: 1,
  hlLowColor: '#ff3030', hlHighColor: '#1fdc64', hlWidth: 1.5, hlStyle: 0,
  hlHi2Color: '#a8f0c0', hlLo2Color: '#ffa3a3', hl2Width: 1.5, hl2Style: 0, hlExitColor: '#f0b43c', hlSlColor: '#ff5fa2', hlAreaUpColor: '#1fdc64', hlAreaDnColor: '#ff3030',
  pvWidth: 1, pvSize: 6,
  fpBuyColor: '#5cc98a', fpSellColor: '#f05d46', fpPocColor: '#f0b43c', fpImb: 3, fpAlpha: 100, fpPoc: 1,
  vfpCandle: 1, vfpBuyColor: '#5cc98a', vfpSellColor: '#f05d46', vfpAlpha: 100, vfpLabels: 1,
  cvdColor: '#f0b43c', cvdWidth: 1, cvdStyle: 0, dUpColor: '#5cc98a', dDnColor: '#f05d46', dAlpha: 70, cvdShow: 1, deltaShow: 1,
  divBullColor: '#5cc98a', divBearColor: '#f05d46', divWidth: 1.3, divStyle: 1, divLabels: 1, divBull: 1, divBear: 1,
  iceColor: '#f0b43c', iceSize: 6, iceLabels: 1,
  effortColor: '#f0b43c', effortSize: 3.5,
  liqLongColor: '#f05d46', liqShortColor: '#5cc98a', liqMinUsd: 0, liqFill: 20, liqSize: 20, liqLabels: 1, liqLongs: 1, liqShorts: 1,
  oiColor: '#ede4d1', oiWidth: 1, oiStyle: 0,
  profColor: '#ede4d1', profPocColor: '#f0b43c', profWidth: 12, profAlpha: 16, profVaLines: 1,
  dpBuyColor: '#5cc98a', dpSellColor: '#f05d46', dpWidth: 50, dpAlpha: 60,
  tpoColor: '#ede4d1', tpoIbColor: '#8db9da', tpoSingleColor: '#f0b43c',
  ssColor: '#8db9da', ssStyle: 1, ssSep: 1, ssIbEnd: 1,
  vbColor: '#8db9da', vbFill: 5, vbWidth: 1.2, vbOuter: 1, vbThird: 0,
  pdHL: 1, pdVwap: 1, pdPoc: 1, pdVa: 1, pdColor: '#ede4d1', pdVwapColor: '#8db9da', pdPocColor: '#f0b43c',
  anBarColor: '#8db9da', anPocColor: '#f0b43c', anWidth: 15, anOverlapColor: '#f4efe2',
  hmMin: 3, hmRef: 97, hmAlpha: 100, hmPalette: 0,
  wallBidColor: '#5cc98a', wallAskColor: '#f05d46', wallWidth: 2, wallLabels: 1,
  zoneBidColor: '#5cc98a', zoneAskColor: '#f05d46', zoneAlpha: 7, zoneLabels: 1,
}

export type IndParams = BaseParams & typeof STYLE_DEFAULTS

/** Regole di Canale medio cercate per riprodurre i 14 trade disegnati a mano su BTC 4h (22/11 - 25/12 2026). */
const HL_RULES = {
  hlTf: 60, hlLen: 42, hlSlow: 0, hlEntryLive: 1, hlSigAfter: 2, hlVolLen: 3, hlVolMult: 1, hlExitTouch: 1, hlExitOn: 1, hlMargin: 0.7, hlGrace: 3,
}

/** Impostazioni salvate prima di queste regole: si passa alle nuove una volta sola, poi valgono le scelte fatte. */
export const withHlRules = (p: Partial<IndParams> | undefined) => (p && p.hlMargin === undefined ? { ...p, ...HL_RULES } : p)

export const DEFAULT_PARAMS: IndParams = {
  ...STYLE_DEFAULTS,
  emaLen: 9, bandK1: 1, bandK2: 2, bandK3: 3, vaPct: 70, tpoMin: 30, ibMin: 60, divK: 3, effortN: 20, effortVol: 1.8,
  effortRange: 0.6, wallsK: 5, wallsSec: 30, wallsTop: 3, zonesMin: 30, zonesMult: 3, iceMult: 2.5, iceSec: 15,
  ecFast1: 5, ecFast2: 12, ecSlow1: 34, ecSlow2: 50, hlHi2: 1, hlHi2Tf: 60, hlHi2Len: 480, hlLo2: 1, hlLo2Tf: 60, hlLo2Len: 480, hlSig: 1, hlSigS: 1, hlExit: 1, hlLabels: 1, hlPrices: 1, hlAgain: 1, hlSl: 1, hlSlAtr: 2, ...HL_RULES, hlArea: 1, hlAreaAlpha: 12, hlFee: 0.07,
  atMult: 0.2, atPeriod: 28, atNoVol: 0, atSignals: 1, lvnPct: 20, lvnColor: '#c77dff', hvnPct: 30, hvnColor: '#38c6e8',
  pvLeft: 5, pvRight: 5, pvLines: 1, pvPrice: 1, pvHighColor: '#f05d46', pvLowColor: '#5cc98a',
  bigMult: 1, bigMinUsd: 0, bigBuys: 1, bigSells: 1, bigLabels: 1,
  bigBuyColor: '#5cc98a', bigSellColor: '#f05d46', bigStyle: 0, bigFill: 16, bigLine: 1.8, bigSize: 16,
}

export interface ParamField {
  key: keyof IndParams
  label: string
  hint?: string
  min: number
  max: number
  step: number
  suffix?: string
  int?: boolean
  /** casella sì/no, salvata come 1/0 */
  bool?: boolean
  /** colore, salvato come #rrggbb */
  color?: boolean
  /** scelta tra poche voci, salvata come numero */
  options?: { v: number; label: string }[]
  /** le voci in un menu a tendina invece che in una fila di pulsanti */
  select?: boolean
  /** il campo si mostra solo se serve con gli altri valori scelti */
  when?: (p: IndParams) => boolean
  /** inizio di un gruppo nella finestra, con la casella per accendere o spegnere quell'indicatore */
  section?: { title: string; toggle?: string }
}

/** Timeframe del Canale medio, in minuti: 0 = quello del grafico, HL_SESSION = dall'inizio della sessione. */
export const HL_SESSION = -1
export const HL_TFS = [
  { v: 0, label: 'Grafico' }, { v: HL_SESSION, label: 'Sessione' }, { v: 3, label: '3m' }, { v: 5, label: '5m' }, { v: 15, label: '15m' },
  { v: 30, label: '30m' }, { v: 60, label: '1h' }, { v: 240, label: '4h' }, { v: 1440, label: '1D' },
]

/** Indicatori con parametri: chiave dell'indicatore → campi. */
export const PARAM_SPECS: Record<string, { title: string; fields: ParamField[]; note?: string }> = {
  emaCloud: {
    title: 'EMA cloud',
    fields: [
      { key: 'ecShowFast', label: 'Nuvola veloce', min: 0, max: 1, step: 1, bool: true, section: { title: 'Nuvola veloce (ritracciamenti)' } },
      { key: 'ecFast1', label: 'EMA corta', hint: 'Candele', min: 2, max: 500, step: 1, int: true },
      { key: 'ecFast2', label: 'EMA lunga', hint: 'Candele', min: 2, max: 500, step: 1, int: true },
      { key: 'ecFastFill', label: 'Riempimento', min: 0, max: 80, step: 2, suffix: '%', int: true },
      { key: 'ecShowSlow', label: 'Nuvola lenta', min: 0, max: 1, step: 1, bool: true, section: { title: 'Nuvola lenta (tendenza)' } },
      { key: 'ecSlow1', label: 'EMA corta', hint: 'Candele', min: 2, max: 500, step: 1, int: true },
      { key: 'ecSlow2', label: 'EMA lunga', hint: 'Candele', min: 2, max: 500, step: 1, int: true },
      { key: 'ecSlowFill', label: 'Riempimento', min: 0, max: 80, step: 2, suffix: '%', int: true },
      { key: 'ecUpColor', label: 'Colore al rialzo', min: 0, max: 0, step: 0, color: true, section: { title: 'Aspetto' } },
      { key: 'ecDnColor', label: 'Colore al ribasso', min: 0, max: 0, step: 0, color: true },
      { key: 'ecLines', label: 'Bordi delle nuvole', min: 0, max: 1, step: 1, bool: true },
    ],
    note: 'Predefiniti come le EMA Clouds più diffuse su TradingView: 5/12 per i ritracciamenti, 34/50 per la tendenza. Calcolate sulla chiusura, sulle candele del timeframe del grafico.',
  },
  hlAvg: {
    title: 'Canale medio',
    fields: [
      { key: 'hlTf', label: 'Timeframe', hint: 'Su quali candele si calcola', min: -1, max: 1440, step: 1, int: true, select: true, options: HL_TFS },
      { key: 'hlLen', label: 'Periodi (X)', hint: 'Quante candele entrano nella media', min: 1, max: 500, step: 1, int: true, when: (p) => p.hlTf !== HL_SESSION },
      { key: 'hlHi2', label: 'Mostra la seconda media dei massimi', min: 0, max: 1, step: 1, bool: true, section: { title: 'Seconda media dei massimi' } },
      { key: 'hlHi2Tf', label: 'Timeframe', hint: 'Su quali candele si calcola', min: -1, max: 1440, step: 1, int: true, select: true, options: HL_TFS, when: (p) => !!p.hlHi2 },
      { key: 'hlHi2Len', label: 'Periodi', hint: 'Quante candele entrano nella media', min: 1, max: 500, step: 1, int: true, when: (p) => !!p.hlHi2 && p.hlHi2Tf !== HL_SESSION },
      { key: 'hlHi2Color', label: 'Colore', min: 0, max: 0, step: 0, color: true, when: (p) => !!p.hlHi2 },
      { key: 'hlLo2', label: 'Mostra la seconda media dei minimi', min: 0, max: 1, step: 1, bool: true, section: { title: 'Seconda media dei minimi' } },
      { key: 'hlLo2Tf', label: 'Timeframe', hint: 'Su quali candele si calcola', min: -1, max: 1440, step: 1, int: true, select: true, options: HL_TFS, when: (p) => !!p.hlLo2 },
      { key: 'hlLo2Len', label: 'Periodi', hint: 'Quante candele entrano nella media', min: 1, max: 500, step: 1, int: true, when: (p) => !!p.hlLo2 && p.hlLo2Tf !== HL_SESSION },
      { key: 'hlLo2Color', label: 'Colore', min: 0, max: 0, step: 0, color: true, when: (p) => !!p.hlLo2 },
      { key: 'hlSig', label: 'Segnali LONG', min: 0, max: 1, step: 1, bool: true, section: { title: 'Segnali di rottura' } },
      { key: 'hlSigS', label: 'Segnali SHORT', min: 0, max: 1, step: 1, bool: true },
      { key: 'hlSlow', label: 'Le seconde medie filtrano i segnali', hint: 'Acceso: LONG solo se il prezzo è anche sopra le seconde medie, SHORT solo se è sotto', min: 0, max: 1, step: 1, bool: true, when: (p) => !!((p.hlSig || p.hlSigS) && (p.hlHi2 || p.hlLo2)) },
      { key: 'hlEntryLive', label: 'Entrata', min: 0, max: 1, step: 1, int: true, options: [{ v: 1, label: 'Appena rompe' }, { v: 0, label: 'A candela chiusa' }], when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlSigAfter', label: 'Candele dopo la rottura', hint: 'Entro quante candele deve arrivare il volume (0 = solo quella di rottura)', min: 0, max: 200, step: 1, int: true, when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlVolLen', label: 'Periodi del volume medio', hint: 'Candele prima di quella controllata', min: 1, max: 500, step: 1, int: true, when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlVolMult', label: 'Volume minimo', hint: 'Volte il volume medio', min: 1, max: 20, step: 0.1, suffix: '×', when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlExitTouch', label: 'EXIT quando il prezzo', min: 0, max: 1, step: 1, int: true, options: [{ v: 1, label: 'Tocca la linea' }, { v: 0, label: 'Chiude oltre' }], when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlExitOn', label: 'Linea di uscita', min: 1, max: 2, step: 1, int: true, options: [{ v: 1, label: 'Prima linea' }, { v: 2, label: 'Seconda linea' }], when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlMargin', label: 'Margine di uscita', hint: 'Quanto oltre la linea deve andare il prezzo per EXIT, in ATR (0 = sulla linea)', min: 0, max: 5, step: 0.1, suffix: 'ATR', when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlGrace', label: 'Candele iniziali protette', hint: 'Entrata compresa: qui per EXIT serve la chiusura, non basta il tocco (0 = nessuna)', min: 0, max: 50, step: 1, int: true, when: (p) => !!(p.hlExitTouch && (p.hlSig || p.hlSigS)) },
      { key: 'hlAgain', label: 'Rientra dopo EXIT', hint: 'Se il prezzo è ancora oltre le linee, la prossima candela con volume dà un nuovo segnale', min: 0, max: 1, step: 1, bool: true, when: (p) => !!(p.hlExitTouch && (p.hlSig || p.hlSigS)) },
      { key: 'hlSl', label: 'Stop loss', hint: 'Il trade si chiude a EXIT o allo SL, a quello che arriva prima', min: 0, max: 1, step: 1, bool: true, section: { title: 'Stop loss' }, when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlSlAtr', label: 'Distanza dello SL', hint: 'Dal prezzo di entrata, in ATR a 14 candele del grafico', min: 0.1, max: 20, step: 0.1, suffix: 'ATR', when: (p) => !!(p.hlSl && (p.hlSig || p.hlSigS)) },
      { key: 'hlSlColor', label: 'Colore dello SL', min: 0, max: 0, step: 0, color: true, when: (p) => !!(p.hlSl && (p.hlSig || p.hlSigS)) },
      { key: 'hlLabels', label: 'Mostra le etichette sul grafico', min: 0, max: 1, step: 1, bool: true, section: { title: 'Etichette' }, when: (p) => !!(p.hlSig || p.hlSigS) },
      { key: 'hlExit', label: 'Mostra anche EXIT e SL', min: 0, max: 1, step: 1, bool: true, when: (p) => !!(p.hlLabels && (p.hlSig || p.hlSigS)) },
      { key: 'hlExitColor', label: 'Colore di EXIT', min: 0, max: 0, step: 0, color: true, when: (p) => !!(p.hlLabels && p.hlExit && (p.hlSig || p.hlSigS)) },
      { key: 'hlPrices', label: 'Mostra i prezzi di entrata e uscita', min: 0, max: 1, step: 1, bool: true, when: (p) => !!(p.hlLabels && (p.hlSig || p.hlSigS)) },
      { key: 'hlArea', label: 'Colora i trade in base al risultato', min: 0, max: 1, step: 1, bool: true, section: { title: 'Area colorata' } },
      { key: 'hlAreaUpColor', label: 'Trade in guadagno', min: 0, max: 0, step: 0, color: true, when: (p) => !!p.hlArea },
      { key: 'hlAreaDnColor', label: 'Trade in perdita', min: 0, max: 0, step: 0, color: true, when: (p) => !!p.hlArea },
      { key: 'hlFee', label: 'Costi per lato', hint: 'Commissioni e slippage tolti dal risultato (0 = non contarli)', min: 0, max: 1, step: 0.01, suffix: '%', when: (p) => !!p.hlArea },
      { key: 'hlAreaAlpha', label: 'Opacità', min: 2, max: 60, step: 2, suffix: '%', int: true, when: (p) => !!p.hlArea },
    ],
    note: 'LONG: il prezzo passa sopra le prime due linee (anche le seconde, se scegli che filtrino) e, in quella candela o entro le candele indicate, il volume supera quello medio mentre il prezzo è ancora sopra. SHORT: lo stesso sotto tutte le linee. Appena rompe: non aspetta la chiusura, la candela si segue dentro su candele più corte (1m, 3m, 5m o più secondo il grafico). A candela chiusa: serve la chiusura oltre le linee. Dopo un segnale non ne escono altri finché il trade non si chiude, a EXIT o allo SL. EXIT: dopo un LONG il prezzo scende sotto la prima linea verde del margine scelto, dopo uno SHORT sale sopra la prima linea rossa dello stesso margine, anche a candela ancora aperta; nelle candele iniziali protette serve la chiusura. In alternativa si aspetta sempre la chiusura. Si può scegliere la seconda linea; se è spenta vale la prima. L’area va dal segnale a EXIT: verde se il trade ha guadagnato, rossa se ha perso, tolti i costi; grigia finché è aperto. Grafico: le ultime X candele del timeframe aperto. Sessione: tutte le candele dalle 00:00 UTC, e riparte ogni giorno (su 1D e 1W non si mostra). Un timeframe specifico: le ultime X candele di quel timeframe, su qualsiasi grafico.',
  },
  alphaTrend: {
    title: 'AlphaTrend',
    fields: [
      { key: 'atMult', label: 'Multiplier', hint: 'Distanza dalla candela in ATR', min: 0.01, max: 10, step: 0.1 },
      { key: 'atPeriod', label: 'Common Period', hint: 'Candele di ATR e MFI', min: 2, max: 500, step: 1, int: true },
      { key: 'atNoVol', label: 'Senza volumi: RSI al posto dell’MFI', min: 0, max: 1, step: 1, bool: true },
      { key: 'atSignals', label: 'Mostra i segnali BUY e SELL', min: 0, max: 1, step: 1, bool: true },
    ],
    note: 'Predefiniti come il tuo TradingView: Multiplier 0,2, Common Period 28, sorgente la chiusura (usata solo con l’RSI).',
  },
  pivots: {
    title: 'Pivot swing',
    fields: [
      { key: 'pvLeft', label: 'Candele a sinistra', hint: 'Più basse (o più alte) prima del pivot', min: 1, max: 50, step: 1, int: true },
      { key: 'pvRight', label: 'Candele a destra', hint: 'Dopo il pivot: è anche il ritardo di conferma', min: 1, max: 50, step: 1, int: true },
      { key: 'pvLines', label: 'Linea orizzontale fino alla rottura', min: 0, max: 1, step: 1, bool: true },
      { key: 'pvPrice', label: 'Mostra il prezzo del pivot', min: 0, max: 1, step: 1, bool: true },
      { key: 'pvHighColor', label: 'Colore swing high', min: 0, max: 0, step: 0, color: true },
      { key: 'pvLowColor', label: 'Colore swing low', min: 0, max: 0, step: 0, color: true },
    ],
    note: 'Come ta.pivothigh e ta.pivotlow di TradingView. Un pivot compare solo quando sono chiuse le candele a destra: con 5 arriva 5 candele dopo il massimo o il minimo.',
  },
  bigTrades: {
    title: 'Big trades',
    fields: [
      { key: 'bigMult', label: 'Soglia', hint: 'Volte la soglia della coppia (automatica o fissa)', min: 1, max: 50, step: 0.5, suffix: '×' },
      { key: 'bigMinUsd', label: 'Valore minimo', hint: 'Importo fisso per bolla, uguale per tutte le coppie (0 = non usato)', min: 0, max: 10_000_000, step: 10_000, suffix: 'USD', int: true },
      { key: 'bigBuys', label: 'Mostra gli acquisti a mercato', min: 0, max: 1, step: 1, bool: true },
      { key: 'bigSells', label: 'Mostra le vendite a mercato', min: 0, max: 1, step: 1, bool: true },
      { key: 'bigLabels', label: 'Scrivi l’importo dentro le bolle più grandi', min: 0, max: 1, step: 1, bool: true },
      { key: 'bigBuyColor', label: 'Colore acquisti', min: 0, max: 0, step: 0, color: true },
      { key: 'bigSellColor', label: 'Colore vendite', min: 0, max: 0, step: 0, color: true },
      { key: 'bigStyle', label: 'Stile', min: 0, max: 3, step: 1, int: true,
        options: [{ v: 0, label: 'Anello' }, { v: 1, label: 'Contorno' }, { v: 2, label: 'Piena' }, { v: 3, label: 'Torta' }] },
      { key: 'bigFill', label: 'Riempimento', hint: 'Opacità dell’interno delle bolle', min: 0, max: 100, step: 5, suffix: '%', int: true },
      { key: 'bigLine', label: 'Spessore del bordo', min: 0.5, max: 5, step: 0.5, suffix: 'px' },
      { key: 'bigSize', label: 'Grandezza massima', hint: 'Raggio della bolla più grande', min: 6, max: 40, step: 1, suffix: 'px', int: true },
    ],
    note: 'Stili: Anello = interno tenue e bordo diviso tra acquisti e vendite; Contorno = solo il bordo; Piena = interno pieno del colore prevalente; Torta = interno diviso in fette di acquisti e vendite. Vale il filtro più severo tra soglia e valore minimo. La soglia della coppia è scritta in cima al Nastro; automatica o fissa si sceglie in Impostazioni → Order flow. Lo storico registrato arriva già filtrato alla soglia della coppia, quindi un filtro più basso non si può avere.',
  },
  ema: {
    title: 'EMA',
    fields: [{ key: 'emaLen', label: 'Periodi', hint: 'Candele della media', min: 2, max: 500, step: 1, int: true }],
    note: 'Cambia solo la linea sul grafico: i segnali del Trend 1h usano i periodi scelti nella scheda Profili.',
  },
  vwapBands: {
    title: 'Bande del VWAP',
    fields: [
      { key: 'bandK1', label: 'Banda interna', hint: 'Deviazioni standard', min: 0.1, max: 5, step: 0.25, suffix: 'σ' },
      { key: 'bandK2', label: 'Banda esterna', hint: 'Deviazioni standard', min: 0.1, max: 6, step: 0.25, suffix: 'σ' },
      { key: 'bandK3', label: 'Terza banda', hint: 'Deviazioni standard', min: 0.1, max: 8, step: 0.25, suffix: 'σ' },
    ],
  },
  profile: {
    title: 'Volume profile',
    fields: [{ key: 'vaPct', label: 'Value area', hint: 'Quota del volume attorno al POC', min: 50, max: 95, step: 5, suffix: '%', int: true }],
    note: 'Vale anche per i livelli di ieri (VAH, VAL) e per il profilo ancorato.',
  },
  anchored: {
    title: 'Profilo ancorato',
    fields: [
      { key: 'lvnPct', label: 'Low volume node', hint: 'Volume al massimo in % del POC (0 = spenti)', min: 0, max: 60, step: 1, suffix: '%', int: true },
      { key: 'lvnColor', label: 'Colore dei low volume node', min: 0, max: 0, step: 0, color: true },
      { key: 'hvnPct', label: 'High volume node fuori VA', hint: 'Picco almeno in % del POC (0 = spenti)', min: 0, max: 100, step: 5, suffix: '%', int: true },
      { key: 'hvnColor', label: 'Colore degli high volume node', min: 0, max: 0, step: 0, color: true },
    ],
    note: 'Low volume node: valle del profilo, livelli con poco volume fra due zone con più volume (le code non contano); linea sul livello col volume minore. High volume node: il picco di volume più alto sopra la VAH e quello sotto la VAL, solo se separato dalla value area da una valle; linea sul livello col volume maggiore.',
  },
  tpo: {
    title: 'TPO',
    fields: [{ key: 'tpoMin', label: 'Periodo per lettera', min: 5, max: 120, step: 5, suffix: 'min', int: true }],
  },
  sessionStats: {
    title: 'Statistiche di sessione',
    fields: [{ key: 'ibMin', label: 'Initial balance', hint: 'Dalla mezzanotte UTC', min: 15, max: 240, step: 15, suffix: 'min', int: true }],
  },
  divergences: {
    title: 'Divergenze di delta',
    fields: [{ key: 'divK', label: 'Candele per lato', hint: 'Per riconoscere un massimo o minimo', min: 1, max: 20, step: 1, int: true }],
  },
  effort: {
    title: 'Sforzo sul volume',
    fields: [
      { key: 'effortN', label: 'Media su', hint: 'Candele', min: 5, max: 200, step: 1, int: true },
      { key: 'effortVol', label: 'Volume almeno', hint: 'Volte la media', min: 1, max: 10, step: 0.1, suffix: '×' },
      { key: 'effortRange', label: 'Range al massimo', hint: 'Volte il range medio', min: 0.1, max: 2, step: 0.05, suffix: '×' },
    ],
  },
  walls: {
    title: 'Muri di liquidità',
    fields: [
      { key: 'wallsK', label: 'Soglia', hint: 'Volte la mediana delle fasce del book (stesso lato)', min: 2, max: 50, step: 0.5, suffix: '×' },
      { key: 'wallsSec', label: 'Presente da almeno', hint: 'Ordini rimasti lì senza interruzioni', min: 0, max: 3600, step: 5, suffix: 's', int: true },
      { key: 'wallsTop', label: 'Muri per lato', hint: 'I più grandi in dollari', min: 1, max: 10, step: 1, int: true },
    ],
    note: 'Dal book della heatmap (fino a ±10% dal prezzo, fasce fini fino a ±1,2%). Un muro resta tale finché la sua fascia tiene almeno metà della soglia; fasce attaccate diventano un solo muro. Il DOM evidenzia gli stessi muri.',
  },
  zones: {
    title: 'Zone di liquidità',
    fields: [
      { key: 'zonesMin', label: 'Storico', hint: 'Minuti di heatmap considerati', min: 5, max: 240, step: 5, suffix: 'min', int: true },
      { key: 'zonesMult', label: 'Soglia', hint: 'Volte la mediana', min: 1.5, max: 20, step: 0.5, suffix: '×' },
    ],
  },
  icebergs: {
    title: 'Iceberg',
    fields: [
      { key: 'iceMult', label: 'Eseguito almeno', hint: 'Volte la quantità visibile', min: 1.2, max: 20, step: 0.1, suffix: '×' },
      { key: 'iceSec', label: 'Entro', hint: 'Finestra di tempo', min: 2, max: 120, step: 1, suffix: 's', int: true },
    ],
  },
}


// ---------- aspetto e filtri di ogni indicatore: aggiunti in coda ai parametri di calcolo (o come voce nuova) ----------
type F = ParamField
const col = (key: keyof IndParams, label: string): F => ({ key, label, min: 0, max: 0, step: 0, color: true })
const yes = (key: keyof IndParams, label: string): F => ({ key, label, min: 0, max: 1, step: 1, bool: true })
const STYLE_OPTS = [{ v: 0, label: 'Continua' }, { v: 1, label: 'Tratteggiata' }, { v: 2, label: 'Punteggiata' }]
const lstyle = (key: keyof IndParams, label = 'Stile della linea'): F => ({ key, label, min: 0, max: 2, step: 1, int: true, options: STYLE_OPTS })
const width = (key: keyof IndParams, label = 'Spessore', max = 5): F => ({ key, label, min: 0.5, max, step: 0.5, suffix: 'px' })
const swidth = (key: keyof IndParams, label = 'Spessore'): F => ({ key, label, min: 1, max: 4, step: 1, suffix: 'px', int: true })
const pctF = (key: keyof IndParams, label: string, hint?: string, min = 0, max = 100): F => ({ key, label, hint, min, max, step: 5, suffix: '%', int: true })

const EXTRA: Record<string, { title: string; fields: F[]; note?: string }> = {
  ema: { title: 'EMA', fields: [col('emaColor', 'Colore'), swidth('emaWidth'), lstyle('emaStyle')] },
  vwap: { title: 'VWAP di sessione', fields: [col('vwapColor', 'Colore'), swidth('vwapWidth'), lstyle('vwapStyle')] },
  volume: {
    title: 'Volume',
    fields: [col('volUpColor', 'Colore candele in rialzo'), col('volDnColor', 'Colore candele in ribasso'),
      pctF('volAlpha', 'Opacità', undefined, 5, 100), pctF('volHeight', 'Altezza', 'Quota del grafico occupata dalle barre', 5, 50)],
  },
  markers: {
    title: 'Segnali, ingressi e uscite',
    fields: [yes('mkSignals', 'Mostra i segnali dei profili (L / S)'), yes('mkEntries', 'Mostra gli ingressi (Entrato)'), yes('mkExits', 'Mostra le uscite'),
      col('mkLongColor', 'Colore segnali long'), col('mkShortColor', 'Colore segnali short'), col('mkEntryColor', 'Colore ingressi'), col('mkExitColor', 'Colore uscite'),
      { key: 'mkSize', label: 'Grandezza', hint: 'Volte la grandezza normale', min: 0.5, max: 3, step: 0.1, suffix: '×' }],
  },
  alphaTrend: {
    title: 'AlphaTrend',
    fields: [col('atColor', 'Colore della linea'), col('atLagColor', 'Colore della linea ritardata (2 candele)'), col('atUpColor', 'Riempimento e BUY in rialzo'),
      col('atDnColor', 'Riempimento e SELL in ribasso'), pctF('atFill', 'Opacità del riempimento'), width('atWidth', 'Spessore', 5)],
  },
  hlAvg: { title: 'Canale medio', fields: [{ ...col('hlLowColor', 'Colore media dei minimi'), section: { title: 'Aspetto' } }, col('hlHighColor', 'Colore media dei massimi'), width('hlWidth'), lstyle('hlStyle'),
    { ...width('hl2Width', 'Spessore delle seconde medie'), when: (p) => !!(p.hlHi2 || p.hlLo2) }, { ...lstyle('hl2Style', 'Stile delle seconde medie'), when: (p) => !!(p.hlHi2 || p.hlLo2) }] },
  pivots: { title: 'Pivot swing', fields: [width('pvWidth', 'Spessore della linea', 4), { key: 'pvSize', label: 'Grandezza del triangolo', min: 2, max: 14, step: 1, suffix: 'px', int: true }] },
  footprint: {
    title: 'Footprint',
    fields: [{ key: 'fpImb', label: 'Squilibrio', hint: 'Acquisti contro vendite del livello sotto (e viceversa) per il riquadro', min: 1.5, max: 10, step: 0.5, suffix: ':1' },
      yes('fpPoc', 'Evidenzia il POC della candela'), col('fpBuyColor', 'Colore acquisti'), col('fpSellColor', 'Colore vendite'), col('fpPocColor', 'Colore del POC'),
      pctF('fpAlpha', 'Intensità delle celle', undefined, 10, 100)],
    note: 'Si vede da 3m a 30m, ingrandendo il grafico finché le colonne sono abbastanza larghe.',
  },
  volFootprint: {
    title: 'Volume footprint',
    fields: [yes('vfpCandle', 'Usa i colori delle candele'), col('vfpBuyColor', 'Colore prevalenza acquisti'), col('vfpSellColor', 'Colore prevalenza vendite'),
      pctF('vfpAlpha', 'Intensità delle barre', undefined, 10, 100), yes('vfpLabels', 'Scrivi il volume sulle barre più lunghe')],
    note: 'I due colori valgono con “Usa i colori delle candele” spento.',
  },
  cvd: {
    title: 'Delta e CVD',
    fields: [yes('deltaShow', 'Mostra le barre del delta'), yes('cvdShow', 'Mostra la linea del CVD'), col('dUpColor', 'Delta positivo'), col('dDnColor', 'Delta negativo'),
      pctF('dAlpha', 'Opacità delle barre', undefined, 10, 100), col('cvdColor', 'Colore del CVD'), swidth('cvdWidth', 'Spessore del CVD'), lstyle('cvdStyle', 'Stile del CVD')],
  },
  divergences: {
    title: 'Divergenze di delta',
    fields: [yes('divBull', 'Mostra le rialziste'), yes('divBear', 'Mostra le ribassiste'), yes('divLabels', 'Scrivi “div.” accanto alla linea'),
      col('divBullColor', 'Colore rialziste'), col('divBearColor', 'Colore ribassiste'), width('divWidth', 'Spessore', 4), lstyle('divStyle')],
  },
  icebergs: { title: 'Iceberg', fields: [col('iceColor', 'Colore'), { key: 'iceSize', label: 'Grandezza', min: 3, max: 16, step: 1, suffix: 'px', int: true }, yes('iceLabels', 'Scrivi “iceberg?”')] },
  effort: { title: 'Sforzo sul volume', fields: [col('effortColor', 'Colore'), { key: 'effortSize', label: 'Grandezza', min: 2, max: 10, step: 0.5, suffix: 'px' }] },
  liquidations: {
    title: 'Liquidazioni',
    fields: [yes('liqLongs', 'Mostra i long liquidati'), yes('liqShorts', 'Mostra gli short liquidati'),
      { key: 'liqMinUsd', label: 'Valore minimo', hint: 'Importo per quadrato (0 = tutte)', min: 0, max: 10_000_000, step: 1000, suffix: 'USD', int: true },
      col('liqLongColor', 'Colore long liquidati'), col('liqShortColor', 'Colore short liquidati'), pctF('liqFill', 'Riempimento'),
      { key: 'liqSize', label: 'Grandezza massima', min: 6, max: 40, step: 1, suffix: 'px', int: true }, yes('liqLabels', 'Scrivi l’importo sui quadrati grandi')],
    note: 'Grandezza in proporzione all’importo, rispetto alla liquidazione più grande in vista.',
  },
  oi: { title: 'Open interest', fields: [col('oiColor', 'Colore'), swidth('oiWidth'), lstyle('oiStyle')] },
  profile: {
    title: 'Volume profile',
    fields: [col('profColor', 'Colore delle barre'), col('profPocColor', 'Colore del POC'), pctF('profAlpha', 'Opacità in value area', undefined, 5, 80),
      pctF('profWidth', 'Larghezza', 'Quota della larghezza del grafico', 4, 40), yes('profVaLines', 'Linee VAH e VAL')],
  },
  deltaProfile: {
    title: 'Delta profile',
    fields: [col('dpBuyColor', 'Colore delta positivo'), col('dpSellColor', 'Colore delta negativo'), pctF('dpAlpha', 'Opacità', undefined, 10, 100),
      { key: 'dpWidth', label: 'Larghezza', min: 20, max: 200, step: 10, suffix: 'px', int: true }],
  },
  tpo: { title: 'TPO', fields: [col('tpoColor', 'Colore delle lettere'), col('tpoIbColor', 'Colore initial balance (A, B)'), col('tpoSingleColor', 'Colore single print')] },
  sessionStats: { title: 'Statistiche di sessione', fields: [col('ssColor', 'Colore'), lstyle('ssStyle'), yes('ssIbEnd', 'Linea di fine initial balance'), yes('ssSep', 'Separatore della sessione (00:00 UTC)')] },
  vwapBands: { title: 'Bande del VWAP', fields: [yes('vbOuter', 'Mostra la banda esterna'), yes('vbThird', 'Mostra la terza banda'), col('vbColor', 'Colore'), pctF('vbFill', 'Riempimento tra le bande interne', undefined, 0, 40), width('vbWidth', 'Spessore', 4)] },
  prevDay: {
    title: 'Livelli di ieri',
    fields: [yes('pdHL', 'Massimo e minimo'), yes('pdVwap', 'VWAP'), yes('pdPoc', 'POC'), yes('pdVa', 'VAH e VAL'),
      col('pdColor', 'Colore massimo, minimo, VAH, VAL'), col('pdVwapColor', 'Colore VWAP'), col('pdPocColor', 'Colore POC')],
  },
  anchored: { title: 'Profilo ancorato', fields: [col('anBarColor', 'Colore delle barre'), col('anPocColor', 'Colore del POC'), pctF('anWidth', 'Larghezza', 'Quota della larghezza del grafico', 5, 40), col('anOverlapColor', 'Colore della parte in comune')] },
  heatmap: {
    title: 'Heatmap della liquidità',
    fields: [{ key: 'hmPalette', label: 'Colori', min: 0, max: 1, step: 1, int: true, options: [{ v: 0, label: 'Termica (blu → rosso)' }, { v: 1, label: 'Brace' }] },
      pctF('hmMin', 'Nascondi sotto', 'Quote del book più piccole di questa percentuale del riferimento', 0, 90),
      { key: 'hmRef', label: 'Contrasto', hint: 'Percentile usato come “massimo”: più basso = più colori accesi', min: 50, max: 100, step: 1, suffix: '°', int: true },
      pctF('hmAlpha', 'Opacità', undefined, 10, 100)],
    note: 'Termica: blu poca liquidità, giallo e arancio tanta, rosso e bianco i blocchi più grandi. Copre ±10% dal prezzo (fasce fini fino a ±1,2%, più larghe oltre), dal book completo di OKX letto ogni 3 secondi; lo storico registrato prima di oggi copre solo pochi livelli vicino al prezzo.',
  },
  walls: { title: 'Muri di liquidità', fields: [col('wallBidColor', 'Colore lato acquisti (bid)'), col('wallAskColor', 'Colore lato vendite (ask)'), width('wallWidth', 'Spessore', 6), yes('wallLabels', 'Scrivi la quantità')] },
  zones: { title: 'Zone di liquidità', fields: [col('zoneBidColor', 'Colore lato acquisti (bid)'), col('zoneAskColor', 'Colore lato vendite (ask)'), pctF('zoneAlpha', 'Riempimento', undefined, 0, 40), yes('zoneLabels', 'Scrivi “zona liquidità”')] },
}
for (const [k, v] of Object.entries(EXTRA)) {
  const cur = PARAM_SPECS[k]
  if (cur) cur.fields.push(...v.fields)
  else PARAM_SPECS[k] = v
}
// VWAP e bande del VWAP in un'unica finestra: si apre da "Modifica" di tutte e due le voci
{
  const v = PARAM_SPECS.vwap.fields
  const b = PARAM_SPECS.vwapBands.fields
  const both = {
    title: 'VWAP e bande',
    fields: [
      { ...v[0], section: { title: 'Linea del VWAP', toggle: 'vwap' } }, ...v.slice(1),
      { ...b[0], section: { title: 'Bande del VWAP', toggle: 'vwapBands' } }, ...b.slice(1),
    ],
    note: 'Il VWAP riparte ogni giorno alle 00:00 UTC; le bande stanno a ± deviazioni standard dei prezzi pesati per volume della stessa sessione. Su 1D e 1W il VWAP non si mostra.',
  }
  PARAM_SPECS.vwap = both
  PARAM_SPECS.vwapBands = both
}

/** Colore di un parametro come prefisso rgba( , o il predefinito se non valido. */
export function pcol(key: keyof IndParams): string {
  const v = String(cur[key])
  const h = /^#[0-9a-f]{6}$/i.test(v) ? v : String(DEFAULT_PARAMS[key])
  const n = parseInt(h.slice(1, 7), 16)
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},`
}
/** Tratteggio del canvas per uno stile linea (0 continua, 1 tratteggiata, 2 punteggiata). */
export const dashOf = (st: number): number[] => (st === 1 ? [5, 4] : st === 2 ? [1, 3] : [])

let cur: IndParams = { ...DEFAULT_PARAMS }

/** Parametri correnti (letti dai calcoli degli indicatori). */
export const P = () => cur

export function setParams(p: Partial<IndParams> | undefined) {
  cur = cleanParams(p)
}

/** Valori salvati ripuliti: un numero non valido (vuoto, NaN, testo) o un colore sbagliato tornano al predefinito,
 * così un campo scritto male non spegne un indicatore. */
export function cleanParams(p: Partial<IndParams> | undefined): IndParams {
  const out: any = { ...DEFAULT_PARAMS }
  for (const [k, v] of Object.entries(p ?? {})) {
    const def = (DEFAULT_PARAMS as any)[k]
    if (def === undefined) continue
    if (typeof def === 'number') {
      const n = typeof v === 'number' ? v : Number(v)
      if (v !== null && v !== '' && Number.isFinite(n)) out[k] = n
    } else if (typeof def === 'string') {
      if (typeof v === 'string' && /^#[0-9a-f]{6}$/i.test(v)) out[k] = v
    }
  }
  return out
}

export function clampParam(f: ParamField, v: number) {
  const x = Math.max(f.min, Math.min(f.max, v))
  return f.int ? Math.round(x) : Math.round(x * 1000) / 1000
}
