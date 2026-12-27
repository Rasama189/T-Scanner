import { drawHeatmap as paintHeatmap, type Rgba } from './heatmap'
import { HL_SESSION, P, dashOf, pcol } from '../lib/indParams'
import { firstFull, fromChart, hlAtr, hlClosed, hlHigher, hlLive, hlOuter, hlSession, hlShift, hlSignals, hlTouches, hlTrades, lineClosed, lineHigher, lineSession, type HlEvent, type HlLine, type HlBar, type HlLines } from '../lib/hlAvg'
// Livelli di order flow disegnati su canvas, allineati al grafico.
import { tfBars, type ChartData } from '../lib/chartData'
import {
  aggregate, barStartOf, bucketOf, deltaSeries, divergences, effort, fpFor, liquidityZones, niceStep, profile, sessionOf,
  sessionStats, tpo, liquidityWalls, vwapBands, prevDayLevels, type Profile, alphaTrend, lowVolumeNodes, highVolumeNodesOutsideVA, swingPivots, type Pivot } from '../lib/orderflow'
import { compact, ddhhmm, duration, hhmm, px } from '../lib/format'
import { rgbaPrefix } from '../lib/candleColors'
import type { CandleColors } from '../lib/types'

const DAY_MS = 86_400_000

export interface Mapper {
  x: (ts: number) => number | null // centro della candela con quel ts di apertura
  xt: (ms: number) => number | null // un istante qualsiasi
  y: (p: number) => number | null
  spacing: number
  width: number // area del grafico senza scala prezzi
  height: number
  from: number // ts visibili
  to: number
  pMin: number
  pMax: number
}

export interface Layers {
  heatmap: boolean
  footprint: boolean
  fpMode: 'bidask' | 'volume' | 'delta'
  volFootprint: boolean
  profile: boolean
  deltaProfile: boolean
  tpo: boolean
  bigTrades: boolean
  icebergs: boolean
  divergences: boolean
  effort: boolean
  zones: boolean
  walls: boolean
  sessionStats: boolean
  liquidations: boolean
  vwapBands: boolean
  prevDay: boolean
  alphaTrend: boolean
  emaCloud: boolean
  hlAvg: boolean
  ctx4h: boolean
  pivots: boolean
}

const C = {
  bone: 'rgba(237,228,209,',
  long: 'rgba(92,201,138,',
  short: 'rgba(240,93,70,',
  sodium: 'rgba(240,180,60,',
  vwap: 'rgba(141,185,218,',
}

type Stop = readonly [number, readonly [number, number, number, number]]
// rampa "brace" (la prima): fuliggine → brace → sodio → osso, trasparente
const EMBER: readonly Stop[] = [
  [0, [40, 26, 16, 0]],
  [0.25, [92, 38, 18, 0.16]],
  [0.5, [176, 82, 28, 0.3]],
  [0.75, [240, 180, 60, 0.46]],
  [1, [250, 240, 214, 0.66]],
]
// rampa "termica": poca liquidità blu notte → azzurro → giallo → arancio → rosso → quasi bianco, quasi opaca
const THERMAL: readonly Stop[] = [
  [0, [6, 20, 44, 0.55]],
  [0.1, [10, 38, 78, 0.8]],
  [0.3, [18, 96, 160, 0.88]],
  [0.48, [52, 178, 226, 0.92]],
  [0.64, [246, 226, 84, 0.96]],
  [0.78, [250, 148, 34, 1]],
  [0.92, [232, 48, 24, 1]],
  [1, [255, 236, 220, 1]],
]
const ramp = (stops: readonly Stop[]): Rgba[] => {
  const out: Rgba[] = []
  for (let i = 0; i < 64; i++) {
    const t = i / 63
    let k = 0
    while (k < stops.length - 2 && t > stops[k + 1][0]) k++
    const [t0, a] = stops[k]
    const [t1, b] = stops[k + 1]
    const f = (t - t0) / (t1 - t0)
    const m = (j: number) => a[j] + (b[j] - a[j]) * f
    out.push([m(0), m(1), m(2), m(3)])
  }
  return out
}
const HEAT_EMBER = ramp(EMBER)
const HEAT_THERMAL = ramp(THERMAL)

/** Heatmap della liquidità (chart/heatmap.ts). Ritorna true se conviene ridisegnare fra poco: colori da riallineare alla vista. */
export function drawHeatmap(g: CanvasRenderingContext2D, d: ChartData, m: Mapper): boolean {
  return paintHeatmap(g, d, m, HEAT_EMBER, HEAT_THERMAL)
}

export function drawZonesAndWalls(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, L: Layers) {
  if (L.zones) {
    for (const z of liquidityZones(d.heat)) {
      const y0 = m.y(z.hi)
      const y1 = m.y(z.lo)
      if (y0 == null || y1 == null) continue
      const zc = z.side === 'bid' ? pcol('zoneBidColor') : pcol('zoneAskColor')
      g.fillStyle = zc + (P().zoneAlpha / 100) + ')'
      g.fillRect(0, y0, m.width, Math.max(2, y1 - y0))
      g.strokeStyle = zc + '0.35)'
      g.setLineDash([1, 3])
      g.beginPath()
      g.moveTo(0, y0 + 0.5)
      g.lineTo(m.width, y0 + 0.5)
      g.moveTo(0, y1 - 0.5)
      g.lineTo(m.width, y1 - 0.5)
      g.stroke()
      g.setLineDash([])
      if (P().zoneLabels) label(g, 'zona liquidità', 6, y0 - 3, zc + '0.8)', 'left')
    }
  }
  if (L.walls && d.heat.length) {
    const nowTs = d.heat[d.heat.length - 1].ts
    for (const w of liquidityWalls(d.heat)) {
      const y = m.y(w.px)
      if (y == null || y < -4 || y > m.height + 4) continue
      const col = w.side === 'bid' ? pcol('wallBidColor') : pcol('wallAskColor')
      // da quando il muro è lì (dove si vede) fino al bordo destro
      const x0 = Math.max(0, Math.min(m.width, m.xt(w.since) ?? 0))
      const yLo = m.y(w.lo)
      const yHi = m.y(w.hi)
      if (yLo != null && yHi != null && yLo - yHi >= 3) {
        g.fillStyle = col + '0.10)'
        g.fillRect(x0, yHi, m.width - x0, yLo - yHi)
      }
      g.strokeStyle = col + '0.85)'
      g.lineWidth = P().wallWidth || 2
      g.beginPath()
      g.moveTo(x0, y)
      g.lineTo(m.width, y)
      g.stroke()
      g.lineWidth = 1
      if (P().wallLabels) label(g, `muro ${compact(w.usd)} $ · da ${duration(nowTs - w.since)}`, m.width - 4, y - 4, col + '0.95)', 'right')
    }
  }
}

function label(g: CanvasRenderingContext2D, text: string, x: number, y: number, color: string, align: CanvasTextAlign) {
  g.font = '600 10px Archivo'
  g.textAlign = align
  g.textBaseline = 'alphabetic'
  g.fillStyle = color
  g.fillText(text, x, y)
}

/**
 * Footprint: celle per fascia di prezzo dentro ogni candela visibile.
 * Come nello schema della guida: candela sottile a sinistra della colonna, poi due caselle per livello,
 * vendite a mercato (rosso, numero a destra) e acquisti a mercato (verde, numero a sinistra), separate da uno spazio.
 */
export const FP_MIN_SPACING = 22

export function drawFootprint(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, mode: Layers['fpMode'], cc: CandleColors) {
  if (m.spacing < FP_MIN_SPACING) return
  const tick = d.instrument?.tickSz ?? 0.0001
  const pxPerPrice = m.height / Math.max(1e-12, m.pMax - m.pMin)
  const step = niceStep(14 / pxPerPrice, tick)
  const colW = m.spacing * 0.94
  const showText = m.spacing >= 64
  const gap = showText ? 3 : 1.5
  const fs = Math.min(11, Math.max(9, m.spacing / 11))
  const fpP = P()
  const cB = pcol('fpBuyColor')
  const cS = pcol('fpSellColor')
  const cPoc = pcol('fpPocColor')
  const ia = Math.max(0.1, Math.min(1, fpP.fpAlpha / 100)) // intensità delle celle
  const imb = Math.max(1.5, fpP.fpImb || 3)
  for (const c of d.candles) {
    if (c.ts < m.from - d.barMs || c.ts > m.to) continue
    const x = m.x(c.ts)
    if (x == null) continue
    const left = x - colW / 2
    const right = x + colW / 2
    const lv = fpFor(d.fp, c.ts, d.barMs)
    const has = !!lv && lv.size > 0
    // con i trade registrati la candela sta sul bordo sinistro della colonna e si ingrossa con lo zoom;
    // senza trade registrati si disegna una candela normale, larga come nel grafico
    const bodyW = has ? Math.max(4, Math.min(14, m.spacing * 0.12)) : Math.max(4, Math.min(28, m.spacing * 0.42))
    const cx = has ? left + bodyW / 2 + 1 : x
    drawCandle(g, m, c, cx, bodyW, cc)
    if (!has) continue
    const x0 = left + bodyW + 5 // inizio delle celle
    const mid = (x0 + right) / 2
    const halfW = (right - x0) / 2 - gap / 2
    const agg = aggregate(lv, step)
    let maxV = 0
    let maxSide = 0
    let maxAbsD = 0
    let pocP = 0
    let topY = Infinity
    for (const [p, [b, s]] of agg) {
      if (b + s > maxV) {
        maxV = b + s
        pocP = p
      }
      maxSide = Math.max(maxSide, b, s)
      maxAbsD = Math.max(maxAbsD, Math.abs(b - s))
    }
    g.font = `560 ${fs}px Archivo`
    g.textBaseline = 'middle'
    for (const [p, [b, s]] of agg) {
      const y0 = m.y(p + step)
      const y1 = m.y(p)
      if (y0 == null || y1 == null || y1 < 0 || y0 > m.height) continue
      topY = Math.min(topY, y0)
      const h = Math.max(1, y1 - y0 - 1.5)
      const yt = y0 + 0.75
      const ym = yt + h / 2
      if (mode === 'bidask') {
        g.fillStyle = cS + ((0.14 + (s / (maxSide || 1)) * 0.6) * ia).toFixed(3) + ')'
        g.fillRect(x0, yt, halfW, h)
        g.fillStyle = cB + ((0.14 + (b / (maxSide || 1)) * 0.6) * ia).toFixed(3) + ')'
        g.fillRect(mid + gap / 2, yt, halfW, h)
        // squilibrio diagonale (3:1 predefinito): acquisti a p contro vendite a p - step, e viceversa
        const below = agg.get(bucketOf(p - step, step))
        if (below && b > 0 && b >= below[1] * imb) {
          g.strokeStyle = cB + '1)'
          g.lineWidth = 1.4
          g.strokeRect(mid + gap / 2 + 0.7, yt + 0.7, halfW - 1.4, h - 1.4)
        }
        const above = agg.get(bucketOf(p + step, step))
        if (above && s > 0 && s >= above[0] * imb) {
          g.strokeStyle = cS + '1)'
          g.lineWidth = 1.4
          g.strokeRect(x0 + 0.7, yt + 0.7, halfW - 1.4, h - 1.4)
        }
        g.lineWidth = 1
        if (showText && h >= 9) {
          g.fillStyle = C.bone + '0.95)'
          g.textAlign = 'right'
          g.fillText(compact(s), mid - gap / 2 - 4, ym)
          g.textAlign = 'left'
          g.fillText(compact(b), mid + gap / 2 + 4, ym)
        }
      } else {
        const t = mode === 'delta' ? Math.abs(b - s) / (maxAbsD || 1) : (b + s) / (maxV || 1)
        g.fillStyle = mode === 'delta'
          ? (b >= s ? cB : cS) + ((0.12 + t * 0.55) * ia).toFixed(3) + ')'
          : C.bone + ((0.06 + t * 0.3) * ia).toFixed(3) + ')'
        g.fillRect(x0, yt, right - x0, h)
        if (showText && h >= 9) {
          g.fillStyle = C.bone + '0.95)'
          g.textAlign = 'center'
          g.fillText(mode === 'delta' ? (b - s >= 0 ? '+' : '−') + compact(Math.abs(b - s)) : compact(b + s), (x0 + right) / 2, ym)
        }
      }
      if (p === pocP && fpP.fpPoc) {
        g.strokeStyle = cPoc + '1)'
        g.lineWidth = 1.6
        g.strokeRect(x0 - 0.5, yt - 0.5, right - x0 + 1, h + 1)
        g.lineWidth = 1
      }
    }
    // intestazione della colonna, come nello schema
    if (showText && mode === 'bidask' && topY > 12 && topY < m.height) {
      g.font = '650 8.5px Archivo'
      g.textBaseline = 'alphabetic'
      g.textAlign = 'right'
      g.fillStyle = cS + '0.95)'
      g.fillText('VEND.', mid - gap / 2 - 4, topY - 4)
      g.textAlign = 'left'
      g.fillStyle = cB + '0.95)'
      g.fillText('ACQ.', mid + gap / 2 + 4, topY - 4)
    }
  }
}

