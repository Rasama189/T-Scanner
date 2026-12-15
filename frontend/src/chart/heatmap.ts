// Heatmap della liquidità: un'immagine già dipinta (x = tempo, y = prezzo) che a ogni fotogramma si stira al posto giusto.
// Prima ogni ridisegno dipingeva le celle una a una (decine di migliaia di rettangoli, sempre di più col passare delle
// ore): scorrere e zoomare andava a scatti. Ora si aggiunge solo la colonna nuova e si ricolora solo se serve.
import type { ChartData } from '../lib/chartData'
import type { HeatCol } from '../lib/types'
import { P } from '../lib/indParams'
import type { Mapper } from './draw'

/** Colore di una casella della rampa: [r, g, b, a] con a fra 0 e 1. */
export type Rgba = readonly [number, number, number, number]

const MAX_W = 3000 // colonne dell'immagine
const MAX_H = 2048 // righe dell'immagine
const ROOM_MS = 20 * 60_000 // spazio libero a destra: l'immagine si ricrea ogni 20 minuti, non a ogni colonna
const HOLD_MS = 60_000 // una fotografia del book vale al massimo un minuto (poi c'è un buco nella registrazione)
const REF_MS = 400 // ogni quanto si ricalcola il riferimento dei colori mentre ci si muove

/** Tempo (ms) di una colonna dell'immagine, per coprire `span` con al massimo MAX_W colonne. */
export function binMs(span: number): number {
  return Math.max(1000, Math.ceil(span / MAX_W / 1000) * 1000)
}

interface Tex {
  src: HeatCol[] // stesso elenco di colonne: se cambia (coppia, timeframe, replay) si riparte
  t0: number
  dt: number
  w: number
  h: number
  top: number // prezzo del bordo alto
  row: number // prezzo di una riga
  val: Float32Array // densità di liquidità, 0 = niente
  img: ImageData
  px: Uint32Array
  cv: HTMLCanvasElement
  g: CanvasRenderingContext2D
  lastTs: number // ultima colonna scritta
  wx: number // colonne dell'immagine già scritte
  lut: Uint32Array | null
  lutKey: string
  ref: number
  refAt: number
  refKey: string
}

let tex: Tex | null = null

function build(cols: HeatCol[]): Tex | null {
  let lo = Infinity
  let hi = -Infinity
  let row = Infinity
  for (const c of cols) {
    row = Math.min(row, c.step)
    const fs = c.fs || c.step
    for (const [list, st] of [[c.b, c.step], [c.a, c.step], [c.fb ?? [], fs], [c.fa ?? [], fs]] as const) {
      for (const [p] of list) {
        if (p - st < lo) lo = p - st
        if (p + st > hi) hi = p + st
      }
    }
  }
  if (!(hi > lo) || !(row > 0)) return null
  const pad = (hi - lo) * 0.1 // margine: se il prezzo si sposta le fasce nuove ci stanno ancora
  while ((hi - lo + 2 * pad) / row > MAX_H) row *= 2
  const base = Math.floor((lo - pad) / row) * row
  const h = Math.ceil((hi + pad - base) / row)
  const t0 = cols[0].ts
  const span = cols[cols.length - 1].ts - t0 + ROOM_MS
  const dt = binMs(span)
  const w = Math.ceil(span / dt) + 1
  const cv = document.createElement('canvas')
  cv.width = w
  cv.height = h
  const g = cv.getContext('2d')!
  const img = g.createImageData(w, h)
  return {
    src: cols, t0, dt, w, h, top: base + h * row, row, val: new Float32Array(w * h), img, px: new Uint32Array(img.data.buffer), cv, g,
    lastTs: -1, wx: 0, lut: null, lutKey: '', ref: 0, refAt: 0, refKey: '',
  }
}

