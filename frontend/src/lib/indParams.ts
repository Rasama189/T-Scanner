// Parametri modificabili degli indicatori del grafico (pulsante "Modifica" nella lista Indicatori).
// I valori vivono negli indicatori salvati nel browser; qui c'è la copia corrente letta dai calcoli.

export interface IndParams {
  emaLen: number
  bandK1: number
  bandK2: number
  vaPct: number
  tpoMin: number
  ibMin: number
  divK: number
  effortN: number
  effortVol: number
  effortRange: number
  wallsMult: number
  zonesMin: number
  zonesMult: number
  iceMult: number
  iceSec: number
  atMult: number
  atPeriod: number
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
}

export const DEFAULT_PARAMS: IndParams = {
  emaLen: 9, bandK1: 1, bandK2: 2, vaPct: 70, tpoMin: 30, ibMin: 60, divK: 3, effortN: 20, effortVol: 1.8,
  effortRange: 0.6, wallsMult: 4, zonesMin: 30, zonesMult: 3, iceMult: 2.5, iceSec: 15,
  atMult: 0.2, atPeriod: 28, atNoVol: 0, atSignals: 1, lvnPct: 20, lvnColor: '#c77dff', hvnPct: 30, hvnColor: '#38c6e8',
  pvLeft: 5, pvRight: 5, pvLines: 1, pvPrice: 1, pvHighColor: '#f05d46', pvLowColor: '#5cc98a',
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
}

/** Indicatori con parametri: chiave dell'indicatore → campi. */
export const PARAM_SPECS: Record<string, { title: string; fields: ParamField[]; note?: string }> = {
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
  ema: {
    title: 'EMA',
    fields: [{ key: 'emaLen', label: 'Periodi', hint: 'Candele della media', min: 2, max: 500, step: 1, int: true }],
    note: 'Cambia solo la linea sul grafico: i segnali del profilo EMA9/VWAP 3m restano calcolati con l’EMA9.',
  },
  vwapBands: {
    title: 'Bande del VWAP',
    fields: [
      { key: 'bandK1', label: 'Banda interna', hint: 'Deviazioni standard', min: 0.1, max: 5, step: 0.25, suffix: 'σ' },
      { key: 'bandK2', label: 'Banda esterna', hint: 'Deviazioni standard', min: 0.1, max: 6, step: 0.25, suffix: 'σ' },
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
    fields: [{ key: 'wallsMult', label: 'Soglia', hint: 'Volte la quantità media del book', min: 1.5, max: 20, step: 0.5, suffix: '×' }],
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

let cur: IndParams = { ...DEFAULT_PARAMS }

/** Parametri correnti (letti dai calcoli degli indicatori). */
export const P = () => cur

export function setParams(p: Partial<IndParams> | undefined) {
  cur = { ...DEFAULT_PARAMS, ...(p ?? {}) }
}

export function clampParam(f: ParamField, v: number) {
  const x = Math.max(f.min, Math.min(f.max, v))
  return f.int ? Math.round(x) : Math.round(x * 1000) / 1000
}
