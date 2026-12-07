import { useState } from 'react'
import { BellRing, X } from 'lucide-react'
import { link } from '../lib/ws'
import { select, toast, useStore } from '../lib/store'
import { tickerFor } from '../lib/chartData'
import { duration, num, pct, px, qty, shortInst, signed } from '../lib/format'
import type { AccountName, Position, Tracked } from '../lib/types'
import { Dir, Popover, Tick, useNow } from './ui'
import { LEVEL_PROFILES, exitText, levelsText, profileName, profileShort } from '../lib/profiles'

export function Positions({ account }: { account: AccountName }) {
  const tracked = useStore((s) => s.tracked)
  const acc = useStore((s) => s.paper[account])
  const positions = acc?.positions ?? []
  const orders = acc?.orders ?? []
  const real = account === 'okx_real'
  const ro = real && acc?.can_trade === false
  return (
    <div className="scroll grow-1">
      {account === 'live' && (
        <section className="pos-section">
          <div className="pos-title"><span className="label">Posizioni seguite</span><span className="count">{tracked.length}</span></div>
          {tracked.map((t) => <TrackedRow key={t.id} t={t} />)}
          {!tracked.length && <div className="empty sm">Apri un trade paper (ticket, DOM o tasto destro sul grafico) o premi “Entrato” su un segnale: lo scanner segue la posizione e ti avvisa all’uscita prevista dal profilo del segnale.</div>}
        </section>
      )}
      <section className="pos-section">
        <div className="pos-title"><span className="label">{real ? <>Posizioni OKX · <b className="real-word">REALE</b></> : <>Posizioni paper{account === 'replay' ? ' · replay' : ''}</>}</span><span className="count">{positions.length}</span></div>
        {positions.map((p) => <PaperRow key={p.inst} p={p} account={account} ro={ro} />)}
        {!positions.length && <div className="empty sm">{real ? 'Nessuna posizione aperta sul conto OKX.' : 'Nessuna posizione aperta. Usa il ticket, il DOM o il tasto destro sul grafico.'}</div>}
      </section>
      <section className="pos-section">
        <div className="pos-title"><span className="label">Ordini in attesa</span><span className="count">{orders.length}</span></div>
        {orders.map((o) => (
          <div key={o.id} className="ord-row num">
            <span className={o.side === 'buy' ? 'up' : 'down'}>{o.side === 'buy' ? 'Acq.' : 'Vend.'}</span>
            <span className="strong" onClick={() => select(o.inst)} style={{ cursor: 'pointer' }}>{shortInst(o.inst)}</span>
            <span className="faint">{{ market: 'mercato', limit: 'limite', stop_market: 'stop', stop_limit: o.triggered ? 'stop lim. attivo' : 'stop lim.' }[o.type]}</span>
            <span>{qty(o.qty)}</span>
            <span>@ {px(o.type === 'stop_market' || (o.type === 'stop_limit' && !o.triggered) ? o.trigger : o.px)}</span>
            <span className="grow" />
            <button className="btn ghost sm icon" disabled={ro} title={ro ? 'Chiave in sola lettura' : 'Cancella ordine'} onClick={() => link.call('cancel', { account, order_id: o.id }).catch((e) => toast({ kind: 'error', title: 'Ordine non cancellato', body: e.message }))}><X size={12} /></button>
          </div>
        ))}
        {!orders.length && <div className="empty sm">Nessun ordine in attesa.</div>}
      </section>
    </div>
  )
}

function TrackedRow({ t }: { t: Tracked }) {
  const price = useStore((s) => s.prices[t.inst])
  const now = useNow(5000)
  const tk = tickerFor(t.inst) ?? price
  const last = tk?.last
  const pnl = last ? (last / t.entry_px - 1) * (t.side === 'long' ? 1 : -1) : null
  const [exit, setExit] = useState<DOMRect | null>(null)
  const exitSig = !!t.exit_signal_ts
  return (
    <div className={`trk-row ${exitSig ? 'exit' : ''}`} onClick={() => select(t.inst)}>
      <Tick state={exitSig ? 'new' : 'active'} color={exitSig ? 'var(--sodium)' : t.side === 'long' ? 'var(--long)' : 'var(--short)'} />
      <div className="trk-main">
        <div className="sig-line">
          <span className="strong">{shortInst(t.inst)}</span>
          <Dir side={t.side} />
          {t.real_pos ? <span className="tag acct-real" title="Posizione aperta sul conto OKX reale">Reale</span> : null}
          {t.paper_pos ? <span className="tag acct-paper" title="Aperta anche in paper trading">Paper</span> : null}
          {t.profile && LEVEL_PROFILES.includes(t.profile) ? <span className="tag" title={`${profileName(t.profile)} · ${levelsText(t)}`}>{profileShort(t.profile)}</span> : null}
          <span className="grow" />
          <span className={`num strong ${pnl == null ? '' : pnl >= 0 ? 'up' : 'down'}`}>{pct(pnl)}</span>
        </div>
        <div className="sig-line sub num">
          <span className="faint">da {px(t.entry_px)}</span>
          <span>{px(last)}</span>
          <span className="faint">{duration(now - t.entry_ts)}</span>
          <span className="grow" />
          <button className="btn sm" disabled={!!t.real_pos} title={t.real_pos ? 'Posizione del conto reale: esce da qui quando la chiudi (pannello Reale o OKX)' : undefined}
            onClick={(e) => { e.stopPropagation(); setExit(e.currentTarget.getBoundingClientRect()) }}>Uscito</button>
        </div>
        {exitSig && (
          <div className="exit-flag"><BellRing size={12} /> Segnale di uscita: {exitText(t).replace(/^./, (c) => c.toLowerCase())}</div>
        )}
      </div>
      {exit && <ExitDialog anchor={exit} t={t} last={last ?? t.entry_px} onClose={() => setExit(null)} />}
    </div>
  )
}