/** Scrive le colonne nuove. Ritorna [prima, ultima] colonna dell'immagine toccata, null se serve ricrearla. */
function write(t: Tex, cols: HeatCol[]): [number, number] | null {
  let i = cols.length
  // si riparte dall'ultima già scritta: la sua durata si conosce solo ora che c'è la successiva
  while (i > 0 && cols[i - 1].ts >= t.lastTs) i--
  let a = t.w
  let b = -1
  for (; i < cols.length; i++) {
    const c = cols[i]
    const end = cols[i + 1] ? Math.min(cols[i + 1].ts, c.ts + HOLD_MS) : c.ts + 2000
    const x0 = Math.floor((c.ts - t.t0) / t.dt)
    const x1 = Math.max(x0 + 1, Math.round((end - t.t0) / t.dt))
    if (x1 > t.w) return null
    if (x0 < 0) continue
    if (x0 < t.wx) for (let y = 0; y < t.h; y++) t.val.fill(0, y * t.w + x0, y * t.w + Math.min(x1, t.wx))
    t.wx = Math.max(t.wx, x1)
    // fasce fini vicino al prezzo, fasce larghe (fs) fino a ±10%: la quantità delle larghe si divide per quante
    // fasce fini contengono, così il colore misura la stessa densità di liquidità
    const fs = c.fs || c.step
    // bid arrotondati per difetto (fascia [p, p+passo]), ask per eccesso (fascia [p−passo, p])
    for (const [list, st, up] of [[c.b, c.step, 1], [c.a, c.step, 0], [c.fb ?? [], fs, 1], [c.fa ?? [], fs, 0]] as const) {
      const per = st / c.step
      for (const [p, s] of list) {
        const y0 = Math.round((t.top - (up ? p + st : p)) / t.row)
        const y1 = Math.max(y0 + 1, Math.round((t.top - (up ? p : p - st)) / t.row))
        if (y0 < 0 || y1 > t.h) return null
        for (let y = y0; y < y1; y++) t.val.fill(s / per, y * t.w + x0, y * t.w + x1)
      }
    }
    a = Math.min(a, x0)
    b = Math.max(b, x1 - 1)
    t.lastTs = c.ts
  }
  return [a, b]
}

const LUT = 2048

/** Tabella quantità / riferimento → colore (ABGR, come i pixel dell'immagine). */
export function colorTable(ramp: readonly Rgba[], gamma: number, cut: number): Uint32Array {
  const out = new Uint32Array(LUT + 1)
  for (let i = 0; i <= LUT; i++) {
    const v = Math.pow(i / LUT, gamma)
    if (v < cut) continue
    const [r, g, b, a] = ramp[Math.round(v * (ramp.length - 1))]
    out[i] = ((Math.round(a * 255) << 24) | ((b | 0) << 16) | ((g | 0) << 8) | (r | 0)) >>> 0
  }
  return out
}

function paint(t: Tex, a: number, b: number) {
  const k = LUT / t.ref
  const lut = t.lut!
  for (let y = 0; y < t.h; y++) {
    const o = y * t.w
    for (let i = o + a; i <= o + b; i++) {
      const v = t.val[i]
      t.px[i] = v > 0 ? lut[Math.min(LUT, Math.round(v * k))] : 0
    }
  }
  t.g.putImageData(t.img, 0, 0, a, 0, b - a + 1, t.h)
}

/** Riferimento di intensità: percentile delle quantità visibili, da un campione di colonne. */
function refOf(cols: HeatCol[], from: number, to: number, q: number): number {
  let i0 = 0
  while (i0 < cols.length && cols[i0].ts < from) i0++
  let i1 = cols.length
  while (i1 > i0 && cols[i1 - 1].ts > to) i1--
  if (i1 <= i0) return 0
  const out: number[] = []
  for (let i = i0, st = Math.max(1, Math.floor((i1 - i0) / 60)); i < i1; i += st) {
    for (const l of cols[i].b) out.push(l[1])
    for (const l of cols[i].a) out.push(l[1])
  }
  if (!out.length) return 0
  const s = Float64Array.from(out).sort()
  return s[Math.min(s.length - 1, Math.floor(s.length * q))] || 1
}

