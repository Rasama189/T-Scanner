import { useState } from 'react'
import { Plus, X } from 'lucide-react'
import { FIB_MAX, fibDefault, type FibExt, type FibLevel, type FibStyle } from '../lib/fib'

const EXT: { v: FibExt; label: string }[] = [{ v: 'none', label: 'No' }, { v: 'left', label: 'Sinistra' }, { v: 'right', label: 'Destra' }, { v: 'both', label: 'Entrambi' }]

/** Valore di un livello: si scrive libero (anche con la virgola) e vale quando esci dal campo o premi Invio. */
function LevelInput({ value, onCommit }: { value: number; onCommit: (v: number) => void }) {
  const [txt, setTxt] = useState<string | null>(null)
  const done = () => {
    const n = Number((txt ?? '').trim().replace(',', '.'))
    if (txt?.trim() && Number.isFinite(n) && Math.abs(n) <= 20) onCommit(Math.round(n * 10000) / 10000)
    setTxt(null)
  }
  return <input className="input num fib-val" inputMode="decimal" aria-label="Valore del livello" value={txt ?? String(value).replace('.', ',')}
    onChange={(e) => setTxt(e.target.value)} onBlur={done} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
}

/** Livelli di Fibonacci: acceso o spento, valore, colore; estensione delle linee e prezzi. `onLive` = si vede subito, `onSave` = si salva. */
export function FibEditor({ value, onLive, onSave }: { value: FibStyle; onLive: (p: Partial<FibStyle>) => void; onSave: (p: Partial<FibStyle>) => void }) {
  const set = (i: number, p: Partial<FibLevel>) => value.levels.map((l, k) => (k === i ? { ...l, ...p } : l))
  return (
    <div className="fib-ed" onKeyDown={(e) => { if (e.key === 'Delete' || e.key === 'Backspace') e.stopPropagation() }}>
      <div className="label">Livelli di Fibonacci</div>
      <div className="fib-grid">
        {value.levels.map((l, i) => (
          <div key={i} className="fib-row">
            <label className="check"><input type="checkbox" checked={l.on} aria-label={`Livello ${l.v}`} onChange={(e) => onSave({ levels: set(i, { on: e.target.checked }) })} /></label>
            <LevelInput value={l.v} onCommit={(v) => v !== l.v && onSave({ levels: set(i, { v }) })} />
            <input type="color" className="ind-color" value={l.color} aria-label={`Colore del livello ${l.v}`}
              onChange={(e) => onLive({ levels: set(i, { color: e.target.value.toLowerCase() }) })} />
            <button className="btn ghost sm" title="Togli il livello" aria-label={`Togli il livello ${l.v}`} disabled={value.levels.length < 2}
              onClick={() => onSave({ levels: value.levels.filter((_, k) => k !== i) })}><X size={12} /></button>
          </div>
        ))}
      </div>
      <button className="btn ghost sm" disabled={value.levels.length >= FIB_MAX} onClick={() => onSave({ levels: [...value.levels, { v: 2, color: '#f0b43c', on: true }] })}>
        <Plus size={12} /> <span>Aggiungi livello</span>
      </button>
      <div className="fib-ext">
        <span>Estendi le linee</span>
        <div className="seg full">{EXT.map((x) => <button key={x.v} className={value.ext === x.v ? 'on' : ''} onClick={() => onSave({ ext: x.v })}>{x.label}</button>)}</div>
      </div>
      <label className="check"><input type="checkbox" checked={value.prices} onChange={(e) => onSave({ prices: e.target.checked })} />Mostra i prezzi</label>
      <div className="fib-foot">
        <span className="faint">Il prossimo Fibonacci nasce con queste impostazioni</span>
        <button className="btn ghost sm" onClick={() => onSave({ ...fibDefault(), reverse: value.reverse })}>Ripristina</button>
      </div>
    </div>
  )
}
