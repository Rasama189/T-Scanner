// Dati del grafico per lo strumento aperto: candele, EMA9, VWAP, footprint, book, nastro. Aggiornati in tempo reale.
import { link } from './ws'
import { IcebergDetector, aggregateTrades, barStartOf, sessionOf, type BigTrade, type Levels } from './orderflow'
import type { HlBar } from './hlAvg'
import type { Candle, FootprintCandle, HeatCol, Instrument, Ticker, Trade } from './types'
import { getState } from './store'

export const BAR_MS: Record<string, number> = {
  '3m': 180_000, '5m': 300_000, '15m': 900_000, '30m': 1_800_000, '1H': 3_600_000, '4H': 14_400_000,
  '1D': 86_400_000, '1W': 604_800_000,
}
// lunghezza dell'EMA disegnata (il programma manda l'EMA9; con un altro valore si ricalcola qui)
let emaLen = 9
const alpha = () => 2 / (emaLen + 1)

export interface Marker {
  ts: number
  side: 'long' | 'short'
  price: number
  kind: 'signal' | 'entry' | 'exit'
}

export interface ChartData {
  inst: string
  bar: string
  barMs: number
  mode: 'live' | 'replay'
  loading: boolean
  error: string | null
  instrument: Instrument | null
  candles: Candle[]
  ema: (number | null)[]
  vwap: (number | null)[]
  markers: Marker[]
  fp: Map<number, Levels>
  trades: Trade[]
  big: BigTrade[]
  bigHist: BigTrade[] // grandi esecuzioni da tutto il registrato (per le bolle)
  ofSource: string | null // order flow preso da un altro strumento (perpetual USDT per gli X-Perp)
  bigThreshold: number // soglia big trade di questa coppia (automatica o fissa)
  bigAuto: boolean
  liqs: [number, number, number, string][] // ts, prezzo, quantità (base), lato della posizione liquidata
  oi: [number, number, number][] // ts, OI in valuta base, OI in USD
  ctx4h: [number, number | null][] // contesto 4h: da quando (ms), stato (1 rialzo, -1 ribasso, 0 misto, null ignoto)
  heat: HeatCol[]
  book: { bids: [number, number][]; asks: [number, number][]; step: number; ts: number }
  ticker: Ticker | null
  coverage: { from: number | null; to: number | null; trades: number }
  icebergs: IcebergDetector
  version: number // cambia a ogni aggiornamento
  structVersion: number // cambia quando cambiano strumento/storico
  more: 'idle' | 'busy' | 'done' // candele più vecchie: da chiedere, in arrivo, storico finito
  simNow: number // replay: istante simulato (0 in diretta)
  keepView: number // structVersion dell'ultima aggiunta di candele vecchie: il grafico non deve tornare all'ultima candela
}

let verSeq = 0
let structSeq = 0

function empty(inst: string, bar: string): ChartData {
  return {
    inst, bar, barMs: BAR_MS[bar], mode: 'live', loading: true, error: null, instrument: null, candles: [], ema: [], vwap: [],
    markers: [], fp: new Map(), trades: [], big: [], bigHist: [], ofSource: null, bigThreshold: 0, bigAuto: true, liqs: [], oi: [], ctx4h: [], heat: [], book: { bids: [], asks: [], step: 0, ts: 0 }, ticker: null,
    coverage: { from: null, to: null, trades: 0 }, icebergs: new IcebergDetector(), version: verSeq, structVersion: structSeq, more: 'idle', simNow: 0, keepView: -1,
  }
}

let data: ChartData = empty('', '3m')
const subs = new Set<() => void>()
let raf = 0
let reqSeq = 0

// accumulatori per ricalcolare EMA/VWAP della candela in formazione
let acc = { ema: NaN, sess: -1, pv: 0, vv: 0 }

// contatori globali: non ripartono mai da zero, così un cambio di coppia non può mai sembrare "nessun cambiamento"
function notify(struct = false) {
  data.version = ++verSeq
  if (struct) data.structVersion = ++structSeq
  if (raf) return
  // di norma al prossimo fotogramma; se il browser non ne disegna (scheda in background) un timer fa da riserva
  const flush = () => {
    if (!raf) return
    cancelAnimationFrame(raf)
    clearTimeout(fallback)
    raf = 0
    subs.forEach((f) => f())
  }
  raf = requestAnimationFrame(flush)
  fallback = setTimeout(flush, 120)
}
let fallback: ReturnType<typeof setTimeout> | undefined

