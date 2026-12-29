import { P, pcol, type IndParams } from '../lib/indParams'
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { profileShort, trailsWithTarget } from '../lib/profiles'
import {
  CandlestickSeries, CrosshairMode, HistogramSeries, LineSeries, LineStyle, createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type ISeriesMarkersPluginApi, type Logical, type Time, type UTCTimestamp,
} from 'lightweight-charts'
import { chart as store, loadMore, type ChartData } from '../lib/chartData'
import { deltaSeries } from '../lib/orderflow'
import { decimalsFor, pct as fmtPct, px as fmtPx, qty as fmtQty, signed } from '../lib/format'
import { getState, toast, useStore } from '../lib/store'
import { link } from '../lib/ws'
import { activeAccount } from '../lib/account'
import { confirmRealOrder } from '../components/ConfirmOrder'
import { ticket, useTicket } from '../lib/ticket'
import { VoceAnalizza } from '../components/ml/Analisi'
import {
  drawBigTrades, drawDivergencesAndEffort, drawFootprint, drawHeatmap, drawIcebergs, drawProfiles, drawSessionLines,
  drawZonesAndWalls, FP_MIN_SPACING, drawLiquidations, drawVwapBands, drawPrevDay, drawAlphaTrend, drawEmaCloud, drawHlAvg, drawContext4h, drawPivots, drawVolumeFootprint, VFP_MIN_SPACING,
  drawAnchoredProfiles, drawTradeMarks, type AnchoredBox, type Layers, type Mapper, type TradeMark,
} from './draw'
import { candleColors, seriesColors } from '../lib/candleColors'
import { Popover } from '../components/ui'
import { ArrowUpDown, Bell, BellOff, SlidersHorizontal, Trash2 } from 'lucide-react'
import { FibEditor } from '../components/FibEditor'
import { fibPrice, type FibStyle } from '../lib/fib'
import { drawFib, fibSpan } from './drawFib'
import { exitReason, loadTradeMarks, rememberSlTp, tradeMarks } from '../lib/tradeMarks'
import { DRAW_COLORS, deleteDrawing, drawings, hexA, fibStyle, lastFib, lastOpacity, linePrice, loadDrawings, rememberFib, saveDrawing, type DrawKind, type Drawing } from '../lib/drawings'

export interface Indicators extends Layers {
  ema: boolean
  tradeMarks: boolean // trade presi sul conto: Entry / Exit
  vwap: boolean
  volume: boolean
  markers: boolean
  cvd: boolean
  oi: boolean
  params: IndParams
}

const T = (ms: number) => Math.floor(ms / 1000) as UTCTimestamp

