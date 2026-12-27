import type { Mapper } from './draw'
import { hexA } from '../lib/drawings'
import { fibLabels, fibPrice, type FibStyle } from '../lib/fib'
import { px as fmtPx } from '../lib/format'

/** Estremi orizzontali delle linee sullo schermo, con l'estensione scelta. */
export function fibSpan(xa: number, xb: number, width: number, ext: FibStyle['ext']): [number, number] {
  let x0 = Math.min(xa, xb)
  let x1 = Math.max(xa, xb)
  if (ext === 'left' || ext === 'both') x0 = Math.min(x0, 0)
  if (ext === 'right' || ext === 'both') x1 = Math.max(x1, width)
  return [x0, x1]
}

export const fibName = (v: number) => String(v).replace('.', ',')

/** Livelli con riempimento fra l'uno e l'altro, linea fra i due punti e, a sinistra, livello e prezzo. */
export function drawFib(g: CanvasRenderingContext2D, m: Mapper, f: { p1: [number, number]; p2: [number, number] } & FibStyle, color: string, sel: boolean, tick?: number) {
  const xa = m.x(f.p1[0])
  const xb = m.x(f.p2[0])
  const ya = m.y(f.p1[1])
  const yb = m.y(f.p2[1])
  if (xa == null || xb == null || ya == null || yb == null) return
  const [x0, x1] = fibSpan(xa, xb, m.width, f.ext)
  if (x1 < 0 || x0 > m.width) return
  const rows = f.levels.filter((l) => l.on).map((l) => ({ ...l, price: fibPrice(f.p1[1], f.p2[1], l.v, f.reverse) }))
    .map((l) => ({ ...l, y: l.price > 0 ? m.y(l.price) : null })).filter((l): l is typeof l & { y: number } => l.y != null)
    .sort((a, b) => a.v - b.v)
  g.save()
  g.beginPath()
  g.rect(0, 0, m.width, m.height)
  g.clip()
  g.setLineDash([])
  // la fascia ha il colore del livello più lontano da 0, come su TradingView
  for (let i = 1; i < rows.length; i++) {
    g.fillStyle = hexA(rows[i].color, f.opacity)
    g.fillRect(x0, Math.min(rows[i - 1].y, rows[i].y), x1 - x0, Math.abs(rows[i].y - rows[i - 1].y))
  }
  g.lineWidth = sel ? 1.5 : 1
  for (const l of rows) {
    const y = Math.round(l.y) + 0.5
    g.strokeStyle = l.color
    g.beginPath()
    g.moveTo(x0, y)
    g.lineTo(x1, y)
    g.stroke()
  }
  g.strokeStyle = hexA(color, 0.7)
  g.lineWidth = 1
  g.setLineDash([4, 4])
  g.beginPath()
  g.moveTo(xa, ya)
  g.lineTo(xb, yb)
  g.stroke()
  g.setLineDash([])
  g.font = '600 10.5px Archivo, system-ui, sans-serif'
  g.textBaseline = 'middle'
  const show = fibLabels(rows)
  rows.forEach((l, i) => {
    if (!show.has(i)) return
    const txt = fibName(l.v) + (f.prices ? ` (${fmtPx(l.price, tick)})` : '')
    const w = g.measureText(txt).width
    // a sinistra delle linee; se lì non c'è posto, dentro, sopra la linea
    const inside = x0 - w - 6 < 2
    const x = inside ? Math.max(x0, 0) + 5 : x0 - w - 6
    const y = inside ? l.y - 7 : l.y
    g.fillStyle = 'rgba(17,16,14,0.78)'
    g.fillRect(x - 2, y - 6.5, w + 4, 13)
    g.fillStyle = l.color
    g.fillText(txt, x, y + 0.5)
  })
  g.restore()
}
