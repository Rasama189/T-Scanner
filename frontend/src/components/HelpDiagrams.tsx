// Schemi illustrati per la guida degli indicatori: situazioni d'esempio disegnate (dati sintetici),
// nello stesso linguaggio visivo della dashboard. Le etichette indicano cosa guardare.
import type { ReactNode } from 'react'
import { alphaTrend } from '../lib/orderflow'

const W = 400
const H = 200
type K = { o: number; h: number; l: number; c: number }

const LONG = 'var(--long)'
const SHORT = 'var(--short)'
const BONE = 'var(--bone)'
const BONE2 = 'var(--bone-2)'
const BONE3 = 'var(--bone-3)'
const SOD = 'var(--sodium)'
const VW = 'var(--vwap)'

/** Candele da una lista di chiusure (apertura = chiusura precedente). */
function mk(closes: number[], wick = 1.2, start?: number): K[] {
  let prev = start ?? closes[0] - 0.8
  return closes.map((c, i) => {
    const o = prev
    prev = c
    const w = wick * (0.6 + ((i * 37) % 10) / 12)
    return { o, c, h: Math.max(o, c) + w, l: Math.min(o, c) - w * 0.9 }
  })
}

function emaOf(v: number[], a = 0.2) {
  let e = v[0]
  return v.map((x) => (e = a * x + (1 - a) * e))
}

function vwapOf(ks: K[], vols: number[]) {
  let pv = 0
  let vv = 0
  return ks.map((k, i) => {
    pv += ((k.o + k.h + k.l + k.c) / 4) * vols[i]
    vv += vols[i]
    return pv / vv
  })
}

function scale(lo: number, hi: number, top = 14, bot = H - 30) {
  return (p: number) => bot - ((p - lo) / (hi - lo)) * (bot - top)
}

function Frame({ children, caption }: { children: ReactNode; caption: string }) {
  return (
    <figure className="hd">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={caption}>
        <defs>
          <pattern id="hd-grid" width="40" height="22" patternUnits="userSpaceOnUse">
            <path d="M0 0.5H40" stroke="rgba(237,228,209,0.06)" strokeDasharray="1 3" />
          </pattern>
          <marker id="hd-arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0 0L8 4L0 8z" fill={SOD} />
          </marker>
        </defs>
        <rect width={W} height={H} fill="var(--soot-0)" />
        <rect width={W} height={H} fill="url(#hd-grid)" />
        {children}
      </svg>
      <figcaption>{caption}</figcaption>
    </figure>
  )
}

function Candles({ ks, y, x0 = 22, step = 13, w = 7, hollow = false, dim }: {
  ks: K[]; y: (p: number) => number; x0?: number; step?: number; w?: number; hollow?: boolean; dim?: (i: number) => boolean
}) {
  return (
    <g>
      {ks.map((k, i) => {
        const x = x0 + i * step
        const up = k.c >= k.o
        const col = up ? LONG : SHORT
        const top = y(Math.max(k.o, k.c))
        const bh = Math.max(1, Math.abs(y(k.o) - y(k.c)))
        return (
          <g key={i} opacity={dim?.(i) ? 0.35 : 1}>
            <line x1={x} x2={x} y1={y(k.h)} y2={y(k.l)} stroke={col} strokeWidth="1" />
            <rect x={x - w / 2} y={top} width={w} height={bh} fill={hollow ? 'none' : col} stroke={col} strokeWidth="1" />
          </g>
        )
      })}
    </g>
  )
}

function Path({ pts, color, width = 1.5, dash, cls = 'hd-trace' }: { pts: [number, number][]; color: string; width?: number; dash?: string; cls?: string }) {
  return <polyline className={cls} points={pts.map((p) => p.join(',')).join(' ')} fill="none" stroke={color} strokeWidth={width} strokeDasharray={dash} strokeLinejoin="round" strokeLinecap="round" />
}

/** Etichetta con linea di richiamo: (x,y) è il punto indicato, (tx,ty) dove sta il testo. */
function Note({ x, y, tx, ty, text, color = BONE2, align = 'start' }: {
  x: number; y: number; tx: number; ty: number; text: string | string[]; color?: string; align?: 'start' | 'end' | 'middle'
}) {
  const lines = Array.isArray(text) ? text : [text]
  return (
    <g className="hd-note">
      <line x1={x} y1={y} x2={tx} y2={ty + (ty > y ? -9 : 3)} stroke={SOD} strokeWidth="0.8" strokeDasharray="2 2" />
      <circle cx={x} cy={y} r="2.4" fill={SOD} />
      {lines.map((l, i) => (
        <text key={i} x={tx} y={ty + i * 11} fill={color} fontSize="9.5" fontWeight="560" textAnchor={align} stroke="var(--soot-0)" strokeWidth="3" paintOrder="stroke" strokeLinejoin="round">{l}</text>
      ))}
    </g>
  )
}

function Label({ x, y, text, color = BONE3, align = 'start', size = 9, weight = 600 }: {
  x: number; y: number; text: string; color?: string; align?: 'start' | 'end' | 'middle'; size?: number; weight?: number
}) {
  return <text x={x} y={y} fill={color} fontSize={size} fontWeight={weight} textAnchor={align} letterSpacing="0.04em" stroke="var(--soot-0)" strokeWidth="3" paintOrder="stroke" strokeLinejoin="round">{text}</text>
}

function Legend({ items }: { items: [string, string, string?][] }) {
  let x = 12
  return (
    <g>
      {items.map(([color, text, dash], i) => {
        const g = (
          <g key={i}>
            <line x1={x} x2={x + 14} y1={H - 10} y2={H - 10} stroke={color} strokeWidth="2" strokeDasharray={dash} />
            <text x={x + 18} y={H - 7} fill={BONE3} fontSize="9" fontWeight="600">{text}</text>
          </g>
        )
        x += 26 + text.length * 5.2
        return g
      })}
    </g>
  )
}

// ---------------------------------------------------------------- schemi

function Ema() {
  const cl = [50, 51, 50.5, 52, 54, 56, 57, 59, 62, 66, 65, 63, 62, 61.5, 62.5, 61.8, 62.2, 61.6, 62.4, 61.9, 59.5, 57, 55, 53, 52, 50.5, 49]
  const ks = mk(cl, 1.1)
  const e = emaOf(cl)
  const y = scale(45, 70)
  const x = (i: number) => 22 + i * 13.6
  return (
    <Frame caption="Esempio: rialzo, poi fase laterale, poi ribasso. La linea chiara è l’EMA 9.">
      <Candles ks={ks} y={y} step={13.6} />
      <Path pts={e.map((v, i) => [x(i), y(v)])} color={BONE} width={1.6} />
      <Note x={x(7)} y={y(e[7])} tx={40} ty={30} text={['Prezzo sopra l’EMA che sale:', 'spinta rialzista']} />
      <Note x={x(9)} y={y(66.8)} tx={150} ty={22} text={['Troppo lontano dall’EMA:', 'spesso ci ritorna']} />
      <Note x={x(16)} y={y(e[16])} tx={238} ty={120} text={['EMA piatta e attraversata:', 'laterale, incroci deboli']} />
      <Note x={x(23)} y={y(e[23])} tx={300} ty={44} text={['Sotto l’EMA che scende:', 'spinta ribassista']} />
      <Legend items={[[BONE, 'EMA 9'], [LONG, 'candela su'], [SHORT, 'candela giù']]} />
    </Frame>
  )
}