const romeTime = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome' })
const romeDay = new Intl.DateTimeFormat('it-IT', { day: 'numeric', month: 'short', timeZone: 'Europe/Rome' })
const romeFull = new Intl.DateTimeFormat('it-IT', { weekday: 'short', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome' })

interface DragLine {
  line: IPriceLine
  price: number
  // sl/tp: della posizione · order: ordine in attesa · entry: si trascina per creare stop o target
  // tsl/ttp: stop e target del prossimo ordine (dal ticket)
  kind: 'sl' | 'tp' | 'order' | 'entry' | 'tsl' | 'ttp'
  orderId?: number | string
  field?: 'px' | 'trigger'
}

interface Tag {
  el: HTMLElement
  price: () => number // dove sta (segue la linea anche mentre la trascini)
  dy?: number // spostamento verticale (etichette fantasma TP/SL sopra e sotto l'ingresso)
  update?: () => void // testo che cambia in diretta (P&L)
}

const GRIP = '<svg width="8" height="12" viewBox="0 0 8 12" aria-hidden="true"><g fill="currentColor">' +
  '<circle cx="2" cy="2" r="1"/><circle cx="6" cy="2" r="1"/><circle cx="2" cy="6" r="1"/><circle cx="6" cy="6" r="1"/>' +
  '<circle cx="2" cy="10" r="1"/><circle cx="6" cy="10" r="1"/></g></svg>'

function pnlAt(price: number, pos: { side: string; entry: number; qty: number }) {
  return (price - pos.entry) * pos.qty * (pos.side === 'long' ? 1 : -1)
}

/** Volatilità media (range medio delle ultime 14 candele): base per stop e target proposti. */
function avgRange(n = 14) {
  const cs = store.get().candles.slice(-n - 1, -1)
  if (!cs.length) return 0
  return cs.reduce((a, c) => a + (c.h - c.l), 0) / cs.length
}

/** Trendline, rettangolo o Fibonacci in costruzione (primo punto messo, il secondo segue il mouse). */
interface Pending { kind: 'trend' | 'rect' | 'fib'; p1: [number, number]; p2: [number, number]; x0: number; y0: number; click: boolean }
/**
 * Disegno trascinato: tutto, o uno dei punti. Rettangolo: p1 e p2 sono due angoli opposti,
 * q1 = [tempo di p1, prezzo di p2] e q2 = [tempo di p2, prezzo di p1] gli altri due.
 */
interface DrawDrag { id: string; part: 'move' | 'p1' | 'p2' | 'q1' | 'q2'; ts: number; price: number; orig: Drawing; moved: boolean; x0: number; y0: number }

/** Profilo ancorato preso col mouse: trascinato subito, oppure "Sposta" dal menu (segue il mouse fino al clic). */
interface AnMove { idx: number; t0: number; orig: [number, number]; x0: number; moved: boolean; follow: boolean }

export function Chart({ ind, anchorTool, onAnchorDone, anchoredRanges, onAnchoredChange, drawTool, onDrawDone }: {
  ind: Indicators
  drawTool: DrawKind | null
  onDrawDone: () => void
  anchorTool: boolean
  onAnchorDone: () => void
  anchoredRanges: [number, number][]
  onAnchoredChange: (r: [number, number][]) => void
}) {
  const wrap = useRef<HTMLDivElement>(null)
  const host = useRef<HTMLDivElement>(null)
  const under = useRef<HTMLCanvasElement>(null)
  const over = useRef<HTMLCanvasElement>(null)
  const api = useRef<{
    chart: IChartApi
    candles: ISeriesApi<'Candlestick'>
    volume: ISeriesApi<'Histogram'>
    ema: ISeriesApi<'Line'>
    vwap: ISeriesApi<'Line'>
    delta: ISeriesApi<'Histogram'> | null
    cvd: ISeriesApi<'Line'> | null
    oi: ISeriesApi<'Line'> | null
    markers: ISeriesMarkersPluginApi<Time>
  } | null>(null)
  const indRef = useRef(ind)
  indRef.current = ind
  const anchored = useRef<[number, number][]>([]) // profili ancorati della coppia, in orari assoluti [inizio, fine)
  const anchorDrag = useRef<number | null>(null) // inizio del profilo che stai trascinando
  const anchorNew = useRef<[number, number] | null>(null) // profilo nuovo in costruzione
  const anBoxes = useRef<AnchoredBox[]>([])
  const anMove = useRef<AnMove | null>(null)
  const [anSel, setAnSel] = useState<{ idx: number; x: number; y: number } | null>(null)
  const anSelRef = useRef<number | null>(null)
  anSelRef.current = anSel?.idx ?? null
  const [anFollow, setAnFollow] = useState(false)
  const marksVer = useRef(0)
  const lines = useRef<DragLine[]>([])
  const chips = useRef<Tag[]>([])
  const posRef = useRef<any>(null)
  const createdRef = useRef<{ kind: 'sl' | 'tp'; price: number } | null>(null)
  const startDragRef = useRef<(l: DragLine, forced?: 'sl' | 'tp', clientY?: number) => void>(() => {})
  const ghostProposal = useRef<{ kind: 'sl' | 'tp'; price: number } | null>(null)
  const chipBox = useRef<HTMLDivElement>(null)
  const dragging = useRef(false)
  const linesSig = useRef('')
  const [linesVer, setLinesVer] = useState(0)
  const tk = useTicket()
  const staticLines = useRef<IPriceLine[]>([])
  const [menu, setMenu] = useState<{ x: number; y: number; price: number } | null>(null)
  const [legend, setLegend] = useState<{ o: number; h: number; l: number; c: number; ema: number | null; vwap: number | null; t: number } | null>(null)
  const dirty = useRef(true)
  const replay = useStore((s) => s.replay.active)
  const accountName = useStore(activeAccount)
  const acc = useStore((s) => s.paper[activeAccount(s)])
  const tracked = useStore((s) => s.tracked)
  const active = useStore((s) => s.active)
  const bigUsd = useStore((s) => s.settings?.orderflow.big_trade_usd ?? 50000)
  const bigRef = useRef(bigUsd)
  bigRef.current = bigUsd
  const chartColors = useStore((s) => s.settings?.chart)
  const colorsRef = useRef(candleColors(chartColors))
  colorsRef.current = candleColors(chartColors)
  const candleSig = useRef('')
  const pending = useRef<Pending | null>(null)
  const drawDrag = useRef<DrawDrag | null>(null)
  const drawTags = useRef<IPriceLine[]>([])
  const drawToolRef = useRef(drawTool)
  drawToolRef.current = drawTool
  const onDrawDoneRef = useRef(onDrawDone)
  onDrawDoneRef.current = onDrawDone
  const dw = useSyncExternalStore(drawings.subscribe, drawings.get)
  const selDraw = dw.items.find((x) => x.id === dw.selected) ?? null

  // ------------------------------------------------------------- creazione
  useEffect(() => {
    const el = host.current!
    const chart = createChart(el, {
      autoSize: true,
      layout: {
        background: { color: 'transparent' },
        textColor: '#8c8371',
        fontFamily: 'Archivo, system-ui, sans-serif',
        fontSize: 11,
        attributionLogo: false,
        panes: { separatorColor: 'rgba(237,228,209,0.12)', separatorHoverColor: 'rgba(240,180,60,0.25)', enableResize: true },
      },
      grid: { vertLines: { visible: false }, horzLines: { color: 'rgba(237,228,209,0.055)', style: LineStyle.Dotted } },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: 'rgba(237,228,209,0.35)', style: LineStyle.Dashed, width: 1, labelBackgroundColor: '#2b2722' },
        horzLine: { color: 'rgba(237,228,209,0.35)', style: LineStyle.Dashed, width: 1, labelBackgroundColor: '#2b2722' },
      },
      rightPriceScale: { borderColor: 'rgba(237,228,209,0.1)', scaleMargins: { top: 0.08, bottom: 0.08 } },
      timeScale: {
        borderColor: 'rgba(237,228,209,0.1)', rightOffset: 14, barSpacing: 8, timeVisible: true, secondsVisible: false,
        tickMarkFormatter: (t: Time, type: number) => {
          const d = (t as number) * 1000
          return type <= 2 ? romeDay.format(d) : romeTime.format(d)
        },
      },
      localization: { locale: 'it-IT', timeFormatter: (t: Time) => romeFull.format((t as number) * 1000) },
    })
    const candles = chart.addSeries(CandlestickSeries, {
      ...seriesColors(colorsRef.current), priceLineColor: 'rgba(237,228,209,0.5)',
      priceLineStyle: LineStyle.Dotted,
    })
    const volume = chart.addSeries(HistogramSeries, { priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    const ema = chart.addSeries(LineSeries, { color: '#ede4d1', lineWidth: 1, priceLineVisible: false, lastValueVisible: true, title: 'EMA9', crosshairMarkerVisible: false })
    const vwap = chart.addSeries(LineSeries, { color: '#8db9da', lineWidth: 2, lineStyle: LineStyle.Solid, priceLineVisible: false, lastValueVisible: true, title: 'VWAP', crosshairMarkerVisible: false })
    const markers = createSeriesMarkers(candles, [])
    api.current = { chart, candles, volume, ema, vwap, delta: null, cvd: null, oi: null, markers }

    chart.subscribeCrosshairMove((p) => {
      const d = store.get()
      if (!p.time || !d.candles.length) return setLegend(null)
      const ms = (p.time as number) * 1000
      const i = d.candles.findIndex((c) => c.ts === ms)
      if (i < 0) return
      const c = d.candles[i]
      setLegend({ o: c.o, h: c.h, l: c.l, c: c.c, ema: d.ema[i], vwap: d.vwap[i], t: ms })
    })
    chart.timeScale().subscribeVisibleLogicalRangeChange((r) => {
      dirty.current = true
      // vicino al bordo sinistro: chiede le candele precedenti (solo il grafico in diretta; in replay non fa nulla)
      if (r && r.from < 40) loadMore()
    })
    return () => {
      chart.remove()
      api.current = null
    }
  }, [])

  // ------------------------------------------------------------- dati
  useEffect(() => {
    let lastStruct = -1
    let lastLen = 0
    const apply = () => {
      const a = api.current
      if (!a) return
      const d = store.get()
      const ind = indRef.current
      const tick = d.instrument?.tickSz ?? 0.01
      if (d.inst && d.inst !== drawings.get().inst) loadDrawings(d.inst)
      if (d.structVersion !== lastStruct) {
        lastStruct = d.structVersion
        const prec = decimalsFor(tick)
        a.candles.applyOptions({ priceFormat: { type: 'price', precision: prec, minMove: tick } })
        a.ema.applyOptions({ priceFormat: { type: 'price', precision: prec, minMove: tick } })
        a.vwap.applyOptions({ priceFormat: { type: 'price', precision: prec, minMove: tick } })
        a.candles.setData(d.candles.map(toBar))
        a.volume.setData(d.candles.map(toVol))
        a.ema.setData(d.candles.map((c, i) => line(c.ts, d.ema[i])))
        a.vwap.setData(d.candles.map((c, i) => line(c.ts, d.vwap[i])))
        lastLen = d.candles.length
        // nuova coppia o timeframe: scale dei prezzi di nuovo automatiche (una scala trascinata a mano
        // resterebbe sui prezzi della coppia precedente e le candele finirebbero fuori vista)
        // candele vecchie aggiunte in testa: stesso grafico, la vista resta dov'è (scala e posizione comprese)
        if (d.keepView !== d.structVersion) {
          a.candles.priceScale().applyOptions({ autoScale: true })
          a.volume.priceScale().applyOptions({ autoScale: true })
          a.delta?.priceScale().applyOptions({ autoScale: true })
          a.cvd?.priceScale().applyOptions({ autoScale: true })
          if (d.candles.length) a.chart.timeScale().scrollToRealTime()
        }
        // il profilo ancorato resta: l'intervallo è in orari assoluti e lo sceglie il pannello per ogni coppia
        dirty.current = true
      } else if (d.candles.length) {
        const n = d.candles.length
        const from = Math.max(0, Math.min(lastLen, n) - 1)
        for (let i = from; i < n; i++) {
          const c = d.candles[i]
          a.candles.update(toBar(c))
          a.volume.update(toVol(c))
          a.ema.update(line(c.ts, d.ema[i]))
          a.vwap.update(line(c.ts, d.vwap[i]))
        }
        lastLen = n
      }
      const pp = P()
      a.ema.applyOptions({ visible: ind.ema, title: `EMA${pp.emaLen}`, color: pcol('emaColor') + '1)', lineWidth: lw(pp.emaWidth), lineStyle: ls(pp.emaStyle) })
      // VWAP di sessione giornaliera: su 1D e 1W coinciderebbe con la candela, quindi non si mostra
      a.vwap.applyOptions({ visible: ind.vwap && d.barMs < 86_400_000, color: pcol('vwapColor') + '1)', lineWidth: lw(pp.vwapWidth), lineStyle: ls(pp.vwapStyle) })
      a.volume.applyOptions({ visible: ind.volume })
      a.volume.priceScale().applyOptions({ scaleMargins: { top: 1 - Math.max(0.05, Math.min(0.5, pp.volHeight / 100)), bottom: 0 } })
      // footprint: candele ridotte a contorno per lasciare spazio alle celle
      // marcatori dei segnali
      a.markers.setMarkers(ind.markers ? d.markers
        .filter((m) => d.candles.length && m.ts >= d.candles[0].ts
          && (m.kind === 'exit' ? pp.mkExits : m.kind === 'entry' ? pp.mkEntries : pp.mkSignals))
        .map((m) => ({
          time: T(barStart(m.ts, d.barMs)),
          position: m.kind === 'exit' ? (m.side === 'long' ? 'aboveBar' : 'belowBar') : m.side === 'long' ? 'belowBar' : 'aboveBar',
          color: pcol(m.kind === 'exit' ? 'mkExitColor' : m.kind === 'entry' ? 'mkEntryColor' : m.side === 'long' ? 'mkLongColor' : 'mkShortColor') + '1)',
          shape: m.kind === 'exit' ? 'square' : m.kind === 'entry' ? 'circle' : m.side === 'long' ? 'arrowUp' : 'arrowDown',
          text: m.kind === 'exit' ? 'Uscita' : m.kind === 'entry' ? 'Entrato' : m.side === 'long' ? 'L' : 'S',
          size: (m.kind === 'signal' ? 1.1 : 0.8) * (pp.mkSize || 1),
        } as const))
        .sort((x, y) => (x.time as number) - (y.time as number)) : [])
      // pannello delta / CVD
      if (ind.cvd) {
        if (!a.delta) {
          a.delta = a.chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false, title: 'Delta', priceFormat: { type: 'volume' } }, 1)
          a.cvd = a.chart.addSeries(LineSeries, { color: '#f0b43c', lineWidth: 1, priceLineVisible: false, title: 'CVD', priceScaleId: 'left', priceFormat: { type: 'volume' } }, 1)
          a.chart.applyOptions({ leftPriceScale: { visible: false } })
          const fit = () => {
            const panes = a.chart.panes()
            const total = host.current?.clientHeight ?? 600
            if (panes[1]) panes[1].setHeight(Math.round(Math.min(140, total * 0.2)))
          }
          fit()
          requestAnimationFrame(fit)
        }
        const ds = deltaSeries(d.candles, d.fp, d.barMs)
        const da = pp.dAlpha / 100
        a.delta.applyOptions({ visible: !!pp.deltaShow })
        a.cvd!.applyOptions({ visible: !!pp.cvdShow, color: pcol('cvdColor') + '1)', lineWidth: lw(pp.cvdWidth), lineStyle: ls(pp.cvdStyle) })
        a.delta.setData(ds.map((x) => (x.delta == null ? { time: T(x.ts) } : { time: T(x.ts), value: x.delta, color: (x.delta >= 0 ? pcol('dUpColor') : pcol('dDnColor')) + da + ')' })))
        a.cvd!.setData(ds.map((x) => (x.cvd == null ? { time: T(x.ts) } : { time: T(x.ts), value: x.cvd })))
      } else if (a.delta) {
        a.chart.removeSeries(a.delta)
        a.chart.removeSeries(a.cvd!)
        a.delta = a.cvd = null
      }
      // pannello open interest (valori allineati alle candele: niente tempi extra sull'asse)
      if (ind.oi && d.oi.length) {
        if (!a.oi) {
          a.oi = a.chart.addSeries(LineSeries, {
            color: '#ede4d1', lineWidth: 1, priceLineVisible: false, lastValueVisible: true, title: 'OI',
            priceFormat: { type: 'custom', formatter: (v: number) => compactUsd(v), minMove: 1 },
          }, a.delta ? 2 : 1)
          const fit = () => {
            const panes = a.chart.panes()
            const total = host.current?.clientHeight ?? 600
            const idx = panes.length - 1
            if (panes[idx]) panes[idx].setHeight(Math.round(Math.min(110, total * 0.15)))
          }
          fit()
          requestAnimationFrame(fit)
        }
        a.oi.applyOptions({ color: pcol('oiColor') + '1)', lineWidth: lw(pp.oiWidth), lineStyle: ls(pp.oiStyle) })
        let j = 0
        const pts = d.candles.map((c) => {
          while (j + 1 < d.oi.length && d.oi[j + 1][0] <= c.ts + d.barMs) j++
          const o = d.oi[j]
          return o && o[0] <= c.ts + d.barMs && c.ts + d.barMs - o[0] < 3_600_000 ? { time: T(c.ts), value: o[2] } : { time: T(c.ts) }
        })
        a.oi.setData(pts)
      } else if (a.oi) {
        a.chart.removeSeries(a.oi)
        a.oi = null
      }
      dirty.current = true
    }
    apply()
    return store.subscribe(apply)
  }, [ind])

  // ------------------------------------------------------------- linee ordini / posizione / stop e target
  useEffect(() => {
    const a = api.current
    const d = store.get()
    posRef.current = acc?.positions.find((p) => p.inst === d.inst) ?? null // per P&L e zone in diretta
    if (!a || dragging.current) return // mai ricostruire le linee mentre ne trascini una
    {
      // ricostruisce linee ed etichette solo se cambia qualcosa che si vede (il conto si aggiorna ogni secondo)
      const p0 = posRef.current
      const sig = JSON.stringify([d.inst, d.structVersion, replay, accountName, linesVer, tk.sl, tk.tp,
        p0 && [p0.side, p0.qty, p0.entry, p0.sl, p0.tp, p0.liq && Math.round(p0.liq / (d.instrument?.tickSz ?? 0.01))],
        acc?.orders.filter((o) => o.inst === d.inst).map((o) => [o.id, o.px, o.trigger, o.triggered, o.qty]),
        tracked.filter((t) => t.inst === d.inst).map((t) => [t.id, t.entry_px, t.stop, t.target]),
        active.filter((x) => x.inst === d.inst && x.stop != null).map((x) => x.id)])
      if (sig === linesSig.current) return
      linesSig.current = sig
    }
    for (const l of lines.current) a.candles.removePriceLine(l.line)
    for (const l of staticLines.current) a.candles.removePriceLine(l)
    lines.current = []
    staticLines.current = []
    for (const c of chips.current) c.el.remove()
    chips.current = []
    const inst = d.inst
    const account = accountName
    const pos = posRef.current
    const tick = d.instrument?.tickSz ?? 0.01
    const roundTick = (p: number) => Math.round(p / tick) * tick
    const mk = (price: number, color: string, style: LineStyle, title = '', width: 1 | 2 = 1) =>
      a.candles.createPriceLine({ price, color, title, lineStyle: style, lineWidth: width, axisLabelVisible: true, axisLabelColor: color, axisLabelTextColor: '#11100e' })
    const send = async (args: Record<string, any>) => {
      try {
        await link.call('sltp', { account, inst, ...args })
      } catch (err: any) {
        toast({ kind: 'error', title: 'Non applicato', body: err.message })
      }
    }
    const act = async (el: HTMLElement, fn: () => Promise<any> | void) => {
      if (el.classList.contains('busy')) return
      el.classList.add('busy')
      try {
        await fn()
      } finally {
        el.classList.remove('busy')
      }
    }
    /** Etichetta d'ordine: [−] [lato] [⠿ quantità | testo]▶  — il corpo si trascina, il − toglie. */
    const tag = (o: {
      cls: string; line?: DragLine; price: () => number; qty: string; text: () => string; textCls?: () => string
      remove?: { title: string; fn: () => Promise<any> | void; confirm?: string }; side?: { label: string; cls: string }; title?: string
    }) => {
      const el = document.createElement('div')
      el.className = `otag ${o.cls}`
      if (o.remove) {
        const x = document.createElement('button')
        x.className = 'otag-x'
        x.title = o.remove.title
        x.innerHTML = '<svg width="10" height="10" viewBox="0 0 10 10"><path d="M2 5h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>'
        let armed = 0
        x.addEventListener('click', (e) => {
          e.stopPropagation()
          if (o.remove!.confirm && Date.now() - armed > 3000) {
            // azione importante: secondo clic entro 3 secondi per confermare
            armed = Date.now()
            x.classList.add('armed')
            x.dataset.tip = o.remove!.confirm
            setTimeout(() => x.classList.remove('armed'), 3000)
            return
          }
          act(x, o.remove!.fn)
        })
        el.appendChild(x)
      }
      if (o.side) {
        const sd = document.createElement('span')
        sd.className = `otag-side ${o.side.cls}`
        sd.textContent = o.side.label
        el.appendChild(sd)
      }
      const body = document.createElement('div')
      body.className = 'otag-body'
      if (o.title) body.title = o.title
      body.innerHTML = `<div class="otag-in"><span class="otag-grip">${GRIP}</span><span class="otag-q num">${o.qty}</span><span class="otag-sep"></span><span class="otag-t num"></span></div>`
      const t = body.querySelector('.otag-t') as HTMLElement
      if (o.line) body.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return
        e.stopPropagation()
        e.preventDefault()
        startDragRef.current(o.line!, undefined, e.clientY)
      })
      el.appendChild(body)
      chipBox.current?.appendChild(el)
      let last = ''
      chips.current.push({
        el, price: o.price, update: () => {
          const txt = o.text()
          const cl = o.textCls?.() ?? ''
          const key = txt + cl
          if (key !== last) {
            last = key
            t.textContent = txt
            t.className = `otag-t num ${cl}`
          }
        },
      })
    }
    /** Etichetta fantasma TP / SL accanto all'ingresso: trascinala fuori, o cliccala per una proposta. */
    const ghost = (kind: 'sl' | 'tp', entryLine: DragLine, proposal: number) => {
      const el = document.createElement('div')
      el.className = `otag ghost ${kind}`
      el.title = kind === 'tp' ? 'Trascina per mettere il target (clic: a 2 volte il rischio)' : 'Trascina per mettere lo stop loss (clic: a 1,5 volte il range medio)'
      el.innerHTML = `<div class="otag-body"><div class="otag-in"><span class="otag-grip">${GRIP}</span><span class="otag-q">${kind === 'tp' ? 'TP' : 'SL'}</span></div></div>`
      el.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return
        e.stopPropagation()
        e.preventDefault()
        ghostProposal.current = { kind, price: proposal }
        startDragRef.current(entryLine, kind, e.clientY)
      })
      chipBox.current?.appendChild(el)
      chips.current.push({ el, price: () => entryLine.price, dy: kind === 'tp' ? -30 : 30 })
    }

    if (pos) {
      const dir = pos.side === 'long' ? 1 : -1
      const qtyTxt = fmtQty(pos.qty)
      const entryLine: DragLine = { line: mk(pos.entry, '#ede4d1', LineStyle.Dotted, '', 1), price: pos.entry, kind: 'entry' }
      staticLines.current.push(entryLine.line)
      lines.current.push(entryLine)
      if (pos.liq) staticLines.current.push(mk(pos.liq, '#b8412f', LineStyle.SparseDotted, 'Liq. stimata'))
      tag({
        cls: `entry ${pos.side}`, price: () => entryLine.price, qty: qtyTxt,
        side: { label: pos.side === 'long' ? 'Long' : 'Short', cls: pos.side },
        text: () => `${signed(posRef.current?.upnl ?? 0, 2)} USDT`,
        textCls: () => ((posRef.current?.upnl ?? 0) >= 0 ? 'up' : 'down'),
        remove: { title: 'Chiudi la posizione a mercato', confirm: 'Clicca di nuovo per chiudere', fn: () => link.call('position_action', { account, inst, action: 'close' }).catch((e) => toast({ kind: 'error', title: 'Chiusura non eseguita', body: e.message })) },
        title: 'Trascina verso il guadagno per il target, verso la perdita per lo stop',
      })
      if (pos.sl) {
        const l: DragLine = { line: mk(pos.sl, '#f05d46', LineStyle.Dotted), price: pos.sl, kind: 'sl' }
        lines.current.push(l)
        tag({ cls: 'sl', line: l, price: () => l.price, qty: qtyTxt, text: () => `${signed(pnlAt(l.price, posRef.current ?? pos), 2)} USDT`,
          remove: { title: 'Togli lo stop loss', fn: () => send({ clear_sl: true }) }, title: 'Stop loss: trascina per spostarlo' })
      }
      if (pos.tp) {
        const l: DragLine = { line: mk(pos.tp, '#5cc98a', LineStyle.Dotted), price: pos.tp, kind: 'tp' }
        lines.current.push(l)
        tag({ cls: 'tp', line: l, price: () => l.price, qty: qtyTxt, text: () => `${signed(pnlAt(l.price, posRef.current ?? pos), 2)} USDT`,
          remove: { title: 'Togli il target', fn: () => send({ clear_tp: true }) }, title: 'Target: trascina per spostarlo' })
      }
      // proposte per il clic sulle etichette fantasma: stop a 1,5 volte il range medio, target a 2 volte il rischio
      const mark = pos.mark || pos.entry
      const r = avgRange() * 1.5 || pos.entry * 0.005
      const slProp = roundTick(dir > 0 ? Math.min(pos.entry, mark) - r : Math.max(pos.entry, mark) + r)
      const risk = Math.abs(pos.entry - slProp)
      const tpProp = roundTick(dir > 0 ? Math.max(pos.entry, mark) + 2 * risk : Math.min(pos.entry, mark) - 2 * risk)
      if (!pos.tp) ghost('tp', entryLine, tpProp)
      if (!pos.sl) ghost('sl', entryLine, slProp)
    } else {
      // nessuna posizione: stop e target del prossimo ordine, presi dal ticket
      const last = d.ticker?.last ?? d.candles[d.candles.length - 1]?.c
      const tsl = Number(String(tk.sl).replace(',', '.'))
      const ttp = Number(String(tk.tp).replace(',', '.'))
      if (tsl > 0 && last) {
        const l: DragLine = { line: mk(tsl, 'rgba(240,93,70,0.75)', LineStyle.Dotted), price: tsl, kind: 'tsl' }
        lines.current.push(l)
        tag({ cls: 'sl preview', line: l, price: () => l.price, qty: 'SL', text: () => `prossimo ordine ${fmtPct(l.price / last - 1, 2)}`,
          remove: { title: 'Togli lo stop del prossimo ordine', fn: () => ticket.set({ sl: '' }) } })
      }
      if (ttp > 0 && last) {
        const l: DragLine = { line: mk(ttp, 'rgba(92,201,138,0.75)', LineStyle.Dotted), price: ttp, kind: 'ttp' }
        lines.current.push(l)
        tag({ cls: 'tp preview', line: l, price: () => l.price, qty: 'TP', text: () => `prossimo ordine ${fmtPct(l.price / last - 1, 2)}`,
          remove: { title: 'Togli il target del prossimo ordine', fn: () => ticket.set({ tp: '' }) } })
      }
    }
    for (const o of acc?.orders.filter((o) => o.inst === inst) ?? []) {
      const isStop = o.type === 'stop_market' || (o.type === 'stop_limit' && !o.triggered)
      const price = isStop ? o.trigger! : o.px!
      const name = { market: 'Mercato', limit: 'Limite', stop_market: 'Stop', stop_limit: 'Stop lim.' }[o.type]
      const l: DragLine = { line: mk(price, '#f0b43c', LineStyle.Dashed), price, kind: 'order', orderId: o.id, field: isStop ? 'trigger' : 'px' }
      lines.current.push(l)
      tag({ cls: 'order', line: l, price: () => l.price, qty: fmtQty(o.qty), text: () => name,
        side: { label: o.side === 'buy' ? 'Compra' : 'Vendi', cls: o.side === 'buy' ? 'long' : 'short' },
        remove: { title: 'Annulla l’ordine', fn: () => link.call('cancel', { account, order_id: o.id }) }, title: 'Ordine in attesa: trascina per spostarlo' })
    }
    if (!replay) for (const t of tracked.filter((t) => t.inst === inst)) {
      staticLines.current.push(mk(t.entry_px, 'rgba(179,169,145,0.9)', LineStyle.LargeDashed, `Seguita ${t.side === 'long' ? 'L' : 'S'}`))
    }
    // stop (fisso o mobile) e target suggeriti dal profilo Trend 1h: della posizione seguita (se non c'è già la
    // posizione paper con i suoi livelli) oppure del segnale attivo su questa coppia. Con lo stop mobile il target può mancare.
    if (!replay) {
      const own = tracked.find((t) => t.inst === inst && t.stop != null)
      const sig = active.find((x) => x.inst === inst && x.stop != null)
      const src = own ?? sig
      const trail = src != null && src.target == null
      const show = src && !(pos && pos.sl && (trail || pos.tp))
      if (show) {
        const tf = profileShort(src.profile) ?? '1h'
        const label = own ? `seguita ${tf}` : `segnale ${tf} ${src.side === 'long' ? 'L' : 'S'}`
        staticLines.current.push(mk(src.stop!, 'rgba(240,93,70,0.8)', LineStyle.LargeDashed, `${trail || trailsWithTarget(src.profile) ? 'SL mobile' : 'SL'} ${label}`))
        if (!trail) staticLines.current.push(mk(src.target!, 'rgba(92,201,138,0.8)', LineStyle.LargeDashed, `TP ${label}`))
      }
      // la scala dei prezzi si allarga per far stare in vista stop e target suggeriti; il target dell'AlphaTrend 4h è
      // lontano (spesso 20-35%) e sotto l'ora schiaccerebbe le candele: lì la linea c'è ma la scala non la insegue
      const far = src?.profile === 'alphatrend_4h' && d.barMs < 3_600_000
      const lv = show ? (trail || far ? [src.stop!] : [src.stop!, src.target!]) : []
      a.candles.applyOptions({
        autoscaleInfoProvider: (orig: () => any) => {
          const r = orig()
          if (!r || !lv.length) return r
          return { ...r, priceRange: { minValue: Math.min(r.priceRange.minValue, ...lv), maxValue: Math.max(r.priceRange.maxValue, ...lv) } }
        },
      })
    }
    dirty.current = true
  }, [acc, accountName, tracked, active, replay, store.get().structVersion, tk.sl, tk.tp, linesVer])

  // ------------------------------------------------------------- disegno dei livelli
  useEffect(() => {
    let raf = 0
    let heatTimer: ReturnType<typeof setTimeout> | undefined
    let sig = ''
    const frame = () => {
      raf = requestAnimationFrame(frame)
      const a = api.current
      const d = store.get()
      if (!a || !under.current || !over.current || !d.candles.length) return
      // etichette d'ordine: allineate a destra vicino all'asse, seguono il prezzo anche mentre scorri o zoomi
      if (chips.current.length) {
        const right = a.chart.priceScale('right').width() + 10
        for (const c of chips.current) {
          const y = a.candles.priceToCoordinate(c.price())
          if (y == null) {
            c.el.style.display = 'none'
            continue
          }
          c.el.style.display = ''
          c.el.style.top = `${Math.round(y) - 12 + (c.dy ?? 0)}px`
          c.el.style.right = `${right}px`
          c.update?.()
        }
      }
      const ts = a.chart.timeScale()
      const lr = ts.getVisibleLogicalRange()
      if (!lr) return
      const width = ts.width()
      const paneH = a.chart.panes()[0]?.getHeight() ?? host.current!.clientHeight
      const y1 = a.candles.priceToCoordinate(d.candles[d.candles.length - 1].c)
      const cc = colorsRef.current
      const ccSig = JSON.stringify(cc)
      const s = `${lr.from.toFixed(2)}|${lr.to.toFixed(2)}|${width}|${paneH}|${y1}|${d.version}|${JSON.stringify(indRef.current)}|${JSON.stringify(anchored.current)}|${anchorNew.current}|${anSelRef.current}|${marksVer.current}|${bigRef.current}|${ccSig}|${drawings.get().version}`
      if (s === sig && !dirty.current) return
      sig = s
      dirty.current = false
      const first = d.candles[0].ts
      const barMs = d.barMs
      const pTop = a.candles.coordinateToPrice(0) as number
      const pBot = a.candles.coordinateToPrice(paneH) as number
      const spacing = ts.options().barSpacing
      // logicalToCoordinate accetta solo indici interi: interpoliamo noi le posizioni frazionarie
      const xl = (l: number) => {
        const f = Math.floor(l)
        const x0 = ts.logicalToCoordinate(f as Logical)
        return x0 == null ? null : x0 + (l - f) * spacing
      }
      const m: Mapper = {
        x: (t) => xl((t - first) / barMs),
        xt: (t) => xl((t - first) / barMs - 0.5),
        y: (p) => a.candles.priceToCoordinate(p),
        spacing,
        width,
        height: paneH,
        from: first + Math.floor(lr.from) * barMs,
        to: first + Math.ceil(lr.to) * barMs,
        pMin: Math.min(pTop, pBot),
        pMax: Math.max(pTop, pBot),
      }
      // footprint visibili: le candele di Lightweight Charts si nascondono e le ridisegna il canvas, strette a sinistra
      const fpOn = indRef.current.footprint && spacing >= FP_MIN_SPACING && d.barMs <= 1_800_000
      const vfpOn = !fpOn && indRef.current.volFootprint && spacing >= VFP_MIN_SPACING && d.barMs <= 1_800_000
      const hide = fpOn || vfpOn
      if (`${hide}|${ccSig}` !== candleSig.current) {
        candleSig.current = `${hide}|${ccSig}`
        const clear = 'rgba(0,0,0,0)'
        a.candles.applyOptions(hide
          ? { upColor: clear, downColor: clear, borderUpColor: clear, borderDownColor: clear, wickUpColor: clear, wickDownColor: clear }
          : seriesColors(cc))
      }
      const L: Layers = indRef.current
      const anList = anchorNew.current ? [...anchored.current, anchorNew.current] : anchored.current
      for (const cv of [under.current, over.current]) {
        const dpr = window.devicePixelRatio || 1
        const w = width
        const h = paneH
        if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
          cv.width = Math.round(w * dpr)
          cv.height = Math.round(h * dpr)
          cv.style.width = w + 'px'
          cv.style.height = h + 'px'
        }
        const g = cv.getContext('2d')!
        g.setTransform(dpr, 0, 0, dpr, 0, 0)
        g.clearRect(0, 0, w, h)
      }
      const gu = under.current.getContext('2d')!
      const go = over.current.getContext('2d')!
      // zone della posizione: verde fino al target, rossa fino allo stop (anche mentre li trascini)
      const pos = posRef.current
      if (pos) {
        const yE = m.y(pos.entry)
        const tpL = lines.current.find((l) => l.kind === 'tp')?.price ?? (createdRef.current?.kind === 'tp' ? createdRef.current.price : null)
        const slL = lines.current.find((l) => l.kind === 'sl')?.price ?? (createdRef.current?.kind === 'sl' ? createdRef.current.price : null)
        const x0 = Math.max(0, m.xt(pos.open_ts) ?? 0)
        for (const [p, col] of [[tpL, 'rgba(92,201,138,0.075)'], [slL, 'rgba(240,93,70,0.075)']] as const) {
          if (p == null || yE == null) continue
          const y2 = m.y(p)
          if (y2 == null) continue
          gu.fillStyle = col
          gu.fillRect(x0, Math.min(yE, y2), width - x0, Math.abs(y2 - yE))
        }
      }
      // ogni livello per conto suo: se uno va in errore gli altri si disegnano lo stesso (prima un errore spegneva
      // tutto quello che veniva dopo: bolle, liquidazioni, pivot…)
      const layer = (name: string, fn: () => void) => {
        try {
          fn()
        } catch (err) {
          gu.globalAlpha = go.globalAlpha = 1
          gu.setLineDash([])
          go.setLineDash([])
          if (!layerErr.has(name)) {
            layerErr.add(name)
            console.error(`Indicatore ${name} non disegnato`, err)
          }
        }
      }
      if (L.heatmap) layer('heatmap', () => {
        // con il footprint visibile la heatmap resta sullo sfondo, per non coprire i numeri
        gu.globalAlpha = fpOn ? 0.3 : vfpOn ? 0.55 : 1
        // mentre si scorre i colori si riallineano alla vista ogni tanto: un ultimo ridisegno da fermi
        if (drawHeatmap(gu, d, m)) {
          clearTimeout(heatTimer)
          heatTimer = setTimeout(() => { dirty.current = true }, 450)
        }
        gu.globalAlpha = 1
      })
      if (L.zones || L.walls) layer('liquidità', () => drawZonesAndWalls(gu, d, m, L))
      if (L.profile || L.deltaProfile || L.tpo) layer('profili', () => drawProfiles(gu, d, m, L))
      anBoxes.current = []
      if (anList.length) layer('profili ancorati', () => { anBoxes.current = drawAnchoredProfiles(gu, d, m, anList, anMove.current?.idx ?? anSelRef.current) })
      if (L.sessionStats) layer('sessione', () => drawSessionLines(gu, d, m))
      if (L.footprint && d.barMs <= 1_800_000) layer('footprint', () => drawFootprint(go, d, m, L.fpMode, cc))
      else if (L.volFootprint && d.barMs <= 1_800_000) layer('volume footprint', () => drawVolumeFootprint(go, d, m, cc))
      if (L.bigTrades) layer('big trades', () => drawBigTrades(go, d, m, d.bigThreshold || bigRef.current))
      if (L.icebergs) layer('iceberg', () => drawIcebergs(go, d, m))
      if (L.divergences || L.effort) layer('divergenze', () => drawDivergencesAndEffort(go, d, m, L))
      if (L.vwapBands) layer('bande VWAP', () => drawVwapBands(gu, d, m))
      if (L.prevDay) layer('livelli di ieri', () => drawPrevDay(gu, d, m))
      if (L.emaCloud) layer('EMA cloud', () => drawEmaCloud(gu, d, m))
      if (L.hlAvg) layer('canale medio', () => drawHlAvg(gu, go, d, m))
      if (L.alphaTrend) layer('AlphaTrend', () => drawAlphaTrend(gu, d, m))
      if (L.pivots) layer('pivot', () => drawPivots(go, d, m))
      if (L.liquidations) layer('liquidazioni', () => drawLiquidations(go, d, m))
      if (L.ctx4h) layer('contesto 4h', () => drawContext4h(go, d, m))
      if (indRef.current.tradeMarks) layer('trade', () => {
        const p = posRef.current
        const open: TradeMark[] = p && p.inst === d.inst && p.open_ts
          ? [{ inst: p.inst, side: p.side, openTs: p.open_ts, entry: p.entry, closeTs: null, exit: null, pnl: null, reason: null }] : []
        drawTradeMarks(go, d, m, [...tradeMarks.get(), ...open], exitReason)
      })
      drawDrawings(go, m, drawings.get(), pending.current, d.instrument?.tickSz)
    }
    frame()
    return () => {
      cancelAnimationFrame(raf)
      clearTimeout(heatTimer)
    }
  }, [])

  // ------------------------------------------------------------- interazione: trascinamento linee, ancoraggio, menu
  useEffect(() => {
    const el = wrap.current!
    let drag: DragLine | null = null
    let orig = 0
    let created: IPriceLine | null = null // linea nuova trascinata fuori dall'ingresso
    let createdKind: 'sl' | 'tp' | null = null
    const near = (y: number) => {
      const a = api.current
      if (!a) return null
      // prima stop, target e ordini; l'ingresso solo se non c'è altro sotto il mouse
      const sorted = [...lines.current].sort((p, q) => (p.kind === 'entry' ? 1 : 0) - (q.kind === 'entry' ? 1 : 0))
      for (const l of sorted) {
        const ly = a.candles.priceToCoordinate(l.price)
        if (ly != null && Math.abs(ly - y) < 6) return l
      }
      return null
    }
    const priceAt = (y: number) => {
      const a = api.current!
      const tick = store.get().instrument?.tickSz ?? 0.01
      const p = a.candles.coordinateToPrice(y) as number
      // arrotondato al tick e ai suoi decimali (niente 49455.100000000006)
      return Number((Math.round(p / tick) * tick).toFixed(decimalsFor(tick)))
    }
    const tsAt = (x: number) => {
      const a = api.current!
      const d = store.get()
      const lg = a.chart.timeScale().coordinateToLogical(x)
      if (lg == null || !d.candles.length) return null
      return d.candles[0].ts + Math.round(lg as number) * d.barMs
    }
    const rel = (e: MouseEvent) => {
      const r = host.current!.getBoundingClientRect()
      return { x: e.clientX - r.left, y: e.clientY - r.top }
    }
    // --- disegni: tempo e prezzo del punto sotto il mouse (il tempo cade sull'apertura di una candela)
    const pointAt = (x: number, y: number): [number, number] | null => {
      const t = tsAt(x)
      return t == null ? null : [t, priceAt(y)]
    }
    /** Fibonacci si appoggia da solo al massimo o al minimo della candela vicina (Ctrl premuto: libero). */
    const snapAt = (x: number, y: number, free: boolean): [number, number] | null => {
      const pt = pointAt(x, y)
      const d = store.get()
      if (!pt || free || !d.candles.length) return pt
      const c = d.candles[Math.round((pt[0] - d.candles[0].ts) / d.barMs)]
      if (!c || c.ts !== pt[0]) return pt
      let best: [number, number] = pt
      let dist = 12
      for (const p of [c.h, c.l]) {
        const cy = api.current!.candles.priceToCoordinate(p)
        if (cy != null && Math.abs(cy - y) < dist) {
          dist = Math.abs(cy - y)
          best = [pt[0], p]
        }
      }
      return best
    }
    const lock = (on: boolean) => api.current?.chart.applyOptions({ handleScroll: !on, handleScale: !on })
    const hitDrawing = (x: number, y: number): { id: string; part: DrawDrag['part'] } | null => {
      const a = api.current
      if (!a) return null
      const items = drawings.get().items
      const width = a.chart.timeScale().width()
      for (let i = items.length - 1; i >= 0; i--) {
        const dr = items[i]
        if (dr.kind === 'hline') {
          const ly = a.candles.priceToCoordinate(dr.price!)
          if (ly != null && Math.abs(ly - y) < 6 && x <= width) return { id: dr.id, part: 'move' }
          continue
        }
        const P1 = xy(a, dr.p1!)
        const P2 = xy(a, dr.p2!)
        if (!P1 || !P2) continue
        if (Math.hypot(P1[0] - x, P1[1] - y) < 8) return { id: dr.id, part: 'p1' }
        if (Math.hypot(P2[0] - x, P2[1] - y) < 8) return { id: dr.id, part: 'p2' }
        if (dr.kind === 'fib') {
          // si prende dalle linee dei livelli o da quella fra i due punti: dentro si può ancora scorrere il grafico
          const f = fibStyle(dr)
          const [x0, x1] = fibSpan(P1[0], P2[0], width, f.ext)
          const on = x <= width && x >= x0 - 3 && x <= x1 + 3 && f.levels.some((l) => {
            const ly = l.on ? a.candles.priceToCoordinate(fibPrice(dr.p1![1], dr.p2![1], l.v, f.reverse)) : null
            return ly != null && Math.abs(ly - y) < 5
          })
          if (on || segDist(x, y, P1[0], P1[1], P2[0], P2[1]) < 5) return { id: dr.id, part: 'move' }
          continue
        }
        if (dr.kind === 'rect') {
          if (Math.hypot(P1[0] - x, P2[1] - y) < 8) return { id: dr.id, part: 'q1' }
          if (Math.hypot(P2[0] - x, P1[1] - y) < 8) return { id: dr.id, part: 'q2' }
          // dentro il rettangolo o sul bordo: si sposta tutto
          if (x >= Math.min(P1[0], P2[0]) - 5 && x <= Math.max(P1[0], P2[0]) + 5 && y >= Math.min(P1[1], P2[1]) - 5 && y <= Math.max(P1[1], P2[1]) + 5) return { id: dr.id, part: 'move' }
          continue
        }
        const [L, R] = P1[0] <= P2[0] ? [P1, P2] : [P2, P1]
        const end = R[0] === L[0] ? R : [Math.max(width, R[0]), L[1] + ((R[1] - L[1]) * (Math.max(width, R[0]) - L[0])) / (R[0] - L[0])]
        if (segDist(x, y, L[0], L[1], end[0], end[1]) < 6) return { id: dr.id, part: 'move' }
      }
      return null
    }
    const finishTrend = async () => {
      const p = pending.current
      pending.current = null
      lock(false)
      dirty.current = true
      if (!p) return
      onDrawDoneRef.current()
      const rect = p.kind === 'rect'
      const fib = p.kind === 'fib'
      if (p.p1[0] === p.p2[0] || ((rect || fib) && p.p1[1] === p.p2[1])) {
        toast({ kind: 'error', title: rect ? 'Rettangolo non creato' : fib ? 'Fibonacci non creato' : 'Trendline non creata',
          body: fib ? 'I due punti devono stare su candele e prezzi diversi: di solito il minimo e il massimo del movimento.' : rect ? 'Trascina da un angolo a quello opposto, su almeno due candele e due prezzi diversi.' : 'I due punti devono stare su candele diverse.' }, 3500)
        return
      }
      try {
        const saved = await saveDrawing(fib
          ? { kind: 'fib', p1: p.p1, p2: p.p2, color: '#787b86', alert: false, ...lastFib() }
          : rect
          ? { kind: 'rect', p1: p.p1, p2: p.p2, color: lastColor(), opacity: lastOpacity(), alert: false }
          : { kind: 'trend', p1: p.p1, p2: p.p2, color: lastColor(), alert: true })
        drawings.select(saved.id)
      } catch (err: any) {
        toast({ kind: 'error', title: rect ? 'Rettangolo non salvato' : fib ? 'Fibonacci non salvato' : 'Trendline non salvata', body: err.message })
      }
    }
    const position = () => {
      const s = getState()
      const account = activeAccount(s)
      return { account, inst: store.get().inst, pos: s.paper[account]?.positions.find((p) => p.inst === store.get().inst) }
    }
    let forced: 'sl' | 'tp' | null = null
    let moved = false
    let startY = 0
    startDragRef.current = (l: DragLine, f?: 'sl' | 'tp', clientY?: number) => {
      startY = clientY ?? -1e9
      drag = l
      orig = l.price
      forced = f ?? null
      moved = false
      dragging.current = true
      api.current!.chart.applyOptions({ handleScroll: false, handleScale: false })
    }
    const endDrag = () => {
      drag = null
      forced = null
      createdRef.current = null
      dragging.current = false
      api.current?.chart.applyOptions({ handleScroll: true, handleScale: true })
    }
    // zona evidenziata di un profilo (tutta l'altezza): un clic lì apre il menu, trascinare scorre il grafico
    const hitAnchoredZone = (x: number) => {
      for (let i = anBoxes.current.length - 1; i >= 0; i--) {
        const b = anBoxes.current[i]
        if (x >= b.zx0 && x <= b.zx1) return b.idx
      }
      return null
    }
    let zoneClick: { idx: number; cx: number; cy: number } | null = null
    const hitAnchored = (x: number, y: number) => {
      for (let i = anBoxes.current.length - 1; i >= 0; i--) {
        const b = anBoxes.current[i]
        if (x >= b.x0 && x <= b.x1 && y >= b.y0 - 3 && y <= b.y1 + 3) return b.idx
      }
      return null
    }
    // sposta un profilo di un numero intero di candele, in base a dove sta il mouse
    const followAnchored = (x: number) => {
      const mv = anMove.current
      if (!mv) return
      const t = tsAt(x)
      if (t == null) return
      const dt = t - mv.t0
      const next = [...anchored.current]
      next[mv.idx] = [mv.orig[0] + dt, mv.orig[1] + dt]
      anchored.current = next
      dirty.current = true
    }
    const down = (e: MouseEvent) => {
      if (e.button !== 0) return
      if ((e.target as HTMLElement).closest?.('.otag, .draw-bar, .an-menu')) return // etichette e barre gestiscono da sole i clic
      const { x, y } = rel(e)
      if (anMove.current?.follow) {
        // "Sposta" dal menu: il clic lascia il profilo dove sta
        const mv = anMove.current
        anMove.current = null
        setAnFollow(false)
        followAnchored(x)
        onAnchoredChangeRef.current([...anchored.current])
        if (mv) dirty.current = true
        e.preventDefault()
        e.stopPropagation()
        return
      }
      if (anchorToolRef.current) {
        const t = tsAt(x)
        if (t != null) {
          anchorDrag.current = t
          anchorNew.current = [t, t + store.get().barMs] // intervallo in orari assoluti: [inizio, fine)
          api.current!.chart.applyOptions({ handleScroll: false, handleScale: false })
          e.preventDefault()
          e.stopPropagation()
        }
        return
      }
      const tool = drawToolRef.current
      if (tool) {
        const pt = tool === 'fib' ? snapAt(x, y, e.ctrlKey || e.metaKey) : pointAt(x, y)
        e.preventDefault()
        e.stopPropagation()
        if (!pt) return
        if (tool === 'hline') {
          onDrawDoneRef.current()
          saveDrawing({ kind: 'hline', price: pt[1], color: lastColor(), alert: true })
            .then((saved) => drawings.select(saved.id))
            .catch((err) => toast({ kind: 'error', title: 'Linea non salvata', body: err.message }))
          return
        }
        if (pending.current?.click) {
          pending.current.p2 = pt
          finishTrend()
          return
        }
        pending.current = { kind: tool, p1: pt, p2: pt, x0: x, y0: y, click: false }
        lock(true)
        dirty.current = true
        return
      }
      const l = near(y)
      if (!l) {
        const ai = hitAnchored(x, y)
        if (ai != null) {
          const t = tsAt(x)
          if (t != null) {
            anMove.current = { idx: ai, t0: t, orig: anchored.current[ai], x0: x, moved: false, follow: false }
            lock(true)
            dirty.current = true
          }
          e.preventDefault()
          e.stopPropagation()
          return
        }
        const hit = hitDrawing(x, y)
        if (hit) {
          const orig = drawings.get().items.find((q) => q.id === hit.id)!
          const pt = pointAt(x, y)
          drawings.select(hit.id)
          if (pt) {
            drawDrag.current = { id: hit.id, part: hit.part, ts: pt[0], price: (api.current!.candles.coordinateToPrice(y) as number), orig, moved: false, x0: x, y0: y }
            lock(true)
          }
          e.preventDefault()
          e.stopPropagation()
          return
        }
        drawings.select(null)
        const zi = hitAnchoredZone(x)
        // non blocca il grafico: se al rilascio il mouse non si è mosso è un clic sul profilo
        zoneClick = zi != null ? { idx: zi, cx: e.clientX, cy: e.clientY } : null
      }
      if (l) {
        drag = l
        startY = e.clientY
        moved = false
        orig = l.price
        dragging.current = true
        api.current!.chart.applyOptions({ handleScroll: false, handleScale: false })
        e.preventDefault()
        e.stopPropagation()
      }
    }
    const move = (e: MouseEvent) => {
      const { x, y } = rel(e)
      if (pending.current) {
        const pt = pending.current.kind === 'fib' ? snapAt(x, y, e.ctrlKey || e.metaKey) : pointAt(x, y)
        if (pt) pending.current.p2 = pt
        dirty.current = true
        return
      }
      const dd = drawDrag.current
      if (dd) {
        if (!dd.moved && Math.hypot(x - dd.x0, y - dd.y0) < 4) return
        dd.moved = true
        const o = dd.orig
        const pt = o.kind === 'fib' && dd.part !== 'move' ? snapAt(x, y, e.ctrlKey || e.metaKey) : pointAt(x, y)
        if (!pt) return
        let next: Drawing
        if (o.kind === 'hline') next = { ...o, price: pt[1] }
        else if (dd.part === 'move') {
          const tick = store.get().instrument?.tickSz ?? 0.01
          const dt = pt[0] - dd.ts
          const dp = (api.current!.candles.coordinateToPrice(y) as number) - dd.price
          const sh = (q: [number, number]): [number, number] => [q[0] + dt, Number((Math.round((q[1] + dp) / tick) * tick).toFixed(decimalsFor(tick)))]
          next = { ...o, p1: sh(o.p1!), p2: sh(o.p2!) }
        } else if (dd.part === 'q1') next = { ...o, p1: [pt[0], o.p1![1]], p2: [o.p2![0], pt[1]] }
        else if (dd.part === 'q2') next = { ...o, p1: [o.p1![0], pt[1]], p2: [pt[0], o.p2![1]] }
        else next = { ...o, [dd.part]: pt }
        drawings.local(next)
        dirty.current = true
        return
      }
      if (anchorDrag.current != null) {
        const t = tsAt(x)
        if (t != null) anchorNew.current = [Math.min(anchorDrag.current, t), Math.max(anchorDrag.current, t) + store.get().barMs]
        dirty.current = true
        return
      }
      const mv = anMove.current
      if (mv) {
        if (!mv.follow && !mv.moved && Math.abs(x - mv.x0) < 4) return
        mv.moved = true
        followAnchored(x)
        return
      }
      if (drag) {
        // sotto i 4 pixel è ancora un clic, non un trascinamento
        if (!moved && Math.abs(e.clientY - startY) < 4) return
        const p = priceAt(y)
        moved = true
        const a = api.current!
        const { pos } = position()
        if (drag.kind === 'entry') {
          // trascinando fuori dall'ingresso nasce uno stop (lato perdita) o un target (lato guadagno)
          if (!pos || Math.abs(p - drag.price) < 1e-12) return
          const gain = pos.side === 'long' ? p > pos.entry : p < pos.entry
          const kind = gain ? 'tp' : 'sl'
          if (createdKind !== kind && created) {
            a.candles.removePriceLine(created)
            created = null
          }
          if (!created) {
            createdKind = kind
            created = a.candles.createPriceLine({
              price: p, color: kind === 'sl' ? '#f05d46' : '#5cc98a', lineStyle: LineStyle.Dashed, lineWidth: 2,
              axisLabelVisible: true, axisLabelColor: kind === 'sl' ? '#f05d46' : '#5cc98a', axisLabelTextColor: '#11100e', title: '',
            })
          }
          created.applyOptions({ price: p, title: sltpTitle(kind, p, pos) })
          createdRef.current = { kind, price: p }
          dirty.current = true
          return
        }
        drag.price = p
        drag.line.applyOptions({ price: p })
        dirty.current = true
        return
      }
      if ((e.target as HTMLElement).closest?.('.otag, .draw-bar')) {
        el.style.cursor = ''
        return
      }
      const hit = near(y)
      const dh = hit || drawToolRef.current ? null : hitDrawing(x, y)
      const ah = hit || dh || anchorToolRef.current || drawToolRef.current ? null : hitAnchored(x, y)
      el.style.cursor = anchorToolRef.current || drawToolRef.current ? 'crosshair' : hit ? (hit.kind === 'entry' ? 'row-resize' : 'ns-resize')
        : ah != null ? 'grab'
        : dh ? (dh.part === 'move' ? (drawings.get().items.find((q) => q.id === dh.id)?.kind === 'hline' ? 'ns-resize' : 'move') : 'grab') : ''
    }
    const up = async (e: MouseEvent) => {
      const zc = zoneClick
      zoneClick = null
      if (zc && !anMove.current && !anchorDrag.current && Math.hypot(e.clientX - zc.cx, e.clientY - zc.cy) < 4 && anchored.current[zc.idx]) {
        setAnSel({ idx: zc.idx, x: e.clientX, y: e.clientY })
        dirty.current = true
        return
      }
      if (pending.current) {
        const { x, y } = rel(e)
        // trascinato: la trendline finisce qui; solo un clic: il secondo punto si mette con un altro clic
        if (Math.hypot(x - pending.current.x0, y - pending.current.y0) > 5) finishTrend()
        else pending.current.click = true
        return
      }
      const dd = drawDrag.current
      if (dd) {
        drawDrag.current = null
        lock(false)
        if (!dd.moved) return
        const cur = drawings.get().items.find((q) => q.id === dd.id)
        if (!cur) return
        try {
          await saveDrawing(cur)
        } catch (err: any) {
          drawings.local(dd.orig)
          toast({ kind: 'error', title: cur.kind === 'rect' ? 'Rettangolo non spostato' : cur.kind === 'fib' ? 'Fibonacci non spostato' : 'Linea non spostata', body: err.message })
        }
        return
      }
      if (anchorDrag.current != null) {
        anchorDrag.current = null
        api.current?.chart.applyOptions({ handleScroll: true, handleScale: true })
        const nw = anchorNew.current
        anchorNew.current = null
        if (nw) {
          anchored.current = [...anchored.current, nw]
          onAnchoredChangeRef.current(anchored.current)
        }
        onAnchorDoneRef.current()
        return
      }
      const mv = anMove.current
      if (mv && !mv.follow) {
        anMove.current = null
        lock(false)
        if (mv.moved) onAnchoredChangeRef.current([...anchored.current])
        else setAnSel({ idx: mv.idx, x: e.clientX, y: e.clientY }) // solo un clic: menu Sposta / Rimuovi
        dirty.current = true
        return
      }
      if (!drag) return
      const l = drag
      const { account, inst } = position()
      if (l.kind === 'entry') {
        let kind = createdKind
        let p = created ? (created.options().price as number) : null
        // clic su un'etichetta fantasma senza trascinare: usa la proposta
        if (!moved && forced && ghostProposal.current?.kind === forced) {
          kind = forced
          p = ghostProposal.current.price
        }
        if (created) api.current?.candles.removePriceLine(created)
        created = null
        createdKind = null
        endDrag()
        if (kind && p != null) {
          try {
            await link.call('sltp', { account, inst, [kind]: p })
          } catch (err: any) {
            toast({ kind: 'error', title: kind === 'sl' ? 'Stop non applicato' : 'Target non applicato', body: err.message })
          }
        }
        setLinesVer((v) => v + 1)
        return
      }
      endDrag()
      try {
        if (l.kind === 'order') await link.call('modify', { account, order_id: l.orderId, [l.field!]: l.price })
        else if (l.kind === 'tsl') ticket.set({ sl: fixP(l.price) })
        else if (l.kind === 'ttp') ticket.set({ tp: fixP(l.price) })
        else await link.call('sltp', { account, inst, [l.kind]: l.price })
      } catch (err: any) {
        toast({ kind: 'error', title: 'Modifica non applicata', body: err.message })
        l.price = orig
        l.line.applyOptions({ price: orig })
      }
      setLinesVer((v) => v + 1)
    }
    const ctx = (e: MouseEvent) => {
      e.preventDefault()
      const { y } = rel(e)
      setMenu({ x: e.clientX, y: e.clientY, price: priceAt(y) })
    }
    const key = (e: KeyboardEvent) => {
      const tgt = e.target as HTMLElement
      if (tgt?.closest?.('input, textarea, select, [contenteditable]')) return
      if (e.key === 'Escape') {
        const mv = anMove.current
        if (mv) {
          // annulla lo spostamento: il profilo torna dov'era
          const next = [...anchored.current]
          next[mv.idx] = mv.orig
          anchored.current = next
          anMove.current = null
          setAnFollow(false)
          lock(false)
          dirty.current = true
        }
        if (pending.current) {
          pending.current = null
          lock(false)
          dirty.current = true
        }
        drawings.select(null)
      }
      const sel = drawings.get().selected
      if (sel && (e.key === 'Delete' || e.key === 'Backspace')) {
        e.preventDefault()
        deleteDrawing(sel).catch((err) => toast({ kind: 'error', title: 'Linea non eliminata', body: err.message }))
      }
    }
    window.addEventListener('keydown', key)
    el.addEventListener('mousedown', down, true)
    window.addEventListener('mousemove', move)
    window.addEventListener('mouseup', up)
    el.addEventListener('contextmenu', ctx)
    return () => {
      el.removeEventListener('mousedown', down, true)
      window.removeEventListener('mousemove', move)
      window.removeEventListener('mouseup', up)
      window.removeEventListener('keydown', key)
      el.removeEventListener('contextmenu', ctx)
    }
  }, [])

  // etichette sull'asse dei prezzi per le linee orizzontali (la linea la disegna il canvas)
  useEffect(() => {
    const a = api.current
    if (!a) return
    for (const l of drawTags.current) a.candles.removePriceLine(l)
    drawTags.current = dw.items.filter((x) => x.kind === 'hline').map((x) => a.candles.createPriceLine({
      price: x.price!, color: x.color, lineVisible: false, axisLabelVisible: true, axisLabelColor: x.color, axisLabelTextColor: '#11100e', title: '',
    }))
    dirty.current = true
  }, [dw.items])
  useEffect(() => {
    // strumento spento a metà trendline (Esc o pulsante): si annulla
    if (drawTool || !pending.current) return
    pending.current = null
    api.current?.chart.applyOptions({ handleScroll: true, handleScale: true })
    dirty.current = true
  }, [drawTool])

  const anchorToolRef = useRef(anchorTool)
  anchorToolRef.current = anchorTool
  const onAnchorDoneRef = useRef(onAnchorDone)
  onAnchorDoneRef.current = onAnchorDone
  const onAnchoredChangeRef = useRef(onAnchoredChange)
  onAnchoredChangeRef.current = onAnchoredChange
  useEffect(() => {
    // il pannello è la fonte: menu "Profilo ancorato", rimozione, cambio coppia
    if (anchorDrag.current != null || anMove.current) return
    anchored.current = anchoredRanges
    setAnSel(null)
    dirty.current = true
  }, [anchoredRanges])

  // trade presi sul conto attivo (paper, replay o reale): si rileggono a ogni operazione chiusa
  const journalVer = useStore((s) => s.journalVersion)
  useEffect(() => {
    if (!ind.tradeMarks) return
    let alive = true
    loadTradeMarks(accountName).then(() => {
      if (!alive) return
      marksVer.current++
      dirty.current = true
    })
    return () => {
      alive = false
    }
  }, [accountName, journalVer, ind.tradeMarks])
  useEffect(() => {
    if (accountName === 'okx_real') rememberSlTp(acc?.positions)
  }, [accountName, acc])

  const anAction = (what: 'move' | 'remove') => {
    const sel = anSel
    setAnSel(null)
    if (!sel || !anchored.current[sel.idx]) return
    if (what === 'remove') {
      anchored.current = anchored.current.filter((_, i) => i !== sel.idx)
      onAnchoredChange(anchored.current)
      dirty.current = true
      return
    }
    // il profilo segue il mouse (di candela in candela) finché non clicchi
    const r = host.current!.getBoundingClientRect()
    const lg = api.current?.chart.timeScale().coordinateToLogical(sel.x - r.left)
    const d0 = store.get()
    if (lg == null || !d0.candles.length) return
    anMove.current = { idx: sel.idx, t0: d0.candles[0].ts + Math.round(lg as number) * d0.barMs, orig: anchored.current[sel.idx], x0: sel.x - r.left, moved: true, follow: true }
    setAnFollow(true)
    dirty.current = true
  }

  const d = store.get()
  const tick = d.instrument?.tickSz

  return (
    <div className="chart-wrap" ref={wrap}>
      <canvas ref={under} className="chart-layer under" aria-hidden="true" />
      <div ref={host} className="chart-host" />
      <canvas ref={over} className="chart-layer over" aria-hidden="true" />
      <div ref={chipBox} className="trade-chips" />
      {legend && (
        <div className="chart-legend num">
          <span>A <b>{fmtPx(legend.o, tick)}</b></span>
          <span>Max <b>{fmtPx(legend.h, tick)}</b></span>
          <span>Min <b>{fmtPx(legend.l, tick)}</b></span>
          <span>C <b className={legend.c >= legend.o ? 'up' : 'down'}>{fmtPx(legend.c, tick)}</b></span>
          {ind.ema && <span>EMA{P().emaLen} <b>{fmtPx(legend.ema, tick)}</b></span>}
          {ind.vwap && <span style={{ color: 'var(--vwap)' }}>VWAP <b>{fmtPx(legend.vwap, tick)}</b></span>}
        </div>
      )}
      {menu && <ChartMenu {...menu} onClose={() => setMenu(null)} />}
      {anSel && (
        <Popover anchor={{ x: anSel.x, y: anSel.y }} onClose={() => setAnSel(null)}>
          <div className="menu an-menu" role="menu">
            <div className="menu-group label">Profilo ancorato {anchoredRanges[anSel.idx] ? romeFull.format(anchoredRanges[anSel.idx][0]) : ''}</div>
            <button className="menu-item" onClick={() => anAction('move')}><span>Sposta</span><span className="hint">segue il mouse, clic per lasciarlo</span></button>
            <button className="menu-item" onClick={() => anAction('remove')}><span className="down">Rimuovi</span><span className="hint">solo questo</span></button>
          </div>
        </Popover>
      )}
      {anFollow && <div className="chart-hint">Muovi il mouse e clicca per lasciare il profilo · Esc per annullare</div>}
      {selDraw?.kind === 'fib' ? <FibBar key={selDraw.id} item={selDraw} tick={tick} /> : <DrawBar item={selDraw} tick={tick} />}
    </div>
  )
}

