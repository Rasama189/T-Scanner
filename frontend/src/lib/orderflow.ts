import { P } from './indParams'
// Calcoli di order flow sul lato dashboard, a partire da trade e book registrati dal programma.
import type { Candle, HeatCol, Trade } from './types'

export const DAY = 86_400_000
export const sessionOf = (ts: number) => ts - (ts % DAY)

export type Levels = Map<number, [number, number]> // prezzo → [acquisti, vendite]

export function bucketOf(p: number, step: number) {
  return Math.round(Math.floor(p / step + 1e-9) * step * 1e10) / 1e10
}

/** Aggrega i livelli di una candela in fasce di prezzo. */
export function aggregate(levels: Levels | undefined, step: number): Map<number, [number, number]> {
  const out = new Map<number, [number, number]>()
  if (!levels) return out
  for (const [p, [b, s]] of levels) {
    const k = bucketOf(p, step)
    const v = out.get(k)
    if (v) {
      v[0] += b
      v[1] += s
    } else out.set(k, [b, s])
  }
  return out
}

export function levelsDelta(levels: Levels | undefined) {
  if (!levels) return null
  let d = 0
  let v = 0
  for (const [, [b, s]] of levels) {
    d += b - s
    v += b + s
  }
  return { delta: d, volume: v }
}

export interface ProfileLevel {
  p: number
  v: number
  b: number
  s: number
}
export interface Profile {
  levels: ProfileLevel[]
  poc: number | null
  vah: number | null
  val: number | null
  max: number
  maxDelta: number
  estimated: boolean
}

/** Profilo di volume (e delta) su un intervallo: usa i trade registrati, altrimenti stima dalla candela. */
export function profile(candles: Candle[], fp: Map<number, Levels>, from: number, to: number, step: number, barMs: number): Profile {
  const acc = new Map<number, ProfileLevel>()
  let estimated = false
  const add = (p: number, v: number, b: number, s: number) => {
    const k = bucketOf(p, step)
    const x = acc.get(k)
    if (x) {
      x.v += v
      x.b += b
      x.s += s
    } else acc.set(k, { p: k, v, b, s })
  }
  for (const c of candles) {
    if (c.ts < from || c.ts > to) continue // to compreso (profilo ancorato): chi chiama passa la fine giusta
    const lv = fpFor(fp, c.ts, barMs)
    if (lv && lv.size) {
      for (const [p, [b, s]] of lv) add(p, b + s, b, s)
    } else {
      estimated = true
      const vol = c.volCcy ?? c.vol
      const lo = bucketOf(c.l, step)
      const n = Math.max(1, Math.round((bucketOf(c.h, step) - lo) / step) + 1)
      for (let i = 0; i < n; i++) add(lo + i * step, vol / n, 0, 0)
    }
  }
  const levels = [...acc.values()].sort((a, b) => a.p - b.p)
  let max = 0
  let maxDelta = 0
  let poc: number | null = null
  let total = 0
  for (const l of levels) {
    total += l.v
    if (l.v > max) {
      max = l.v
      poc = l.p
    }
    maxDelta = Math.max(maxDelta, Math.abs(l.b - l.s))
  }
  // Value Area 70%: si allarga dal POC verso il lato con più volume
  let vah: number | null = null
  let val: number | null = null
  if (poc != null) {
    let i = levels.findIndex((l) => l.p === poc)
    let lo = i
    let hi = i
    let sum = levels[i].v
    while (sum < total * (P().vaPct / 100) && (lo > 0 || hi < levels.length - 1)) {
      const up = hi < levels.length - 1 ? levels[hi + 1].v : -1
      const dn = lo > 0 ? levels[lo - 1].v : -1
      if (up >= dn) sum += levels[++hi].v
      else sum += levels[--lo].v
    }
    vah = levels[hi].p + step
    val = levels[lo].p
  }
  return { levels, poc, vah, val, max, maxDelta, estimated }
}

/** Nodo a basso volume: gruppo di livelli contigui sotto la soglia, con più volume sia sopra sia sotto. */
export interface Lvn {
  lo: number // prezzo inferiore del gruppo
  hi: number // prezzo superiore (lo dell'ultimo livello + step)
  p: number // livello col volume minore (centro del suo bucket)
}

