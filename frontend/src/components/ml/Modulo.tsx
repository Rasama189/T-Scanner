import { useCallback, useEffect, useState } from 'react'
import { X } from 'lucide-react'
import { link } from '../../lib/ws'
import { setState, useStore } from '../../lib/store'
import { Scheda } from './Scheda'
import type { DatiML } from './tipi'
import './ml.css'

const OGNI = 10_000

/** Il pannello del modulo ML: si aggiorna da solo finché è aperto. */
export function ModuloML() {
  const open = useStore((s) => s.mlOpen)
  const [d, setD] = useState<DatiML | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const chiudi = useCallback(() => setState({ mlOpen: false }), [])
  useEffect(() => {
    if (!open) return
    let vivo = true, t = 0
    const carica = async () => {
      try {
        const x = await link.call<DatiML>('ml_stato')
        if (vivo) { setD(x); setErr(null) }
      } catch (e: any) {
        if (vivo) setErr(e.message)
      }
      if (vivo) t = window.setTimeout(carica, OGNI)
    }
    carica()
    const k = (e: KeyboardEvent) => e.key === 'Escape' && !document.querySelector('.popover') && chiudi()
    window.addEventListener('keydown', k)
    return () => { vivo = false; clearTimeout(t); window.removeEventListener('keydown', k) }
  }, [open, chiudi])
  if (!open) return null
  return (
    <>
      <div className="scrim" onClick={chiudi} />
      {d ? <Scheda d={d} onClose={chiudi} avviso={err ? <p className="ml-avviso" role="alert">{err} Qui sotto vedi gli ultimi dati ricevuti.</p> : undefined} /> : (
        <section className="ml" role="dialog" aria-label="Modulo ML">
          <header className="ml-testa"><h1>Modulo ML</h1><span className="ml-paper">Soldi finti: nessun ordine arriva a OKX</span>
            <button className="btn ghost icon" onClick={chiudi} title="Chiudi" aria-label="Chiudi"><X size={15} /></button></header>
          <div className="ml-corpo">
            {err ? <p className="ml-nota" role="alert">{err}</p> : (
              <div className="ml-attesa" aria-label="Carico i dati del modulo">{[52, 74, 100, 100, 100].map((w, i) => <div key={i} className="skeleton" style={{ width: `${w}%`, height: i < 2 ? 20 : 54 }} />)}</div>
            )}
          </div>
        </section>
      )}
    </>
  )
}