function Vwap() {
  const cl = [60, 58, 61, 57, 55, 54.5, 56, 58, 59.5, 61, 62, 61, 59.6, 59.2, 60.5, 62, 63.5, 64, 63, 65, 66]
  const ks = mk(cl, 1.3, 63)
  const vols = cl.map((_, i) => 1 + ((i * 7) % 5))
  const v = vwapOf(ks, vols)
  const y = scale(50, 70)
  const x = (i: number) => 60 + i * 15.5
  return (
    <Frame caption="Esempio: il VWAP riparte a inizio sessione e diventa il riferimento della giornata.">
      <line x1={48} x2={48} y1={10} y2={H - 26} stroke={BONE3} strokeDasharray="1 3" />
      <Label x={52} y={20} text="00:00 UTC · NUOVA SESSIONE" />
      <Candles ks={ks} y={y} x0={60} step={15.5} w={8} />
      <Path pts={v.map((p, i) => [x(i), y(p)])} color={VW} width={2.2} />
      <Note x={x(4)} y={y(56.5)} tx={70} ty={170 - 30} text={['Sotto il VWAP:', 'comandano i venditori']} />
      <Note x={x(13)} y={y(59.2) + 4} tx={190} ty={165 - 22} text="Ritorno sul VWAP e rimbalzo" />
      <Note x={x(18)} y={y(65)} tx={250} ty={34} text={['Sopra il VWAP:', 'comandano i compratori']} />
      <Legend items={[[VW, 'VWAP di sessione']]} />
    </Frame>
  )
}

function Volume() {
  const cl = [50, 51, 50.6, 51.2, 50.8, 51.4, 50.9, 54.5, 55.5, 55, 56, 55.6, 57.2, 56.8, 57.4, 56.6, 55.4, 55]
  const ks = mk(cl, 0.7)
  const vol = [3, 2.5, 2.8, 2.4, 2.6, 2.2, 2.5, 9, 6, 4, 4.5, 3.5, 2, 1.8, 1.6, 3, 3.5, 3]
  const y = scale(47, 60, 14, 110)
  const x = (i: number) => 26 + i * 20
  return (
    <Frame caption="Esempio: due rotture dello stesso tipo, con volumi molto diversi.">
      <line x1={10} x2={390} y1={y(51.9)} y2={y(51.9)} stroke={BONE3} strokeDasharray="3 3" />
      <Label x={12} y={y(51.9) - 4} text="RESISTENZA" />
      <line x1={10} x2={390} y1={y(57.6)} y2={y(57.6)} stroke={BONE3} strokeDasharray="3 3" />
      <Candles ks={ks} y={y} x0={26} step={20} w={10} />
      {vol.map((v, i) => (
        <rect key={i} x={x(i) - 5} y={H - 24 - v * 5.5} width={10} height={v * 5.5} fill={ks[i].c >= ks[i].o ? 'rgba(92,201,138,0.4)' : 'rgba(240,93,70,0.4)'} />
      ))}
      <Note x={x(7)} y={H - 24 - 9 * 5.5} tx={70} ty={140 - 14} text={['Rottura con volume alto:', 'partecipazione, più affidabile']} />
      <Note x={x(12)} y={H - 24 - 2 * 5.5} tx={270} ty={128} text={['Nuovo massimo con volume', 'in calo: rottura sospetta']} />
    </Frame>
  )
}

function Markers() {
  const cl = [58, 57, 56, 55.2, 54.6, 54.2, 54.5, 55.4, 56.8, 58, 59.3, 60.5, 61.2, 61.8, 61.5, 61.9, 60.2, 59.4]
  const ks = mk(cl, 0.9, 58.5)
  const e = emaOf(cl, 0.2)
  const vols = cl.map(() => 2)
  const v = vwapOf(ks, vols).map((p, i) => p - 0.4 + i * 0.03)
  const y = scale(51, 64)
  const step = 20
  const x = (i: number) => 26 + i * step
  const sig = 9
  const exit = 16
  return (
    <Frame caption="Esempio con il profilo Trend 1h: incrocio EMA9/VWAP confermato in chiusura, ingresso, uscita allo stop.">
      <Candles ks={ks} y={y} x0={26} step={step} w={10} />
      <Path pts={v.map((p, i) => [x(i), y(p)])} color={VW} width={2} />
      <Path pts={e.map((p, i) => [x(i), y(p)])} color={BONE} width={1.5} />
      <path d={`M${x(sig)} ${y(ks[sig].l) + 6} l-5 9 h10 z`} fill={LONG} />
      <text x={x(sig)} y={y(ks[sig].l) + 26} fill={LONG} fontSize="10" fontWeight="700" textAnchor="middle">L</text>
      <circle cx={x(sig + 1)} cy={y(ks[sig + 1].c)} r="4" fill="none" stroke={BONE} strokeWidth="1.5" />
      <rect x={x(exit) - 5} y={y(ks[exit].h) - 16} width="10" height="10" fill={SOD} />
      <Note x={x(sig) - 2} y={y(v[sig])} tx={20} ty={30} text={['1 · L’EMA9 incrocia il VWAP', 'dal basso verso l’alto']} />
      <Note x={x(sig) + 5} y={y(ks[sig].c)} tx={150} ty={24} text={['2 · La candela chiude sopra', 'l’EMA9: segnale confermato']} />
      <Note x={x(sig + 1) + 4} y={y(ks[sig + 1].c)} tx={200} ty={176} text="3 · Premi “Entrato”" />
      <Note x={x(exit)} y={y(ks[exit].h) - 11} tx={392} ty={150} text={['4 · Il prezzo tocca lo stop', '(mobile o fisso): uscita']} align="end" />
      <Legend items={[[BONE, 'EMA 9'], [VW, 'VWAP'], [SOD, 'uscita']]} />
    </Frame>
  )
}

function Footprint() {
  // una candela ingrandita: [prezzo, vendite, acquisti]
  const rows: [number, number, number][] = [
    [106, 4, 2], [105, 12, 9], [104, 18, 25], [103, 9, 41], [102, 14, 52], [101, 22, 30], [100, 16, 11], [99, 6, 3],
  ]
  const y0 = 22
  const rh = 18
  const cx = 150
  const max = 52
  return (
    <Frame caption="Una candela vista dentro: a ogni prezzo, vendite a mercato (sinistra) e acquisti a mercato (destra).">
      <line x1={cx} x2={cx} y1={y0 - 8} y2={y0 + rows.length * rh + 8} stroke={LONG} strokeWidth="1" />
      {rows.map(([p, s, b], i) => {
        const yy = y0 + i * rh
        const below = rows[i + 1]
        const imbB = below && b > below[1] * 3
        const poc = b + s === Math.max(...rows.map((r) => r[1] + r[2]))
        return (
          <g key={p}>
            <rect x={cx - 60} y={yy} width={59} height={rh - 2} fill={`rgba(240,93,70,${0.08 + (s / max) * 0.45})`} />
            <rect x={cx + 1} y={yy} width={59} height={rh - 2} fill={`rgba(92,201,138,${0.08 + (b / max) * 0.45})`} />
            {imbB && <rect x={cx + 2} y={yy + 1} width={57} height={rh - 4} fill="none" stroke={LONG} strokeWidth="1.4" />}
            {poc && <rect x={cx - 60} y={yy - 0.5} width={120} height={rh - 1} fill="none" stroke={SOD} strokeWidth="1.6" />}
            <text x={cx - 5} y={yy + 12} fill={BONE} fontSize="10" textAnchor="end" fontWeight="560">{s}</text>
            <text x={cx + 5} y={yy + 12} fill={BONE} fontSize="10" fontWeight="560">{b}</text>
            <text x={cx - 68} y={yy + 12} fill={BONE3} fontSize="9" textAnchor="end">{p}</text>
          </g>
        )
      })}
      <Label x={cx - 30} y={12} text="VENDITE" align="middle" color={SHORT} />
      <Label x={cx + 30} y={12} text="ACQUISTI" align="middle" color={LONG} />
      <Note x={cx + 60} y={y0 + 4 * rh + 8} tx={232} ty={58} text={['POC: il prezzo con più', 'volume nella candela']} />
      <Note x={cx + 60} y={y0 + 3 * rh + 8} tx={232} ty={28} text={['Bordo verde: acquisti 41 contro', 'vendite 14 sotto (oltre 3:1)']} />
      <Note x={cx + 60} y={y0 + 2 * rh + 8} tx={232} ty={112} text={['Squilibri in acquisto in fila', 'nella parte bassa: compratori', 'aggressivi, conferma per un long']} />
      <Note x={cx - 60} y={y0 + 0 * rh + 8} tx={14} ty={192} text="Massimo con pochi scambi: nessuno lo ha difeso" />
    </Frame>
  )
}