function ExitDialog({ anchor, t, last, onClose }: { anchor: DOMRect; t: Tracked; last: number; onClose: () => void }) {
  const [price, setPrice] = useState(String(last))
  const [busy, setBusy] = useState(false)
  const p = Number(price.replace(',', '.'))
  const go = async () => {
    setBusy(true)
    try {
      const r = await link.call('exit_tracked', { id: t.id, px: p })
      toast({ kind: r.pnl_pct >= 0 ? 'fill' : 'error', title: `Uscito da ${shortInst(t.inst)}`, body: `Risultato ${pct(r.pnl_pct)} · salvato nel diario` }, 5000)
      onClose()
    } catch (e: any) {
      toast({ kind: 'error', title: 'Errore', body: e.message })
    } finally {
      setBusy(false)
    }
  }
  return (
    <Popover anchor={anchor} onClose={onClose} align="right" width={240}>
      <div className="dlg" onClick={(e) => e.stopPropagation()}>
        <div className="dlg-head"><span className="strong">Uscito da {shortInst(t.inst)}</span></div>
        <div className="dlg-body">
          {t.paper_pos ? (
            <p className="muted" style={{ margin: 0, lineHeight: 1.5 }}>Chiude la posizione paper a mercato. Il tracking si chiude con il prezzo di uscita reale e tutto finisce nel diario.</p>
          ) : (
            <>
              <label className="field"><span className="label">Prezzo di uscita</span>
                <input className="input num" autoFocus value={price} onChange={(e) => setPrice(e.target.value)} inputMode="decimal" />
              </label>
              <p className="faint" style={{ margin: 0 }}>Chiude il tracking e salva l’operazione nel diario.</p>
            </>
          )}
        </div>
        <div className="dlg-foot">
          <button className="btn ghost" onClick={onClose}>Annulla</button>
          <button className={`btn primary ${busy ? 'loading' : ''}`} disabled={!t.paper_pos && !(p > 0)} onClick={go}>{t.paper_pos ? 'Chiudi a mercato' : 'Conferma uscita'}</button>
        </div>
      </div>
    </Popover>
  )
}