/** Barra del Fibonacci selezionato: livelli, inverti, opacità, elimina. */
function FibBar({ item, tick }: { item: Drawing; tick?: number }) {
  const [ed, setEd] = useState<DOMRect | null>(null)
  const close = useCallback(() => setEd(null), [])
  const f = fibStyle(item)
  const current = () => drawings.get().items.find((x) => x.id === item.id) ?? item
  const live = (p: Partial<FibStyle>) => {
    drawings.local({ ...current(), ...p })
    // il colore si salva quando smetti di muoverti nel selettore
    clearTimeout(colorTimer)
    if (p.levels) colorTimer = setTimeout(() => save({}), 400)
  }
  const save = (p: Partial<FibStyle>) => {
    const next = { ...current(), ...p }
    drawings.local(next)
    rememberFib(fibStyle(next))
    saveDrawing(next).catch((e) => toast({ kind: 'error', title: 'Fibonacci non aggiornato', body: e.message }))
  }
  const op = Math.round(f.opacity * 100)
  return (
    <div className="draw-bar" role="toolbar" aria-label="Fibonacci selezionato" onMouseDown={(e) => e.stopPropagation()}>
      <span className="draw-name num">Fibonacci {fmtPx(item.p1![1], tick)} → {fmtPx(item.p2![1], tick)}</span>
      <button className={`btn ghost sm ${ed ? 'on' : ''}`} title="Livelli, colori, estensione delle linee" onClick={(e) => setEd(ed ? null : e.currentTarget.getBoundingClientRect())}>
        <SlidersHorizontal size={13} /> <span>Livelli</span>
      </button>
      <button className={`btn ghost sm ${f.reverse ? 'on' : ''}`} title="Scambia lo 0 e l’1" onClick={() => save({ reverse: !f.reverse })}>
        <ArrowUpDown size={13} /> <span>Inverti</span>
      </button>
      <label className="draw-opacity" title="Opacità del riempimento">
        <span className="faint">Opacità</span>
        <input type="range" min={0} max={60} step={2} value={op} aria-label="Opacità del riempimento"
          onChange={(e) => live({ opacity: Number(e.target.value) / 100 })} onPointerUp={() => save({})} onKeyUp={() => save({})} />
        <span className="num draw-op-val">{op}%</span>
      </label>
      <button className="btn ghost sm" title="Elimina il Fibonacci (tasto Canc)" aria-label="Elimina il Fibonacci"
        onClick={() => deleteDrawing(item.id).catch((e) => toast({ kind: 'error', title: 'Fibonacci non eliminato', body: e.message }))}>
        <Trash2 size={13} />
      </button>
      {ed && <Popover anchor={ed} onClose={close} width={250}><FibEditor value={f} onLive={live} onSave={save} /></Popover>}
    </div>
  )
}