function VolFootprint() {
  // tre candele strette con l'istogramma del volume per livello: [prezzo, vendite, acquisti]
  const bars: { k: K; rows: [number, number, number][] }[] = [
    { k: { o: 101.2, c: 104.6, h: 105.3, l: 100.4 }, rows: [[105, 3, 2], [104, 6, 9], [103, 5, 12], [102, 8, 22], [101, 7, 31], [100, 2, 4]] },
    { k: { o: 104.6, c: 106.8, h: 107.6, l: 103.9 }, rows: [[107, 9, 4], [106, 14, 10], [105, 7, 12], [104, 4, 6], [103, 1, 1]] },
    { k: { o: 106.8, c: 104.1, h: 107.4, l: 103.4 }, rows: [[107, 26, 9], [106, 18, 8], [105, 11, 7], [104, 6, 5], [103, 2, 2]] },
  ]
  const y = scale(98, 109, 16, 176)
  const rh = y(100) - y(101)
  const step = 120
  const x0 = 44
  const bodyW = 7
  const maxLen = 78
  return (
    <Frame caption="Volume footprint: accanto a ogni candela stretta, il volume per livello di prezzo; colore della parte che domina, POC più acceso.">
      {bars.map(({ k, rows }, i) => {
        const cx = x0 + i * step
        const up = k.c >= k.o
        const col = up ? LONG : SHORT
        const maxV = Math.max(...rows.map((r) => r[1] + r[2]))
        return (
          <g key={i}>
            <line x1={cx} x2={cx} y1={y(k.h)} y2={y(k.l)} stroke={col} strokeWidth="1" />
            <rect x={cx - bodyW / 2} y={y(Math.max(k.o, k.c))} width={bodyW} height={Math.abs(y(k.o) - y(k.c))} fill={col} />
            {rows.map(([p, s, b]) => {
              const v = s + b
              const t = v / maxV
              const len = t * maxLen
              const c = b >= s ? 'rgba(92,201,138,' : 'rgba(240,93,70,'
              const poc = v === maxV
              return (
                <rect key={p} x={cx + bodyW / 2 + 2} y={y(p + 1) + 1} width={len} height={rh - 2}
                  fill={c + (poc ? 0.62 : 0.1 + t * 0.26) + ')'} stroke={c + (poc ? 1 : 0.45 + t * 0.4) + ')'} strokeWidth={poc ? 1.3 : 1} />
              )
            })}
          </g>
        )
      })}
      <Note x={x0 + 8 + 70} y={y(101.5)} tx={14} ty={192} text="POC in basso, acquisti: compratori al minimo" />
      <Note x={x0 + step + 8 + 70} y={y(106.5)} tx={150} ty={22} text={['Sopra 105 prevalgono le vendite:', 'il rialzo trova chi vende']} />
      <Note x={x0 + 2 * step + 8 + 74} y={y(107.5)} tx={392} ty={181} text={['POC sul massimo, vendite:', 'resistenza']} align="end" />
    </Frame>
  )
}

function Cvd() {
  const cl = [50, 51, 52.5, 53, 54.4, 55, 56.2, 56.8, 57.6, 58.4, 59, 59.6]
  const ks = mk(cl, 0.6)
  const delta = [3, 4, 5, 2, 6, 3, 4, -1, -3, -2, -4, -3]
  let c = 0
  const cvd = delta.map((d) => (c += d))
  const y = scale(48, 61, 12, 92)
  const step = 28
  const x = (i: number) => 30 + i * step
  const zero = 150
  const yc = (v: number) => 110 + (35 - v) * 1.7
  return (
    <Frame caption="Il prezzo continua a salire, ma da metà in poi il delta è negativo e il CVD scende.">
      <Candles ks={ks} y={y} x0={30} step={step} w={12} />
      <line x1={10} x2={390} y1={100} y2={100} stroke="rgba(237,228,209,0.12)" />
      <line x1={10} x2={390} y1={zero} y2={zero} stroke="rgba(237,228,209,0.15)" strokeDasharray="1 3" />
      {delta.map((d, i) => (
        <rect key={i} x={x(i) - 6} y={d > 0 ? zero - d * 4 : zero} width={12} height={Math.abs(d) * 4} fill={d > 0 ? 'rgba(92,201,138,0.65)' : 'rgba(240,93,70,0.65)'} />
      ))}
      <Path pts={cvd.map((v, i) => [x(i), yc(v)])} color={SOD} width={1.8} />
      <Label x={12} y={112} text="DELTA E CVD" />
      <Note x={x(3)} y={yc(cvd[3])} tx={60} ty={186} text="CVD sale col prezzo: rialzo sostenuto" />
      <Note x={x(9)} y={zero + 8} tx={250} ty={186} text="Delta negativo: il rialzo si svuota" />
      <Note x={x(10)} y={y(59)} tx={20} ty={22} text={['Prezzo su, CVD giù:', 'attenzione ai long']} />
    </Frame>
  )
}

function Divergences() {
  const cl = [50, 53, 56, 58, 56, 54, 55, 57, 59.5, 60.5, 58.5, 56, 55]
  const ks = mk(cl, 0.8)
  const y = scale(46, 64, 12, 96)
  const step = 28
  const x = (i: number) => 26 + i * step
  const cvd = [0, 8, 15, 20, 17, 13, 14, 15, 16, 15, 11, 7, 4]
  const yc = (v: number) => 172 - v * 3
  return (
    <Frame caption="Divergenza ribassista: massimo più alto del prezzo, massimo più basso del CVD.">
      <Candles ks={ks} y={y} x0={26} step={step} w={12} />
      <line x1={x(3)} y1={y(ks[3].h) - 7} x2={x(9)} y2={y(ks[9].h) - 7} stroke={SHORT} strokeDasharray="4 3" strokeWidth="1.5" />
      <line x1={10} x2={390} y1={106} y2={106} stroke="rgba(237,228,209,0.12)" />
      <Path pts={cvd.map((v, i) => [x(i), yc(v)])} color={SOD} width={1.8} />
      <line x1={x(3)} y1={yc(cvd[3]) - 6} x2={x(9)} y2={yc(cvd[9]) - 6} stroke={SHORT} strokeDasharray="4 3" strokeWidth="1.5" />
      <Label x={12} y={118} text="CVD" />
      <Note x={x(9)} y={y(ks[9].h) - 7} tx={392} ty={22} text={['Prezzo: massimo', 'più alto']} align="end" />
      <Note x={x(9)} y={yc(cvd[9]) - 6} tx={392} ty={128} text={['CVD: massimo più basso.', 'Gli acquisti finiscono']} align="end" />
      <Note x={x(11)} y={y(ks[11].c)} tx={170} ty={100 - 2} text="Poi il prezzo scende" />
    </Frame>
  )
}