export const chart = {
  get: () => data,
  subscribe(fn: () => void) {
    subs.add(fn)
    return () => {
      subs.delete(fn)
    }
  },
}

function rebuildAcc() {
  // accumulatori calcolati fino all'ultima candela chiusa
  const cs = data.candles
  const lastClosed = cs.length && !cs[cs.length - 1].confirm ? cs.length - 2 : cs.length - 1
  acc = { ema: NaN, sess: -1, pv: 0, vv: 0 }
  if (lastClosed < 0) return
  acc.ema = data.ema[lastClosed] ?? NaN
  const sess = sessionOf(cs[lastClosed].ts)
  acc.sess = sess
  for (let i = 0; i <= lastClosed; i++) {
    const c = cs[i]
    if (sessionOf(c.ts) !== sess) continue
    const src = (c.o + c.h + c.l + c.c) / 4
    acc.pv += src * c.vol
    acc.vv += c.vol
  }
}

function formingValues(c: Candle) {
  const ema = isNaN(acc.ema) ? null : alpha() * c.c + (1 - alpha()) * acc.ema
  const s = sessionOf(c.ts)
  const src = (c.o + c.h + c.l + c.c) / 4
  const pv = (s === acc.sess ? acc.pv : 0) + src * c.vol
  const vv = (s === acc.sess ? acc.vv : 0) + c.vol
  return { ema, vwap: vv > 0 ? pv / vv : src }
}

function closeLast() {
  const i = data.candles.length - 1
  const c = data.candles[i]
  c.confirm = true
  const v = formingValues(c)
  data.ema[i] = v.ema
  data.vwap[i] = v.vwap
  if (v.ema != null) acc.ema = v.ema
  const s = sessionOf(c.ts)
  if (s !== acc.sess) {
    acc.sess = s
    acc.pv = 0
    acc.vv = 0
  }
  const src = (c.o + c.h + c.l + c.c) / 4
  acc.pv += src * c.vol
  acc.vv += c.vol
}

/** Candela in diretta dello stesso timeframe del grafico (OKX la manda già aggregata e allineata). */
function upsertCandle(c: Candle) {
  const cs = data.candles
  const last = cs[cs.length - 1]
  if (!last) return
  const ts = c.ts
  if (ts < last.ts) return
  if (ts > last.ts) {
    if (!last.confirm) closeLast()
    const n: Candle = { ...c }
    cs.push(n)
    const v = formingValues(n)
    data.ema.push(v.ema)
    data.vwap.push(v.vwap)
  } else {
    const i = cs.length - 1
    cs[i] = { ...c }
    if (!cs[i].confirm) {
      const v = formingValues(cs[i])
      data.ema[i] = v.ema
      data.vwap[i] = v.vwap
    }
  }
}

function addFootprint(f: FootprintCandle) {
  const m: Levels = new Map()
  for (const [p, b, s] of f.levels) m.set(p, [b, s])
  data.fp.set(f.t, m)
}

export function loadChart(inst: string, bar = '3m') {
  return load(inst, bar, 'live')
}

/** Il grafico del replay all'istante simulato: stessi dati e stessi indicatori di quello in diretta. */
export function loadReplay(inst: string, bar: string) {
  return load(inst, bar, 'replay')
}

// candele del replay arrivate mentre il grafico si carica: si applicano subito dopo, così non si perde niente
let held: any[] = []