/**
 * Low volume node di un profilo: livelli con volume (lisciato su 3 livelli) ≤ pct% del POC,
 * esclusi i bordi del profilo (le code sopra e sotto hanno sempre poco volume e non sono "valli").
 */
export function lowVolumeNodes(pr: Profile, step: number, pct: number): Lvn[] {
  if (pct <= 0 || pr.levels.length < 5 || !pr.max) return []
  // griglia continua: i bucket senza scambi valgono 0
  const first = pr.levels[0].p
  const n = Math.round((pr.levels[pr.levels.length - 1].p - first) / step) + 1
  if (n > 5000) return []
  const raw = new Float64Array(n)
  for (const l of pr.levels) raw[Math.round((l.p - first) / step)] += l.v
  const sm = new Float64Array(n)
  let smMax = 0
  for (let i = 0; i < n; i++) {
    const a = raw[Math.max(0, i - 1)], b = raw[i], c = raw[Math.min(n - 1, i + 1)]
    sm[i] = (a + b + c) / 3
    smMax = Math.max(smMax, sm[i])
  }
  const thr = smMax * (pct / 100)
  const out: Lvn[] = []
  let i = 0
  while (i < n) {
    if (sm[i] > thr) {
      i++
      continue
    }
    let j = i
    let k = i
    while (j + 1 < n && sm[j + 1] <= thr) {
      j++
      if (sm[j] < sm[k]) k = j
    }
    // valle vera: c'è volume sopra la soglia da entrambi i lati
    if (i > 0 && j < n - 1) out.push({ lo: first + i * step, hi: first + (j + 1) * step, p: first + k * step + step / 2 })
    i = j + 1
  }
  return out
}

/** Nodo ad alto volume fuori dalla value area: il picco più alto sopra la VAH e quello sotto la VAL. */
export interface Hvn {
  p: number // centro del livello col volume maggiore del picco
  above: boolean // sopra la VAH (true) o sotto la VAL
}

/**
 * Per ogni lato della value area, il picco di volume (lisciato su 3 livelli) più alto, se:
 * è un massimo locale, vale almeno pct% del POC ed è separato dalla value area da una valle
 * (in mezzo il volume scende sotto l'80% del picco: altrimenti è solo il bordo della value area che digrada).
 */
export function highVolumeNodesOutsideVA(pr: Profile, step: number, pct: number): Hvn[] {
  if (pct <= 0 || pr.levels.length < 5 || !pr.max || pr.val == null || pr.vah == null) return []
  const first = pr.levels[0].p
  const n = Math.round((pr.levels[pr.levels.length - 1].p - first) / step) + 1
  if (n > 5000) return []
  const raw = new Float64Array(n)
  for (const l of pr.levels) raw[Math.round((l.p - first) / step)] += l.v
  const sm = new Float64Array(n)
  let smMax = 0
  for (let i = 0; i < n; i++) {
    sm[i] = (raw[Math.max(0, i - 1)] + raw[i] + raw[Math.min(n - 1, i + 1)]) / 3
    smMax = Math.max(smMax, sm[i])
  }
  const thr = smMax * (pct / 100)
  const vaLo = Math.round((pr.val - first) / step) // primo livello dentro la VA
  const vaHi = Math.round((pr.vah - first) / step) - 1 // ultimo livello dentro la VA
  const out: Hvn[] = []
  for (const above of [true, false]) {
    let best = -1
    // scorre dal bordo della VA verso l'esterno, tenendo il minimo incontrato (la valle)
    let valley = Infinity
    const from = above ? vaHi + 1 : vaLo - 1
    const dir = above ? 1 : -1
    for (let i = from; i >= 0 && i < n; i += dir) {
      valley = Math.min(valley, sm[i])
      const prev = i - dir >= 0 && i - dir < n ? sm[i - dir] : 0
      const next = i + dir >= 0 && i + dir < n ? sm[i + dir] : 0
      const isPeak = sm[i] >= prev && sm[i] >= next && (sm[i] > prev || sm[i] > next)
      if (isPeak && sm[i] >= thr && valley < sm[i] * 0.8 && (best < 0 || sm[i] > sm[best])) best = i
    }
    if (best >= 0) {
      // centro del livello grezzo più carico attorno al picco lisciato
      let k = best
      for (const j of [best - 1, best + 1]) if (j >= 0 && j < n && raw[j] > raw[k]) k = j
      out.push({ p: first + k * step + step / 2, above })
    }
  }
  return out
}

