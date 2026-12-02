import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { HELP, KIND_LABEL } from '../lib/help'
import { DIAGRAMS } from './HelpDiagrams'

export function HelpButton({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <button type="button" className="help-btn" onClick={onClick} title={`Come funziona: ${label}`} aria-label={`Guida: ${label}`}>?</button>
  )
}

export function HelpView({ id, on, onToggle, onBack }: { id: string; on: boolean | null; onToggle: (v: boolean) => void; onBack: () => void }) {
  const h = HELP[id]
  const keys = Object.keys(HELP)
  const [cur, setCur] = useState(id)
  useEffect(() => setCur(id), [id])
  if (!h) return null
  const go = (d: number) => {
    const n = keys[(keys.indexOf(cur) + d + keys.length) % keys.length]
    setCur(n)
  }
  const hh = HELP[cur]
  return (
    <div className="help" onKeyDown={(e) => { if (e.key === 'ArrowLeft') go(-1); if (e.key === 'ArrowRight') go(1) }}>
      <div className="help-head">
        <button className="btn ghost sm icon" onClick={onBack} title="Torna agli indicatori" autoFocus><ChevronLeft size={14} /></button>
        <div className="help-title">
          <div className="strong">{hh.title}</div>
          <span className={`tag ${hh.kind === 'stima' ? 'ev' : ''}`}>{KIND_LABEL[hh.kind]}</span>
        </div>
        <span className="grow" />
        <button className="btn ghost sm icon" onClick={() => go(-1)} title="Indicatore precedente"><ChevronLeft size={13} /></button>
        <button className="btn ghost sm icon" onClick={() => go(1)} title="Indicatore successivo"><ChevronRight size={13} /></button>
      </div>
      <div className="help-body" key={cur}>
        {DIAGRAMS[cur] && DIAGRAMS[cur]()}
        <p className="help-what">{hh.what}</p>
        <h4 className="label">Come si legge</h4>
        <ul>{hh.read.map((t, k) => <li key={k}>{t}</li>)}</ul>
        <h4 className="label">Come usarlo con EMA9 × VWAP</h4>
        <ul>{hh.use.map((t, k) => <li key={k}>{t}</li>)}</ul>
        {hh.limits && (
          <>
            <h4 className="label">Limiti</h4>
            <p className="help-limits">{hh.limits}</p>
          </>
        )}
      </div>
      {cur === id && on != null && (
        <div className="help-foot">
          <label className="check"><input type="checkbox" checked={on} onChange={(e) => onToggle(e.target.checked)} />Mostra sul grafico</label>
        </div>
      )}
    </div>
  )
}