function BigTrades() {
  const cl = [60, 59, 57.5, 56, 55.2, 54.8, 55.6, 56.9, 58.2, 59, 60.1, 61]
  const ks = mk(cl, 0.8, 60.5)
  const y = scale(50, 64)
  const step = 30
  const x = (i: number) => 30 + i * step
  const bub: [number, number, number, 1 | -1][] = [[1, 59.5, 6, -1], [3, 56.4, 9, -1], [5, 54.6, 22, 1], [5, 55, 11, 1], [6, 55.4, 8, 1], [8, 58, 7, 1], [10, 60.3, 5, -1]]
  return (
    <Frame caption="Bolle = grandi esecuzioni a mercato. Più grande la bolla, più grande l’importo.">
      <Candles ks={ks} y={y} x0={30} step={step} w={12} />
      {bub.map(([i, p, r, s], k) => (
        <circle key={k} cx={x(i) + (k % 2 ? 4 : -3)} cy={y(p)} r={r} fill={s > 0 ? 'rgba(92,201,138,0.16)' : 'rgba(240,93,70,0.16)'} stroke={s > 0 ? LONG : SHORT} strokeWidth="1.3" />
      ))}
      <text x={x(5) - 3} y={y(54.6) + 3} fill={BONE} fontSize="9" fontWeight="700" textAnchor="middle">1,2 M</text>
      <Note x={x(5) + 18} y={y(54.6)} tx={200} ty={166} text={['Grande acquisto sul minimo:', 'qualcuno di grosso compra']} />
      <Note x={x(3) - 8} y={y(56.4)} tx={20} ty={24} text={['Vendite grandi che non', 'spingono più giù: assorbite']} />
      <Label x={388} y={20} text="SOGLIA: IMPOSTAZIONI → ORDER FLOW" align="end" />
    </Frame>
  )
}

function Icebergs() {
  const lvl = 60
  const y = scale(55, 64)
  return (
    <Frame caption="Iceberg: a un prezzo si esegue molto più di quanto il book abbia mai mostrato.">
      <line x1={20} x2={300} y1={y(lvl)} y2={y(lvl)} stroke={SHORT} strokeWidth="1" strokeDasharray="2 2" />
      <Path cls="" pts={[[20, y(57)], [60, y(58.2)], [100, y(59.4)], [130, y(59.95)], [150, y(59.6)], [170, y(59.95)], [195, y(59.7)], [220, y(59.95)], [245, y(59.5)], [270, y(58.6)], [300, y(57.4)]]} color={BONE} width={1.6} />
      {[128, 140, 152, 165, 172, 186, 200, 214, 222, 236].map((xx, i) => (
        <circle key={i} cx={xx} cy={y(lvl) + 1} r={2 + (i % 3)} fill="rgba(92,201,138,0.5)" stroke={LONG} strokeWidth="0.8" />
      ))}
      <path d={`M240 ${y(lvl) - 7} l7 7 l-7 7 l-7 -7 z`} fill="none" stroke={SOD} strokeWidth="1.5" />
      <rect x={312} y={y(lvl) - 30} width={78} height={60} fill="var(--soot-2)" stroke="rgba(237,228,209,0.15)" />
      <Label x={318} y={y(lvl) - 18} text="NEL BOOK A 60" />
      <text x={318} y={y(lvl) - 3} fill={BONE} fontSize="10" fontWeight="600">visibile 5</text>
      <text x={318} y={y(lvl) + 12} fill={SOD} fontSize="10" fontWeight="700">eseguito 41</text>
      <Note x={180} y={y(lvl) + 2} tx={40} ty={150} text={['Tanti acquisti a mercato su 60, il prezzo', 'non passa: il venditore si ricarica']} />
      <Note x={240} y={y(lvl) - 7} tx={160} ty={24} text={['Rombo giallo: iceberg in vendita', 'stimato, è una resistenza']} />
    </Frame>
  )
}

function Effort() {
  const cl = [62, 60.5, 59, 57.6, 56, 54.5, 53.3, 53.0, 53.6, 54.8, 56, 57.3]
  const ks = mk(cl, 0.7, 63)
  ks[7] = { o: 53.4, c: 53.0, h: 53.9, l: 52.6 }
  const vol = [3, 3.2, 3, 3.4, 3.6, 4, 4.5, 11, 5, 4, 3.5, 3.2]
  const y = scale(50, 64, 14, 112)
  const step = 30
  const x = (i: number) => 30 + i * step
  return (
    <Frame caption="Sforzo: tanto volume, poco movimento. Qualcuno assorbe le vendite.">
      <Candles ks={ks} y={y} x0={30} step={step} w={13} />
      {vol.map((v, i) => (
        <rect key={i} x={x(i) - 6.5} y={H - 22 - v * 4.5} width={13} height={v * 4.5} fill={i === 7 ? 'rgba(240,180,60,0.6)' : 'rgba(237,228,209,0.16)'} />
      ))}
      <circle cx={x(7)} cy={y(53.9) - 9} r="4" fill="none" stroke={SOD} strokeWidth="1.5" />
      <Note x={x(7) + 4} y={y(53.9) - 9} tx={250} ty={34} text={['Volume 1,8× la media e range', 'piccolo: compratori assorbono']} />
      <Note x={x(7)} y={H - 22 - 11 * 4.5} tx={110} ty={110} text="Volume altissimo" align="end" />
      <Note x={x(10)} y={y(56)} tx={270} ty={100} text="Poi il ribasso si ferma" />
    </Frame>
  )
}

function ProfileDia() {
  const levels = [2, 4, 7, 12, 18, 26, 34, 30, 22, 15, 10, 6, 3, 2, 1]
  const cl = [52, 55, 54, 57, 58, 56.5, 57.5, 56, 57.8, 58.2, 57, 58.6, 60.5]
  const ks = mk(cl, 0.9)
  const y = scale(48, 64)
  const rowH = 9.2
  const top = 18
  const maxV = 34
  return (
    <Frame caption="Volume profile: quanto si è scambiato a ogni prezzo nella sessione.">
      <Candles ks={ks} y={y} x0={24} step={17} w={9} />
      <rect x={230} y={top + 3 * rowH} width={160} height={rowH * 7} fill="rgba(237,228,209,0.04)" />
      {levels.map((v, i) => {
        const yy = top + i * rowH
        const inVA = i >= 3 && i <= 9
        return <rect key={i} x={390 - (v / maxV) * 120} y={yy} width={(v / maxV) * 120} height={rowH - 1.5} fill={i === 6 ? 'var(--sodium)' : inVA ? 'rgba(237,228,209,0.32)' : 'rgba(237,228,209,0.13)'} />
      })}
      <line x1={220} x2={390} y1={top + 3 * rowH} y2={top + 3 * rowH} stroke={BONE3} strokeDasharray="3 3" />
      <line x1={220} x2={390} y1={top + 10 * rowH} y2={top + 10 * rowH} stroke={BONE3} strokeDasharray="3 3" />
      <Label x={226} y={top + 3 * rowH - 3} text="VAH" color={BONE2} />
      <Label x={226} y={top + 10 * rowH + 10} text="VAL" color={BONE2} />
      <Note x={390 - 120} y={top + 6 * rowH + 4} tx={20} ty={162} text={['POC: il prezzo più scambiato,', 'il “magnete” della giornata']} />
      <Note x={340} y={top + 12 * rowH + 4} tx={392} ty={172} text={['Poco volume: il prezzo', 'lo attraversa in fretta']} align="end" />
      <Note x={235} y={top + 5 * rowH} tx={20} ty={22} text="Value Area: il 70% del volume" />
    </Frame>
  )
}