const WEEK = 7 * DAY
/** Inizio della candela che contiene ts (UTC; la settimanale parte il lunedì, l'epoca Unix è un giovedì). */
export function barStartOf(ts: number, barMs: number) {
  const off = barMs === WEEK ? 4 * DAY : 0
  return Math.floor((ts - off) / barMs) * barMs + off
}

/** Footprint della candela che inizia a ts: storico e trade in diretta sono salvati per inizio candela. */
export function fpFor(fp: Map<number, Levels>, ts: number, _barMs: number): Levels | undefined {
  return fp.get(ts)
}

/** TPO: lettere per periodo da 30 minuti su ogni fascia di prezzo toccata. */
export function tpo(candles: Candle[], session: number, step: number) {
  const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXabcdefghijklmnopqrstuvwx'
  const rows = new Map<number, string[]>()
  for (const c of candles) {
    if (sessionOf(c.ts) !== session) continue
    const period = Math.floor((c.ts - session) / (P().tpoMin * 60_000))
    const letter = LETTERS[period] ?? '?'
    const lo = bucketOf(c.l, step)
    const n = Math.round((bucketOf(c.h, step) - lo) / step) + 1
    for (let i = 0; i < n; i++) {
      const k = Math.round((lo + i * step) * 1e10) / 1e10
      const r = rows.get(k) ?? []
      if (r[r.length - 1] !== letter) r.push(letter)
      rows.set(k, r)
    }
  }
  const single = [...rows.entries()].filter(([, l]) => l.length === 1).map(([p]) => p)
  return { rows, single }
}

export interface SessionStats {
  session: number
  ibHigh: number
  ibLow: number
  ibDone: boolean
  high: number
  low: number
  upPct: number
  extUp: number
  extDown: number
  open: number
}

/** Statistiche di sessione: initial balance (prima ora), range, % chiusure al rialzo, estensione. */
export function sessionStats(candles: Candle[], session: number, barMs = 180_000): SessionStats | null {
  const cs = candles.filter((c) => sessionOf(c.ts) === session)
  if (!cs.length) return null
  const ibEnd = session + P().ibMin * 60_000
  const ib = cs.filter((c) => c.ts < ibEnd)
  // senza le candele della prima parte della sessione (storico che parte dopo) l'initial balance non si conosce
  if (!ib.length || ib[0].ts !== session) return null
  const ibHigh = Math.max(...ib.map((c) => c.h))
  const ibLow = Math.min(...ib.map((c) => c.l))
  const high = Math.max(...cs.map((c) => c.h))
  const low = Math.min(...cs.map((c) => c.l))
  const ibR = ibHigh - ibLow || 1e-12
  return {
    session,
    ibHigh,
    ibLow,
    ibDone: cs[cs.length - 1].ts + barMs >= ibEnd,
    high,
    low,
    upPct: cs.filter((c) => c.c > c.o).length / cs.length,
    extUp: Math.max(0, high - ibHigh) / ibR,
    extDown: Math.max(0, ibLow - low) / ibR,
    open: cs[0].o,
  }
}

/** Delta e CVD per candela (CVD azzerato a inizio sessione). Null dove non ci sono trade registrati. */
export function deltaSeries(candles: Candle[], fp: Map<number, Levels>, barMs: number) {
  const out: { ts: number; delta: number | null; cvd: number | null }[] = []
  let sess = -1
  let cvd = 0
  for (const c of candles) {
    const s = sessionOf(c.ts)
    if (s !== sess) {
      sess = s
      cvd = 0
    }
    const d = levelsDelta(fpFor(fp, c.ts, barMs))
    if (d) {
      cvd += d.delta
      out.push({ ts: c.ts, delta: d.delta, cvd })
    } else out.push({ ts: c.ts, delta: null, cvd: null })
  }
  return out
}

export interface Divergence {
  kind: 'ribassista' | 'rialzista'
  a: { ts: number; p: number }
  b: { ts: number; p: number }
}