async function load(inst: string, bar: string, mode: 'live' | 'replay') {
  const id = ++reqSeq
  data = empty(inst, bar)
  data.mode = mode
  held = []
  notify(true)
  try {
    const r: any = await Promise.race([
      mode === 'replay' ? link.call('replay_chart') : link.call('chart', { inst, bar, count: bar === '3m' ? 1000 : bar === '1W' ? 400 : 600 }),
      new Promise((_, rej) => setTimeout(() => rej(new Error('il programma non ha risposto in tempo')), 45_000)),
    ])
    if (id !== reqSeq) return
    data.simNow = r.now ?? 0
    data.instrument = r.instrument
    data.candles = r.candles
    data.ema = r.ema
    data.vwap = r.vwap
    if (emaLen !== 9) data.ema = emaOf(data.candles, emaLen)
    // ema/vwap sono calcolati solo sulle candele chiuse: allinea la candela in formazione
    while (data.ema.length < data.candles.length) {
      data.ema.push(null)
      data.vwap.push(null)
    }
    data.markers = r.markers.map((m: any) => ({ ts: m.ts, side: m.side, price: m.price, kind: 'signal' }))
    for (const t of r.tracked ?? []) {
      data.markers.push({ ts: Math.floor(t.entry_ts / 180_000) * 180_000, side: t.side, price: t.entry_px, kind: 'entry' })
      if (t.exit_signal_ts) data.markers.push({ ts: t.exit_signal_ts, side: t.side, price: t.exit_signal_px, kind: 'exit' })
    }
    data.bigHist = r.big ?? []
    data.ofSource = r.of_source ?? null
    data.bigThreshold = r.big_threshold ?? 0
    data.bigAuto = r.big_auto ?? true
    data.liqs = r.liquidations ?? []
    data.oi = r.oi_history ?? []
    if (r.ctx4h) data.ctx4h = r.ctx4h
    for (const f of r.footprint) addFootprint(f)
    data.heat = r.heatmap
    data.trades = r.trades
    data.big = aggregateTrades(r.trades)
    data.ticker = r.ticker
    data.coverage = r.coverage
    data.loading = false
    rebuildAcc()
    const lastIdx = data.candles.length - 1
    if (lastIdx >= 0 && !data.candles[lastIdx].confirm) {
      const v = formingValues(data.candles[lastIdx])
      data.ema[lastIdx] = v.ema
      data.vwap[lastIdx] = v.vwap
    }
    const late = held
    held = []
    for (const e of late) if (e.now > data.simNow) applyReplayBar(e)
    notify(true)
  } catch (e: any) {
    if (id !== reqSeq) return
    data.loading = false
    data.error = e.message
    notify(true)
  }
}

const MORE_COUNT = 600
const MORE_MAX = 4000 // oltre il grafico rallenta (sul 3m ogni candela porta centinaia di livelli di footprint): più indietro si guarda su un timeframe più lungo

function vwapOf(cs: Candle[]): (number | null)[] {
  let sess = -1
  let pv = 0
  let vv = 0
  return cs.map((c) => {
    if (!c.confirm) return null
    const s = sessionOf(c.ts)
    if (s !== sess) {
      sess = s
      pv = 0
      vv = 0
    }
    const src = (c.o + c.h + c.l + c.c) / 4
    pv += src * c.vol
    vv += c.vol
    return vv > 0 ? pv / vv : src
  })
}

/** Candele più vecchie di quelle caricate, messe in testa al grafico (si chiama scorrendo verso sinistra). */
export async function loadMore() {
  if (data.loading || data.error || data.more !== 'idle' || !data.candles.length) return
  if (data.candles.length >= MORE_MAX) {
    data.more = 'done'
    return
  }
  const id = reqSeq
  const d = data
  d.more = 'busy'
  notify()
  try {
    const r: any = await link.call('chart_more', { inst: d.inst, bar: d.bar, before: d.candles[0].ts, count: MORE_COUNT })
    if (id !== reqSeq || d !== data) return
    const first = d.candles[0].ts
    const older: Candle[] = (r.candles ?? []).filter((c: Candle) => c.ts < first)
    if (!older.length) {
      d.more = 'done'
      notify()
      return
    }
    d.candles = [...older, ...d.candles]
    // EMA e VWAP ripartono dal nuovo inizio: il primo tratto di prima era calcolato su una storia più corta
    d.ema = emaOf(d.candles, emaLen)
    d.vwap = vwapOf(d.candles)
    const fresh: Marker[] = (r.markers ?? []).map((m: any) => ({ ts: m.ts, side: m.side, price: m.price, kind: 'signal' }))
    for (const t of d.mode === 'live' ? r.tracked ?? [] : []) {
      fresh.push({ ts: Math.floor(t.entry_ts / 180_000) * 180_000, side: t.side, price: t.entry_px, kind: 'entry' })
      if (t.exit_signal_ts) fresh.push({ ts: t.exit_signal_ts, side: t.side, price: t.exit_signal_px, kind: 'exit' })
    }
    d.markers = [...fresh.filter((m) => m.ts < first), ...d.markers]
    d.bigHist = [...(r.big ?? []), ...d.bigHist]
    d.liqs = [...(r.liquidations ?? []), ...d.liqs]
    for (const f of r.footprint ?? []) if (!d.fp.has(f.t)) addFootprint(f)
    rebuildAcc()
    const last = d.candles.length - 1
    if (!d.candles[last].confirm) {
      const v = formingValues(d.candles[last])
      d.ema[last] = v.ema
      d.vwap[last] = v.vwap
    }
    d.more = r.done || d.candles.length >= MORE_MAX ? 'done' : 'idle'
    d.keepView = structSeq + 1
    notify(true)
  } catch {
    if (d !== data) return
    d.more = 'idle' // rete o programma occupato: si riprova al prossimo scorrimento
    notify()
  }
}