function DeltaProfile() {
  const d = [-2, -5, -9, -4, 3, 8, 14, 10, 6, -3, -8, -12, -6, 2, 4]
  const top = 16
  const rh = 10.5
  const cx = 230
  return (
    <Frame caption="Delta profile: per ogni prezzo, acquisti meno vendite. Destra = compratori, sinistra = venditori.">
      <line x1={cx} x2={cx} y1={top - 4} y2={top + d.length * rh} stroke={BONE3} />
      {d.map((v, i) => (
        <rect key={i} x={v >= 0 ? cx : cx + v * 7} y={top + i * rh} width={Math.abs(v) * 7} height={rh - 2} fill={v >= 0 ? 'rgba(92,201,138,0.65)' : 'rgba(240,93,70,0.65)'} />
      ))}
      <Label x={cx + 6} y={12} text="ACQUISTI →" color={LONG} />
      <Label x={cx - 6} y={12} text="← VENDITE" color={SHORT} align="end" />
      <Note x={cx + 98} y={top + 6 * rh + 4} tx={340} ty={44} text={['Compratori', 'decisi qui']} />
      <Note x={cx - 84} y={top + 11 * rh + 4} tx={14} ty={164} text={['Venditori forti: se poi il prezzo', 'sale, restano intrappolati e quel', 'livello diventa supporto']} />
    </Frame>
  )
}

function Tpo() {
  const rows: string[] = ['F', 'EF', 'DEF', 'CDEFG', 'BCDEFGH', 'ABCDEFGH', 'ABCDGH', 'ABH', 'A', 'A']
  const top = 22
  const rh = 14
  const x0 = 120
  return (
    <Frame caption="TPO: ogni mezz’ora una lettera (A, B, C…) scritta a ogni prezzo toccato.">
      {rows.map((r, i) => (
        <g key={i}>
          <text x={x0 - 14} y={top + i * rh + 10} fill={BONE3} fontSize="9" textAnchor="end">{110 - i}</text>
          {r.split('').map((ch, k) => (
            <text key={k} x={x0 + k * 13} y={top + i * rh + 10} fontSize="11" fontWeight="650"
              fill={r.length === 1 ? SOD : 'AB'.includes(ch) ? VW : 'rgba(237,228,209,0.7)'}>{ch}</text>
          ))}
        </g>
      ))}
      <Note x={x0 + 4} y={top + 8 * rh + 6} tx={250} ty={160} text={['Single print: toccato una volta sola,', 'spesso il prezzo torna a “riempirlo”']} />
      <Note x={x0 + 90} y={top + 5 * rh + 6} tx={250} ty={96} text={['Riga lunga: prezzo accettato,', 'il mercato ci è rimasto a lungo']} />
      <Note x={x0 + 13} y={top + 6 * rh + 6} tx={250} ty={44} text={['Lettere azzurre (A, B):', 'la prima ora, initial balance']} />
    </Frame>
  )
}

function SessionStatsDia() {
  const cl = [55, 56.5, 54.5, 56, 55.2, 56.3, 57.8, 59, 60.6, 61.5, 62.8, 64, 63.4, 65]
  const ks = mk(cl, 0.9)
  const y = scale(50, 67)
  const step = 26
  const x = (i: number) => 30 + i * step
  const hi = 57
  const lo = 53.7
  return (
    <Frame caption="Initial balance = massimo e minimo della prima ora. L’estensione misura quanto il prezzo ne esce.">
      <rect x={x(0) - 10} y={y(hi)} width={x(5) - x(0) + 20} height={y(lo) - y(hi)} fill="rgba(141,185,218,0.08)" />
      <line x1={x(0) - 10} x2={390} y1={y(hi)} y2={y(hi)} stroke={VW} strokeDasharray="5 4" />
      <line x1={x(0) - 10} x2={390} y1={y(lo)} y2={y(lo)} stroke={VW} strokeDasharray="5 4" />
      <Label x={392} y={y(hi) + 11} text="IB ALTO" color={VW} align="end" />
      <Label x={392} y={y(lo) + 11} text="IB BASSO" color={VW} align="end" />
      <Candles ks={ks} y={y} x0={30} step={step} w={11} />
      <line x1={370} x2={370} y1={y(hi)} y2={y(65.9)} stroke={SOD} strokeWidth="1.4" markerEnd="url(#hd-arr)" />
      <text x={364} y={y(62)} fill={SOD} fontSize="10" fontWeight="700" textAnchor="end">↑ 2,7×</text>
      <Note x={x(2)} y={y(lo)} tx={20} ty={186} text="Prima ora (00:00–01:00 UTC): si forma l’IB" />
      <Note x={x(8)} y={y(60.6)} tx={170} ty={28} text={['Esce dall’IB e si estende:', 'giornata di trend al rialzo']} align="end" />
    </Frame>
  )
}

function Heatmap() {
  const y = scale(50, 64, 10, 172)
  const bands: { p: number; from: number; to: number; s: number }[] = [
    { p: 61, from: 10, to: 390, s: 0.9 },
    { p: 58.5, from: 10, to: 215, s: 0.7 },
    { p: 54, from: 10, to: 390, s: 0.8 },
    { p: 56.4, from: 10, to: 140, s: 0.55 },
    { p: 52, from: 120, to: 390, s: 0.4 },
    { p: 59.6, from: 60, to: 170, s: 0.3 },
  ]
  const price: [number, number][] = [[10, 56], [50, 55.6], [90, 56.3], [130, 56.8], [160, 57.8], [190, 58.6], [215, 59.2], [245, 60.2], [275, 60.8], [300, 60.4], [330, 60.85], [360, 60.3], [390, 60.6]]
  return (
    <Frame caption="Heatmap: gli ordini in attesa nel book nel tempo. Dal blu al giallo, arancio e rosso = più quantità a quel prezzo.">
      {bands.map((b, i) => (
        <rect key={i} x={b.from} y={y(b.p + 0.35)} width={b.to - b.from} height={y(b.p) - y(b.p + 0.35)}
          fill={b.s > 0.75 ? 'rgba(232,48,24,0.7)' : b.s > 0.5 ? 'rgba(250,148,34,0.6)' : b.s > 0.35 ? 'rgba(246,226,84,0.5)' : 'rgba(52,178,226,0.45)'} />
      ))}
      <Path pts={price.map(([xx, p]) => [xx, y(p)])} color={BONE} width={1.8} />
      <Note x={215} y={y(58.7)} tx={240} ty={150} text={['Livello consumato: il prezzo', 'lo ha rotto davvero']} />
      <Note x={140} y={y(56.55)} tx={20} ty={24} text={['Sparito appena il prezzo si avvicina:', 'ordine ritirato, non fidarti']} />
      <Note x={330} y={y(61.2)} tx={330} ty={24} text={['Striscia stabile: resistenza,', 'metti il target prima']} align="end" />
    </Frame>
  )
}