/** Divergenze: massimi (minimi) del prezzo crescenti (decrescenti) con CVD in direzione opposta. */
export function divergences(candles: Candle[], ds: { ts: number; cvd: number | null }[], k = P().divK): Divergence[] {
  const out: Divergence[] = []
  const highs: number[] = []
  const lows: number[] = []
  for (let i = k; i < candles.length - k; i++) {
    let isH = true
    let isL = true
    for (let j = i - k; j <= i + k; j++) {
      if (j === i) continue
      if (candles[j].h >= candles[i].h) isH = false
      if (candles[j].l <= candles[i].l) isL = false
    }
    if (isH && ds[i].cvd != null) highs.push(i)
    if (isL && ds[i].cvd != null) lows.push(i)
  }
  const same = (a: number, b: number) => sessionOf(candles[a].ts) === sessionOf(candles[b].ts)
  for (let n = 1; n < highs.length; n++) {
    const a = highs[n - 1]
    const b = highs[n]
    if (same(a, b) && candles[b].h > candles[a].h && ds[b].cvd! < ds[a].cvd!)
      out.push({ kind: 'ribassista', a: { ts: candles[a].ts, p: candles[a].h }, b: { ts: candles[b].ts, p: candles[b].h } })
  }
  for (let n = 1; n < lows.length; n++) {
    const a = lows[n - 1]
    const b = lows[n]
    if (same(a, b) && candles[b].l < candles[a].l && ds[b].cvd! > ds[a].cvd!)
      out.push({ kind: 'rialzista', a: { ts: candles[a].ts, p: candles[a].l }, b: { ts: candles[b].ts, p: candles[b].l } })
  }
  return out
}

/** Sforzo: volume alto con range stretto (assorbimento). */
export function effort(candles: Candle[], n = P().effortN): number[] {
  const out: number[] = []
  for (let i = n; i < candles.length; i++) {
    let v = 0
    let r = 0
    for (let j = i - n; j < i; j++) {
      v += candles[j].vol
      r += candles[j].h - candles[j].l
    }
    const c = candles[i]
    if (c.vol > (v / n) * P().effortVol && c.h - c.l < (r / n) * P().effortRange) out.push(c.ts)
  }
  return out
}

/** Zone di liquidità: fasce con quantità in attesa persistentemente alta nella heatmap. */
type Zones = ReturnType<typeof findZones>
let zoneCache: { cols: HeatCol[]; key: string; out: Zones } | null = null
/** Zone di liquidità: si ricalcolano quando arriva una fotografia del book, non a ogni fotogramma del grafico. */
export function liquidityZones(cols: HeatCol[], minutes = P().zonesMin): Zones {
  const key = `${cols.length}|${cols[cols.length - 1]?.ts}|${minutes}|${P().zonesMult}`
  if (!zoneCache || zoneCache.cols !== cols || zoneCache.key !== key) zoneCache = { cols, key, out: findZones(cols, minutes) }
  return zoneCache.out
}

function findZones(cols: HeatCol[], minutes: number) {
  // per tempo, non per numero di colonne: lo storico ha un'istantanea ogni 5 s, la diretta una al secondo
  const lastTs = cols.length ? cols[cols.length - 1].ts : 0
  const recent = cols.filter((c) => c.ts >= lastTs - minutes * 60_000)
  if (recent.length < 10) return []
  const step = recent[recent.length - 1].step
  // chiave = bordo inferiore della fascia: i bid sono arrotondati per difetto ([p, p+passo]), gli ask per eccesso ([p−passo, p])
  const acc = new Map<number, { sum: number; side: number }>()
  const add = (lo: number, s: number, sign: number) => {
    const k = Math.round(lo * 1e10) / 1e10
    const x = acc.get(k) ?? { sum: 0, side: 0 }
    x.sum += s
    x.side += sign * s
    acc.set(k, x)
  }
  for (const c of recent) {
    if (c.step !== step) continue
    for (const [p, s] of c.b) add(p, s, 1)
    for (const [p, s] of c.a) add(p - step, s, -1)
  }
  const vals = [...acc.values()].map((x) => x.sum).sort((a, b) => a - b)
  const med = vals[Math.floor(vals.length / 2)] || 0
  const hot = [...acc.entries()].filter(([, x]) => x.sum > med * P().zonesMult).sort((a, b) => a[0] - b[0])
  const zones: { lo: number; hi: number; side: 'bid' | 'ask'; strength: number }[] = []
  for (const [p, x] of hot) {
    const last = zones[zones.length - 1]
    const side = x.side >= 0 ? 'bid' : 'ask'
    if (last && Math.abs(p - last.hi) <= step * 0.01 && last.side === side) {
      last.hi = p + step
      last.strength += x.sum
    } else zones.push({ lo: p, hi: p + step, side, strength: x.sum })
  }
  return zones.sort((a, b) => b.strength - a.strength).slice(0, 6)
}

