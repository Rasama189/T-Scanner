// Libreria di strategie del Backtest (le regole vere sono in backend/backtest/strategies.py).

export type StrategyId = 'vwap_pullback' | 'breakout' | 'vwap_revert' | 'ema_ribbon' | 'orb' | 'cvd_divergence' | 'absorption' | 'big_trades' | 'va_reentry' | 'ib_breakout' | 'alphatrend'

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
  orderflow?: boolean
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
  {
    id: 'cvd_divergence', name: 'Divergenza di CVD', orderflow: true,
    desc: 'Nuovo massimo (minimo) della sessione più alto (basso) del precedente con il CVD di sessione più basso (alto): i compratori (venditori) aggressivi si stanno esaurendo. Massimo/minimo confermato dopo N candele, opzionalmente oltre la banda del VWAP. Target al VWAP, stop oltre l’estremo.',
    defaults: { k: 3, band_sd: 1, stop_atr: 0.3, min_rr: 1 },
    fields: [
      { key: 'k', label: 'Candele per lato', hint: 'Per confermare massimo/minimo' },
      { key: 'band_sd', label: 'Oltre la banda', hint: 'Deviazioni dal VWAP, 0 = spento', step: 0.5, suffix: 'σ' },
      { key: 'stop_atr', label: 'Margine dello stop', hint: 'In ATR', step: 0.1, suffix: '×' },
      { key: 'min_rr', label: 'Rapporto min.', hint: 'Guadagno atteso / rischio', step: 0.25 },
    ],
  },
  {
    id: 'absorption', name: 'Assorbimento', orderflow: true,
    desc: 'Sforzo senza risultato: volume molto sopra la media, range stretto e delta contro la chiusura (tanta vendita aggressiva ma la candela chiude nella metà alta → long, e viceversa). Opzionale: solo vicino ai livelli di ieri (POC, VAH, VAL, massimo, minimo). Stop oltre l’estremo, target in R.',
    defaults: { vol_mult: 1.8, range_mult: 0.8, delta_frac: 0.15, level: 'none', level_atr: 0.5, stop_atr: 0.2, r_target: 2 },
    fields: [
      { key: 'vol_mult', label: 'Volume almeno', hint: 'Volte la media di 20', step: 0.1, suffix: '×' },
      { key: 'range_mult', label: 'Range al massimo', hint: 'Volte il range medio', step: 0.1, suffix: '×' },
      { key: 'delta_frac', label: 'Delta contrario', hint: 'Quota del volume', step: 0.05 },
      { key: 'level', label: 'Livelli', kind: 'choice', choices: [{ v: 'none', label: 'Ovunque' }, { v: 'prevday', label: 'Livelli di ieri' }] },
      { key: 'level_atr', label: 'Vicino al livello', hint: 'Entro ATR', step: 0.1, suffix: '×' },
      { key: 'stop_atr', label: 'Margine dello stop', step: 0.1, suffix: '×' },
      { key: 'r_target', label: 'Target × rischio', step: 0.5 },
    ],
  },
  {
    id: 'big_trades', name: 'Big trades', orderflow: true,
    desc: 'Candela con acquisti (vendite) aggressivi di ordini grandi netti oltre una quota del volume medio e chiusura nella parte giusta della candela: entrano i grossi, si segue. Ordini grandi = nozionale ≥ volume 24 h × 10⁻⁵ (BTC circa 100k USDT).',
    defaults: { net_mult: 0.3, close_pos: 0.6, vwap_filter: true, stop_atr: 1.5, r_target: 2 },
    fields: [
      { key: 'net_mult', label: 'Big netti almeno', hint: 'Volte il volume medio', step: 0.1, suffix: '×' },
      { key: 'close_pos', label: 'Chiusura nella candela', hint: 'Posizione minima (long)', step: 0.1 },
      { key: 'stop_atr', label: 'Stop × ATR', step: 0.1 },
      { key: 'r_target', label: 'Target × rischio', step: 0.5 },
      { key: 'vwap_filter', label: 'Solo dal lato giusto del VWAP', kind: 'bool' },
    ],
  },
  {
    id: 'va_reentry', name: 'Rientro nella value area',
    desc: 'Regola dell’80%: la sessione apre fuori dalla value area di ieri, poi chiude dentro per N candele di fila (2 × 15m = due periodi TPO da 30 minuti). Target al lato opposto della value area, stop oltre l’estremo delle candele di rientro. Profilo stimato dalle candele.',
    defaults: { va_pct: 70, hold_bars: 2, window_h: 8, stop_atr: 0.3, min_rr: 1 },
    fields: [
      { key: 'va_pct', label: 'Value area', step: 5, suffix: '%' },
      { key: 'hold_bars', label: 'Candele dentro', hint: 'Di fila' },
      { key: 'window_h', label: 'Finestra', hint: 'Ore dalla mezzanotte UTC', step: 1, suffix: 'h' },
      { key: 'stop_atr', label: 'Margine dello stop', step: 0.1, suffix: '×' },
      { key: 'min_rr', label: 'Rapporto min.', step: 0.25 },
    ],
  },
  {
    id: 'ib_breakout', name: 'Rottura dell’initial balance',
    desc: 'Initial balance = massimo e minimo della prima ora (o mezz’ora) dall’apertura della sessione. Segnale alla prima chiusura oltre l’IB entro la finestra, dal lato del VWAP, con conferma facoltativa del delta della candela. Stop al lato opposto (o a metà), target in R.',
    defaults: { session: 'us', ib_min: 60, window_h: 3, delta_confirm: false, vwap_filter: true, stop_mode: 'mid', r_target: 1.5 },
    fields: [
      { key: 'session', label: 'Sessione', kind: 'choice', choices: [{ v: 'us', label: 'New York' }, { v: 'london', label: 'Londra' }, { v: 'utc', label: 'UTC' }] },
      { key: 'ib_min', label: 'Initial balance', hint: 'Minuti', step: 15, suffix: 'min' },
      { key: 'window_h', label: 'Finestra breakout', hint: 'Ore dopo l’IB', step: 0.5, suffix: 'h' },
      { key: 'stop_mode', label: 'Stop', kind: 'choice', choices: [{ v: 'range', label: 'Lato opposto' }, { v: 'mid', label: 'Metà IB' }] },
      { key: 'r_target', label: 'Target × rischio', step: 0.5 },
      { key: 'vwap_filter', label: 'Solo dal lato giusto del VWAP', kind: 'bool' },
      { key: 'delta_confirm', label: 'Delta della candela a favore (order flow)', kind: 'bool' },
    ],
  },
  {
    id: 'alphatrend', name: 'AlphaTrend',
    desc: 'Indicatore AlphaTrend (KivancOzbilgic): ingresso ai segnali BUY e SELL a candela chiusa (la linea che cambia verso rispetto a 2 candele prima, segnali alternati). Uscita predefinita: quando una candela tocca le linee (per un long il minimo arriva alla più alta tra AlphaTrend e AlphaTrend di 2 candele prima, all’ultima chiusura; per uno short il massimo alla più bassa), al prezzo della linea. In alternativa al segnale opposto o alla chiusura oltre la linea.',
    defaults: { mult: 0.2, period: 28, novolume: false, exit_mode: 'touch', delay: false },
    fields: [
      { key: 'mult', label: 'Multiplier', hint: 'Distanza in ATR', step: 0.1 },
      { key: 'period', label: 'Common Period', hint: 'Candele di ATR e MFI' },
      { key: 'exit_mode', label: 'Uscita', kind: 'choice', choices: [{ v: 'touch', label: 'Candela tocca le linee' }, { v: 'reverse', label: 'Segnale opposto' }, { v: 'line', label: 'Chiusura oltre la linea' }] },
      { key: 'novolume', label: 'Senza volumi: RSI al posto dell’MFI', kind: 'bool' },
      { key: 'delay', label: 'Ingresso una candela dopo (alert “Confirmed”)', kind: 'bool' },
    ],
  },
]