/** Candela disegnata a mano (footprint attivi: quelle di Lightweight Charts sono nascoste), con i colori scelti. */
function drawCandle(g: CanvasRenderingContext2D, m: Mapper, c: { o: number; h: number; l: number; c: number }, cx: number, bodyW: number, cc: CandleColors) {
  const yh = m.y(c.h)
  const yl = m.y(c.l)
  const yo = m.y(c.o)
  const yc = m.y(c.c)
  if (yh == null || yl == null || yo == null || yc == null) return
  const up = c.c >= c.o
  const xw = Math.round(cx) + 0.5
  g.strokeStyle = rgbaPrefix(up ? cc.up_wick : cc.down_wick) + '0.9)'
  g.lineWidth = 1
  g.beginPath()
  g.moveTo(xw, yh)
  g.lineTo(xw, yl)
  g.stroke()
  const bx = Math.round(cx - bodyW / 2)
  const by = Math.min(yo, yc)
  const bh = Math.max(1, Math.abs(yo - yc))
  g.fillStyle = up ? cc.up_body : cc.down_body
  g.fillRect(bx, by, bodyW, bh)
  if (bodyW >= 3 && bh >= 3) {
    g.strokeStyle = up ? cc.up_border : cc.down_border
    g.strokeRect(bx + 0.5, by + 0.5, bodyW - 1, bh - 1)
  }
}

/**
 * Volume footprint: accanto a ogni candela (stretta, a sinistra della colonna) un istogramma orizzontale
 * del volume per livello di prezzo. Barra più lunga = più volume a quel prezzo. Colore della prevalenza:
 * acquisti a mercato → colore rialzista, vendite → colore ribassista. Il POC della candela è più acceso.
 */
export const VFP_MIN_SPACING = 12

export function drawVolumeFootprint(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, cc: CandleColors) {
  if (m.spacing < VFP_MIN_SPACING) return
  const tick = d.instrument?.tickSz ?? 0.0001
  const pxPerPrice = m.height / Math.max(1e-12, m.pMax - m.pMin)
  // righe fitte (≈9 px), più sottili delle celle del footprint bid/ask
  const step = niceStep(9 / pxPerPrice, tick)
  const colW = m.spacing * 0.92
  const vp = P()
  const upC = vp.vfpCandle ? rgbaPrefix(cc.up_body) : pcol('vfpBuyColor')
  const dnC = vp.vfpCandle ? rgbaPrefix(cc.down_body) : pcol('vfpSellColor')
  const va = Math.max(0.1, Math.min(1, vp.vfpAlpha / 100))
  const showText = m.spacing >= 90 && !!vp.vfpLabels
  for (const c of d.candles) {
    if (c.ts < m.from - d.barMs || c.ts > m.to) continue
    const x = m.x(c.ts)
    if (x == null) continue
    const left = x - colW / 2
    const right = x + colW / 2
    const lv = fpFor(d.fp, c.ts, d.barMs)
    const has = !!lv && lv.size > 0
    const bodyW = has ? Math.max(3, Math.min(9, m.spacing * 0.1)) : Math.max(3, Math.min(28, m.spacing * 0.42))
    const cx = has ? left + bodyW / 2 + 1 : x
    drawCandle(g, m, c, cx, bodyW, cc)
    if (!has) continue
    const x0 = Math.round(cx + bodyW / 2) + 1.5 // le barre partono dal lato destro del corpo
    const maxLen = right - x0
    if (maxLen < 4) continue
    const agg = aggregate(lv, step)
    let maxV = 0
    let pocP = NaN
    for (const [p, [b, s]] of agg) {
      if (b + s > maxV) {
        maxV = b + s
        pocP = p
      }
    }
    if (!maxV) continue
    g.font = '560 9px Archivo'
    g.textBaseline = 'middle'
    g.textAlign = 'left'
    for (const [p, [b, s]] of agg) {
      const y0 = m.y(p + step)
      const y1 = m.y(p)
      if (y0 == null || y1 == null || y1 < 0 || y0 > m.height) continue
      const v = b + s
      if (v <= 0) continue
      const h = Math.max(1, y1 - y0 - 1)
      const len = Math.max(1.5, (v / maxV) * maxLen)
      const col = b >= s ? upC : dnC
      const poc = p === pocP
      const t = v / maxV
      g.fillStyle = col + ((poc ? 0.62 : 0.1 + t * 0.26) * va).toFixed(3) + ')'
      g.fillRect(x0, y0 + 0.5, len, h)
      if (h >= 3 && len >= 3) {
        g.strokeStyle = col + (poc ? va : (0.45 + t * 0.4) * va).toFixed(3) + ')'
        g.lineWidth = poc ? 1.3 : 1
        g.strokeRect(x0 + 0.5, y0 + 1, len - 1, h - 1)
        g.lineWidth = 1
      }
      if (showText && h >= 8 && (poc || t >= 0.5) && len + 34 < maxLen) {
        g.fillStyle = C.bone + (poc ? '0.95)' : '0.7)')
        g.fillText(compact(v), x0 + len + 4, y0 + 0.5 + h / 2)
      }
    }
  }
}

function sessionCandles(d: ChartData) {
  const last = d.candles[d.candles.length - 1]
  if (!last) return { session: 0, cs: [] as typeof d.candles }
  const session = sessionOf(last.ts)
  return { session, cs: d.candles.filter((c) => sessionOf(c.ts) === session) }
}

function profileStep(d: ChartData, m: Mapper, px = 5) {
  const tick = d.instrument?.tickSz ?? 0.0001
  const pxPerPrice = m.height / Math.max(1e-12, m.pMax - m.pMin)
  return niceStep(px / pxPerPrice, tick)
}

function drawProfileBars(g: CanvasRenderingContext2D, pr: Profile, m: Mapper, step: number, right: number, maxW: number, kind: 'volume' | 'delta') {
  for (const l of pr.levels) {
    const y0 = m.y(l.p + step)
    const y1 = m.y(l.p)
    if (y0 == null || y1 == null || y1 < 0 || y0 > m.height) continue
    const h = Math.max(1, y1 - y0 - 0.5)
    if (kind === 'volume') {
      const w = (l.v / (pr.max || 1)) * maxW
      const inVA = pr.val != null && pr.vah != null && l.p >= pr.val && l.p < pr.vah
      const pa = P().profAlpha / 100
      g.fillStyle = l.p === pr.poc ? pcol('profPocColor') + '0.8)' : pcol('profColor') + (inVA ? pa : pa * 0.44).toFixed(3) + ')'
      g.fillRect(right - w, y0, w, h)
    } else {
      const dlt = l.b - l.s
      const w = (Math.abs(dlt) / (pr.maxDelta || 1)) * maxW
      g.fillStyle = (dlt >= 0 ? pcol('dpBuyColor') : pcol('dpSellColor')) + (P().dpAlpha / 100) + ')'
      g.fillRect(dlt >= 0 ? right : right - w, y0, w, h)
    }
  }
}

export function drawProfiles(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, L: Layers) {
  const { session, cs } = sessionCandles(d)
  if (!cs.length) return
  const step = profileStep(d, m)
  const pw = P().profWidth / 100
  const profW = Math.min(96 * pw / 0.12, m.width * pw) // larghezza del volume profile (predefinito 12%, max 96 px)
  const dpW = P().dpWidth || 50
  if (L.profile || L.deltaProfile) {
    const pr = profile(d.candles, d.fp, session, session + 86_400_000 - 1, step, d.barMs)
    if (L.profile) {
      drawProfileBars(g, pr, m, step, m.width - 2, profW, 'volume')
      for (const [p, name] of (P().profVaLines ? [[pr.vah, 'VAH'], [pr.val, 'VAL']] as const : [])) {
        if (p == null) continue
        const y = m.y(p)
        if (y == null) continue
        g.strokeStyle = C.bone + '0.25)'
        g.setLineDash([3, 3])
        g.beginPath()
        g.moveTo(m.width - profW - 8, y)
        g.lineTo(m.width, y)
        g.stroke()
        g.setLineDash([])
        label(g, name, m.width - profW - 12, y + 3, C.bone + '0.6)', 'right')
      }
      if (pr.estimated) label(g, 'profilo stimato dove mancano i trade registrati', m.width - 4, m.height - 6, C.bone + '0.4)', 'right')
    }
    if (L.deltaProfile) {
      const cx = m.width - (L.profile ? profW + dpW + 10 : dpW + 10)
      g.strokeStyle = C.bone + '0.15)'
      g.beginPath()
      g.moveTo(cx, 0)
      g.lineTo(cx, m.height)
      g.stroke()
      drawProfileBars(g, pr, m, step, cx, dpW, 'delta')
    }
  }
  if (L.tpo && d.barMs <= 1_800_000) {  // con candele da 1h o 4h le mezz'ore non si distinguono
    const tStep = profileStep(d, m, 11)
    const { rows, single } = tpo(d.candles, session, tStep)
    const x0 = m.x(session)
    if (x0 != null) {
      g.font = '600 9.5px Archivo'
      g.textAlign = 'left'
      g.textBaseline = 'middle'
      for (const [p, letters] of rows) {
        const y0 = m.y(p + tStep)
        const y1 = m.y(p)
        if (y0 == null || y1 == null) continue
        const yc = (y0 + y1) / 2
        const isSingle = single.includes(p)
        letters.forEach((ch, i) => {
          const x = x0 + i * 7
          if (x > m.width) return
          g.fillStyle = isSingle ? pcol('tpoSingleColor') + '0.9)' : ch === 'A' || ch === 'B' ? pcol('tpoIbColor') + '0.75)' : pcol('tpoColor') + '0.42)'
          g.fillText(ch, x, yc)
        })
      }
    }
  }
}

