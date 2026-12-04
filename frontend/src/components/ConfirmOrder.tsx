import { useEffect, useSyncExternalStore } from 'react'
import { ShieldAlert } from 'lucide-react'
import { getState } from '../lib/store'
import { num, px, qty as fq, shortInst } from '../lib/format'

export interface RealOrder {
  inst: string
  side: 'buy' | 'sell'
  type: string
  qty: number
  px?: number | null
  trigger?: number | null
  sl?: number | null
  tp?: number | null
  /** prezzo di riferimento per il valore (limite, attivazione o ultimo) */
  ref?: number
}

type Pending = { order: RealOrder; resolve: (ok: boolean) => void } | null
let pending: Pending = null
const subs = new Set<() => void>()
const emit = () => subs.forEach((f) => f())

/** Chiede conferma prima di ogni ordine nuovo sul conto OKX reale. true = invia, false = annullato. */
export function confirmRealOrder(order: RealOrder): Promise<boolean> {
  pending?.resolve(false)
  return new Promise((resolve) => {
    pending = { order, resolve }
    emit()
  })
}

function close(ok: boolean) {
  const p = pending
  pending = null
  emit()
  p?.resolve(ok)
}

const TYPES: Record<string, string> = { market: 'A mercato', limit: 'Limite', stop_market: 'Stop', stop_limit: 'Stop limite' }

/** Finestra di conferma: montata una volta in App. */
export function ConfirmOrderHost() {
  const p = useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb) }, () => pending)
  useEffect(() => {
    if (!p) return
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') close(false) }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [p])
  if (!p) return null
  const o = p.order
  const s = getState()
  const tick = s.instruments[o.inst]?.tickSz
  const base = s.instruments[o.inst]?.base ?? ''
  const ref = o.px ?? o.trigger ?? o.ref ?? s.prices[o.inst]?.last ?? 0
  const value = o.qty * (ref || 0)
  const lev = s.settings?.paper.leverage ?? 1
  const mode = s.settings?.paper.margin_mode === 'cross' ? 'cross' : 'isolato'
  const buy = o.side === 'buy'
  return (
    <div className="mx-modal-wrap real-confirm-wrap" onClick={() => close(false)}>
      <div className="mx-modal real-confirm" role="alertdialog" aria-modal="true" aria-label="Conferma ordine sul conto reale" onClick={(e) => e.stopPropagation()}>
        <div className="real-confirm-head"><ShieldAlert size={16} /> Ordine sul conto REALE · soldi veri</div>
        <div className="real-confirm-title">
          <span className={buy ? 'up' : 'down'}>{buy ? 'Compra · Long' : 'Vendi · Short'}</span> <span className="strong">{shortInst(o.inst)}</span>
        </div>
        <dl className="kv num">
          <dt>Tipo</dt><dd>{TYPES[o.type] ?? o.type}</dd>
          <dt>Quantità</dt><dd>{fq(o.qty)} {base}</dd>
          {o.trigger != null && <><dt>Attivazione</dt><dd>{px(o.trigger, tick)}</dd></>}
          {o.px != null && <><dt>Prezzo limite</dt><dd>{px(o.px, tick)}</dd></>}
          <dt>Valore</dt><dd className="strong">≈ {num(value, 2)} USDT</dd>
          <dt>Leva · margine</dt><dd>{lev}x · {mode}</dd>
          <dt>Stop loss</dt><dd>{o.sl ? px(o.sl, tick) : '–'}</dd>
          <dt>Target</dt><dd>{o.tp ? px(o.tp, tick) : '–'}</dd>
        </dl>
        <div className="mx-modal-foot">
          <button className="btn" onClick={() => close(false)} autoFocus>Annulla</button>
          <button className={`btn big ${buy ? 'buy' : 'sell'}`} onClick={() => close(true)}>Invia ordine REALE</button>
        </div>
      </div>
    </div>
  )
}
