import { useEffect, useState } from 'react'
import { KeyRound, RefreshCw, ShieldCheck, X } from 'lucide-react'
import { link } from '../lib/ws'
import { setState, toast, useStore } from '../lib/store'
import { applyOkxStatus } from '../lib/sync'
import type { OkxStatus } from '../lib/types'
import './metrics.css'

/** Collegamento del conto OKX reale: la chiave la scrive Leo, va solo al programma sul PC e torna indietro solo "presente". */
export function OkxLinkDialog() {
  const open = useStore((s) => s.okxLinkOpen)
  const st = useStore((s) => s.okxStatus)
  const [key, setKey] = useState('')
  const [secret, setSecret] = useState('')
  const [pass, setPass] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [del, setDel] = useState(false)
  const close = () => {
    setKey(''); setSecret(''); setPass(''); setErr(null); setDel(false)
    setState({ okxLinkOpen: false })
  }
  useEffect(() => {
    if (!open) return
    link.call('okx_link_status').then((r) => applyOkxStatus(r.real)).catch(() => {})
    const k = (e: KeyboardEvent) => e.key === 'Escape' && close()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open])
  if (!open) return null

  const run = async (name: string, cmd: string, args: Record<string, any> = {}) => {
    setErr(null)
    setBusy(name)
    try {
      const r = await link.call(cmd, args)
      applyOkxStatus(r.real as OkxStatus)
      return r.real as OkxStatus
    } catch (e: any) {
      setErr(e.message)
      return null
    } finally {
      setBusy(null)
    }
  }
  const save = async () => {
    const r = await run('save', 'okx_keys_set', { key, secret, passphrase: pass })
    setKey(''); setSecret(''); setPass('') // i campi non tengono mai le chiavi dopo il salvataggio
    if (r?.tested) toast({ kind: 'info', title: 'Conto OKX collegato', body: r.can_trade ? 'Permesso Trade attivo' : 'Chiave in sola lettura' }, 4000)
  }
  const ready = key.trim() && secret.trim() && pass.trim()

  return (
    <div className="mx-modal-wrap okx-link-wrap" onClick={close}>
      <div className="mx-modal" role="dialog" aria-label="Collega account OKX" onClick={(e) => e.stopPropagation()}>
        <div className="section-head">
          <span className="strong">Collega account OKX</span>
          <span className="grow" />
          <span className={`tag ${st?.tested ? 'long' : ''}`}>{st?.tested ? (st.connected ? 'Collegato · in tempo reale' : 'Collegato') : st?.set ? 'Chiave presente' : 'Non collegato'}</span>
          <button className="btn ghost icon" onClick={close} title="Chiudi"><X size={14} /></button>
        </div>
        <div className="mx-modal-body">
          {st?.set ? (
            <dl className="kv num okx-status">
              <dt>Chiave</dt><dd><KeyRound size={12} /> presente ✓ (cifrata su questo PC)</dd>
              <dt>Permesso Trade</dt><dd className={st.can_trade ? 'up' : 'down'}>{st.tested ? (st.can_trade ? 'sì' : 'no · sola lettura') : '–'}</dd>
              <dt>Livello conto</dt><dd>{st.acct_ok == null ? '–' : st.acct_ok ? 'margine: ok per i perpetual' : 'spot: non adatto ai perpetual'}</dd>
              <dt>Modalità posizioni</dt><dd>{st.pos_mode === 'net_mode' ? 'net ✓' : st.pos_mode === 'long_short_mode' ? 'long/short' : '–'}
                {st.pos_mode === 'long_short_mode' && <button className="btn sm" style={{ marginLeft: 8 }} disabled={!!busy} onClick={() => run('net', 'okx_position_mode_net')}>Passa a net</button>}
              </dd>
              <dt>Aggiornamenti</dt><dd>{st.connected ? 'in tempo reale' : 'canale privato non collegato'}</dd>
            </dl>
          ) : (
            <ol className="mx-steps">
              <li>Su OKX: <em>Profilo → API → Crea chiave API</em>, permessi <strong>Lettura</strong> (per iniziare solo questo) e poi <strong>Trade</strong>. <strong>Mai Prelievo.</strong></li>
              <li>Lega la chiave all’indirizzo IP di questo PC.</li>
              <li>Scrivi qui chiave, segreto e passphrase: vengono cifrate e salvate solo su questo PC, mai nel repository.</li>
            </ol>
          )}
          {st?.error && <div className="form-error">{st.error}</div>}
          {err && <div className="form-error">{err}</div>}
          <form className="mx-form on" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (ready) save() }}>
            <label className="field"><span className="label">API key{st?.set ? ' · sostituisci' : ''}</span><input className="input" autoComplete="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} /></label>
            <label className="field"><span className="label">Secret</span><input className="input" type="password" autoComplete="new-password" value={secret} onChange={(e) => setSecret(e.target.value)} /></label>
            <label className="field"><span className="label">Passphrase</span><input className="input" type="password" autoComplete="new-password" value={pass} onChange={(e) => setPass(e.target.value)} /></label>
          </form>
          <p className="faint mx-safe"><ShieldCheck size={13} /> Mai il permesso Prelievo: con Lettura + Trade lo scanner può operare ma non spostare fondi fuori dal conto.</p>
        </div>
        <div className="mx-modal-foot">
          {st?.set && (del ? (
            <button className="btn sm sell" onClick={() => { setDel(false); run('del', 'okx_keys_delete') }} onBlur={() => setDel(false)} autoFocus>Conferma eliminazione</button>
          ) : (
            <button className="btn sm danger" onClick={() => setDel(true)}>Elimina chiave</button>
          ))}
          <span className="grow" />
          {st?.set && <button className="btn sm ghost" disabled={!!busy} onClick={() => run('test', 'okx_test')}><RefreshCw size={12} className={busy === 'test' ? 'spin' : ''} /> Prova collegamento</button>}
          <button className={`btn primary sm ${busy === 'save' ? 'loading' : ''}`} disabled={!ready || !!busy} onClick={save}>{st?.set ? 'Sostituisci chiave' : 'Salva e collega'}</button>
        </div>
      </div>
    </div>
  )
}