/** Muro di liquidità: fascia del book con molta più quantità in attesa delle altre, rimasta lì nel tempo. */
export interface Wall {
  side: 'bid' | 'ask'
  /** fascia di prezzo [lo, hi] */
  lo: number
  hi: number
  /** prezzo del cuore del muro (centro della fascia più carica) */
  px: number
  /** quantità in attesa, in dollari */
  usd: number
  /** da quando il muro è lì senza interruzioni */
  since: number
}

interface WallBin { lo: number; hi: number; size: number; dens: number }

/** Fasce di un lato di una colonna della heatmap. Bid arrotondati per difetto ([p, p+passo]), ask per eccesso ([p−passo, p]). */
function sideBins(c: HeatCol, side: 'bid' | 'ask'): WallBin[] {
  const fs = c.fs || c.step
  const out: WallBin[] = []
  for (const [lv, st] of side === 'bid' ? [[c.b, c.step], [c.fb ?? [], fs]] as const : [[c.a, c.step], [c.fa ?? [], fs]] as const) {
    const per = st / c.step
    for (const [p, sz] of lv) {
      if (!(sz > 0)) continue
      out.push(side === 'bid' ? { lo: p, hi: p + st, size: sz, dens: sz / per } : { lo: p - st, hi: p, size: sz, dens: sz / per })
    }
  }
  return out
}

/** Quantità per passo fine (densità) al prezzo px in una colonna, 0 se lì non c'è nulla. */
function densAt(c: HeatCol, side: 'bid' | 'ask', px: number): number {
  const fs = c.fs || c.step
  for (const [lv, st] of side === 'bid' ? [[c.b, c.step], [c.fb ?? [], fs]] as const : [[c.a, c.step], [c.fa ?? [], fs]] as const) {
    const key = side === 'bid' ? Math.floor(px / st + 1e-9) * st : Math.ceil(px / st - 1e-9) * st
    // livelli ordinati: bid dal più alto, ask dal più basso
    let a = 0
    let b = lv.length - 1
    const tol = st * 1e-6
    while (a <= b) {
      const m = (a + b) >> 1
      const p = lv[m][0]
      if (Math.abs(p - key) <= tol) return lv[m][1] / (st / c.step)
      if (side === 'bid' ? p > key : p < key) a = m + 1
      else b = m - 1
    }
  }
  return 0
}

/** La colonna arriva fino a px su quel lato? */
function covers(c: HeatCol, side: 'bid' | 'ask', px: number): boolean {
  const lv = side === 'bid' ? (c.fb?.length ? c.fb : c.b) : (c.fa?.length ? c.fa : c.a)
  if (!lv.length) return false
  const far = lv[lv.length - 1][0]
  return side === 'bid' ? far <= px : far >= px
}

const MAX_LOOKBACK_MS = 6 * 3_600_000
const MAX_GAP_MS = 60_000 // oltre questo buco nelle istantanee (programma spento) non si sa se il muro c'era

let wallCache: { cols: HeatCol[]; key: string; out: Wall[] } | null = null

/**
 * Muri dal book della heatmap (fino a ±10% dal prezzo). Una fascia è un muro se la sua quantità per passo supera
 * k volte la mediana delle fasce dello stesso lato e se è rimasta oltre metà di quella soglia, senza interruzioni,
 * per almeno `sec` secondi. Fasce vicine si uniscono; restano i `top` muri più grandi per lato.
 */