function PaperRow({ p, account, ro = false }: { p: Position; account: string; ro?: boolean }) {
  const tick = useStore((s) => s.instruments[p.inst]?.tickSz)
  const [confirm, setConfirm] = useState(false)
  const [closing, setClosing] = useState<DOMRect | null>(null)
  const parts = p.parts ?? []
  const multi = parts.length > 1
  const act = async (action: string, pos_id = '') => {
    try {
      await link.call('position_action', { account, inst: p.inst, action, pos_id })
    } catch (e: any) {
      toast({ kind: 'error', title: 'Azione non eseguita', body: e.message })
    }
  }
  const roe = p.margin ? p.upnl / p.margin : 0
  return (
    <div className="pp-row">
      <div className="sig-line">
        <span className="strong" style={{ cursor: 'pointer' }} onClick={() => select(p.inst)}>{shortInst(p.inst)}</span>
        <Dir side={p.side} />
        <span className="faint num">{p.leverage}x {p.mode === 'cross' ? 'cross' : 'isol.'}</span>
        {multi && <span className="tag" title="Su OKX sono posizioni separate: qui le vedi sommate">{parts.length} posizioni</span>}
        <span className="grow" />
        <span className={`num strong ${p.upnl >= 0 ? 'up' : 'down'}`}>{signed(p.upnl, 2)}</span>
        <span className={`num faint`}>{pct(roe, 1)}</span>
      </div>
      <dl className="pp-grid num">
        <dt>Dimensione</dt><dd>{qty(p.qty)}</dd>
        <dt>Prezzo medio</dt><dd>{px(p.entry, tick)}</dd>
        <dt>Attuale</dt><dd>{px(p.mark, tick)}</dd>
        <dt>Margine</dt><dd>{num(p.margin, 2)}</dd>
        <dt>Liquidazione</dt><dd className="down">{p.liq ? px(p.liq, tick) : '–'}</dd>
        <dt>Realizzato</dt><dd>{signed(p.realized - p.fees - p.funding, 2)}</dd>
        <dt>Stop</dt><dd>{p.sl ? px(p.sl, tick) : '–'}</dd>
        <dt>Target</dt><dd>{p.tp ? px(p.tp, tick) : '–'}</dd>
      </dl>
      {multi && (
        <ol className="pp-parts num">
          {parts.map((x, i) => (
            <li key={x.pos_id}>
              <span className="faint">{i + 1}ª</span>
              <span>{qty(x.qty)}</span>
              <span className="faint">a {px(x.entry, tick)}</span>
              <span className={x.upnl >= 0 ? 'up' : 'down'}>{signed(x.upnl, 2)}</span>
            </li>
          ))}
        </ol>
      )}
      <fieldset className="pp-actions" disabled={ro} title={ro ? 'Chiave in sola lettura: abilita il permesso Trade su OKX' : undefined}>
        <button className="btn sm" onClick={() => act('breakeven')} title="Sposta lo stop al prezzo di ingresso">Pareggio</button>
        <button className="btn sm" onClick={() => act('half')}>Chiudi metà</button>
        <button className="btn sm" onClick={() => act('cancel_orders')} title="Cancella gli ordini in attesa su questo strumento">Annulla ordini</button>
        {multi ? (
          <button className="btn sm danger" onClick={(e) => setClosing(e.currentTarget.getBoundingClientRect())}>Chiudi tutto</button>
        ) : confirm ? (
          <button className="btn sm sell" onClick={() => { setConfirm(false); act('close') }} onBlur={() => setConfirm(false)} autoFocus>Conferma chiusura</button>
        ) : (
          <button className="btn sm danger" onClick={() => setConfirm(true)}>Chiudi tutto</button>
        )}
      </fieldset>
      {closing && multi && <CloseDialog anchor={closing} p={p} tick={tick} act={act} onClose={() => setClosing(null)} />}
    </div>
  )
}

/** Più posizioni OKX separate sullo stesso strumento: chiede se chiuderle tutte o una sola. */
function CloseDialog({ anchor, p, tick, act, onClose }: {
  anchor: DOMRect
  p: Position
  tick?: number
  act: (action: string, pos_id?: string) => Promise<void>
  onClose: () => void
}) {
  const parts = p.parts ?? []
  const [one, setOne] = useState(false)
  const all = parts.length === 2 ? 'entrambe' : `tutte e ${parts.length}`
  const go = (action: string, pos_id?: string) => { onClose(); act(action, pos_id) }
  return (
    <Popover key={one ? 'one' : 'all'} anchor={anchor} onClose={onClose} align="right" width={280}>{/* key: si riposiziona quando cambia altezza */}
      <div className="dlg" onClick={(e) => e.stopPropagation()}>
        <div className="dlg-head"><span className="strong">Chiudi {shortInst(p.inst)}</span></div>
        <div className="dlg-body">
          {one ? (
            <>
              <p className="muted" style={{ margin: 0, lineHeight: 1.5 }}>Quale vuoi chiudere? Parte un ordine a mercato per la sua quantità; l’altra resta aperta.</p>
              <ol className="pp-parts pick num">
                {parts.map((x, i) => (
                  <li key={x.pos_id}>
                    <span className="faint">{i + 1}ª</span>
                    <span>{qty(x.qty)}</span>
                    <span className="faint">a {px(x.entry, tick)}</span>
                    <span className={x.upnl >= 0 ? 'up' : 'down'}>{signed(x.upnl, 2)}</span>
                    <button className="btn sm danger" onClick={() => go('close_part', x.pos_id)}>Chiudi</button>
                  </li>
                ))}
              </ol>
              <p className="faint" style={{ margin: 0, lineHeight: 1.45 }}>A quale delle posizioni attribuire la chiusura lo decide OKX: se ti serve chiudere proprio quella, fallo dalla sua riga su OKX.</p>
            </>
          ) : (
            <p className="muted" style={{ margin: 0, lineHeight: 1.5 }}>Su questo strumento hai {parts.length} posizioni aperte. Vuoi chiuderle {all}?</p>
          )}
        </div>
        <div className="dlg-foot">
          <button className="btn ghost" onClick={onClose}>Annulla</button>
          {!one && <button className="btn" onClick={() => setOne(true)}>No, una sola</button>}
          {!one && <button className="btn sell" onClick={() => go('close')} autoFocus>Sì, {all}</button>}
        </div>
      </div>
    </Popover>
  )
}