export const strategyName = (id?: string) => STRATEGIES.find((s) => s.id === id)?.name
export const isStrategy = (id?: string): id is StrategyId => !!STRATEGIES.find((s) => s.id === id)

/** Parametri dei profili segnale della libreria, da caricare nel Backtest (stessi di backend/scanner/profiles.py). */
export const PROFILE_PRESETS: Record<StrategyId, { profile: string; bar: string; exit?: 'levels' | 'trail' | 'strategy'; trail_atr?: number; filters: { rvol_min?: number; trend_len?: number; mtf?: 'off' | '4H' }; sp: Record<string, number | string | boolean> }> = {
  orb: { profile: 'ORB New York 15m', bar: '15m', filters: { rvol_min: 1.5 }, sp: { session: 'us', or_bars: 2, window_h: 2, stop_mode: 'range', r_target: 2, vwap_filter: true } },
  vwap_revert: { profile: 'Ritorno al VWAP 1h', bar: '1H', filters: { trend_len: 200 }, sp: { band_atr: 2, stop_atr: 0.5, min_rr: 1 } },
  ema_ribbon: { profile: 'Ventaglio EMA 1h', bar: '1H', filters: { rvol_min: 1.2, mtf: '4H' }, sp: { fast: 12, mid: 26, slow: 100, stop_atr: 2, r_target: 2 } },
  breakout: { profile: 'Breakout 1h', bar: '1H', filters: { rvol_min: 1.5 }, sp: { lookback: 20, squeeze: 6, stop_atr: 2, r_target: 3 } },
  ib_breakout: { profile: 'Initial balance NY 15m', bar: '15m', filters: {}, sp: { session: 'us', ib_min: 60, window_h: 2, delta_confirm: false, vwap_filter: true, stop_mode: 'range', r_target: 1 } },
  big_trades: { profile: 'Big trades 1h', bar: '1H', exit: 'trail', trail_atr: 3, filters: {}, sp: { net_mult: 0.2, close_pos: 0.5, vwap_filter: false } },
  cvd_divergence: { profile: 'Divergenza CVD 15m', bar: '15m', filters: {}, sp: { k: 5, band_sd: 0, stop_atr: 0.2, min_rr: 0.5 } },
  absorption: { profile: 'Assorbimento 15m', bar: '15m', filters: {}, sp: { vol_mult: 1.5, range_mult: 1, delta_frac: 0.15, level: 'none', r_target: 3 } },
  va_reentry: { profile: 'Rientro value area 15m', bar: '15m', filters: {}, sp: { va_pct: 60, hold_bars: 4, window_h: 8, stop_atr: 1, min_rr: 1.5 } },
  alphatrend: { profile: 'AlphaTrend (parametri TradingView)', bar: '4H', exit: 'strategy', filters: {}, sp: { mult: 0.2, period: 28, novolume: false, exit_mode: 'touch' } },
  vwap_pullback: { profile: 'Pullback al VWAP 1h', bar: '1H', filters: {}, sp: { trend_len: 200, touch_atr: 0.2, stop_atr: 0.5, r_target: 3 } },
}