// candele di altri timeframe per il Canale medio: tratto continuo, solo chiuse. Legate al grafico aperto: cambiando
// coppia, timeframe o istante del replay si riparte da zero
interface TfStore { bars: HlBar[]; busy: boolean; done: boolean; wait: number }
const tfStores = new WeakMap<ChartData, Map<number, TfStore>>()
const TF_PAGE = 1500
const TF_MAX = 9000

/** Candele chiuse di durata T (ms) da `from` a `to` (escluso; null = adesso). Dà quelle che ha già e chiede le altre:
 * quando arrivano il grafico si ridisegna. */
export function tfBars(d: ChartData, T: number, from: number, to: number | null): HlBar[] {
  const bar = T === 60_000 ? '1m' : Object.keys(BAR_MS).find((b) => BAR_MS[b] === T)
  if (!bar || d.loading || d !== data) return []
  let all = tfStores.get(d)
  if (!all) tfStores.set(d, (all = new Map()))
  let s = all.get(T)
  if (!s) all.set(T, (s = { bars: [], busy: false, done: false, wait: 0 }))
  const now = d.mode === 'replay' ? d.simNow : Date.now()
  const end = to ?? now - (now % T)
  const start = Math.max(from, end - TF_MAX * T)
  if (s.busy || Date.now() < s.wait) return s.bars
  const first = s.bars[0]?.[0]
  const next = s.bars.length ? s.bars[s.bars.length - 1][0] + T : 0
  if (!s.bars.length) {
    if (start < end && !s.done) void askBars(d, s, bar, end, (end - start) / T, true)
  } else if (next < end) void askBars(d, s, bar, end, (end - next) / T, false)
  else if (first > start && !s.done) void askBars(d, s, bar, first, (first - start) / T, true)
  return s.bars
}

async function askBars(d: ChartData, s: TfStore, bar: string, before: number, need: number, back: boolean) {
  s.busy = true
  try {
    const r: any = await link.call('bars', { inst: d.inst, bar, before, count: Math.min(TF_PAGE, Math.max(1, Math.ceil(need))) })
    const got = new Map<number, HlBar>(s.bars.map((b) => [b[0], b]))
    for (const b of r.bars as HlBar[]) got.set(b[0], b)
    s.bars = [...got.values()].sort((a, b) => a[0] - b[0])
    if (back && r.done) s.done = true
    // la candela appena chiusa può arrivare qualche secondo dopo: non si richiede a ogni ridisegno
    if (!back) s.wait = Date.now() + 3000
  } catch {
    s.wait = Date.now() + 15_000
  }
  s.busy = false
  if (d === data) notify()
}

// ---------------------------------------------------------------- eventi live
link.on('candle', ({ inst, bar, candle }) => {
  if (data.mode !== 'live' || inst !== data.inst || data.loading || (bar ?? '3m') !== data.bar) return
  upsertCandle(candle)
  notify()
})

