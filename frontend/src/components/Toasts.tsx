import { BellRing, CircleAlert, CircleCheck, Info, Radio } from 'lucide-react'
import { select, setState, useStore } from '../lib/store'

const ICON = { signal: Radio, exit: BellRing, fill: CircleCheck, error: CircleAlert, info: Info }

export function Toasts() {
  const toasts = useStore((s) => s.toasts)
  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map((t) => {
        const I = ICON[t.kind]
        return (
          <div key={t.id} className={`toast ${t.kind}`} onClick={() => {
            if (t.inst) select(t.inst)
            setState((s) => ({ toasts: s.toasts.filter((x) => x.id !== t.id) }))
          }}>
            <I size={15} className="toast-icon" />
            <div>
              <div className="strong">{t.title}</div>
              {t.body && <div className="muted">{t.body}</div>}
            </div>
          </div>
        )
      })}
    </div>
  )
}