function Walls() {
  const y = scale(50, 64, 12, 176)
  return (
    <Frame caption="Muri: grossi ordini rimasti nel book, molto sopra la mediana. La linea parte da quando sono comparsi.">
      <Path pts={[[10, y(56)], [60, y(57)], [110, y(56.2)], [160, y(57.6)], [200, y(57.1)], [240, y(58)]]} color={BONE} width={1.8} />
      <line x1={60} x2={390} y1={y(59.2)} y2={y(59.2)} stroke={SHORT} strokeWidth="3" />
      <line x1={150} x2={390} y1={y(54.8)} y2={y(54.8)} stroke={LONG} strokeWidth="3" />
      <text x={388} y={y(59.2) - 5} fill={SHORT} fontSize="10" fontWeight="700" textAnchor="end">muro 420 k $ · da 2 h 10 min</text>
      <text x={388} y={y(54.8) - 5} fill={LONG} fontSize="10" fontWeight="700" textAnchor="end">muro 380 k $ · da 45 min</text>
      <rect x={240} y={y(58) - 4} width="8" height="8" fill={BONE} />
      <Note x={300} y={y(59.2)} tx={200} ty={30} text={['Muro in vendita poco sopra:', 'poco spazio per un long']} align="end" />
      <Note x={300} y={y(54.8)} tx={200} ty={160} text={['Muro in acquisto: supporto,', 'stop subito sotto']} align="end" />
    </Frame>
  )
}

function Zones() {
  const y = scale(50, 64, 12, 176)
  return (
    <Frame caption="Zone di liquidità: fasce che il book ha difeso con costanza negli ultimi minuti.">
      <rect x={10} y={y(61.4)} width={380} height={y(60.4) - y(61.4)} fill="rgba(240,93,70,0.12)" />
      <rect x={10} y={y(54.6)} width={380} height={y(53.2) - y(54.6)} fill="rgba(92,201,138,0.12)" />
      {[61.4, 60.4, 54.6, 53.2].map((p, i) => (
        <line key={i} x1={10} x2={390} y1={y(p)} y2={y(p)} stroke={i < 2 ? 'rgba(240,93,70,0.45)' : 'rgba(92,201,138,0.45)'} strokeDasharray="1 3" />
      ))}
      <Label x={14} y={y(61.4) - 4} text="ZONA LIQUIDITÀ" color={SHORT} />
      <Label x={14} y={y(54.6) - 4} text="ZONA LIQUIDITÀ" color={LONG} />
      <Path pts={[[10, y(55.5)], [70, y(54.4)], [120, y(56.5)], [180, y(58.2)], [230, y(60.1)], [270, y(60.8)], [310, y(59.2)], [350, y(57.6)], [390, y(58)]]} color={BONE} width={1.8} />
      <Note x={120} y={y(56.5)} tx={150} ty={180} text={['Entrata long: stop sotto la zona verde']} />
      <Note x={270} y={y(60.8)} tx={300} ty={98} text={['Target prima della', 'zona rossa']} />
    </Frame>
  )
}

function Anchored() {
  const cl = [56, 55, 54, 53, 54.5, 56, 57.5, 58.4, 57.6, 58.6, 59.4, 58.8, 60, 61]
  const ks = mk(cl, 0.8)
  const y = scale(49, 64)
  const step = 26
  const x = (i: number) => 30 + i * step
  const a = 3
  const b = 11
  const lv = [3, 6, 10, 9, 7, 12, 18, 16, 8, 4]
  return (
    <Frame caption="Profilo ancorato: il volume per prezzo solo sull’intervallo che trascini tu.">
      <rect x={x(a) - 13} y={12} width={x(b) - x(a) + 26} height={H - 42} fill="rgba(141,185,218,0.06)" stroke="rgba(141,185,218,0.4)" strokeDasharray="2 3" />
      {lv.map((v, i) => (
        <rect key={i} x={x(a) - 13} y={y(52.4 + i * 0.85 + 0.85)} width={v * 7} height={y(52.4) - y(53.25) - 1}
          fill={v === 18 ? 'var(--sodium)' : 'rgba(141,185,218,0.35)'} />
      ))}
      <Candles ks={ks} y={y} x0={30} step={step} w={11} />
      <Note x={x(a) - 13} y={H - 32} tx={14} ty={190} text="1 · Trascina dall’inizio del movimento…" />
      <Note x={x(b) + 13} y={H - 32} tx={392} ty={190} text="2 · …fino alla fine" align="end" />
      <Note x={x(a) - 13 + 18 * 7} y={y(58)} tx={14} ty={24} text={['POC del movimento: se il prezzo', 'ci torna, spesso trova supporto']} />
    </Frame>
  )
}


function DomDia() {
  // prezzo, bid, ask, scambiato
  const rows: [number, number, number, number][] = [
    [104, 0, 18, 2], [103, 0, 26, 5], [102, 0, 95, 9], [101, 0, 14, 22], [100, 0, 8, 30],
    [99, 12, 0, 34], [98, 20, 0, 18], [97, 9, 0, 10], [96, 88, 0, 4], [95, 15, 0, 1],
  ]
  const top = 24
  const rh = 15.5
  const cols = [12, 62, 108, 158]
  const cw = 46
  const max = 95
  return (
    <Frame caption="Il DOM: ordini in attesa per prezzo (Bid e Ask) e volume già scambiato nella sessione.">
      {['BID', 'PREZZO', 'ASK', 'SCAMBIATO'].map((t, i) => <Label key={t} x={cols[i] + cw / 2} y={16} text={t} align="middle" />)}
      {rows.map(([p, b, a, tr], i) => {
        const y = top + i * rh
        const wall = b > 60 || a > 60
        return (
          <g key={p}>
            {b > 0 && <rect x={cols[0] + cw - (b / max) * cw} y={y + 1} width={(b / max) * cw} height={rh - 3} fill={`rgba(92,201,138,${wall ? 0.55 : 0.25})`} />}
            {a > 0 && <rect x={cols[2]} y={y + 1} width={(a / max) * cw} height={rh - 3} fill={`rgba(240,93,70,${wall ? 0.55 : 0.25})`} />}
            <rect x={cols[3]} y={y + 1} width={(tr / 34) * cw} height={rh - 3} fill="rgba(237,228,209,0.14)" />
            {b > 0 && <text x={cols[0] + cw - 3} y={y + 11} fill="var(--long-ink)" fontSize="9.5" fontWeight={wall ? 800 : 560} textAnchor="end">{b}</text>}
            <text x={cols[1] + cw / 2} y={y + 11} fill={p === 98 ? SOD : p === 100 ? BONE : BONE2} fontSize="9.5" fontWeight={p === 100 ? 700 : 500}
              textAnchor="middle" textDecoration={p === 100 ? 'underline' : undefined}>{p}</text>
            {a > 0 && <text x={cols[2] + 4} y={y + 11} fill="var(--short-ink)" fontSize="9.5" fontWeight={wall ? 800 : 560}>{a}</text>}
            <text x={cols[3] + 4} y={y + 11} fill={BONE3} fontSize="9.5">{tr}</text>
          </g>
        )
      })}
      <line x1={cols[0]} x2={cols[3] + cw} y1={top + 5 * rh} y2={top + 5 * rh} stroke={BONE3} strokeDasharray="3 2" />
      <Note x={cols[2] + cw} y={top + 2 * rh + 7} tx={392} ty={40} text={['Muro in vendita', '(grassetto)']} align="end" />
      <Note x={cols[0] + 20} y={top + 8 * rh + 7} tx={14} ty={192} text="Muro in acquisto: supporto vicino" />
      <Note x={cols[1] + cw - 6} y={top + 4 * rh + 8} tx={392} ty={92} text={['Sottolineato: tuo ingresso', 'Giallo: tuo ordine in attesa']} align="end" />
      <Note x={cols[0] + cw - 2} y={top + 6 * rh + 7} tx={392} ty={150} text={['Clic sul Bid = compra limite', 'Maiusc+clic = ordine stop']} align="end" />
    </Frame>
  )
}