export function liquidityWalls(cols: HeatCol[], k = P().wallsK, sec = P().wallsSec, top = P().wallsTop): Wall[] {
  const cur = cols[cols.length - 1]
  if (!cur) return []
  const key = `${cols.length}|${cur.ts}|${k}|${sec}|${top}`
  if (wallCache && wallCache.cols === cols && wallCache.key === key) return wallCache.out
  const out: Wall[] = []
  for (const side of ['bid', 'ask'] as const) {
    const bins = sideBins(cur, side)
    if (bins.length < 10) continue
    const ds = bins.map((x) => x.dens).sort((a, b) => a - b)
    const med = ds[Math.floor(ds.length / 2)]
    if (!(med > 0)) continue
    const keep = med * k * 0.5
    const passed: (WallBin & { since: number })[] = []
    for (const bin of bins) {
      if (bin.dens < med * k) continue
      const mid = (bin.lo + bin.hi) / 2
      let since = cur.ts
      let prevTs = cur.ts
      for (let i = cols.length - 2; i >= 0; i--) {
        const c = cols[i]
        if (prevTs - c.ts > MAX_GAP_MS || cur.ts - c.ts > MAX_LOOKBACK_MS || c.step !== cur.step) break
        // istantanea che non arriva fino a quel prezzo (per esempio senza il book completo, solo il canale in
        // diretta): non dice nulla sul muro, si salta
        if (!covers(c, side, mid)) { prevTs = c.ts; continue }
        if (densAt(c, side, mid) < keep) break
        since = c.ts
        prevTs = c.ts
      }
      if (cur.ts - since >= sec * 1000) passed.push({ ...bin, since })
    }
    // fasce attaccate = un solo muro
    passed.sort((a, b) => a.lo - b.lo)
    const merged: Wall[] = []
    let best = 0
    for (const x of passed) {
      const last = merged[merged.length - 1]
      const usd = x.size * (x.lo + x.hi) / 2
      if (last && last.side === side && x.lo <= last.hi + (x.hi - x.lo) * 0.01) {
        last.hi = Math.max(last.hi, x.hi)
        last.usd += usd
        last.since = Math.min(last.since, x.since)
        if (x.dens > best) { best = x.dens; last.px = (x.lo + x.hi) / 2 }
      } else {
        merged.push({ side, lo: x.lo, hi: x.hi, px: (x.lo + x.hi) / 2, usd, since: x.since })
        best = x.dens
      }
    }
    out.push(...merged.sort((a, b) => b.usd - a.usd).slice(0, Math.max(1, top)))
  }
  wallCache = { cols, key, out }
  return out
}

export interface BigTrade {
  ts: number
  px: number
  sz: number
  side: number
  usd: number
}

/** Esecuzioni aggregate: trade con stesso millisecondo e lato = un unico ordine aggressore. */
export function aggregateTrades(trades: Trade[]): BigTrade[] {
  const out: BigTrade[] = []
  for (const [ts, p, sz, side] of trades) {
    const last = out[out.length - 1]
    if (last && last.ts === ts && last.side === side) {
      last.usd += p * sz
      last.px = (last.px * last.sz + p * sz) / (last.sz + sz)
      last.sz += sz
    } else out.push({ ts, px: p, sz, side, usd: p * sz })
  }
  return out
}

/** Iceberg (stima): eseguito a un prezzo molto più della quantità mai visibile nel book a quel prezzo. */
export class IcebergDetector {
  private exec = new Map<number, { vol: number; first: number; side: number }>()
  private shown = new Map<number, number>()
  events: { ts: number; px: number; side: number; executed: number; shown: number }[] = []

  onBook(bids: [number, number][], asks: [number, number][]) {
    for (const [p, s] of [...bids, ...asks]) this.shown.set(p, Math.max(this.shown.get(p) ?? 0, s))
  }

  onTrades(trades: Trade[], now: number) {
    for (const [ts, p, sz, side] of trades) {
      const e = this.exec.get(p)
      if (!e || ts - e.first > P().iceSec * 1000) this.exec.set(p, { vol: sz, first: ts, side })
      else e.vol += sz
      const cur = this.exec.get(p)!
      const shown = this.shown.get(p) ?? 0
      if (shown > 0 && cur.vol > shown * P().iceMult && !this.events.some((x) => x.px === p && ts - x.ts < 30_000)) {
        // l'aggressore compra → è l'offerta (ask) che si ricarica, e viceversa
        this.events.push({ ts, px: p, side: -side, executed: cur.vol, shown })
        this.events = this.events.slice(-200)
      }
    }
    if (this.exec.size > 5000) {
      for (const [p, e] of this.exec) if (now - e.first > 60_000) this.exec.delete(p)
    }
  }
}

export function niceStep(raw: number, tick: number) {
  if (raw <= tick) return tick
  const mag = 10 ** Math.floor(Math.log10(raw))
  let step = mag
  for (const m of [1, 2, 2.5, 5, 10]) {
    step = m * mag
    if (step >= raw) break
  }
  return Math.max(tick, Math.round(step / tick) * tick)
}

