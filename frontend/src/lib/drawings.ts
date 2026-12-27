// Disegni sul grafico (linea orizzontale, trendline, rettangolo, Fibonacci) salvati dal programma per ogni coppia.
// Valgono su tutti i timeframe perché sono in tempo (ms) e prezzo. Ogni linea può avere un avviso
// che scatta una volta sola quando il prezzo la tocca (controllo nel programma, anche a grafico chiuso).
import { cleanFib, type FibStyle } from './fib'
import { link } from './ws'

export type DrawKind = 'hline' | 'trend' | 'rect' | 'fib'

export interface Drawing extends Partial<Omit<FibStyle, 'opacity'>> {
  id: string
  kind: DrawKind
  color: string
  alert: boolean
  fired_ts: number | null
  fired_px: number | null
  created?: number
  price?: number // hline
  p1?: [number, number] // trend, rect e fib: [ts, prezzo] (rect: due angoli opposti; fib: livello 1 e livello 0)
  p2?: [number, number]
  opacity?: number // rect e fib: riempimento da 0 a 1
}

export const DRAW_COLORS = ['#f0b43c', '#8db9da', '#a855f7', '#5cc98a', '#f05d46', '#ede4d1']

/** Opacità dell'ultimo rettangolo: il prossimo nasce uguale. */
export function lastOpacity() {
  const v = Number(localStorage.getItem('rectOpacity'))
  return isFinite(v) && v > 0 && v <= 1 ? v : 0.2
}

/** Impostazioni dell'ultimo Fibonacci: il prossimo nasce uguale. */
export function lastFib(): FibStyle {
  try {
    return cleanFib(JSON.parse(localStorage.getItem('fibStyle') || 'null'))
  } catch {
    return cleanFib(null)
  }
}
export const fibStyle = (d: Drawing): FibStyle => cleanFib(d)
export function rememberFib(s: FibStyle) {
  localStorage.setItem('fibStyle', JSON.stringify({ ...s, reverse: false }))
}

/** Colore #rrggbb con trasparenza. */
export function hexA(hex: string, a: number) {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${Math.max(0, Math.min(1, a))})`
}

let state: { inst: string; items: Drawing[]; selected: string | null; version: number } = { inst: '', items: [], selected: null, version: 0 }
const subs = new Set<() => void>()

function set(patch: Partial<typeof state>) {
  state = { ...state, ...patch, version: state.version + 1 }
  subs.forEach((f) => f())
}

export const drawings = {
  get: () => state,
  subscribe(fn: () => void) {
    subs.add(fn)
    return () => {
      subs.delete(fn)
    }
  },
  select(id: string | null) {
    if (id !== state.selected) set({ selected: id })
  },
  /** Aggiorna in locale (durante il trascinamento), senza salvare. */
  local(d: Drawing) {
    set({ items: state.items.map((x) => (x.id === d.id ? d : x)) })
  },
}

export async function loadDrawings(inst: string) {
  if (state.inst !== inst) set({ inst, items: [], selected: null })
  try {
    const items = await link.call<Drawing[]>('drawings', { inst })
    if (state.inst === inst) set({ items })
  } catch {
    /* il programma non risponde: si riprova al prossimo cambio */
  }
}

export async function saveDrawing(d: Partial<Drawing> & { kind: DrawKind }) {
  const inst = state.inst
  const saved = await link.call<Drawing>('drawing_save', { inst, drawing: d })
  if (state.inst === inst) {
    const has = state.items.some((x) => x.id === saved.id)
    set({ items: has ? state.items.map((x) => (x.id === saved.id ? saved : x)) : [...state.items, saved] })
  }
  return saved
}

export async function deleteDrawing(id: string) {
  const inst = state.inst
  set({ items: state.items.filter((x) => x.id !== id), selected: state.selected === id ? null : state.selected })
  await link.call('drawing_delete', { inst, id })
}

/** Prezzo della linea all'istante ts (la trendline continua verso destra). */
export function linePrice(d: Drawing, ts: number): number | null {
  if (d.kind === 'hline') return d.price ?? null
  if (d.kind !== 'trend') return null
  let [t1, p1] = d.p1!
  let [t2, p2] = d.p2!
  if (t1 === t2) return null
  if (t2 < t1) [t1, p1, t2, p2] = [t2, p2, t1, p1]
  return p1 + ((p2 - p1) * (ts - t1)) / (t2 - t1)
}

export function startDrawingsSync() {
  link.on('drawings', ({ inst, items }: { inst: string; items: Drawing[] }) => {
    if (inst === state.inst) set({ items, selected: items.some((x) => x.id === state.selected) ? state.selected : null })
  })
  link.on('_link', (ok: boolean) => {
    if (ok && state.inst) loadDrawings(state.inst)
  })
}