/** Disegna la heatmap. Ritorna true se i colori vanno ancora aggiornati alla vista attuale: ridisegnare fra poco. */
export function drawHeatmap(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, ember: readonly Rgba[], thermalRamp: readonly Rgba[]): boolean {
  const cols = d.heat
  if (!cols.length) return false
  const last = cols[cols.length - 1].ts
  let fresh = false
  if (!tex || tex.src !== cols || cols[0].ts < tex.t0) {
    tex = build(cols)
    fresh = true
  }
  if (!tex) return false
  let dirty: [number, number] | null = [tex.w, -1]
  if (tex.lastTs !== last) {
    dirty = write(tex, cols)
    if (!dirty) {
      // finito lo spazio a destra, o prezzi fuori dall'immagine
      tex = build(cols)
      if (!tex) return false
      fresh = true
      dirty = write(tex, cols)
      if (!dirty) return false
    }
  }
  const t = tex
  const p = P()
  const thermal = p.hmPalette !== 1
  // il riferimento dipende da cosa si vede: mentre ci si muove si ricalcola ogni tanto, da fermi è sempre quello giusto
  const now = performance.now()
  const refKey = `${m.from}|${m.to}|${p.hmRef}|${last}`
  let stale = false
  let all = fresh
  if (t.refKey !== refKey) {
    if (t.ref && now - t.refAt < REF_MS) stale = true
    else {
      const r = refOf(cols, m.from - 600_000, m.to + d.barMs, Math.max(0.5, Math.min(1, p.hmRef / 100)))
      t.refKey = refKey
      t.refAt = now
      if (r && (!t.ref || Math.abs(r / t.ref - 1) > 0.02)) {
        t.ref = r
        all = true
      }
    }
  }
  if (!t.ref) return false
  const lutKey = `${thermal}|${p.hmMin}`
  if (t.lutKey !== lutKey) {
    // termica: curva più morbida, così anche la liquidità media si vede (come nelle heatmap da desk)
    t.lut = colorTable(thermal ? thermalRamp : ember, thermal ? 0.55 : 1, Math.max(0, p.hmMin) / 100)
    t.lutKey = lutKey
    all = true
  }
  if (all) paint(t, 0, t.w - 1)
  else if (dirty[1] >= dirty[0]) paint(t, dirty[0], dirty[1])

  // solo la parte in vista, stirata al suo posto
  const X0 = m.xt(t.t0)
  const X1 = m.xt(t.t0 + t.w * t.dt)
  const Y0 = m.y(t.top)
  const Y1 = m.y(t.top - t.h * t.row)
  if (X0 == null || X1 == null || Y0 == null || Y1 == null || !(X1 > X0) || !(Y1 > Y0)) return stale
  const sx = (X1 - X0) / t.w
  const sy = (Y1 - Y0) / t.h
  const a = Math.max(0, Math.floor(-X0 / sx))
  const b = Math.min(t.w, Math.ceil((m.width - X0) / sx))
  const c = Math.max(0, Math.floor(-Y0 / sy))
  const e = Math.min(t.h, Math.ceil((m.height - Y0) / sy))
  if (b <= a || e <= c) return stale
  const ga = g.globalAlpha
  const sm = g.imageSmoothingEnabled
  g.globalAlpha = ga * Math.max(0.1, Math.min(1, p.hmAlpha / 100))
  g.imageSmoothingEnabled = sy < 1 // righe più sottili di un pixel: si fondono invece di sparire
  g.drawImage(t.cv, a, c, b - a, e - c, X0 + a * sx, Y0 + c * sy, (b - a) * sx, (e - c) * sy)
  g.imageSmoothingEnabled = sm
  g.globalAlpha = ga
  return stale
}