/** Bande del VWAP: deviazione standard ponderata per volume dei prezzi (ohlc4) dall'inizio della sessione. */
export function vwapBands(candles: Candle[]): { vwap: number; sd: number }[] {
  const out: { vwap: number; sd: number }[] = []
  let sess = -1
  let pv = 0
  let vv = 0
  let p2v = 0
  for (const c of candles) {
    const s = sessionOf(c.ts)
    if (s !== sess) {
      sess = s
      pv = vv = p2v = 0
    }
    const src = (c.o + c.h + c.l + c.c) / 4
    pv += src * c.vol
    p2v += src * src * c.vol
    vv += c.vol
    const vw = vv > 0 ? pv / vv : src
    const varc = vv > 0 ? Math.max(0, p2v / vv - vw * vw) : 0
    out.push({ vwap: vw, sd: Math.sqrt(varc) })
  }
  return out
}

export interface PrevDay {
  session: number
  high: number
  low: number
  close: number
  vwap: number
  poc: number | null
  vah: number | null
  val: number | null
}

/** Livelli della sessione precedente: massimo, minimo, chiusura, VWAP finale e profilo (POC, VAH, VAL). */
export function prevDayLevels(candles: Candle[], fp: Map<number, Levels>, barMs: number, step: number): PrevDay | null {
  const last = candles[candles.length - 1]
  if (!last) return null
  const session = sessionOf(last.ts) - DAY
  const cs = candles.filter((c) => sessionOf(c.ts) === session)
  if (barMs >= DAY || cs.length * barMs < 12 * 3_600_000) return null // serve almeno mezza giornata di candele
  let pv = 0
  let vv = 0
  for (const c of cs) {
    const src = (c.o + c.h + c.l + c.c) / 4
    pv += src * c.vol
    vv += c.vol
  }
  const pr = profile(cs, fp, session, session + DAY - 1, step, barMs)
  return {
    session,
    high: Math.max(...cs.map((c) => c.h)),
    low: Math.min(...cs.map((c) => c.l)),
    close: cs[cs.length - 1].c,
    vwap: vv > 0 ? pv / vv : cs[cs.length - 1].c,
    poc: pr.poc,
    vah: pr.vah,
    val: pr.val,
  }
}

/** Lettura dell'open interest rispetto al prezzo su un intervallo. */
export function oiReading(priceCh: number, oiCh: number): { text: string; tone: 'up' | 'down' | 'flat' } {
  const flat = Math.abs(oiCh) < 0.002
  if (flat) return { text: 'open interest stabile: il movimento non cambia le posizioni aperte', tone: 'flat' }
  if (priceCh >= 0 && oiCh > 0) return { text: 'prezzo e OI salgono: entrano nuove posizioni long, rialzo con benzina', tone: 'up' }
  if (priceCh >= 0 && oiCh < 0) return { text: 'prezzo su, OI giù: chiudono gli short, rialzo più fragile', tone: 'flat' }
  if (priceCh < 0 && oiCh > 0) return { text: 'prezzo giù, OI su: entrano nuovi short, pressione in vendita', tone: 'down' }
  return { text: 'prezzo e OI scendono: escono i long (anche liquidati), ribasso che si sfoga', tone: 'flat' }
}

/** Pivot di swing (come ta.pivothigh / ta.pivotlow di TradingView): la candela i è un pivot high se il suo massimo
 * supera i massimi delle `left` candele prima ed è almeno pari a quelli delle `right` dopo (stesso col minimo per il pivot low).
 * Un pivot esiste solo quando le `right` candele dopo sono chiuse: si conferma con quel ritardo. `closedN` = candele chiuse. */
export interface Pivot {
  i: number
  high: boolean
  p: number
  /** indice della candela che lo rompe (massimo sopra un pivot high, minimo sotto un pivot low); null se ancora intatto */
  broken: number | null
}
export function swingPivots(cs: Candle[], left: number, right: number, closedN: number): Pivot[] {
  const out: Pivot[] = []
  for (let i = left; i + right < closedN; i++) {
    const h = cs[i].h
    const l = cs[i].l
    let isH = true
    let isL = true
    for (let k = 1; k <= left && (isH || isL); k++) {
      if (cs[i - k].h >= h) isH = false
      if (cs[i - k].l <= l) isL = false
    }
    for (let k = 1; k <= right && (isH || isL); k++) {
      if (cs[i + k].h > h) isH = false
      if (cs[i + k].l < l) isL = false
    }
    for (const high of [true, false]) {
      if (high ? !isH : !isL) continue
      const p = high ? h : l
      let broken: number | null = null
      for (let j = i + right + 1; j < cs.length; j++) {
        if (high ? cs[j].h > p : cs[j].l < p) {
          broken = j
          break
        }
      }
      out.push({ i, high, p, broken })
    }
  }
  return out
}