let colorTimer: ReturnType<typeof setTimeout> | undefined

/** Barra del disegno selezionato: avviso sì/no (linee), colore, opacità (rettangoli), elimina. */
function DrawBar({ item, tick }: { item: Drawing | null; tick?: number }) {
  if (!item) return null
  const save = (patch: Partial<Drawing>) =>
    saveDrawing({ ...item, ...patch }).catch((e) => toast({ kind: 'error', title: 'Linea non aggiornata', body: e.message }))
  const name = item.kind === 'hline' ? `Linea ${fmtPx(item.price!, tick)}` : item.kind === 'rect'
    ? `Rettangolo ${fmtPx(Math.min(item.p1![1], item.p2![1]), tick)} – ${fmtPx(Math.max(item.p1![1], item.p2![1]), tick)}` : 'Trendline'
  const fired = !item.alert && item.fired_ts
  const rect = item.kind === 'rect'
  const op = Math.round((item.opacity ?? 0.2) * 100)
  const pickColor = (c: string) => {
    localStorage.setItem('drawColor', c)
    save({ color: c })
  }
  // opacità: si vede subito mentre trascini il cursore, si salva quando lo lasci
  const setOp = (v: number) => drawings.local({ ...item, opacity: v / 100 })
  const saveOp = () => {
    const cur = drawings.get().items.find((x) => x.id === item.id)
    if (!cur) return
    localStorage.setItem('rectOpacity', String(cur.opacity ?? 0.2))
    save({ opacity: cur.opacity })
  }
  return (
    <div className="draw-bar" role="toolbar" aria-label="Linea selezionata" onMouseDown={(e) => e.stopPropagation()}>
      <span className="draw-name num">{name}</span>
      {!rect && <button className={`btn ghost sm ${item.alert ? 'on' : ''}`} onClick={() => save({ alert: !item.alert })}
        title={item.alert ? 'Avviso attivo: notifica e suono quando il prezzo tocca la linea (una volta sola). Clic per spegnerlo' : 'Attiva l’avviso: notifica quando il prezzo tocca la linea'}>
        {item.alert ? <Bell size={13} /> : <BellOff size={13} />}
        <span>{item.alert ? 'Avviso attivo' : fired ? 'Riattiva avviso' : 'Avviso spento'}</span>
      </button>}
      {fired && <span className="faint draw-fired num">scattato {romeFull.format(item.fired_ts!)} a {fmtPx(item.fired_px!, tick)}</span>}
      <span className="draw-colors">
        {DRAW_COLORS.map((c) => (
          <button key={c} className={`draw-swatch ${c === item.color ? 'on' : ''}`} style={{ background: c }} aria-label={`Colore ${c}`}
            onClick={() => pickColor(c)} />
        ))}
        <label className={`draw-swatch draw-custom ${DRAW_COLORS.includes(item.color) ? '' : 'on'}`} title="Altro colore" style={DRAW_COLORS.includes(item.color) ? undefined : { background: item.color }}>
          <input type="color" value={item.color} aria-label="Scegli un altro colore" onChange={(e) => {
            // si vede subito; si salva quando smetti di muoverti nel selettore
            const c = e.target.value.toLowerCase()
            drawings.local({ ...item, color: c })
            clearTimeout(colorTimer)
            colorTimer = setTimeout(() => pickColor(c), 400)
          }} />
        </label>
      </span>
      {rect && (
        <label className="draw-opacity" title="Opacità del riempimento">
          <span className="faint">Opacità</span>
          <input type="range" min={5} max={100} step={5} value={op} aria-label="Opacità del rettangolo"
            onChange={(e) => setOp(Number(e.target.value))} onPointerUp={saveOp} onKeyUp={saveOp} />
          <span className="num draw-op-val">{op}%</span>
        </label>
      )}
      <button className="btn ghost sm" title={rect ? 'Elimina il rettangolo (tasto Canc)' : 'Elimina la linea (tasto Canc)'} aria-label={rect ? 'Elimina il rettangolo' : 'Elimina la linea'}
        onClick={() => deleteDrawing(item.id).catch((e) => toast({ kind: 'error', title: 'Linea non eliminata', body: e.message }))}>
        <Trash2 size={13} />
      </button>
    </div>
  )
}

