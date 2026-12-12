export interface Instrument {
  instId: string
  base: string
  quote: string
  tickSz: number
  lotSz: number
  minSz: number
  ctVal: number
  lever: number
  instType?: 'SWAP' | 'FUTURES'
  label?: string
  scan?: boolean // nell'universo dello scanner (segnali); gli altri solo grafico e ticket
  expTime?: number | null
}

export interface NewsItem {
  title: string
  source: string
  ts: number
  url: string
  provider: string
}

export interface Signal {
  id: number
  ts: number
  close_ts: number
  inst: string
  side: 'long' | 'short'
  confirmed: number
  price: number
  ema: number
  vwap: number
  vol24h: number | null
  news: NewsItem[] | null
  mtf?: Record<string, 'pro' | 'contro' | 'misto'> | null
  /** contesto 4h alla chiusura della candela: 1 rialzo, -1 ribasso, 0 misto, null se non si poteva dire */
  ctx4h?: number | null
  profile?: ProfileKey
  bar?: string
  stop?: number | null
  target?: number | null
}

export interface Tracked {
  id: number
  signal_id: number | null
  inst: string
  side: 'long' | 'short'
  entry_px: number
  entry_ts: number
  candle_ts: number
  exit_signal_ts: number | null
  exit_signal_px: number | null
  paper_pos: number
  real_pos?: number
  status: string
  profile?: ProfileKey
  stop?: number | null
  target?: number | null
  exit_reason?: string | null
}

export interface Ticker {
  last: number
  bid: number
  ask: number
  ts: number
  open24h?: number
  high24h?: number
  low24h?: number
}

export interface Status {
  connected: boolean
  instruments: number
  ready: number
  warm_total: number
  warm_done: number
  next_close: number
  server_time: number
  last_scan: { ts?: number; evaluated?: number; signals?: number; unconfirmed?: number; seconds?: number }
  focus: string | null
  error?: string
}

export interface Position {
  inst: string
  side: 'long' | 'short'
  qty: number
  entry: number
  leverage: number
  mode: string
  margin: number
  open_ts: number
  fees: number
  funding: number
  realized: number
  sl: number | null
  tp: number | null
  mark: number
  upnl: number
  liq: number | null
  signal_id: number | null
  /** OKX "Split Position": le singole posizioni sommate in questa, dalla più vecchia. Vuoto se è una sola. */
  parts?: PositionPart[]
}

export interface PositionPart {
  pos_id: string
  side: 'long' | 'short'
  qty: number
  contracts: number
  entry: number
  upnl: number
  open_ts: number
}

export interface Order {
  id: number | string
  inst: string
  side: 'buy' | 'sell'
  type: 'market' | 'limit' | 'stop_market' | 'stop_limit'
  qty: number
  px: number | null
  trigger: number | null
  reduce_only: boolean
  sl: number | null
  tp: number | null
  ts: number
  triggered: boolean
}

export interface Account {
  name: string
  balance: number
  equity: number
  available: number
  used_margin: number
  day_pnl: number
  ccy?: string // conto reale: moneta con il valore più alto
  positions: Position[]
  orders: Order[]
  /** solo conto OKX: false con chiave in sola lettura */
  can_trade?: boolean
  real?: boolean
}

export type AccountName = 'live' | 'replay' | 'okx_real'

export interface OkxStatus {
  set: boolean
  connected: boolean
  tested: boolean
  /** Il programma è appena partito e sta ancora collegando il conto: non è "scollegato". */
  pending?: boolean
  can_trade: boolean
  error: string | null
  acct_ok: boolean | null
  pos_mode: string | null
  tradable?: string[] | null // strumenti che il conto OKX può tradare (null: non ancora letti)
}

export interface FavState {
  inst: string
  last: number | null
  open24h: number | null
  close: number | null
  ema: number | null
  vwap: number | null
  vol24h: number | null
  last_signal: { id: number; ts: number; side: 'long' | 'short'; price: number } | null
  listed: boolean
}

export interface Settings {
  favorites: string[]
  quote_ccys: string[]
  excluded_instruments: string[]
  paper: {
    initial_balance: number
    leverage: number
    margin_mode: 'isolated' | 'cross'
    maker_fee: number
    taker_fee: number
    funding: boolean
    market_at_book: boolean
    maint_margin: number
  }
  notifications: { new_signal: boolean; exit_signal: boolean; paper_fill: boolean; disconnect: boolean; line_alert?: boolean; sound: boolean }
  okx?: { max_order_usdt: number }
  /** Filtri comuni a tutti i profili. min_vol24h: volume minimo delle 24 ore in dollari (0 = spento). */
  filters?: { min_vol24h?: number }
  orderflow: { retention_days: number; big_trade_usd: number; big_trade_auto: boolean; tape_speed_seconds: number }
  chart?: CandleColors
  profiles?: {
    ema_vwap_3m?: { enabled: boolean }
    trend_1h?: TrendProfile
    soldiers_15m?: SoldiersProfile
    [lib: string]: { enabled: boolean; sides?: 'both' | 'long' | 'short' } | undefined
  }
}

export type ProfileKey = string

export interface SoldiersProfile {
  enabled: boolean
  sides: 'both' | 'long' | 'short'
  body_atr: number
  wick_max: number
  context: 'none' | 'pullback'
  r_target: number
  rvol_min: number
}

export interface TrendProfile {
  enabled: boolean
  ema_len: number
  sides: 'both' | 'long' | 'short'
  /** trail = stop mobile chandelier (predefinito), atr = stop e target fissi */
  exit: 'trail' | 'atr'
  trail_atr: number
  atr_stop: number
  atr_target: number
  trend_len: number
  vwap_slope: boolean
}

/** Colori delle candele scelti nelle Impostazioni (#rrggbb). */
export interface CandleColors {
  up_body: string
  down_body: string
  up_wick: string
  down_wick: string
  up_border: string
  down_border: string
}

export interface ReplayInfo {
  active: boolean
  inst: string | null
  speed: number
  playing: boolean
  cursor_ts: number | null
  end_ts: number | null
  remaining: number
  /** timeframe in riproduzione: nel replay lo decide il programma, così ogni pagina aperta vede lo stesso */
  bar: string
  session: number
  pause_on_signal: boolean
  /** le operazioni di questa sessione sono quelle del diario dopo questa riga */
  journal_from: number
  signal: ReplaySignal | null
  error: string | null
}

export interface ReplaySignal {
  ts: number
  side: 'long' | 'short'
  price: number
  bar: string
  profile?: ProfileKey
  stop?: number | null
  target?: number | null
}

export interface Candle {
  ts: number
  o: number
  h: number
  l: number
  c: number
  vol: number
  volCcy?: number
  confirm: boolean
}

export interface FootprintCandle {
  t: number
  first?: number
  last?: number
  levels: [number, number, number][] // prezzo, acquisti, vendite (valuta base)
}

export interface HeatCol {
  ts: number
  step: number
  b: [number, number][]
  a: [number, number][]
  /** fasce larghe (fs) oltre ±1,2% fino a ±10% dal prezzo */
  fb?: [number, number][]
  fa?: [number, number][]
  fs?: number
}

export type Trade = [number, number, number, number] // ts, px, sz (base), lato (+1 acquisto aggressore)