let lastHeat = 0
link.on('of_book', (b) => {
  if (data.mode !== 'live' || b.inst !== data.inst) return
  data.book = { bids: b.bids, asks: b.asks, step: b.step, ts: b.ts }
  data.icebergs.onBook(b.bids, b.asks)
  if (b.bids.length && b.asks.length) {
    const bid = b.bids[0][0]
    const ask = b.asks[0][0]
    data.ticker = { ...(data.ticker ?? { last: (bid + ask) / 2, ts: b.ts }), bid, ask }
  }
  if (b.ts - lastHeat >= 1000) {
    lastHeat = b.ts
    data.heat.push({ ts: b.ts, step: b.step, b: b.heat.b, a: b.heat.a, fb: b.heat.fb, fa: b.heat.fa, fs: b.heat.fs })
    if (data.heat.length > 6000) data.heat.splice(0, data.heat.length - 6000)
  }
  notify()
})

link.on('of_trades', ({ inst, trades }: { inst: string; trades: Trade[] }) => {
  if (data.mode !== 'live' || inst !== data.inst) return
  for (const [ts, p, sz, side] of trades) {
    const ct = barStartOf(ts, data.barMs)
    let lv = data.fp.get(ct)
    if (!lv) {
      lv = new Map()
      data.fp.set(ct, lv)
    }
    const v = lv.get(p)
    if (v) v[side > 0 ? 0 : 1] += sz
    else lv.set(p, side > 0 ? [sz, 0] : [0, sz])
  }
  data.trades.push(...trades)
  if (data.trades.length > 4000) data.trades.splice(0, data.trades.length - 4000)
  const agg = aggregateTrades(trades)
  const last = data.big[data.big.length - 1]
  if (last && agg.length && agg[0].ts === last.ts && agg[0].side === last.side) {
    last.usd += agg[0].usd
    last.sz += agg[0].sz
    agg.shift()
  }
  data.big.push(...agg)
  if (data.big.length > 6000) data.big.splice(0, data.big.length - 6000)
  data.icebergs.onTrades(trades, Date.now())
  data.coverage.trades += trades.length
  if (!data.coverage.from) data.coverage.from = trades[0]?.[0] ?? null
  const lastT = trades[trades.length - 1]
  // con l'order flow di un altro strumento il prezzo resta quello del ticker dello strumento, non dei suoi trade
  if (lastT && !data.ofSource) data.ticker = { ...(data.ticker ?? { bid: lastT[1], ask: lastT[1], ts: 0 }), last: lastT[1], ts: lastT[0] }
  notify()
})

link.on('scan', ({ signals }) => {
  if (data.mode !== 'live') return
  for (const s of signals) if (s.inst === data.inst && (s.bar ?? '3m') === data.bar) data.markers.push({ ts: s.ts, side: s.side, price: s.price, kind: 'signal' })
  notify()
})

link.on('tracked', (tr: any[]) => {
  if (data.mode !== 'live') return
  // le posizioni ancora aperte vengono ridisegnate; quelle chiuse restano con i loro segni
  const openEntries = new Set(tr.filter((t) => t.inst === data.inst).map((t) => Math.floor(t.entry_ts / 180_000) * 180_000))
  data.markers = data.markers.filter((m) => m.kind === 'signal' || !openEntries.has(m.ts) || m.kind === 'exit')
  data.markers = data.markers.filter((m, i, arr) => arr.findIndex((x) => x.kind === m.kind && x.ts === m.ts && x.side === m.side) === i)
  for (const t of tr) {
    if (t.inst !== data.inst) continue
    data.markers.push({ ts: Math.floor(t.entry_ts / 180_000) * 180_000, side: t.side, price: t.entry_px, kind: 'entry' })
    if (t.exit_signal_ts) data.markers.push({ ts: t.exit_signal_ts, side: t.side, price: t.exit_signal_px, kind: 'exit' })
  }
  notify()
})

link.on('replay_bar', (e) => {
  if (data.mode !== 'replay' || e.inst !== data.inst || e.bar !== data.bar) return
  if (data.loading) {
    held.push(e)
    return
  }
  applyReplayBar(e)
  notify()
})