function lastColor() {
  const c = localStorage.getItem('drawColor')
  return c && DRAW_COLORS.includes(c) ? c : DRAW_COLORS[0]
}

/** Coordinate sullo schermo di un punto [ts, prezzo] (anche tra due candele o oltre l'ultima). */
function xy(a: { chart: IChartApi; candles: ISeriesApi<'Candlestick'> }, [ts, price]: [number, number]): [number, number] | null {
  const d = store.get()
  if (!d.candles.length) return null
  const ts0 = a.chart.timeScale()
  const l = (ts - d.candles[0].ts) / d.barMs
  const f = Math.floor(l)
  const x0 = ts0.logicalToCoordinate(f as Logical)
  const y = a.candles.priceToCoordinate(price)
  return x0 == null || y == null ? null : [x0 + (l - f) * ts0.options().barSpacing, y]
}

function segDist(px: number, py: number, x1: number, y1: number, x2: number, y2: number) {
  const dx = x2 - x1
  const dy = y2 - y1
  const len = dx * dx + dy * dy
  const t = len ? Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / len)) : 0
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
}

/** Linee disegnate: orizzontali da bordo a bordo, trendline dal primo punto verso destra. */
function drawDrawings(g: CanvasRenderingContext2D, m: Mapper, st: ReturnType<typeof drawings.get>, pend: Pending | null, tick?: number) {
  const P = (q: [number, number]) => {
    const x = m.x(q[0])
    const y = m.y(q[1])
    return x == null || y == null ? null : [x, y] as [number, number]
  }
  const dot = (x: number, y: number, color: string) => {
    g.beginPath()
    g.arc(x, y, 4, 0, Math.PI * 2)
    g.fillStyle = '#11100e'
    g.fill()
    g.lineWidth = 1.5
    g.strokeStyle = color
    g.stroke()
  }
  g.save()
  g.font = '600 10px Archivo, system-ui, sans-serif'
  for (const d of st.items) {
    const sel = d.id === st.selected
    const fired = !d.alert && d.fired_ts != null
    g.globalAlpha = fired ? 0.55 : 1
    g.strokeStyle = d.color
    g.lineWidth = sel ? 2 : 1.5
    g.setLineDash(fired ? [5, 4] : [])
    let tagY: number | null = null
    if (d.kind === 'fib') {
      drawFib(g, m, { p1: d.p1!, p2: d.p2!, ...fibStyle(d) }, d.color, sel, tick)
      const A = P(d.p1!)
      const B = P(d.p2!)
      if (sel && A && B) {
        dot(A[0], A[1], d.color)
        dot(B[0], B[1], d.color)
      }
      continue
    }
    if (d.kind === 'rect') {
      const A = P(d.p1!)
      const B = P(d.p2!)
      if (!A || !B) continue
      const x0 = Math.min(A[0], B[0])
      const y0 = Math.min(A[1], B[1])
      const w = Math.abs(B[0] - A[0])
      const h = Math.abs(B[1] - A[1])
      g.fillStyle = hexA(d.color, d.opacity ?? 0.2)
      g.fillRect(x0, y0, w, h)
      g.strokeStyle = hexA(d.color, Math.min(1, 0.35 + (d.opacity ?? 0.2)))
      g.lineWidth = sel ? 1.5 : 1
      g.strokeRect(Math.round(x0) + 0.5, Math.round(y0) + 0.5, Math.round(w), Math.round(h))
      if (sel) {
        for (const [cx, cy] of [[A[0], A[1]], [B[0], B[1]], [A[0], B[1]], [B[0], A[1]]]) dot(cx, cy, d.color)
      }
      continue
    }
    if (d.kind === 'hline') {
      const y = m.y(d.price!)
      if (y == null) continue
      g.beginPath()
      g.moveTo(0, Math.round(y) + 0.5)
      g.lineTo(m.width, Math.round(y) + 0.5)
      g.stroke()
      tagY = y
      if (sel) dot(m.width / 2, y, d.color)
    } else {
      const A = P(d.p1!)
      const B = P(d.p2!)
      if (!A || !B) continue
      const [L, R] = A[0] <= B[0] ? [A, B] : [B, A]
      const xe = Math.max(m.width, R[0])
      const slope = R[0] === L[0] ? 0 : (R[1] - L[1]) / (R[0] - L[0])
      g.beginPath()
      g.moveTo(L[0], L[1])
      g.lineTo(xe, L[1] + slope * (xe - L[0]))
      g.stroke()
      const xt = m.width - 8
      if (xt > L[0]) tagY = L[1] + slope * (xt - L[0])
      if (sel) {
        g.setLineDash([])
        dot(A[0], A[1], d.color)
        dot(B[0], B[1], d.color)
      }
    }
    // etichetta a destra: stato dell'avviso
    if (tagY != null && tagY > 8 && tagY < m.height - 8 && (d.alert || fired)) {
      const txt = d.alert ? `Avviso${d.kind === 'trend' ? ' ' + fmtPx(linePrice(d, Date.now())!, tick) : ''}` : 'Scattato'
      const w = g.measureText(txt).width + 10
      const x = m.width - 8 - w
      g.setLineDash([])
      g.globalAlpha = fired ? 0.7 : 1
      g.fillStyle = d.color
      g.beginPath()
      g.roundRect(x, tagY - 16, w, 13, 3)
      g.fill()
      g.fillStyle = '#11100e'
      g.textBaseline = 'middle'
      g.fillText(txt, x + 5, tagY - 9.5)
    }
  }
  if (pend) {
    const A = P(pend.p1)
    const B = P(pend.p2)
    if (A && B) {
      const c = lastColor()
      g.globalAlpha = 1
      g.setLineDash([4, 3])
      g.strokeStyle = c
      g.lineWidth = 1.5
      if (pend.kind === 'fib') drawFib(g, m, { p1: pend.p1, p2: pend.p2, ...lastFib() }, '#787b86', true, tick)
      else if (pend.kind === 'rect') {
        g.fillStyle = hexA(c, lastOpacity())
        g.fillRect(Math.min(A[0], B[0]), Math.min(A[1], B[1]), Math.abs(B[0] - A[0]), Math.abs(B[1] - A[1]))
        g.strokeRect(Math.min(A[0], B[0]), Math.min(A[1], B[1]), Math.abs(B[0] - A[0]), Math.abs(B[1] - A[1]))
      } else {
        g.beginPath()
        g.moveTo(A[0], A[1])
        g.lineTo(B[0], B[1])
        g.stroke()
      }
      g.setLineDash([])
      dot(A[0], A[1], c)
      dot(B[0], B[1], c)
    }
  }
  g.restore()
}