function TapeDia() {
  const rows: [string, number, string, string, 1 | -1, boolean][] = [
    ['22:31:08', 100.4, '0,8', '80', 1, false], ['22:31:08', 100.4, '1,1', '110', 1, false],
    ['22:31:07', 100.3, '42,0', '4,2 k', 1, true], ['22:31:07', 100.2, '0,4', '40', -1, false],
    ['22:31:06', 100.2, '2,5', '250', 1, false], ['22:31:05', 100.1, '0,9', '90', -1, false],
    ['22:31:05', 100.1, '0,2', '20', 1, false],
  ]
  const top = 74
  const rh = 15
  const bars = [2, 3, 2, 4, 3, 5, 4, 6, 5, 7, 9, 8, 11, 10, 13, 12, 15]
  return (
    <Frame caption="Il nastro: ogni esecuzione in ordine di tempo, con velocità e bilancio acquisti/vendite.">
      <Label x={14} y={18} text="VELOCITÀ DEL NASTRO · 10 S" />
      <text x={14} y={38} fill={BONE} fontSize="16" fontWeight="650">6,2 <tspan fontSize="9.5" fill={BONE3} fontWeight="500">esecuzioni/s</tspan></text>
      {bars.map((v, i) => <rect key={i} x={250 + i * 8} y={42 - v * 2.4} width={6} height={v * 2.4} fill={i === bars.length - 1 ? SOD : BONE3} />)}
      <rect x={14} y={50} width={372} height={4} fill={SHORT} />
      <rect x={14} y={50} width={260} height={4} fill={LONG} />
      {rows.map(([t, p, q, usd, side, big], i) => {
        const y = top + i * rh
        const c = side > 0 ? 'var(--long-ink)' : 'var(--short-ink)'
        return (
          <g key={i}>
            {big && <rect x={10} y={y - 1} width={380} height={rh - 1} fill={side > 0 ? 'rgba(92,201,138,0.14)' : 'rgba(240,93,70,0.14)'} />}
            <text x={16} y={y + 10} fill={BONE3} fontSize="9.5">{t}</text>
            <text x={170} y={y + 10} fill={c} fontSize="9.5" textAnchor="end" fontWeight={big ? 800 : 500}>{p.toFixed(1).replace('.', ',')}</text>
            <text x={230} y={y + 10} fill={c} fontSize="9.5" textAnchor="end" fontWeight={big ? 800 : 500}>{q}</text>
            <text x={290} y={y + 10} fill={c} fontSize="9.5" textAnchor="end" fontWeight={big ? 800 : 500}>{usd}</text>
          </g>
        )
      })}
      <Note x={360} y={24} tx={392} ty={66 - 4} text="Barrette: ultimo minuto, l’ultima è gialla" align="end" />
      <Note x={200} y={52} tx={14} ty={192} text="Verde lunga: più acquisti a mercato nel periodo" />
      <Note x={292} y={top + 2 * rh + 6} tx={392} ty={128} text={['Big trade: grassetto', 'e sfondo colorato']} align="end" />
    </Frame>
  )
}


function LiqDia() {
  const cl = [62, 61.5, 60, 58, 56, 54.5, 53.8, 54.6, 56, 57.2, 58]
  const ks = mk(cl, 0.7, 62.5)
  const y = scale(50, 65)
  const step = 32
  const x = (i: number) => 30 + i * step
  const liq: [number, number, number][] = [[3, 58.3, 6], [4, 56.2, 10], [5, 54.7, 15], [6, 54, 9]]
  return (
    <Frame caption="Cascata di liquidazioni: i long chiusi a forza spingono giù, poi il prezzo rimbalza.">
      <Candles ks={ks} y={y} x0={30} step={step} w={13} />
      {liq.map(([i, p, s], k) => (
        <rect key={k} x={x(i) - s + 6} y={y(p) - s} width={s * 2} height={s * 2} fill="rgba(240,93,70,0.2)" stroke={SHORT} strokeWidth="1.5" />
      ))}
      <rect x={x(9) - 4} y={y(58.6) - 4} width={8} height={8} fill="rgba(92,201,138,0.2)" stroke={LONG} strokeWidth="1.5" />
      <Note x={x(5) + 6} y={y(54.7)} tx={200} ty={172} text="Long liquidati: vendite forzate in cascata" />
      <Note x={x(7)} y={y(54.6)} tx={260} ty={40} text={['Finite le liquidazioni,', 'il prezzo rimbalza']} />
      <Note x={x(9) + 2} y={y(58.6)} tx={392} ty={110} text={['Quadrato verde:', 'short liquidati']} align="end" />
    </Frame>
  )
}

function OiDia() {
  const cl = [50, 51, 52, 53.5, 54.6, 55.8, 56.5, 57.2, 57.6, 58]
  const ks = mk(cl, 0.6)
  const y = scale(47, 60, 12, 100)
  const step = 36
  const x = (i: number) => 30 + i * step
  const oi = [40, 42, 45, 48, 51, 54, 53, 50, 47, 44]
  const yo = (v: number) => 178 - (v - 38) * 3.2
  return (
    <Frame caption="Prima prezzo e OI salgono insieme (nuovi long), poi il prezzo sale mentre l’OI scende (short che chiudono).">
      <Candles ks={ks} y={y} x0={30} step={step} w={14} />
      <line x1={10} x2={390} y1={110} y2={110} stroke="rgba(237,228,209,0.12)" />
      <Label x={12} y={122} text="OPEN INTEREST" />
      <Path pts={oi.map((v, i) => [x(i), yo(v)])} color={BONE} width={1.8} />
      <Note x={x(3)} y={yo(48)} tx={20} ty={150 - 2} text="Prezzo e OI su: rialzo con benzina" />
      <Note x={x(8)} y={yo(47)} tx={392} ty={150} text={['Prezzo su, OI giù:', 'rialzo più fragile']} align="end" />
    </Frame>
  )
}

function BandsDia() {
  const cl = [55, 55.5, 56.5, 57.5, 58.8, 60, 61.5, 62.6, 62, 61, 59.5, 58.6, 59]
  const ks = mk(cl, 0.7)
  const y = scale(48, 66)
  const step = 28
  const x = (i: number) => 28 + i * step
  const vw = cl.map((_, i) => 55.5 + i * 0.25)
  const sd = cl.map((_, i) => 1.2 + i * 0.12)
  const pts = (k: number) => vw.map((v, i) => [x(i), y(v + k * sd[i])] as [number, number])
  return (
    <Frame caption="Bande a ±1σ e ±2σ: oltre +2σ il prezzo è tirato e spesso torna verso il VWAP.">
      <path d={`M${pts(1).map((p) => p.join(',')).join(' L')} L${pts(-1).reverse().map((p) => p.join(',')).join(' L')} Z`} fill="rgba(141,185,218,0.06)" />
      <Path pts={pts(2)} color={VW} width={1} dash="1 3" />
      <Path pts={pts(1)} color={VW} width={1} dash="4 3" />
      <Path pts={pts(0)} color={VW} width={2} />
      <Path pts={pts(-1)} color={VW} width={1} dash="4 3" />
      <Path pts={pts(-2)} color={VW} width={1} dash="1 3" />
      <Candles ks={ks} y={y} x0={28} step={step} w={11} />
      <Note x={x(7)} y={y(63)} tx={392} ty={24} text={['Oltre +2σ: tirato,', 'ingresso tardivo']} align="end" />
      <Note x={x(11)} y={y(58.6)} tx={300} ty={180} text="Ritorno verso il VWAP" />
      <Note x={x(2)} y={y(56.5)} tx={20} ty={30} text={['Long vicino al VWAP:', 'target a +1σ e +2σ']} />
    </Frame>
  )
}