/**
 * Colore del profilo ancorato n° idx (prefisso rgba): il primo è quello scelto in "Modifica",
 * i successivi ruotano la tinta di 50° alla volta (stessa luminosità), così ogni profilo si distingue.
 */
export function anchoredColor(idx: number): string {
  const hex = /^#[0-9a-f]{6}$/i.test(String(P().anBarColor)) ? String(P().anBarColor) : '#8db9da'
  if (idx <= 0) return pcol('anBarColor')
  const n = parseInt(hex.slice(1), 16)
  let r = ((n >> 16) & 255) / 255
  let gg = ((n >> 8) & 255) / 255
  let b = (n & 255) / 255
  const max = Math.max(r, gg, b)
  const min = Math.min(r, gg, b)
  const l = (max + min) / 2
  let h = 0
  let s = 0
  if (max !== min) {
    const dd = max - min
    s = l > 0.5 ? dd / (2 - max - min) : dd / (max + min)
    h = max === r ? (gg - b) / dd + (gg < b ? 6 : 0) : max === gg ? (b - r) / dd + 2 : (r - gg) / dd + 4
    h /= 6
  }
  // un colore grigio non ha tinta da ruotare: gli si dà un po' di saturazione
  s = Math.max(s, 0.45)
  h = (h + (idx * 50) / 360) % 1
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s
  const p = 2 * l - q
  const f = (t: number) => {
    t = (t + 1) % 1
    return t < 1 / 6 ? p + (q - p) * 6 * t : t < 1 / 2 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p
  }
  r = f(h + 1 / 3)
  gg = f(h)
  b = f(h - 1 / 3)
  return `rgba(${Math.round(r * 255)},${Math.round(gg * 255)},${Math.round(b * 255)},`
}

/** Riquadro di un profilo ancorato sullo schermo: serve al grafico per i clic (sposta / rimuovi). */
export interface AnchoredBox { idx: number; x0: number; x1: number; y0: number; y1: number; zx0: number; zx1: number }

/**
 * Profili ancorati: ognuno sul suo intervallo [inizio, fine) in orari assoluti (vale su ogni timeframe).
 * Le barre partono dall'inizio del loro intervallo; se l'inizio esce a sinistra (zoom o scorrimento)
 * restano fisse sul bordo sinistro del grafico. Più profili fissi si sovrappongono sul bordo e la parte
 * di barre che hanno in comune (volume presente in almeno due profili allo stesso prezzo) ha un colore suo.
 */