function compactUsd(v: number) {
  const a = Math.abs(v)
  if (a >= 1e9) return (v / 1e9).toFixed(2).replace('.', ',') + ' Mld'
  if (a >= 1e6) return (v / 1e6).toFixed(1).replace('.', ',') + ' M'
  if (a >= 1e3) return (v / 1e3).toFixed(0) + ' k'
  return v.toFixed(0)
}

/** Prezzo come testo per il ticket, con i decimali dello strumento. */
function fixP(p: number) {
  return p.toFixed(decimalsFor(store.get().instrument?.tickSz ?? 0.01))
}

/** Titolo di stop e target: guadagno o perdita in USDT e in % se il prezzo arriva lì. */
function sltpTitle(kind: 'sl' | 'tp', price: number, pos: { side: string; entry: number; qty: number; margin: number }) {
  const pnl = (price - pos.entry) * pos.qty * (pos.side === 'long' ? 1 : -1)
  const roe = pos.margin ? pnl / pos.margin : 0
  return `${kind === 'sl' ? 'Stop' : 'Target'} ${signed(pnl, 2)} USDT (${fmtPct(roe, 1)})`
}

const layerErr = new Set<string>()

function toBar(c: { ts: number; o: number; h: number; l: number; c: number }) {
  return { time: T(c.ts), open: c.o, high: c.h, low: c.l, close: c.c }
}
function toVol(c: { ts: number; o: number; c: number; vol: number }) {
  return { time: T(c.ts), value: c.vol, color: (c.c >= c.o ? pcol('volUpColor') : pcol('volDnColor')) + P().volAlpha / 100 + ')' }
}
/** Spessore per Lightweight Charts (interi da 1 a 4). */
function lw(v: number) {
  return Math.max(1, Math.min(4, Math.round(v || 1))) as 1 | 2 | 3 | 4
}
/** Stile linea dei parametri (0 continua, 1 tratteggiata, 2 punteggiata) → Lightweight Charts. */
function ls(v: number) {
  return v === 1 ? LineStyle.Dashed : v === 2 ? LineStyle.Dotted : LineStyle.Solid
}
function line(ts: number, v: number | null | undefined) {
  return v == null || !isFinite(v) ? { time: T(ts) } : { time: T(ts), value: v }
}