function PrevDayDia() {
  const cl = [58, 59.5, 61, 60, 58.5, 57.2, 56.6, 57.8, 59.2, 60.4, 61.6, 62.2]
  const ks = mk(cl, 0.8)
  const y = scale(50, 66)
  const step = 30
  const x0 = 30
  const lv: [number, string, string][] = [[62.4, 'Max ieri', BONE], [56.2, 'Min ieri', BONE], [59.6, 'POC ieri', SOD], [58.9, 'VWAP ieri', VW]]
  return (
    <Frame caption="I livelli di ieri sulla sessione di oggi: il prezzo li rispetta e ci torna spesso.">
      {lv.map(([p, n, c]) => (
        <g key={n}>
          <line x1={10} x2={390} y1={y(p)} y2={y(p)} stroke={c} strokeDasharray="5 3" opacity="0.7" />
          <Label x={14} y={y(p) - 4} text={n.toUpperCase()} color={c} />
        </g>
      ))}
      <Candles ks={ks} y={y} x0={x0} step={step} w={12} />
      <Note x={x0 + 6 * step} y={y(56.4)} tx={200} ty={186} text="Rimbalzo sul minimo di ieri" />
      <Note x={x0 + 11 * step} y={y(62.4)} tx={392} ty={24} text={['Il massimo di ieri', 'fa da resistenza']} align="end" />
    </Frame>
  )
}

function AlphaTrendDia() {
  const cl = [50, 49.2, 48.5, 49, 48, 47.5, 48.2, 49.5, 51, 52.6, 54, 55.5, 56, 57.4, 58.6, 58, 59.2, 60, 59.4, 58.4, 57, 57.6, 56.2, 54.8, 53.6, 52.4, 53, 51.6]
  const ks = mk(cl, 1.1)
  const cs = ks.map((k, i) => ({ ts: i, ...k, vol: 1 + ((i * 7) % 4), confirm: true }))
  const { at, sig } = alphaTrend(cs, 0.2, 4, false)
  const y = scale(43, 64)
  const step = 13.6
  const x = (i: number) => 22 + i * step
  const from = 6
  const seg = (off: number) => at.map((_, i) => i).filter((i) => i >= from).map((i) => [x(i), y(at[i - off])] as [number, number])
  const buy = sig.findIndex((s) => s > 0)
  const sell = sig.findIndex((s) => s < 0)
  return (
    <Frame caption="AlphaTrend: la linea segue il prezzo dal basso nel rialzo e dall’alto nel ribasso; BUY e SELL quando cambia verso.">
      <Candles ks={ks} y={y} step={step} />
      {at.map((_, i) => i).filter((i) => i > from).map((i) => {
        const up = at[i] > at[i - 2] || (!(at[i] < at[i - 2]) && at[i - 1] > at[i - 3])
        return <path key={i} d={`M${x(i - 1)} ${y(at[i - 1])} L${x(i)} ${y(at[i])} L${x(i)} ${y(at[i - 2])} L${x(i - 1)} ${y(at[i - 3])} Z`} fill={up ? LONG : SHORT} opacity={0.18} />
      })}
      <Path pts={seg(2)} color={SHORT} width={1.4} />
      <Path pts={seg(0)} color={VW} width={2} />
      {buy > 0 && <Note x={x(buy)} y={y(at[buy - 2]) + 4} tx={x(buy) - 10} ty={182} text="BUY: la linea risale" />}
      {sell > 0 && <Note x={x(sell)} y={y(at[sell - 2]) - 4} tx={x(sell) - 60} ty={22} text="SELL: la linea riscende" />}
      <Legend items={[[VW, 'AlphaTrend'], [SHORT, '2 candele prima']]} />
    </Frame>
  )
}

function Ctx4hDia() {
  const cl = [50, 51.5, 51, 53, 55, 57, 58, 60, 62.5, 64, 63.5, 62, 62.8, 61.5, 62.4, 61.2, 62, 60.8, 61.5, 59, 57, 55.5, 53.5, 52, 50.5, 49, 47.5]
  const ks = mk(cl, 1.1)
  const y = scale(44, 68, 14, H - 50)
  const x = (i: number) => 22 + i * 13.6
  const sy = H - 40
  // tratti della fascia: cambiano solo a una chiusura delle 4 ore (linee tratteggiate)
  const segs: [number, number, string][] = [[0, 11.5, 'rgba(92,201,138,0.85)'], [11.5, 19.5, 'rgba(237,228,209,0.3)'], [19.5, 26.6, 'rgba(240,93,70,0.85)']]
  return (
    <Frame caption="Contesto 4h: la fascia in basso dice il regime sulle candele da 4 ore mentre guardi un timeframe più corto.">
      <Candles ks={ks} y={y} step={13.6} />
      {[11.5, 19.5].map((i) => <line key={i} x1={x(i)} x2={x(i)} y1={12} y2={sy + 6} stroke={BONE3} strokeDasharray="1 3" />)}
      {segs.map(([a, b, col], i) => <rect key={i} x={x(a) - (i ? 0 : 6)} y={sy} width={x(b) - x(a) + (i ? 0 : 6)} height={6} fill={col} />)}
      <Note x={x(5)} y={sy + 3} tx={30} ty={28} text={['Verde: sopra l’EMA200 e', 'AlphaTrend al rialzo']} />
      <Note x={x(15.5)} y={sy + 3} tx={176} ty={112} text={['Grigio: i due', 'non concordano']} />
      <Note x={x(23)} y={sy + 3} tx={388} ty={30} text={['Rosso: sotto l’EMA200 e', 'AlphaTrend al ribasso']} align="end" />
      <Label x={x(11.5) + 4} y={20} text="CHIUSURA 4H" />
      <Legend items={[[LONG, 'rialzo'], [BONE3, 'misto'], [SHORT, 'ribasso']]} />
    </Frame>
  )
}

export const DIAGRAMS: Record<string, () => ReactNode> = {
  alphaTrend: AlphaTrendDia,
  ctx4h: Ctx4hDia,
  ema: Ema,
  vwap: Vwap,
  volume: Volume,
  markers: Markers,
  footprint: Footprint,
  volFootprint: VolFootprint,
  cvd: Cvd,
  divergences: Divergences,
  bigTrades: BigTrades,
  icebergs: Icebergs,
  effort: Effort,
  profile: ProfileDia,
  deltaProfile: DeltaProfile,
  tpo: Tpo,
  sessionStats: SessionStatsDia,
  heatmap: Heatmap,
  walls: Walls,
  zones: Zones,
  anchored: Anchored,
  dom: DomDia,
  tape: TapeDia,
  liquidations: LiqDia,
  oi: OiDia,
  vwapBands: BandsDia,
  prevDay: PrevDayDia,
}