/** Avanzamento del replay: candela in corso o appena chiusa, con l'order flow registrato in quel momento. */
function applyReplayBar(e: any) {
  const from = data.simNow
  const c = e.candle as Candle
  // la candela entra come aperta e si chiude con gli stessi conti di EMA e VWAP del grafico in diretta
  upsertCandle({ ...c, confirm: false })
  const last = data.candles[data.candles.length - 1]
  if (e.closed && last?.ts === c.ts && !last.confirm) closeLast()
  for (const m of e.markers ?? []) {
    if (!data.markers.some((x) => x.ts === m.ts && x.side === m.side)) data.markers.push({ ts: m.ts, side: m.side, price: m.price, kind: 'signal' })
  }
  for (const f of e.footprint ?? []) addFootprint(f)
  const seen = data.bigHist[data.bigHist.length - 1]?.ts ?? 0
  data.bigHist.push(...(e.big ?? []).filter((b: BigTrade) => b.ts > seen))
  const seenLiq = data.liqs[data.liqs.length - 1]?.[0] ?? 0
  data.liqs.push(...(e.liquidations ?? []).filter((r: [number]) => r[0] > seenLiq))
  const seenHeat = data.heat[data.heat.length - 1]?.ts ?? 0
  data.heat.push(...(e.heatmap ?? []).filter((h: HeatCol) => h.ts > seenHeat))
  if (data.heat.length > 6000) data.heat.splice(0, data.heat.length - 6000)
  applyReplaySlow(e)
  data.simNow = Math.max(from, e.now)
  data.ticker = { last: c.c, bid: c.c, ask: c.c, ts: e.now }
}

function applyReplaySlow(e: any) {
  if (e.oi?.length) {
    const seen = data.oi[data.oi.length - 1]?.[0] ?? 0
    data.oi.push(...e.oi.filter((o: [number]) => o[0] > seen))
  }
  if (e.ctx4h) data.ctx4h = e.ctx4h
}

// contesto 4h e open interest del periodo: arrivano poco dopo l'avvio
link.on('replay_extra', (e) => {
  if (data.mode !== 'replay' || e.inst !== data.inst) return
  if (data.loading) return // il grafico in arrivo li contiene già
  applyReplaySlow(e)
  notify()
})

export function tickerFor(inst: string): Ticker | null {
  if (data.inst === inst && data.ticker) return data.ticker
  return getState().prices[inst] ?? null
}

link.on('liquidations', ({ inst, rows }) => {
  if (data.mode !== 'live' || inst !== data.inst) return
  data.liqs.push(...rows)
  if (data.liqs.length > 5000) data.liqs.splice(0, data.liqs.length - 5000)
  notify()
})

link.on('oi', (o) => {
  if (data.mode !== 'live' || o.inst !== data.inst || !o.oiUsd) return
  // un punto ogni 5 minuti, come lo storico: l'ultimo si aggiorna in diretta
  const k = o.ts - (o.ts % 300_000)
  const last = data.oi[data.oi.length - 1]
  if (last && last[0] === k) {
    last[1] = o.oi
    last[2] = o.oiUsd
  } else if (!last || k > last[0]) data.oi.push([k, o.oi, o.oiUsd])
  notify()
})

// contesto 4h: arriva a parte se le candele 4h non erano pronte, e a ogni chiusura delle 4 ore
link.on('ctx4h', ({ inst, segs }) => {
  if (data.mode !== 'live' || inst !== data.inst) return
  data.ctx4h = segs ?? []
  notify()
})

/** EMA alla TradingView (media semplice delle prime n chiusure, poi esponenziale) sulle candele chiuse. */
function emaOf(cs: Candle[], n: number): (number | null)[] {
  const out: (number | null)[] = []
  const a = 2 / (n + 1)
  let prev = NaN
  for (let i = 0; i < cs.length; i++) {
    if (!cs[i].confirm || i < n - 1) {
      out.push(null)
      continue
    }
    prev = isNaN(prev) ? cs.slice(i - n + 1, i + 1).reduce((x, c) => x + c.c, 0) / n : a * cs[i].c + (1 - a) * prev
    out.push(prev)
  }
  return out
}

/** Cambia la lunghezza dell'EMA del grafico e ricalcola la linea. */
export function setEmaLen(n: number) {
  if (n === emaLen) return
  emaLen = n
  if (!data.candles.length) return
  data.ema = emaOf(data.candles, n)
  rebuildAcc()
  const last = data.candles.length - 1
  if (last >= 0 && !data.candles[last].confirm) data.ema[last] = formingValues(data.candles[last]).ema
  notify(true)
}