/** Menu del tasto destro: ordini paper al prezzo indicato. */
function ChartMenu({ x, y, price, onClose }: { x: number; y: number; price: number; onClose: () => void }) {
  const s = getState()
  const account = activeAccount(s)
  const d: ChartData = store.get()
  const inst = d.inst
  const last = d.ticker?.last ?? d.candles[d.candles.length - 1]?.c ?? price
  const pos = s.paper[account]?.positions.find((p) => p.inst === inst)
  const usd = ticket.get().usd
  const q = usd / price
  const tick = d.instrument?.tickSz
  const above = price > last
  const send = async (args: Record<string, any>) => {
    onClose()
    let order: Record<string, any> = { account, inst, qty: q, ...args }
    if (account === 'okx_real') {
      if (s.paper.okx_real?.can_trade === false) return toast({ kind: 'error', title: 'Chiave in sola lettura', body: 'Abilita il permesso Trade sulla chiave in OKX.' })
      if (!(await confirmRealOrder({ ...(order as any), ref: price }))) return
      order = { ...order, confirmed: true }
    }
    try {
      await link.call('order', order)
    } catch (e: any) {
      toast({ kind: 'error', title: 'Ordine rifiutato', body: e.message })
    }
  }
  const sltp = async (k: 'sl' | 'tp') => {
    onClose()
    try {
      await link.call('sltp', { account, inst, [k]: price })
    } catch (e: any) {
      toast({ kind: 'error', title: 'Non applicato', body: e.message })
    }
  }
  return (
    <Popover anchor={{ x, y }} onClose={onClose}>
      <div className="menu" role="menu">
        <VoceAnalizza x={x} y={y} onClose={onClose} />
        <div className="menu-sep" />
        <div className="menu-group label">{fmtPx(price, tick)} · {fmtQty(q)} ({usd.toLocaleString('it-IT')} USDT)</div>
        {above ? (
          <>
            <button className="menu-item" onClick={() => send({ side: 'sell', type: 'limit', px: price })}><span className="down">Vendi limite</span><span className="hint">sopra il prezzo</span></button>
            <button className="menu-item" onClick={() => send({ side: 'buy', type: 'stop_market', trigger: price })}><span className="up">Compra stop</span><span className="hint">rottura</span></button>
          </>
        ) : (
          <>
            <button className="menu-item" onClick={() => send({ side: 'buy', type: 'limit', px: price })}><span className="up">Compra limite</span><span className="hint">sotto il prezzo</span></button>
            <button className="menu-item" onClick={() => send({ side: 'sell', type: 'stop_market', trigger: price })}><span className="down">Vendi stop</span><span className="hint">rottura</span></button>
          </>
        )}
        {pos ? (
          <>
            <div className="menu-sep" />
            {((pos.side === 'long' && !above) || (pos.side === 'short' && above)) && (
              <button className="menu-item" onClick={() => sltp('sl')}><span className="down">{pos.sl ? 'Sposta lo stop loss qui' : 'Stop loss qui'}</span><span className="hint">{signed((price - pos.entry) * pos.qty * (pos.side === 'long' ? 1 : -1), 2)} USDT</span></button>
            )}
            {((pos.side === 'long' && above) || (pos.side === 'short' && !above)) && (
              <button className="menu-item" onClick={() => sltp('tp')}><span className="up">{pos.tp ? 'Sposta il target qui' : 'Target qui'}</span><span className="hint">{signed((price - pos.entry) * pos.qty * (pos.side === 'long' ? 1 : -1), 2)} USDT</span></button>
            )}
          </>
        ) : (
          <>
            <div className="menu-sep" />
            <button className="menu-item" onClick={() => { ticket.set({ sl: fixP(price) }); onClose() }}><span className="down">Stop loss del prossimo ordine qui</span><span className="hint">{fmtPct(price / last - 1, 2)}</span></button>
            <button className="menu-item" onClick={() => { ticket.set({ tp: fixP(price) }); onClose() }}><span className="up">Target del prossimo ordine qui</span><span className="hint">{fmtPct(price / last - 1, 2)}</span></button>
          </>
        )}
      </div>
    </Popover>
  )
}

/** Apertura della candela che contiene `ts`. Le settimanali OKX (UTC) partono il lunedì, l'epoca Unix è un giovedì. */
function barStart(ts: number, barMs: number) {
  const off = barMs === 604_800_000 ? 4 * 86_400_000 : 0
  return Math.floor((ts - off) / barMs) * barMs + off
}