export function drawAnchoredProfiles(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, ranges: [number, number][], selected: number | null): AnchoredBox[] {
  const boxes: AnchoredBox[] = []
  if (!d.candles.length || !ranges.length) return boxes
  const step = profileStep(d, m)
  const aw = P().anWidth / 100
  const wFull = Math.max(60, Math.min(170 * aw / 0.15, m.width * aw))
  const lc = rgbaPrefix(/^#[0-9a-f]{6}$/i.test(P().lvnColor) ? P().lvnColor : '#c77dff')
  const hc = rgbaPrefix(/^#[0-9a-f]{6}$/i.test(P().hvnColor) ? P().hvnColor : '#38c6e8')
  const tick = d.instrument?.tickSz
  const many = ranges.length > 1
  // dove sta ogni intervallo sullo schermo (fuori vista: molto a sinistra o a destra)
  const xs = ranges.map(([lo, end]) => {
    const xa = m.xt(lo)
    const xb = m.xt(end)
    return { XA: xa ?? (lo <= m.from ? -1e6 : 1e6), XB: xb ?? (end <= m.from ? -1e6 : 1e6) }
  })
  const w = wFull
  // candele di ogni intervallo: un profilo senza candele caricate (per esempio giorni non coperti da
  // questo timeframe) non si disegna e non deve occupare un posto sul bordo
  const insideOf = ranges.map(([lo, end]) => d.candles.filter((c) => c.ts + d.barMs > lo && c.ts < end))
  // posizione delle barre: all'inizio dell'intervallo, fissa a sinistra se è uscito (a destra se oltre il bordo)
  const xOf = (i: number) => Math.max(0, Math.min(xs[i].XA, m.width - w))
  // profili fissi sul bordo sinistro, in ordine di tempo: le etichette delle date si impilano
  const pinned = ranges.map((_, i) => i).filter((i) => insideOf[i].length > 0 && xOf(i) === 0).sort((a, b) => ranges[a][0] - ranges[b][0])
  const pinRank = new Map(pinned.map((i, k) => [i, k]))
  // larghezza delle barre per prezzo di ogni profilo fisso, per trovare la parte in comune
  const pinWidths = new Map<number, number[]>()
  const pinPocs = new Set<number>() // il POC resta nel suo colore anche dove i profili si sovrappongono
  const later: (() => void)[] = [] // linee, etichette e riquadri: sopra a barre e parte in comune
  ranges.forEach(([lo, end], idx) => {
    const inside = insideOf[idx]
    if (!inside.length) return
    const { XA, XB } = xs[idx]
    const sel = selected === idx
    const col = anchoredColor(idx) // tinta propria di questo profilo
    // zona dell'intervallo
    const l = Math.max(0, XA)
    const r = Math.min(m.width, XB)
    if (r > l) {
      g.fillStyle = col + (sel ? '0.09)' : '0.05)')
      g.fillRect(l, 0, r - l, m.height)
      g.strokeStyle = col + (sel ? '0.8)' : '0.4)')
      g.setLineDash(sel ? [] : [2, 3])
      g.strokeRect(l + 0.5, 0.5, r - l - 1, m.height - 1)
      g.setLineDash([])
    }
    const pr = profile(d.candles, d.fp, inside[0].ts, inside[inside.length - 1].ts, step, d.barMs)
    const x0 = xOf(idx)
    const rank = pinRank.get(idx)
    const lvns = lowVolumeNodes(pr, step, P().lvnPct)
    const inLvn = (p: number) => lvns.some((n) => p >= n.lo - step / 2 && p < n.hi - step / 2)
    // fascia leggera su tutta l'altezza del nodo, così si vede anche dove non ci sono barre
    for (const n of lvns) {
      const y0 = m.y(n.hi)
      const y1 = m.y(n.lo)
      if (y0 == null || y1 == null) continue
      g.fillStyle = lc + '0.14)'
      g.fillRect(x0, y0, w, Math.max(1, y1 - y0))
    }
    for (const lv of pr.levels) {
      const y0 = m.y(lv.p + step)
      const y1 = m.y(lv.p)
      if (y0 == null || y1 == null) continue
      const ww = (lv.v / (pr.max || 1)) * w
      const inVA = pr.val != null && pr.vah != null && lv.p >= pr.val && lv.p < pr.vah
      g.fillStyle = lv.p === pr.poc ? pcol('anPocColor') + '0.8)' : inLvn(lv.p) ? lc + '0.85)' : col + (inVA ? '0.4)' : '0.2)')
      g.fillRect(x0, y0, ww, Math.max(1, y1 - y0 - 0.5))
      if (rank != null && pinned.length > 1) {
        if (lv.p === pr.poc) pinPocs.add(lv.p)
        const list = pinWidths.get(lv.p) ?? []
        list.push(ww)
        pinWidths.set(lv.p, list)
      }
    }
    const hvns = highVolumeNodesOutsideVA(pr, step, P().hvnPct)
    // barra del picco nel colore dell'HVN
    for (const h of hvns) {
      const lv = pr.levels.find((x) => h.p >= x.p && h.p < x.p + step)
      const y0 = m.y(lv ? lv.p + step : h.p + step / 2)
      const y1 = m.y(lv ? lv.p : h.p - step / 2)
      if (lv && y0 != null && y1 != null) {
        g.fillStyle = hc + '0.9)'
        g.fillRect(x0, y0, (lv.v / (pr.max || 1)) * w, Math.max(1, y1 - y0 - 0.5))
      }
    }
    later.push(() => {
    // linee dei nodi: con un solo profilo fino al bordo destro, con più profili fino alla fine del suo intervallo
    const lineEnd = many ? Math.min(m.width, Math.max(XB, x0 + w)) : m.width
    const nodeLine = (p: number, col: string, name: string) => {
      const y = m.y(p)
      if (y == null || y < 0 || y > m.height) return
      const yy = Math.round(y) + 0.5
      g.strokeStyle = col + '0.9)'
      g.lineWidth = 1
      g.beginPath()
      g.moveTo(x0, yy)
      g.lineTo(lineEnd, yy)
      g.stroke()
      label(g, `${name} ${px(p, tick)}`, lineEnd - 4, yy - 4, col + '0.95)', 'right')
    }
    for (const n of lvns) nodeLine(n.p, lc, 'LVN')
    for (const h of hvns) nodeLine(h.p, hc, 'HVN')
    // value area dell'intervallo (stessa % del volume profile): VAH e VAL tratteggiate col prezzo
    const vaCol = col
    for (const [p, name] of [[pr.vah, 'VAH'], [pr.val, 'VAL']] as const) {
      if (p == null) continue
      const y = m.y(p)
      if (y == null || y < 0 || y > m.height) continue
      const yy = Math.round(y) + 0.5
      g.strokeStyle = vaCol + '0.75)'
      g.lineWidth = 1
      g.setLineDash([4, 3])
      g.beginPath()
      g.moveTo(x0, yy)
      g.lineTo(lineEnd, yy)
      g.stroke()
      g.setLineDash([])
      label(g, `${name} ${px(p, tick)}`, lineEnd - 4, name === 'VAH' ? yy - 4 : yy + 12, vaCol + '0.95)', 'right')
    }
    // date in basso; i profili fissi sovrapposti le impilano una sopra l'altra
    label(g, `${many ? '' : 'profilo ancorato '}${ddhhmm(lo)} – ${ddhhmm(end)}`, x0 + 4, m.height - 6 - (rank ?? 0) * 13, col + '0.9)', 'left')
    // riquadro cliccabile: le barre del profilo, dal prezzo più alto al più basso
    if (pr.levels.length) {
      let pHi = -Infinity
      let pLo = Infinity
      for (const lv of pr.levels) {
        pHi = Math.max(pHi, lv.p + step)
        pLo = Math.min(pLo, lv.p)
      }
      const yA = m.y(pHi)
      const yB = m.y(pLo)
      if (yA != null && yB != null) {
        const box = { idx, x0, x1: x0 + w, y0: Math.min(yA, yB), y1: Math.max(yA, yB), zx0: r > l ? l : x0, zx1: Math.max(r, x0 + w) }
        boxes.push(box)
        if (sel) {
          g.strokeStyle = col + '0.9)'
          g.lineWidth = 1
          g.strokeRect(Math.round(box.x0) + 0.5, Math.round(box.y0) - 2.5, Math.round(w) - 1, Math.round(box.y1 - box.y0) + 5)
        }
      }
    }
    })
  })
  // parte in comune dei profili sovrapposti sul bordo: a ogni prezzo, la lunghezza coperta da almeno due profili
  if (pinWidths.size) {
    const oc = /^#[0-9a-f]{6}$/i.test(String(P().anOverlapColor)) ? pcol('anOverlapColor') : 'rgba(244,239,226,'
    g.fillStyle = oc + '0.55)'
    for (const [p, list] of pinWidths) {
      if (list.length < 2 || pinPocs.has(p)) continue
      const second = [...list].sort((a, b) => b - a)[1]
      const y0 = m.y(p + step)
      const y1 = m.y(p)
      if (y0 == null || y1 == null || second < 0.5) continue
      g.fillRect(0, y0, second, Math.max(1, y1 - y0 - 0.5))
    }
  }
  for (const f of later) f()
  return boxes
}

/** Un'operazione del conto (paper o reale) da segnare sul grafico. Senza chiusura: posizione ancora aperta. */
export interface TradeMark {
  inst: string
  side: 'long' | 'short'
  openTs: number
  entry: number
  closeTs: number | null
  exit: number | null
  pnl: number | null
  reason: string | null
}

/** Badge piccolo con punta verso il prezzo: sotto il punto (below) o sopra. */
function badge(g: CanvasRenderingContext2D, x: number, y: number, below: boolean, parts: { text: string; color: string }[], fill: string, stroke: string | null, dot: string) {
  g.font = '600 10px Archivo'
  g.textBaseline = 'middle'
  g.textAlign = 'left'
  const padX = 5
  const h = 16
  const gap = 8
  const widths = parts.map((p) => g.measureText(p.text).width)
  const total = widths.reduce((a, b) => a + b, 0) + padX * 2
  const bx = Math.round(x - total / 2)
  const by = Math.round(below ? y + gap : y - gap - h)
  g.fillStyle = fill
  g.beginPath()
  if (below) {
    g.moveTo(x, y + 2)
    g.lineTo(x - 4, by + 0.5)
    g.lineTo(x + 4, by + 0.5)
  } else {
    g.moveTo(x, y - 2)
    g.lineTo(x - 4, by + h - 0.5)
    g.lineTo(x + 4, by + h - 0.5)
  }
  g.closePath()
  g.fill()
  g.beginPath()
  if (g.roundRect) g.roundRect(bx, by, total, h, 3)
  else g.rect(bx, by, total, h)
  g.fill()
  if (stroke) {
    g.strokeStyle = stroke
    g.lineWidth = 1
    g.stroke()
  }
  let tx = bx + padX
  parts.forEach((p, i) => {
    g.fillStyle = p.color
    g.fillText(p.text, tx, by + h / 2 + 0.5)
    tx += widths[i]
  })
  g.beginPath()
  g.arc(x, y, 2.5, 0, Math.PI * 2)
  g.fillStyle = dot
  g.fill()
  g.strokeStyle = '#11100e'
  g.lineWidth = 1
  g.stroke()
}

/**
 * Trade presi sul conto: badge "Entry" (verde long, rosso short) al prezzo e all'ora d'ingresso,
 * badge "Exit" con il motivo dell'uscita e il risultato (verde se positivo, rosso se negativo).
 */
export function drawTradeMarks(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, trades: TradeMark[], reasonOf: (t: TradeMark) => string) {
  const mine = trades.filter((t) => t.inst === d.inst)
  if (!mine.length) return
  const on = (x: number | null) => x != null && x > -60 && x < m.width + 60
  const seen = new Set<string>()
  g.save()
  // collegamento ingresso → uscita
  for (const t of mine) {
    if (t.closeTs == null || t.exit == null) continue
    const xe = m.xt(t.openTs)
    const ye = m.y(t.entry)
    const xx = m.xt(t.closeTs)
    const yx = m.y(t.exit)
    if (xe == null || ye == null || xx == null || yx == null || (xe > m.width && xx > m.width) || (xe < 0 && xx < 0)) continue
    g.strokeStyle = ((t.pnl ?? 0) >= 0 ? C.long : C.short) + '0.55)'
    g.lineWidth = 1
    g.setLineDash([3, 3])
    g.beginPath()
    g.moveTo(xe, ye)
    g.lineTo(xx, yx)
    g.stroke()
    g.setLineDash([])
  }
  for (const t of mine) {
    const long = t.side === 'long'
    const key = `${t.openTs}|${t.side}|${t.entry}`
    const xe = m.xt(t.openTs)
    const ye = m.y(t.entry)
    if (!seen.has(key) && on(xe) && ye != null) {
      seen.add(key) // chiusure parziali: un solo "Entry" per posizione
      const col = long ? '#5cc98a' : '#f05d46'
      badge(g, xe!, ye, long, [{ text: 'Entry', color: '#11100e' }], col, null, col)
    }
    if (t.closeTs == null || t.exit == null) continue
    const xx = m.xt(t.closeTs)
    const yx = m.y(t.exit)
    if (!on(xx) || yx == null) continue
    const pnl = t.pnl ?? 0
    const pc = pnl >= 0 ? '#5cc98a' : '#f05d46'
    badge(g, xx!, yx, !long, [
      { text: 'Exit', color: '#ede4d1' },
      { text: ` · ${reasonOf(t)} · `, color: 'rgba(237,228,209,0.65)' },
      { text: signedNum(pnl), color: pc },
    ], 'rgba(22,20,17,0.94)', pc, pc)
  }
  g.restore()
}

function signedNum(v: number) {
  const s = Math.abs(v).toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  return (v > 0 ? '+' : v < 0 ? '−' : '') + s
}

export function drawSessionLines(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  // l'initial balance si ricava solo da candele non più lunghe del suo periodo (prima ora di default)
  if (d.barMs > 3_600_000 || d.barMs > P().ibMin * 60_000) return
  const { session } = sessionCandles(d)
  const st = sessionStats(d.candles, session, d.barMs)
  if (!st) return
  const xs = m.x(session) ?? 0
  const xe = m.xt(session + P().ibMin * 60_000)
  const sc = pcol('ssColor')
  for (const [p, name] of [[st.ibHigh, 'IB alto'], [st.ibLow, 'IB basso']] as const) {
    const y = m.y(p)
    if (y == null) continue
    g.strokeStyle = sc + '0.5)'
    g.setLineDash(dashOf(P().ssStyle))
    g.beginPath()
    g.moveTo(Math.max(0, xs), y + 0.5)
    g.lineTo(m.width, y + 0.5)
    g.stroke()
    g.setLineDash([])
    label(g, name, Math.max(4, xs + 2), y - 3, sc + '0.85)', 'left')
  }
  if (P().ssIbEnd && xe != null && xe > 0 && xe < m.width) {
    g.strokeStyle = sc + '0.25)'
    g.beginPath()
    g.moveTo(xe, 0)
    g.lineTo(xe, m.height)
    g.stroke()
  }
  // separatore di sessione (00:00 UTC)
  if (P().ssSep && xs > 0 && xs < m.width) {
    g.strokeStyle = C.bone + '0.18)'
    g.setLineDash([1, 3])
    g.beginPath()
    g.moveTo(xs - m.spacing / 2, 0)
    g.lineTo(xs - m.spacing / 2, m.height)
    g.stroke()
    g.setLineDash([])
  }
}

/** Sotto questa larghezza di candela i big trade si uniscono in un solo cerchio per candela. */
export const BIG_GROUP_SPACING = 48

/** Importo in forma corta per stare dentro una bolla: 22,5M · 3,4M · 850k · 7,5k (senza spazio, una cifra decimale). */
export function bubbleAmount(usd: number): string {
  const f = (v: number, unit: string) => (v >= 99.95 ? String(Math.round(v)) : v.toFixed(1).replace('.', ',').replace(/,0$/, '')) + unit
  if (usd >= 999_500_000) return f(usd / 1e9, 'Mld')
  if (usd >= 999_500) return f(usd / 1e6, 'M')
  if (usd >= 1000) return f(usd / 1e3, 'k')
  return String(Math.round(usd))
}
const BUBBLE_FONT_MAX = 9.5
const BUBBLE_FONT_MIN = 7.5

export function drawBigTrades(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, threshold: number) {
  // storico registrato fino al primo trade arrivato in diretta, poi quelli in diretta
  const liveFrom = d.big.length ? d.big[0].ts : Infinity
  const all = d.bigHist.length ? [...d.bigHist.filter((t) => t.ts < liveFrom), ...d.big] : d.big
  // filtri scelti con "Modifica" sull'indicatore: soglia × moltiplicatore, valore minimo fisso, lati mostrati
  const prm = P()
  threshold = Math.max(threshold * Math.max(1, prm.bigMult || 1), prm.bigMinUsd || 0)
  const visible = all.filter((t) => t.usd >= threshold && t.ts >= m.from - d.barMs && t.ts <= m.to + d.barMs
    && (t.side > 0 ? prm.bigBuys !== 0 : prm.bigSells !== 0))
  if (!visible.length) return

  // Raggruppa per candela e, da vicino, per fasce di prezzo di pochi pixel: le esecuzioni vicine diventano un solo
  // cerchio (grande quanto il totale, anello diviso tra acquisti e vendite) invece di una nuvola di cerchi sovrapposti.
  const zoomed = m.spacing >= BIG_GROUP_SPACING
  const BAND = 16 // px
  const groups = new Map<string, { k: number; buy: number; sell: number; pv: number; usd: number; tv: number }>()
  for (const t of visible) {
    const k = barStartOf(t.ts, d.barMs)
    const y = m.y(t.px)
    if (y == null) continue
    const key = zoomed ? `${k}:${Math.round(y / BAND)}` : String(k)
    const gr = groups.get(key) ?? { k, buy: 0, sell: 0, pv: 0, usd: 0, tv: 0 }
    if (t.side > 0) gr.buy += t.usd
    else gr.sell += t.usd
    gr.pv += t.px * t.usd
    gr.tv += t.ts * t.usd
    gr.usd += t.usd
    groups.set(key, gr)
  }
  const list = [...groups.values()].sort((a, b) => b.usd - a.usd)
  // etichetta solo sui gruppi più grandi in vista
  const labelMin = list[Math.min(list.length, 6) - 1].usd
  const maxUsd = list[0].usd
  const hex = (v: string, def: string) => rgbaPrefix(/^#[0-9a-f]{6}$/i.test(v) ? v : def)
  const cBuy = hex(prm.bigBuyColor, '#5cc98a')
  const cSell = hex(prm.bigSellColor, '#f05d46')
  const style = prm.bigStyle ?? 0 // 0 anello, 1 contorno, 2 piena, 3 torta
  const fillA = Math.max(0, Math.min(100, prm.bigFill ?? 16)) / 100
  const size = Math.max(6, prm.bigSize || 16)
  const rMax = zoomed ? size : Math.max(5, Math.min(size, 3 + m.spacing * 0.9))
  g.textAlign = 'center'
  g.textBaseline = 'middle'
  const labels = prm.bigLabels !== 0
  // dal più grande al più piccolo: i piccoli restano visibili sopra
  const drawn: { x: number; y: number; r: number; usd: number; txt: string; font: number }[] = []
  for (const gr of list) {
    const x = zoomed ? m.xt(gr.tv / gr.usd) : m.x(gr.k)
    const y = m.y(gr.pv / gr.usd)
    if (x == null || y == null) continue
    // area proporzionale all'importo, rispetto alla bolla più grande in vista (prima tutte quelle oltre ~20× la
    // soglia toccavano il raggio massimo: 1M e 4M sembravano uguali)
    let r = Math.max(3.5, rMax * Math.sqrt(gr.usd / maxUsd))
    const strong = gr.usd >= labelMin
    // l'importo sta dentro la bolla: il carattere si stringe fino a un minimo, poi è la bolla ad allargarsi quel tanto
    let txt = ''
    let font = BUBBLE_FONT_MAX
    if (strong && labels) {
      txt = bubbleAmount(gr.usd)
      g.font = `600 ${BUBBLE_FONT_MAX}px Archivo`
      const w = g.measureText(txt).width
      font = Math.max(BUBBLE_FONT_MIN, Math.min(BUBBLE_FONT_MAX, (BUBBLE_FONT_MAX * (2 * r - 5)) / w))
      r = Math.max(r, (w * font) / BUBBLE_FONT_MAX / 2 + 2.5)
    }
    const buyShare = gr.buy / gr.usd
    const dom = buyShare >= 0.5 ? cBuy : cSell
    const start = -Math.PI / 2
    const split = start + buyShare * Math.PI * 2
    // interno: tenue (anello), assente (contorno), pieno (piena) o a fette (torta)
    const fa = style === 1 ? 0 : style === 0 ? fillA * (strong ? 1 : 0.5) : Math.min(1, fillA * (strong ? 3 : 2))
    if (fa > 0) {
      if (style === 3) {
        for (const [c, a0, a1, v] of [[cBuy, start, split, gr.buy], [cSell, split, start + Math.PI * 2, gr.sell]] as const) {
          if (v <= 0) continue
          g.fillStyle = c + fa + ')'
          g.beginPath()
          g.moveTo(x, y)
          g.arc(x, y, r, a0, a1)
          g.closePath()
          g.fill()
        }
      } else {
        g.fillStyle = dom + fa + ')'
        g.beginPath()
        g.arc(x, y, r, 0, Math.PI * 2)
        g.fill()
      }
    }
    const lw = prm.bigLine || 1.8
    g.lineWidth = r >= 10 ? lw : Math.max(0.5, lw * 0.67)
    const a = strong ? '0.9)' : '0.55)'
    if (style === 2) {
      g.strokeStyle = dom + a
      g.beginPath()
      g.arc(x, y, r, 0, Math.PI * 2)
      g.stroke()
    } else {
      if (gr.buy > 0) {
        g.strokeStyle = cBuy + a
        g.beginPath()
        g.arc(x, y, r, start, split)
        g.stroke()
      }
      if (gr.sell > 0) {
        g.strokeStyle = cSell + a
        g.beginPath()
        g.arc(x, y, r, split, start + Math.PI * 2)
        g.stroke()
      }
    }
    drawn.push({ x, y, r, usd: gr.usd, txt, font })
  }
  // importi al centro delle bolle, sopra tutti i cerchi, senza sovrapporsi tra loro (vince la bolla più grande);
  // il bordo scuro li tiene leggibili anche sopra una candela
  const boxes: { x0: number; x1: number; y0: number; y1: number }[] = []
  g.lineJoin = 'round'
  for (const c of drawn) {
    if (!c.txt) continue
    g.font = `600 ${c.font}px Archivo`
    const w = g.measureText(c.txt).width
    const bx = { x0: c.x - w / 2 - 1, x1: c.x + w / 2 + 1, y0: c.y - 6, y1: c.y + 6 }
    if (boxes.some((b) => bx.x0 < b.x1 && bx.x1 > b.x0 && bx.y0 < b.y1 && bx.y1 > b.y0)) continue
    boxes.push(bx)
    g.lineWidth = 2.5
    g.strokeStyle = 'rgba(17,16,14,0.8)'
    g.strokeText(c.txt, c.x, c.y + 0.5)
    g.fillStyle = C.bone + '0.95)'
    g.fillText(c.txt, c.x, c.y + 0.5)
  }
  g.lineJoin = 'miter'
  g.lineWidth = 1
}

export function drawIcebergs(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  for (const e of d.icebergs.events) {
    if (e.ts < m.from - d.barMs) continue
    const x = m.xt(e.ts)
    const y = m.y(e.px)
    if (x == null || y == null) continue
    const ic = pcol('iceColor')
    const z = P().iceSize || 6
    g.strokeStyle = ic + '0.95)'
    g.lineWidth = 1.4
    g.beginPath()
    g.moveTo(x, y - z)
    g.lineTo(x + z, y)
    g.lineTo(x, y + z)
    g.lineTo(x - z, y)
    g.closePath()
    g.stroke()
    if (P().iceLabels) label(g, 'iceberg?', x + z + 2, y + 3, ic + '0.85)', 'left')
  }
  g.lineWidth = 1
}

export function drawDivergencesAndEffort(g: CanvasRenderingContext2D, d: ChartData, m: Mapper, L: Layers) {
  if (L.divergences) {
    const ds = deltaSeries(d.candles, d.fp, d.barMs)
    const dp = P()
    for (const dv of divergences(d.candles, ds)) {
      if (dv.kind === 'ribassista' ? !dp.divBear : !dp.divBull) continue
      const xa = m.x(dv.a.ts)
      const xb = m.x(dv.b.ts)
      const ya = m.y(dv.a.p)
      const yb = m.y(dv.b.p)
      if (xa == null || xb == null || ya == null || yb == null) continue
      const off = dv.kind === 'ribassista' ? -8 : 8
      const col = dv.kind === 'ribassista' ? pcol('divBearColor') : pcol('divBullColor')
      g.strokeStyle = col + '0.85)'
      g.setLineDash(dashOf(dp.divStyle))
      g.lineWidth = dp.divWidth || 1.3
      g.beginPath()
      g.moveTo(xa, ya + off)
      g.lineTo(xb, yb + off)
      g.stroke()
      g.setLineDash([])
      g.lineWidth = 1
      if (dp.divLabels) label(g, `div. ${dv.kind}`, xb + 4, yb + off + (off < 0 ? -2 : 10), col + '0.9)', 'left')
    }
  }
  if (L.effort) {
    for (const ts of effort(d.candles)) {
      if (ts < m.from || ts > m.to) continue
      const c = d.candles.find((x) => x.ts === ts)
      const x = m.x(ts)
      const y = c ? m.y(c.h) : null
      if (x == null || y == null) continue
      const er = P().effortSize || 3.5
      g.strokeStyle = pcol('effortColor') + '0.95)'
      g.lineWidth = 1.4
      g.beginPath()
      g.arc(x, y - 6 - er, er, 0, Math.PI * 2)
      g.stroke()
      g.lineWidth = 1
    }
  }
}

/** Liquidazioni forzate: quadrati (una posizione chiusa a forza). Rosso = long liquidati, verde = short liquidati. */
export function drawLiquidations(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  const lp = P()
  const vis = d.liqs.filter((l) => l[0] >= m.from - d.barMs && l[0] <= m.to + d.barMs && l[1] * l[2] >= (lp.liqMinUsd || 0)
    && (l[3] === 'long' ? lp.liqLongs !== 0 : lp.liqShorts !== 0))
  if (!vis.length) return
  const cL = pcol('liqLongColor') // long liquidati
  const cSh = pcol('liqShortColor') // short liquidati
  const sBig = Math.max(6, lp.liqSize || 20)
  const fillA = Math.max(0, Math.min(100, lp.liqFill ?? 20)) / 100
  g.font = '650 9.5px Archivo'
  g.textAlign = 'center'
  g.textBaseline = 'middle'
  const square = (x: number, y: number, s: number, longs: number, shorts: number, total: number, label: boolean) => {
    const col = longs >= shorts ? cL : cSh
    g.fillStyle = col + fillA + ')'
    g.fillRect(x - s, y - s, s * 2, s * 2)
    g.lineWidth = 1.6
    g.strokeStyle = col + '0.95)'
    g.strokeRect(x - s, y - s, s * 2, s * 2)
    // tacca: quota della parte minoritaria
    if (longs > 0 && shorts > 0) {
      const minor = longs >= shorts ? cSh : cL
      const frac = Math.min(longs, shorts) / (longs + shorts)
      g.fillStyle = minor + '0.95)'
      g.fillRect(x - s, y + s - 3, s * 2 * frac, 3)
    }
    g.lineWidth = 1
    if (label && lp.liqLabels) {
      g.fillStyle = C.bone + '0.95)'
      g.fillText(compact(total), x, y)
    }
  }
  if (m.spacing >= BIG_GROUP_SPACING) {
    // lato del quadrato in proporzione all'importo (area), rispetto alla liquidazione più grande in vista
    const maxV = Math.max(...vis.map((l) => l[1] * l[2]))
    for (const [ts, px, sz, side] of vis) {
      const x = m.xt(ts)
      const y = m.y(px)
      if (x == null || y == null) continue
      const v = px * sz
      const s = Math.max(3, sBig * Math.sqrt(v / maxV))
      square(x, y, s, side === 'long' ? v : 0, side === 'short' ? v : 0, v, s >= 11)
    }
    return
  }
  // zoom indietro: un quadrato per candela
  const groups = new Map<number, { l: number; s: number; pv: number; v: number }>()
  for (const [ts, px, sz, side] of vis) {
    const k = barStartOf(ts, d.barMs)
    const gr = groups.get(k) ?? { l: 0, s: 0, pv: 0, v: 0 }
    const v = px * sz
    if (side === 'long') gr.l += v
    else gr.s += v
    gr.pv += px * v
    gr.v += v
    groups.set(k, gr)
  }
  const sMax = Math.max(4, Math.min(sBig, 3 + m.spacing * 1.2))
  const maxG = Math.max(...[...groups.values()].map((x) => x.v))
  for (const [k, gr] of groups) {
    const x = m.x(k)
    const y = m.y(gr.pv / gr.v)
    if (x == null || y == null) continue
    const s = Math.max(3, sMax * Math.sqrt(gr.v / maxG))
    square(x, y, s, gr.l, gr.s, gr.v, s >= 11)
  }
}

/** Bande del VWAP a ±1 e ±2 deviazioni standard. */
export function drawVwapBands(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  if (d.barMs >= DAY_MS) return // VWAP di sessione giornaliera: con candele da 1D o 1W non ha senso, come la linea
  const bands = vwapBands(d.candles)
  const pts = (k: number) => {
    const out: [number, number][] = []
    for (let i = 0; i < d.candles.length; i++) {
      const c = d.candles[i]
      if (c.ts < m.from - d.barMs * 2 || c.ts > m.to + d.barMs) continue
      // la sessione nuova riparte: interrompe la linea
      const x = m.x(c.ts)
      const y = m.y(bands[i].vwap + k * bands[i].sd)
      if (x == null || y == null) continue
      if (i > 0 && sessionOf(c.ts) !== sessionOf(d.candles[i - 1].ts)) out.push([NaN, NaN])
      out.push([x, y])
    }
    return out
  }
  const vc = pcol('vbColor')
  const line = (p: [number, number][], alpha: number, dash: number[]) => {
    g.strokeStyle = vc + alpha + ')'
    g.setLineDash(dash)
    g.lineWidth = P().vbWidth || 1.2
    g.beginPath()
    let pen = false
    for (const [x, y] of p) {
      if (isNaN(x)) {
        pen = false
        continue
      }
      if (pen) g.lineTo(x, y)
      else g.moveTo(x, y)
      pen = true
    }
    g.stroke()
    g.setLineDash([])
  }
  const k1 = P().bandK1
  const k2 = P().bandK2
  const up1 = pts(k1)
  const dn1 = pts(-k1)
  // area tra ±1: il prezzo "normale" della sessione
  g.fillStyle = vc + (P().vbFill / 100) + ')'
  let seg: [number, number][] = []
  const flush = (i: number) => {
    if (seg.length > 1) {
      g.beginPath()
      seg.forEach(([x, y], j) => (j ? g.lineTo(x, y) : g.moveTo(x, y)))
      for (let j = i - 1; j >= i - seg.length; j--) if (!isNaN(dn1[j]?.[0])) g.lineTo(dn1[j][0], dn1[j][1])
      g.closePath()
      g.fill()
    }
    seg = []
  }
  up1.forEach((p, i) => (isNaN(p[0]) ? flush(i) : seg.push(p)))
  flush(up1.length)
  line(up1, 0.55, [4, 3])
  line(dn1, 0.55, [4, 3])
  // seconda e terza banda: si accendono ognuna per conto suo
  // la terza banda è tratteggiata e più marcata: punteggiata come la seconda non si distingueva
  const extra: [number, number, number[]][] = []
  if (P().vbOuter) extra.push([k2, 0.4, [1, 3]])
  if (P().vbThird) extra.push([P().bandK3, 0.75, [6, 4]])
  for (const [k, alpha, dash] of extra) {
    line(pts(k), alpha, dash)
    line(pts(-k), alpha, dash)
  }
  const last = d.candles.length - 1
  if (last >= 0) {
    for (const k of [k1, ...extra.map((x) => x[0])].flatMap((v) => [v, -v])) {
      const y = m.y(bands[last].vwap + k * bands[last].sd)
      if (y != null) label(g, `${k > 0 ? '+' : '−'}${String(Math.abs(k)).replace('.', ',')}σ`, m.width - 6, y - 3, vc + '0.85)', 'right')
    }
  }
}

/** Livelli della sessione precedente come linee orizzontali sulla sessione in corso. */
export function drawPrevDay(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  const tick = d.instrument?.tickSz ?? 0.0001
  const pxPerPrice = m.height / Math.max(1e-12, m.pMax - m.pMin)
  const pd = prevDayLevels(d.candles, d.fp, d.barMs, niceStep(5 / pxPerPrice, tick))
  if (!pd) return
  const xs = Math.max(0, m.x(pd.session + DAY_MS) ?? 0)
  const pp = P()
  const base = pcol('pdColor')
  const items: [number | null, string, string, number[], number][] = [
    [pd.high, 'Max ieri', base, [6, 3], pp.pdHL],
    [pd.low, 'Min ieri', base, [6, 3], pp.pdHL],
    [pd.vwap, 'VWAP ieri', pcol('pdVwapColor'), [2, 3], pp.pdVwap],
    [pd.poc, 'POC ieri', pcol('pdPocColor'), [2, 3], pp.pdPoc],
    [pd.vah, 'VAH ieri', base, [1, 4], pp.pdVa],
    [pd.val, 'VAL ieri', base, [1, 4], pp.pdVa],
  ]
  for (const [p, name, col, dash, on] of items) {
    if (p == null || !on) continue
    const y = m.y(p)
    if (y == null || y < -2 || y > m.height + 2) continue
    g.strokeStyle = col + (name.startsWith('VA') ? '0.35)' : '0.6)')
    g.setLineDash(dash)
    g.lineWidth = 1
    g.beginPath()
    g.moveTo(xs, y + 0.5)
    g.lineTo(m.width, y + 0.5)
    g.stroke()
    g.setLineDash([])
    label(g, name, xs + 4, y - 3, col + '0.85)', 'left')
  }
}

export const CTX4H_TEXT = { '1': 'rialzo', '-1': 'ribasso', '0': 'misto' } as const

/** Contesto 4h: fascia sul bordo basso del grafico. In ogni istante il colore è lo stato dell'ultima candela 4h già
 * chiusa: verde = sopra l'EMA200 e AlphaTrend al rialzo, rosso = sotto e al ribasso, grigio = i due non concordano. */
export function drawContext4h(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  const segs = d.ctx4h
  const cs = d.candles
  if (!segs.length || !cs.length) return
  const h = 5
  const y = m.height - h
  const start = cs[0].ts
  const end = cs[cs.length - 1].ts + d.barMs // fino alla fine della candela in corso, non oltre
  const col = (st: number) => (st > 0 ? C.long : st < 0 ? C.short : C.bone)
  for (let i = 0; i < segs.length; i++) {
    const [from, st] = segs[i]
    const to = Math.min(i + 1 < segs.length ? segs[i + 1][0] : end, end)
    if (st == null || to <= Math.max(start, m.from - d.barMs) || from >= m.to + d.barMs) continue
    const x0 = Math.max(0, m.xt(Math.max(from, start)) ?? 0)
    const x1 = Math.min(m.width, m.xt(to) ?? m.width)
    if (x1 <= x0) continue
    g.fillStyle = '#0b0a09' // fondo pieno: le barre del volume sotto non devono cambiare il colore della fascia
    g.fillRect(x0, y - 1, x1 - x0, h + 1)
    g.fillStyle = col(st) + (st === 0 ? '0.42)' : '0.9)')
    g.fillRect(x0, y, x1 - x0, h)
  }
  const cur = segs[segs.length - 1][1]
  label(g, cur == null ? '4h: storico insufficiente' : `4h ${CTX4H_TEXT[String(cur) as keyof typeof CTX4H_TEXT]}`, 6, y - 5,
    cur == null ? C.bone + '0.45)' : col(cur) + (cur === 0 ? '0.6)' : '0.95)'), 'left')
}

/** EMA alla TradingView sulla chiusura: media semplice delle prime n candele, poi esponenziale. */
function emaClose(cs: { c: number }[], n: number): number[] {
  const out: number[] = new Array(cs.length).fill(NaN)
  if (cs.length < n) return out
  let v = 0
  for (let i = 0; i < n; i++) v += cs[i].c
  v /= n
  out[n - 1] = v
  const a = 2 / (n + 1)
  for (let i = n; i < cs.length; i++) out[i] = v = a * cs[i].c + (1 - a) * v
  return out
}

/** EMA cloud: area fra due EMA, verde quando la corta sta sopra la lunga, rossa quando sta sotto. Due nuvole: veloce
 * (5/12, i ritracciamenti) e lenta (34/50, la tendenza). Si disegna prima la lenta, così la veloce resta leggibile. */
let ecCache: { key: string; e: number[][] } | null = null
export function drawEmaCloud(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  const p = P()
  const cs = d.candles
  if (cs.length < 3) return
  const last = cs[cs.length - 1]
  const lens = [p.ecSlow1, p.ecSlow2, p.ecFast1, p.ecFast2].map((n) => Math.max(2, Math.round(n)))
  const key = `${d.inst}|${d.barMs}|${cs.length}|${cs[0].ts}|${last.c}|${lens.join(',')}`
  if (!ecCache || ecCache.key !== key) ecCache = { key, e: lens.map((n) => emaClose(cs, n)) }
  const e = ecCache.e
  const vis: number[] = []
  for (let i = 0; i < cs.length; i++) if (cs[i].ts >= m.from - d.barMs * 2 && cs[i].ts <= m.to + d.barMs) vis.push(i)
  if (vis.length < 2) return
  const up = pcol('ecUpColor')
  const dn = pcol('ecDnColor')
  const cloud = (a: number[], b: number[], fill: number) => {
    for (let k = 1; k < vis.length; k++) {
      const i = vis[k]
      const j = vis[k - 1]
      if (isNaN(a[j]) || isNaN(b[j]) || isNaN(a[i]) || isNaN(b[i])) continue
      const x0 = m.x(cs[j].ts)
      const x1 = m.x(cs[i].ts)
      const ya0 = m.y(a[j])
      const ya1 = m.y(a[i])
      const yb0 = m.y(b[j])
      const yb1 = m.y(b[i])
      if (x0 == null || x1 == null || ya0 == null || ya1 == null || yb0 == null || yb1 == null) continue
      const d0 = a[j] - b[j]
      const d1 = a[i] - b[i]
      const paint = (xa: number, xb: number, y1a: number, y1b: number, y2a: number, y2b: number, isUp: boolean) => {
        g.fillStyle = (isUp ? up : dn) + fill + ')'
        g.beginPath()
        g.moveTo(xa, y1a)
        g.lineTo(xb, y1b)
        g.lineTo(xb, y2b)
        g.lineTo(xa, y2a)
        g.closePath()
        g.fill()
      }
      if (d0 * d1 < 0) {
        // le due EMA si incrociano fra le candele: il colore cambia nel punto d'incrocio
        const t = d0 / (d0 - d1)
        const xc = x0 + (x1 - x0) * t
        const yc = ya0 + (ya1 - ya0) * t
        paint(x0, xc, ya0, yc, yb0, yc, d0 > 0)
        paint(xc, x1, yc, ya1, yc, yb1, d1 > 0)
      } else paint(x0, x1, ya0, ya1, yb0, yb1, (d1 || d0) > 0)
    }
    if (!p.ecLines) return
    for (const s of [a, b]) {
      g.beginPath()
      let pen = false
      for (const i of vis) {
        const x = m.x(cs[i].ts)
        const y = isNaN(s[i]) ? null : m.y(s[i])
        if (x == null || y == null) {
          pen = false
          continue
        }
        if (pen) g.lineTo(x, y)
        else g.moveTo(x, y)
        pen = true
      }
      g.strokeStyle = (a[vis[vis.length - 1]] >= b[vis[vis.length - 1]] ? up : dn) + '0.55)'
      g.lineWidth = 1
      g.stroke()
    }
  }
  if (p.ecShowSlow) cloud(e[0], e[1], p.ecSlowFill / 100)
  if (p.ecShowFast) cloud(e[2], e[3], p.ecFastFill / 100)
}

/** Medie di massimi e minimi per ogni candela del grafico, sul timeframe `tf` (minuti, 0 = grafico, HL_SESSION) con n periodi.
 * `slot` = una delle linee del canale, ognuna con la sua copia già calcolata. `back` = candele in più a sinistra. */
const hlCache = new Map<string, { key: string; r: HlLines; bars: HlBar[] }>()
function hlLines(slot: string, d: ChartData, m: Mapper, tf: number, len: number, back: number): HlLines | null {
  const cs = d.candles
  const B = d.barMs
  const n = Math.max(1, Math.round(len))
  const session = tf === HL_SESSION
  if (session && B >= DAY_MS) return null // come il VWAP: una candela da 1D o 1W contiene già tutta la sessione
  const T = tf > 0 ? tf * 60_000 : B
  const chartBars = fromChart(B, T)
  // candele chiuse di un altro timeframe che il grafico non ha: si chiedono e intanto si disegna quello che c'è
  let bars: HlBar[] = []
  if (!session && T !== B) {
    const f0 = firstFull(cs, T)
    bars = chartBars ? tfBars(d, T, f0 - (n - 1) * T, f0) : tfBars(d, T, Math.max(m.from - back * B, cs[0].ts) - n * T, null)
  }
  const last = cs[cs.length - 1]
  const key = [d.inst, B, cs.length, cs[0].ts, last.ts, last.h, last.l, n, tf, bars.length, bars[0]?.[0], bars[bars.length - 1]?.[0]].join('|')
  let c = hlCache.get(slot)
  if (!c || c.key !== key) {
    c = { key, bars, r: session ? hlSession(cs) : chartBars ? hlHigher(cs, T, n, bars) : hlClosed(cs, B, T, n, bars) }
    hlCache.set(slot, c)
  }
  return c.r
}

/** Candele più corte su cui si segue dal vivo quella del grafico, in minuti: grafico → durata. */
const HL_SUB: Record<number, number> = { 3: 1, 5: 1, 15: 3, 30: 5, 60: 5, 240: 15, 1440: 60, 10080: 240 }
type HlRun = { state: number[]; entries: HlEvent[]; exits: HlEvent[] }
let hlLiveCache: { key: string; r: HlRun } | null = null
/** Segnali appena il prezzo rompe, senza aspettare la chiusura. null se mancano le candele corte: vale la chiusura. */
function hlLiveRun(d: ChartData, m: Mapper, back: number, first: boolean, hasHi2: boolean, hasLo2: boolean): HlRun | null {
  const p = P()
  const cs = d.candles
  const B = d.barMs
  const S = (HL_SUB[B / 60_000] ?? 0) * 60_000
  if (!S) return null
  const subs = tfBars(d, S, Math.max(m.from - back * B, cs[0].ts), null)
  if (!subs.length || subs[0].length < 6) return null
  const last = cs[cs.length - 1]
  const key = [subs.length, subs[0][0], subs[subs.length - 1][0], cs.length, cs[0].ts, last.ts, first, p.hlSig, p.hlSigS, p.hlSigAfter, p.hlVolLen, p.hlVolMult, p.hlExitTouch, p.hlAgain, p.hlMargin, p.hlGrace, p.hlSlow, p.hlSl, p.hlSlAtr,
    ...['main', hasHi2 && 'hi2', hasLo2 && 'lo2'].map((k) => (k ? hlCache.get(k)?.key : ''))].join('#')
  if (hlLiveCache?.key === key) return hlLiveCache.r
  const mk = (slot: string, tf: number, len: number, dir: 1 | -1): HlLine => {
    if (tf === HL_SESSION) return lineSession(cs, dir)
    const T = tf > 0 ? tf * 60_000 : B
    const n = Math.max(1, Math.round(len))
    const bars = hlCache.get(slot)?.bars ?? []
    return fromChart(B, T) ? lineHigher(cs, T, n, bars, dir) : lineClosed(bars, T, n, dir)
  }
  const main = (dir: 1 | -1) => mk('main', p.hlTf, p.hlLen, dir)
  const hi2 = () => mk('hi2', p.hlHi2Tf, p.hlHi2Len, 1)
  const lo2 = () => mk('lo2', p.hlLo2Tf, p.hlLo2Len, -1)
  const all: [HlLine, 1 | -1][] = [[main(1), 1], [main(-1), -1]]
  if (hasHi2 && p.hlSlow) all.push([hi2(), 1])
  if (hasLo2 && p.hlSlow) all.push([lo2(), -1])
  const r = hlLive(cs, B, subs, S, { all, up: first || !hasHi2 ? main(1) : hi2(), dn: first || !hasLo2 ? main(-1) : lo2() },
    { long: !!p.hlSig, short: !!p.hlSigS, after: Math.round(p.hlSigAfter), volN: Math.max(1, Math.round(p.hlVolLen)), mult: p.hlVolMult, touch: !!p.hlExitTouch, again: !!p.hlAgain, margin: p.hlMargin, grace: Math.round(p.hlGrace), sl: p.hlSl ? p.hlSlAtr : 0 })
  hlLiveCache = { key, r }
  return r
}

/** Canale medio: la media dei minimi (rossa) e quella dei massimi (verde) sul timeframe scelto, una seconda media per
 * ciascuna con impostazioni sue, i segnali quando il prezzo rompe tutte le linee accese l'uscita sulla linea scelta e un rettangolo per trade fra entrata e uscita, verde se guadagna e rossa se perde. */
export function drawHlAvg(g: CanvasRenderingContext2D, top: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  const p = P()
  const cs = d.candles
  if (!cs.length) return
  const B = d.barMs
  const line = (s: number[], color: string, session: boolean) => {
    g.beginPath()
    let pen = false
    for (let i = 0; i < cs.length; i++) {
      if (cs[i].ts < m.from - B * 2 || cs[i].ts > m.to + B) continue
      if (session && i && sessionOf(cs[i].ts) !== sessionOf(cs[i - 1].ts)) pen = false // ogni sessione è una linea a sé
      const x = m.x(cs[i].ts)
      const y = isNaN(s[i]) ? null : m.y(s[i])
      if (x == null || y == null) {
        pen = false
        continue
      }
      if (pen) g.lineTo(x, y)
      else g.moveTo(x, y)
      pen = true
    }
    g.strokeStyle = color + '0.95)'
    g.stroke()
  }
  // segnali e area dipendono anche da candele a sinistra di quelle visibili
  const back = p.hlArea || p.hlExit ? 300 : p.hlSig || p.hlSigS ? p.hlSigAfter + 2 : 0
  const main = hlLines('main', d, m, p.hlTf, p.hlLen, back)
  const hi2 = p.hlHi2 ? hlLines('hi2', d, m, p.hlHi2Tf, p.hlHi2Len, back) : null
  const lo2 = p.hlLo2 ? hlLines('lo2', d, m, p.hlLo2Tf, p.hlLo2Len, back) : null
  // un segnale vale solo oltre le prime linee (e le seconde, se scelto): LONG sopra la più alta, SHORT sotto la più bassa
  const all = main ? [main.hi, main.lo, ...(hi2 && p.hlSlow ? [hi2.hi] : []), ...(lo2 && p.hlSlow ? [lo2.lo] : [])] : []
  const sig = (on: number, dir: 1 | -1) => (on && all.length
    ? hlSignals(cs, hlOuter(all, dir), dir, Math.round(p.hlSigAfter), Math.max(1, Math.round(p.hlVolLen)), p.hlVolMult) : [])
  // la seconda linea, se scelta, fa da uscita; se è spenta vale la prima
  const up = hi2?.hi ?? main?.hi ?? []
  const dn = lo2?.lo ?? main?.lo ?? []
  // uscita al tocco: se la linea è di un timeframe più corto del grafico il tocco si cerca sulle sue candele
  const first = p.hlExitOn === 1
  // l'uscita sta qualche decimo di ATR oltre la linea scelta
  const atr = p.hlMargin ? hlAtr(cs) : []
  const exUp = hlShift((first ? main?.hi : up) ?? [], atr, 1, p.hlMargin)
  const exDn = hlShift((first ? main?.lo : dn) ?? [], atr, -1, p.hlMargin)
  const touchOf = (dir: 1 | -1) => {
    const [slot, tf, len] = first || !(dir > 0 ? hi2 : lo2) ? ['main', p.hlTf, p.hlLen] : dir > 0 ? ['hi2', p.hlHi2Tf, p.hlHi2Len] : ['lo2', p.hlLo2Tf, p.hlLo2Len]
    const sub = +tf > 0 && +tf * 60_000 < B ? { B, n: Math.max(1, Math.round(+len)), bars: hlCache.get(String(slot))?.bars ?? [] } : undefined
    return hlTouches(cs, dir > 0 ? exUp : exDn, dir, sub, p.hlMargin ? cs.map((_, i) => dir * p.hlMargin * (atr[i - 1] ?? NaN)) : undefined)
  }
  const live = p.hlEntryLive && main && (p.hlSig || p.hlSigS) ? hlLiveRun(d, m, 150, first, !!hi2, !!lo2) : null
  const touch = !live && p.hlExitTouch && main ? { up: touchOf(1), dn: touchOf(-1) } : undefined
  const again = touch && p.hlAgain && all.length
    ? { top: hlOuter(all, 1), bot: hlOuter(all, -1), volN: Math.max(1, Math.round(p.hlVolLen)), mult: p.hlVolMult, long: !!p.hlSig, short: !!p.hlSigS } : undefined
  const run: { state: number[]; entries: { i: number; dir: number; px?: number; sl?: number }[]; exits: { i: number; dir: number; px?: number; sl?: number }[] } = live ?? hlTrades(cs, exUp, exDn, sig(p.hlSig, 1), sig(p.hlSigS, -1), touch, again, Math.round(p.hlGrace), p.hlSl ? p.hlSlAtr : 0)
  const { exits, entries } = run
  // prezzo a cui si entra o si esce: quello del segnale, o l'apertura della candela dopo (la chiusura, finché non c'è)
  const fill = (e: { i: number; px?: number }) => e.px ?? cs[e.i + 1]?.o ?? cs[e.i].c
  if (p.hlArea && entries.length) {
    g.save()
    g.beginPath()
    g.rect(0, 0, m.width, m.height)
    g.clip()
    // un rettangolo per trade, dal prezzo di entrata a quello di uscita e dalla candela del segnale a quella di EXIT:
    // il colore è il risultato, tolti i costi. Il trade ancora aperto è grigio e arriva al prezzo di adesso
    entries.forEach((e, k) => {
      const x = exits[k] // un trade alla volta: la k-esima uscita chiude la k-esima entrata
      const end = x ? x.i : cs.length - 1
      if (cs[end].ts < m.from - B * 2 || cs[e.i].ts > m.to + B) return
      const pIn = fill(e)
      const pOut = x ? fill(x) : cs[end].c
      let x0 = m.x(cs[e.i].ts)
      let x1 = m.x(cs[end].ts)
      const y0 = m.y(pIn)
      const y1 = m.y(pOut)
      if (x0 == null || x1 == null || y0 == null || y1 == null) return
      if (end === e.i) {
        // entrata e uscita nella stessa candela: largo quanto la candela
        x0 -= m.spacing / 2
        x1 += m.spacing / 2
      }
      const net = x ? e.dir * (pOut / pIn - 1) - (2 * p.hlFee) / 100 : 0
      g.fillStyle = (x ? pcol(net > 0 ? 'hlAreaUpColor' : 'hlAreaDnColor') : C.bone) + p.hlAreaAlpha / 100 + ')'
      // con entrata e uscita quasi uguali resta almeno una riga visibile
      const h = Math.max(2, Math.abs(y1 - y0))
      g.fillRect(x0, (y0 + y1 - h) / 2, x1 - x0, h)
    })
    g.restore()
  }
  if (p.hlSl) {
    // livello dello stop loss di ogni trade, tratteggiato dall'entrata alla chiusura
    g.save()
    g.beginPath()
    g.rect(0, 0, m.width, m.height)
    g.clip()
    g.lineWidth = 1.2
    g.setLineDash([4, 3])
    g.strokeStyle = pcol('hlSlColor') + '0.9)'
    entries.forEach((e, k) => {
      const end = exits[k]?.i ?? cs.length - 1
      if (e.sl === undefined || isNaN(e.sl) || cs[end].ts < m.from - B * 2 || cs[e.i].ts > m.to + B) return
      const x0 = m.x(cs[e.i].ts)
      const x1 = m.x(cs[end].ts)
      const y = m.y(e.sl)
      if (x0 == null || x1 == null || y == null) return
      g.beginPath()
      g.moveTo(x0 - m.spacing / 2, y)
      g.lineTo(x1 + m.spacing / 2, y)
      g.stroke()
    })
    g.restore()
  }
  // le seconde medie stanno sotto le prime
  g.lineWidth = p.hl2Width
  g.setLineDash(dashOf(p.hl2Style))
  if (hi2) line(hi2.hi, pcol('hlHi2Color'), p.hlHi2Tf === HL_SESSION)
  if (lo2) line(lo2.lo, pcol('hlLo2Color'), p.hlLo2Tf === HL_SESSION)
  g.setLineDash([])
  if (!main) return
  g.lineWidth = p.hlWidth
  g.setLineDash(dashOf(p.hlStyle))
  line(main.lo, pcol('hlLowColor'), p.hlTf === HL_SESSION)
  line(main.hi, pcol('hlHighColor'), p.hlTf === HL_SESSION)
  g.setLineDash([])
  if (!p.hlLabels) return // restano linee e rettangoli dei trade
  top.font = '700 9.5px Archivo'
  top.textAlign = 'center'
  top.textBaseline = 'middle'
  // le etichette stanno sopra le candele (`top`), che altrimenti coprirebbero i numeri
  // etichette: LONG sotto il minimo della candela, SHORT sopra il massimo, con la punta verso la candela; accanto il
  // prezzo a cui si entra o si esce: l'apertura della candela dopo il segnale (la chiusura, finché non c'è) o la linea toccata
  const tick = d.instrument?.tickSz
  const taken: [number, number, number][] = [] // sinistra, destra e centro in altezza delle etichette già messe
  const labels = (dir: number, at0: { i: number; px?: number; sl?: number }[], text: string, w: number, color: string) => {
    for (const e of at0) {
      const i = e.i
      if (cs[i].ts < m.from - B || cs[i].ts > m.to + B) continue
      const x = m.x(cs[i].ts)
      const yc = m.y(dir > 0 ? cs[i].l : cs[i].h)
      if (x == null || yc == null) continue
      let price = p.hlPrices ? px(fill(e), tick) : ''
      // accanto all'entrata anche il prezzo del suo stop loss
      const slPx = price && text !== 'EXIT' && text !== 'SL' && e.sl !== undefined && !isNaN(e.sl) ? `SL ${px(e.sl, tick)}` : ''
      const pw0 = price ? top.measureText(price).width + 9 : 0
      const pw = pw0 + (slPx ? top.measureText(slPx).width + 6 : 0)
      const left = x - w / 2
      let y = yc + 17 * dir
      const busy = (r: number) => taken.some(([a, b, c]) => left < b + 2 && r > a - 2 && Math.abs(y - c) < 16)
      // sopra un'altra etichetta non si leggerebbe: ci si sposta più in là, e se non basta si toglie il prezzo
      for (let k = 0; k < 5 && busy(left + w + pw); k++) y += 17 * dir
      if (price && busy(left + w + pw)) price = ''
      const right = left + w + (price ? pw : 0)
      taken.push([left, right, y])
      if (Math.abs(y - yc) > 18) {
        top.strokeStyle = color + '0.5)'
        top.lineWidth = 1
        top.beginPath()
        top.moveTo(x, yc + 4 * dir)
        top.lineTo(x, y - 10 * dir)
        top.stroke()
      }
      if (price) {
        top.fillStyle = 'rgba(17,16,14,0.9)'
        top.strokeStyle = color + '0.7)'
        top.lineWidth = 1
        top.beginPath()
        top.roundRect(left + 0.5, y - 6.5, right - left - 1, 13, 3)
        top.fill()
        top.stroke()
        top.fillStyle = color + '1)'
        top.fillText(price, left + w + pw0 / 2 - 0.5, y + 0.5)
        if (slPx) {
          top.fillStyle = pcol('hlSlColor') + '1)'
          top.fillText(slPx, left + w + pw0 + (pw - pw0) / 2 - 2.5, y + 0.5)
        }
      }
      top.fillStyle = color + '0.95)'
      top.beginPath()
      top.roundRect(left, y - 7, w, 14, 3)
      top.fill()
      top.beginPath()
      top.moveTo(x - 4, y - 7 * dir)
      top.lineTo(x, y - 11 * dir)
      top.lineTo(x + 4, y - 7 * dir)
      top.fill()
      top.fillStyle = '#0b0a09'
      top.fillText(text, x, y + 0.5)
    }
  }
  labels(1, entries.filter((e) => e.dir > 0), 'LONG', 34, pcol('hlHighColor'))
  labels(-1, entries.filter((e) => e.dir < 0), 'SHORT', 40, pcol('hlLowColor'))
  // EXIT dalla parte opposta all'ingresso
  if (p.hlExit) for (const dir of [1, -1]) {
    labels(-dir, exits.filter((e) => e.dir === dir && e.sl === undefined), 'EXIT', 32, pcol('hlExitColor'))
    // chiuso dallo stop: dalla parte dello stop, sotto per un long e sopra per uno short
    labels(dir, exits.filter((e) => e.dir === dir && e.sl !== undefined), 'SL', 22, pcol('hlSlColor'))
  }
}

/** AlphaTrend: linea (azzurra) e la stessa linea di 2 candele prima (rossa), riempimento verde se sale e rosso se scende,
 * etichette BUY e SELL sulle candele chiuse. Calcolato sulle candele del timeframe del grafico. */
let atCache: { key: string; at: number[]; sig: number[] } | null = null
export function drawAlphaTrend(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  const p = P()
  const cs = d.candles
  if (cs.length < 5) return
  const last = cs[cs.length - 1]
  const key = `${d.inst}|${d.barMs}|${cs.length}|${cs[0].ts}|${last.c}|${last.h}|${last.l}|${p.atMult}|${p.atPeriod}|${p.atNoVol}`
  if (!atCache || atCache.key !== key) {
    // i segnali si contano solo sulle candele chiuse; la linea include la candela in formazione
    const closed = last.confirm ? cs : cs.slice(0, -1)
    const r = alphaTrend(cs, p.atMult, p.atPeriod, !!p.atNoVol)
    const rc = closed === cs ? r : alphaTrend(closed, p.atMult, p.atPeriod, !!p.atNoVol)
    atCache = { key, at: r.at, sig: [...rc.sig, 0] }
  }
  const { at, sig } = atCache
  const first = Math.max(3, p.atPeriod)
  const vis: number[] = []
  for (let i = first; i < cs.length; i++) if (cs[i].ts >= m.from - d.barMs * 2 && cs[i].ts <= m.to + d.barMs) vis.push(i)
  if (vis.length < 2) return
  const pt = (i: number, v: number) => [m.x(cs[i].ts), m.y(v)] as const
  // riempimento tra AT e AT[2], colore come lo script (rialzo se AT > AT[2], altrimenti si guarda la candela prima)
  for (let k = 1; k < vis.length; k++) {
    const i = vis[k]
    const j = vis[k - 1]
    const [x0, y0] = pt(j, at[j])
    const [x1, y1] = pt(i, at[i])
    const [, z0] = pt(j, at[j - 2])
    const [, z1] = pt(i, at[i - 2])
    if (x0 == null || x1 == null || y0 == null || y1 == null || z0 == null || z1 == null) continue
    const up = at[i] > at[i - 2] || (!(at[i] < at[i - 2]) && at[i - 1] > at[i - 3])
    g.fillStyle = (up ? pcol('atUpColor') : pcol('atDnColor')) + (p.atFill / 100) + ')'
    g.beginPath()
    g.moveTo(x0, y0)
    g.lineTo(x1, y1)
    g.lineTo(x1, z1)
    g.lineTo(x0, z0)
    g.closePath()
    g.fill()
  }
  const line = (off: number, col: string, w: number) => {
    g.strokeStyle = col
    g.lineWidth = w
    g.beginPath()
    let pen = false
    for (const i of vis) {
      const [x, y] = pt(i, at[i - off])
      if (x == null || y == null) {
        pen = false
        continue
      }
      if (pen) g.lineTo(x, y)
      else g.moveTo(x, y)
      pen = true
    }
    g.stroke()
  }
  const aw = p.atWidth || 2
  line(2, pcol('atLagColor') + '0.85)', aw * 0.8)
  line(0, pcol('atColor') + '0.95)', aw)
  g.lineWidth = 1
  if (!p.atSignals) return
  g.font = '700 9.5px Archivo'
  g.textAlign = 'center'
  g.textBaseline = 'middle'
  for (const i of vis) {
    if (!sig[i]) continue
    const buy = sig[i] > 0
    const [x, y0] = pt(i, at[i - 2])
    if (x == null || y0 == null) continue
    const y = y0 + (buy ? 14 : -14)
    const w = buy ? 28 : 30
    g.fillStyle = buy ? pcol('atUpColor') + '0.95)' : pcol('atDnColor') + '0.95)'
    g.beginPath()
    g.roundRect(x - w / 2, y - 7, w, 14, 3)
    g.fill()
    g.beginPath()
    g.moveTo(x - 4, buy ? y - 7 : y + 7)
    g.lineTo(x, buy ? y - 11 : y + 11)
    g.lineTo(x + 4, buy ? y - 7 : y + 7)
    g.fill()
    g.fillStyle = '#0b0a09'
    g.fillText(buy ? 'BUY' : 'SELL', x, y + 0.5)
  }
}

/** Pivot swing: triangolo sopra la candela dello swing high e sotto quella dello swing low, prezzo e linea
 * orizzontale fino alla candela che lo rompe (o fino al bordo destro se è ancora intatto). */
let pvCache: { key: string; pv: Pivot[] } | null = null
const hexOk = (c: string, dflt: string) => rgbaPrefix(/^#[0-9a-f]{6}$/i.test(c) ? c : dflt)
export function drawPivots(g: CanvasRenderingContext2D, d: ChartData, m: Mapper) {
  const p = P()
  const cs = d.candles
  if (cs.length < p.pvLeft + p.pvRight + 1) return
  const last = cs[cs.length - 1]
  const key = `${d.inst}|${d.barMs}|${cs.length}|${cs[0].ts}|${last.h}|${last.l}|${last.confirm}|${p.pvLeft}|${p.pvRight}`
  if (!pvCache || pvCache.key !== key) {
    pvCache = { key, pv: swingPivots(cs, p.pvLeft, p.pvRight, last.confirm ? cs.length : cs.length - 1) }
  }
  const hc = hexOk(p.pvHighColor, '#f05d46')
  const lc = hexOk(p.pvLowColor, '#5cc98a')
  const tick = d.instrument?.tickSz
  const s = Math.max(Math.min(3.5, p.pvSize), Math.min(p.pvSize || 6, m.spacing * 0.35))
  for (const pv of pvCache.pv) {
    const c = cs[pv.i]
    const endTs = pv.broken != null ? cs[pv.broken].ts : null
    // fuori vista: salta, ma tieni le linee che attraversano lo schermo
    if (c.ts > m.to + d.barMs) continue
    if (c.ts < m.from - d.barMs && (!p.pvLines || (endTs != null && endTs < m.from))) continue
    const col = pv.high ? hc : lc
    const y = m.y(pv.p)
    if (y == null) continue
    const x = m.x(c.ts)
    if (p.pvLines) {
      const xs = x ?? 0
      const xe = endTs != null ? (m.x(endTs) ?? m.width) : m.width
      const yy = Math.round(y) + 0.5
      g.strokeStyle = col + (endTs != null ? '0.35)' : '0.75)')
      g.lineWidth = p.pvWidth || 1
      g.setLineDash(endTs != null ? [2, 3] : [5, 3])
      g.beginPath()
      g.moveTo(xs, yy)
      g.lineTo(xe, yy)
      g.stroke()
      g.setLineDash([])
      g.lineWidth = 1
    }
    if (x == null) continue
    // triangolo: punta verso la candela
    const ty = pv.high ? y - 4 : y + 4
    g.fillStyle = col + '0.95)'
    g.beginPath()
    if (pv.high) {
      g.moveTo(x, ty)
      g.lineTo(x - s, ty - s * 1.6)
      g.lineTo(x + s, ty - s * 1.6)
    } else {
      g.moveTo(x, ty)
      g.lineTo(x - s, ty + s * 1.6)
      g.lineTo(x + s, ty + s * 1.6)
    }
    g.closePath()
    g.fill()
    if (p.pvPrice && m.spacing >= 3) {
      g.font = '600 9.5px Archivo'
      g.textAlign = 'center'
      g.textBaseline = pv.high ? 'bottom' : 'top'
      g.fillStyle = col + '0.9)'
      g.fillText(px(pv.p, tick), x, pv.high ? ty - s * 1.6 - 2 : ty + s * 1.6 + 2)
    }
  }
}