/** AlphaTrend (KivancOzbilgic, TradingView): linea e segnali (+1 BUY, -1 SELL) come lo script Pine originale.
 * Stessa formula di backend/backtest/strategies.py (alphatrend): ATR = media semplice del true range, momentum MFI(hlc3)
 * oppure RSI della chiusura senza volumi; la linea sale solo con momentum >= 50 e scende solo sotto. */
export function alphaTrend(cs: Candle[], mult: number, period: number, noVolume: boolean): { at: number[]; sig: number[] } {
  const n = cs.length
  const tr: number[] = cs.map((c, i) => (i ? Math.max(c.h - c.l, Math.abs(c.h - cs[i - 1].c), Math.abs(c.l - cs[i - 1].c)) : NaN))
  const atr: number[] = new Array(n).fill(NaN)
  for (let i = period; i < n; i++) {
    let s = 0
    for (let k = i - period + 1; k <= i; k++) s += tr[k]
    atr[i] = s / period
  }
  const mom: number[] = new Array(n).fill(NaN)
  if (noVolume) {
    let up = NaN
    let dn = NaN
    for (let i = 1; i < n; i++) {
      const ch = cs[i].c - cs[i - 1].c
      if (i < period) continue
      if (isNaN(up)) {
        up = 0
        dn = 0
        for (let k = i - period + 1; k <= i; k++) {
          const d = cs[k].c - cs[k - 1].c
          up += Math.max(d, 0) / period
          dn += Math.max(-d, 0) / period
        }
      } else {
        up = (up * (period - 1) + Math.max(ch, 0)) / period
        dn = (dn * (period - 1) + Math.max(-ch, 0)) / period
      }
      mom[i] = dn === 0 ? 100 : up === 0 ? 0 : 100 - 100 / (1 + up / dn)
    }
  } else {
    const src = cs.map((c) => (c.h + c.l + c.c) / 3)
    const pos: number[] = new Array(n).fill(0)
    const neg: number[] = new Array(n).fill(0)
    for (let i = 1; i < n; i++) {
      const ch = src[i] - src[i - 1]
      if (ch > 0) pos[i] = cs[i].vol * src[i]
      else if (ch < 0) neg[i] = cs[i].vol * src[i]
    }
    for (let i = period; i < n; i++) {
      let up = 0
      let dn = 0
      for (let k = i - period + 1; k <= i; k++) {
        up += pos[k]
        dn += neg[k]
      }
      mom[i] = dn === 0 ? 100 : up === 0 ? 0 : 100 - 100 / (1 + up / dn)
    }
  }
  const at: number[] = new Array(n).fill(0)
  for (let i = 0; i < n; i++) {
    const prev = i ? at[i - 1] : 0
    if (isNaN(atr[i])) {
      at[i] = prev
    } else if (!isNaN(mom[i]) && mom[i] >= 50) {
      at[i] = Math.max(cs[i].l - atr[i] * mult, prev)
    } else {
      const t = cs[i].h + atr[i] * mult
      at[i] = t > prev ? prev : t
    }
  }
  const sig: number[] = new Array(n).fill(0)
  let lastBuy = -1
  let lastSell = -1
  for (let i = 3; i < n; i++) {
    const buy = at[i] > at[i - 2] && at[i - 1] <= at[i - 3]
    const sell = at[i] < at[i - 2] && at[i - 1] >= at[i - 3]
    // segnali alternati, come il filtro barssince dello script: BUY solo se dopo il BUY precedente c'è stato un SELL
    if (buy && lastBuy >= 0 && lastSell >= lastBuy + 2) sig[i] = 1
    if (sell && lastSell >= 0 && lastBuy >= lastSell + 2) sig[i] = -1
    if (buy) lastBuy = i
    if (sell) lastSell = i
  }
  return { at, sig }
}
