// Ritracciamento di Fibonacci come su TradingView: il primo punto è il livello 1, il secondo il livello 0.
// Senza import, così si può provare da solo.
export interface FibLevel { v: number; color: string; on: boolean }
export type FibExt = 'none' | 'left' | 'right' | 'both'
export interface FibStyle { levels: FibLevel[]; opacity: number; ext: FibExt; reverse: boolean; prices: boolean }

const L = (v: number, color: string, on = true): FibLevel => ({ v, color, on })
/** Livelli e colori di TradingView; accesi quelli del ritracciamento, le estensioni si accendono dal menu. */
export const FIB_LEVELS: FibLevel[] = [
  L(0, '#787b86'), L(0.236, '#f23645'), L(0.382, '#ff9800'), L(0.5, '#4caf50'), L(0.618, '#089981'), L(0.786, '#00bcd4'),
  L(1, '#787b86'), L(1.272, '#81c784', false), L(1.618, '#2962ff', false), L(2.618, '#f23645', false), L(3.618, '#9c27b0', false), L(4.236, '#e91e63', false),
]
export const FIB_MAX = 24
export const fibDefault = (): FibStyle => ({ levels: FIB_LEVELS.map((x) => ({ ...x })), opacity: 0.12, ext: 'none', reverse: false, prices: true })

/** Prezzo di un livello: 0 = secondo punto, 1 = primo punto (al contrario se invertito); oltre 1 si prosegue. */
export function fibPrice(p1: number, p2: number, v: number, reverse = false) {
  const [zero, one] = reverse ? [p1, p2] : [p2, p1]
  return zero + (one - zero) * v
}

/** Impostazioni salvate nel browser, ripulite: una voce rovinata torna al valore iniziale. */
export function cleanFib(x: any): FibStyle {
  const d = fibDefault()
  if (!x || typeof x !== 'object') return d
  const levels = Array.isArray(x.levels)
    ? x.levels.filter((l: any) => l && typeof l.v === 'number' && Math.abs(l.v) <= 20 && /^#[0-9a-f]{6}$/i.test(l.color)).slice(0, FIB_MAX)
      .map((l: any): FibLevel => ({ v: l.v, color: l.color.toLowerCase(), on: l.on !== false }))
    : []
  return {
    levels: levels.length ? levels : d.levels,
    opacity: typeof x.opacity === 'number' && x.opacity >= 0 && x.opacity <= 1 ? x.opacity : d.opacity,
    ext: ['none', 'left', 'right', 'both'].includes(x.ext) ? x.ext : d.ext,
    reverse: x.reverse === true,
    prices: x.prices !== false,
  }
}

const TOP = [0, 1, 0.618, 0.5, 0.382, 0.786, 0.236, 1.618]
/** Quali etichette mostrare quando i livelli sono fitti: prima i più usati, le altre solo se restano `gap` pixel liberi. */
export function fibLabels(rows: { v: number; y: number }[], gap = 11): Set<number> {
  const rank = (v: number) => { const i = TOP.indexOf(v); return i < 0 ? TOP.length : i }
  const order = rows.map((_, i) => i).sort((a, b) => rank(rows[a].v) - rank(rows[b].v) || a - b)
  const out = new Set<number>()
  for (const i of order) if (![...out].some((j) => Math.abs(rows[j].y - rows[i].y) < gap)) out.add(i)
  return out
}
