// Libreria di strategie del Backtest (le regole vere sono in backend/backtest/strategies.py).

export type StrategyId = 'vwap_pullback' | 'breakout' | 'vwap_revert' | 'ema_ribbon' | 'orb'

export interface StratField {
  key: string
  label: string
  hint?: string
  step?: number
  suffix?: string
  kind?: 'num' | 'bool' | 'choice'
  choices?: { v: string; label: string }[]
}

export interface StrategyMeta {
  id: StrategyId
  name: string
  desc: string
  defaults: Record<string, number | string | boolean>
  fields: StratField[]
}

export const STRATEGIES: StrategyMeta[] = [
  {
    id: 'vwap_pullback', name: 'Pullback al VWAP',
    desc: 'Nel trend (prezzo dal lato giusto dell’EMA lunga, VWAP inclinato, EMA9 oltre il VWAP) il prezzo torna a toccare il VWAP e la candela chiude di nuovo dal lato del trend. Stop oltre l’estremo della candela, target in multipli del rischio.',
    defaults: { trend_len: 200, touch_atr: 0, stop_atr: 0.3, r_target: 2 },
    fields: [
      { key: 'trend_len', label: 'EMA del trend', hint: '0 = senza filtro trend' },
      { key: 'touch_atr', label: 'Tolleranza tocco', hint: 'Distanza dal VWAP in ATR', step: 0.1, suffix: '×' },
      { key: 'stop_atr', label: 'Margine dello stop', hint: 'Oltre l’estremo della candela, in ATR', step: 0.1, suffix: '×' },
      { key: 'r_target', label: 'Target × rischio', step: 0.5 },
    ],
  },
  {
    id: 'breakout', name: 'Breakout di range',
    desc: 'Chiusura oltre il massimo (long) o il minimo (short) delle ultime N candele, la prima dopo il range. Con il filtro di compressione il range deve essere stretto rispetto all’ATR. Stop a k×ATR, target in multipli del rischio (oppure stop mobile).',
    defaults: { lookback: 20, squeeze: 0, stop_atr: 1.5, r_target: 2 },
    fields: [
      { key: 'lookback', label: 'Candele del range', hint: 'Massimo/minimo delle ultime N' },
      { key: 'squeeze', label: 'Compressione max.', hint: 'Ampiezza del range in ATR, 0 = spento', step: 0.5, suffix: '×' },
      { key: 'stop_atr', label: 'Stop × ATR', step: 0.1 },
      { key: 'r_target', label: 'Target × rischio', step: 0.5 },
    ],
  },
  {
    id: 'vwap_revert', name: 'Ritorno al VWAP',
    desc: 'Il prezzo si allontana dal VWAP di oltre k×ATR e la candela chiude girando verso il VWAP: si punta al ritorno alla media. Target al VWAP, stop oltre l’estremo della candela; trade scartato se il guadagno atteso è meno di N volte il rischio.',
    defaults: { band_atr: 2, stop_atr: 0.5, min_rr: 1 },
    fields: [
      { key: 'band_atr', label: 'Distanza dal VWAP', hint: 'In ATR', step: 0.25, suffix: '×' },
      { key: 'stop_atr', label: 'Margine dello stop', hint: 'Oltre l’estremo, in ATR', step: 0.1, suffix: '×' },
      { key: 'min_rr', label: 'Rapporto min.', hint: 'Guadagno atteso / rischio', step: 0.25 },
    ],
  },
  {
    id: 'ema_ribbon', name: 'Ventaglio EMA',
    desc: 'L’EMA veloce incrocia la media con entrambe dal lato giusto dell’EMA lenta (ventaglio ordinato): ingresso a favore del trend. Stop a k×ATR e target in R, oppure stop mobile.',
    defaults: { fast: 9, mid: 21, slow: 50, stop_atr: 1.5, r_target: 2 },
    fields: [
      { key: 'fast', label: 'EMA veloce' },
      { key: 'mid', label: 'EMA media' },
      { key: 'slow', label: 'EMA lenta' },
      { key: 'stop_atr', label: 'Stop × ATR', step: 0.1 },
      { key: 'r_target', label: 'Target × rischio', step: 0.5 },
    ],
  },
  {
    id: 'orb', name: 'Opening range breakout',
    desc: 'Massimo e minimo delle prime candele dopo l’apertura della sessione (New York 9:30, Londra 8:00 o mezzanotte UTC, ora legale compresa); il primo breakout in chiusura entro la finestra, dal lato giusto del VWAP. Stop al lato opposto del range (o a metà), target in R. Da usare sul 15m o meno.',
    defaults: { session: 'us', or_bars: 2, window_h: 3, stop_mode: 'range', r_target: 1.5, vwap_filter: true },
    fields: [
      { key: 'session', label: 'Sessione', kind: 'choice', choices: [{ v: 'us', label: 'New York' }, { v: 'london', label: 'Londra' }, { v: 'utc', label: 'UTC' }] },
      { key: 'or_bars', label: 'Candele del range', hint: 'Dall’apertura (2 × 15m = 30 minuti)' },
      { key: 'window_h', label: 'Finestra breakout', hint: 'Ore dopo il range', step: 0.5, suffix: 'h' },
      { key: 'stop_mode', label: 'Stop', kind: 'choice', choices: [{ v: 'range', label: 'Lato opposto' }, { v: 'mid', label: 'Metà range' }] },
      { key: 'r_target', label: 'Target × rischio', step: 0.5 },
      { key: 'vwap_filter', label: 'Solo dal lato giusto del VWAP', kind: 'bool' },
    ],
  },
]

export const strategyName = (id?: string) => STRATEGIES.find((s) => s.id === id)?.name
export const isStrategy = (id?: string): id is StrategyId => !!STRATEGIES.find((s) => s.id === id)

/** Parametri dei profili segnale della libreria, da caricare nel Backtest (stessi di backend/scanner/profiles.py). */
export const PROFILE_PRESETS: Record<StrategyId, { profile: string; bar: string; filters: { rvol_min?: number; trend_len?: number; mtf?: 'off' | '4H' }; sp: Record<string, number | string | boolean> }> = {
  orb: { profile: 'ORB New York 15m', bar: '15m', filters: { rvol_min: 1.5 }, sp: { session: 'us', or_bars: 2, window_h: 2, stop_mode: 'range', r_target: 2, vwap_filter: true } },
  vwap_revert: { profile: 'Ritorno al VWAP 1h', bar: '1H', filters: { trend_len: 200 }, sp: { band_atr: 2, stop_atr: 0.5, min_rr: 1 } },
  ema_ribbon: { profile: 'Ventaglio EMA 1h', bar: '1H', filters: { rvol_min: 1.2, mtf: '4H' }, sp: { fast: 12, mid: 26, slow: 100, stop_atr: 2, r_target: 2 } },
  breakout: { profile: 'Breakout 1h', bar: '1H', filters: { rvol_min: 1.5 }, sp: { lookback: 20, squeeze: 6, stop_atr: 2, r_target: 3 } },
  vwap_pullback: { profile: 'Pullback al VWAP 1h', bar: '1H', filters: {}, sp: { trend_len: 200, touch_atr: 0.2, stop_atr: 0.5, r_target: 3 } },
}
