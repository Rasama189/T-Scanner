import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Star } from 'lucide-react'
import { useStore } from '../lib/store'
import { toggleFavorite } from '../lib/favorites'

export function useNow(ms = 1000) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(t)
  }, [ms])
  return now
}

/** Popover posizionato in modo fisso (non viene tagliato dai contenitori con overflow). */
export function Popover({ anchor, onClose, children, align = 'left', width }: {
  anchor: DOMRect | { x: number; y: number }
  onClose: () => void
  children: ReactNode
  align?: 'left' | 'right'
  width?: number
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ left: number; top: number }>({ left: -9999, top: -9999 })
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const a = anchor as any
    let left = 'width' in a ? (align === 'left' ? a.left : a.right - r.width) : a.x
    let top = 'height' in a ? a.bottom + 6 : a.y
    left = Math.max(8, Math.min(left, window.innerWidth - r.width - 8))
    if (top + r.height > window.innerHeight - 8) top = Math.max(8, ('top' in a ? a.top - r.height - 6 : a.y - r.height))
    setPos({ left, top })
  }, [anchor, align])
  useEffect(() => {
    const down = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose()
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    setTimeout(() => window.addEventListener('mousedown', down), 0)
    window.addEventListener('keydown', key)
    return () => {
      window.removeEventListener('mousedown', down)
      window.removeEventListener('keydown', key)
    }
  }, [onClose])
  return createPortal(
    <div ref={ref} className="popover" style={{ ...pos, width }} role="dialog">
      {children}
    </div>,
    document.body,
  )
}

/** Segno di stato a linea: piena = attivo, tratteggiata = storico, doppia = nuovo, mezza = in attesa. */
export function Tick({ state, color = 'currentColor' }: { state: 'new' | 'active' | 'past' | 'pending'; color?: string }) {
  return (
    <svg width="8" height="22" viewBox="0 0 8 22" aria-hidden="true" style={{ flex: 'none', color }}>
      {state === 'new' && (
        <>
          <line x1="2" y1="1" x2="2" y2="21" stroke={color} strokeWidth="1.6" />
          <line x1="6" y1="1" x2="6" y2="21" stroke={color} strokeWidth="1.6" />
        </>
      )}
      {state === 'active' && <line x1="4" y1="1" x2="4" y2="21" stroke={color} strokeWidth="2" />}
      {state === 'past' && <line x1="4" y1="1" x2="4" y2="21" stroke={color} strokeWidth="1.4" strokeDasharray="2.5 2.5" />}
      {state === 'pending' && <line x1="4" y1="8" x2="4" y2="21" stroke={color} strokeWidth="1.6" />}
    </svg>
  )
}

export function Seg<T extends string>({ value, options, onChange, full, size }: {
  value: T
  options: { v: T; label: ReactNode; cls?: string; title?: string }[]
  onChange: (v: T) => void
  full?: boolean
  size?: 'sm'
}) {
  return (
    <div className={`seg${full ? ' full' : ''}`} role="radiogroup" style={size === 'sm' ? { fontSize: 10.5 } : undefined}>
      {options.map((o) => (
        <button key={o.v} role="radio" aria-checked={o.v === value} title={o.title}
          className={`${o.v === value ? 'on' : ''} ${o.cls ?? ''}`} onClick={() => onChange(o.v)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Dir({ side, short }: { side: 'long' | 'short'; short?: boolean }) {
  return <span className={`tag ${side}`}>{side === 'long' ? (short ? 'L' : 'Long') : short ? 'S' : 'Short'}</span>
}

/** Stella dei preferiti: piena (sodio) se la coppia è tra i preferiti. */
export function FavStar({ inst, size = 13 }: { inst: string; size?: number }) {
  const on = useStore((s) => s.settings?.favorites?.includes(inst) ?? false)
  return (
    <button type="button" className={`fav-star ${on ? 'on' : ''}`} aria-pressed={on}
      title={on ? 'Togli dai preferiti' : 'Aggiungi ai preferiti'}
      onClick={(e) => { e.stopPropagation(); toggleFavorite(inst) }}>
      <Star size={size} fill={on ? 'currentColor' : 'none'} strokeWidth={1.8} />
    </button>
  )
}

export type CtxRel = 'pro' | 'contro' | 'misto'

/** Contesto 4h rispetto alla direzione dell'operazione (null se il contesto non c'è). */
export function ctxRel(state: number | null | undefined, side: 'long' | 'short'): CtxRel | null {
  if (state == null) return null
  if (state === 0) return 'misto'
  return state === (side === 'long' ? 1 : -1) ? 'pro' : 'contro'
}

const CTX_WHAT = {
  '1': 'rialzo (prezzo sopra l’EMA200 e AlphaTrend al rialzo)',
  '-1': 'ribasso (prezzo sotto l’EMA200 e AlphaTrend al ribasso)',
  '0': 'misto (EMA200 e AlphaTrend non concordano)',
} as const
const CTX_REL = { pro: 'A favore', contro: 'Contro', misto: 'Né a favore né contro' } as const

/** Etichetta "4h": verde se il contesto 4h era a favore dell'operazione, rossa se contro, gialla se misto. */
export function Ctx4h({ state, side, when }: { state?: number | null; side: 'long' | 'short'; when: string }) {
  const rel = ctxRel(state, side)
  if (!rel) return null
  return (
    <span className={`mtf-chip ctx ${rel}`}
      title={`Contesto 4h ${when}: ${CTX_WHAT[String(state) as keyof typeof CTX_WHAT]}. ${CTX_REL[rel]}${rel === 'misto' ? '' : ` del ${side}`}.`}>4h</span>
  )
}
