import { useState } from 'react'
import { link } from '../lib/ws'
import { toast, useStore } from '../lib/store'
import { chart, tickerFor } from '../lib/chartData'
import { num, pct, px, qty as fq, shortInst } from '../lib/format'
import { lossAtStop, marketEntry, sizeFromRisk, ticket, useTicket } from '../lib/ticket'
import { Seg } from './ui'
import { confirmRealOrder } from './ConfirmOrder'
import type { AccountName } from '../lib/types'
import { useSyncExternalStore } from 'react'

type OType = 'market' | 'limit' | 'stop_market' | 'stop_limit'

export function Ticket({ account, inst }: { account: AccountName; inst: string | null }) {
  const acc = useStore((s) => s.paper[account])
  const settings = useStore((s) => s.settings)
  const instrument = useStore((s) => (inst ? s.instruments[inst] : null))
  useSyncExternalStore(chart.subscribe, () => chart.get().version)
  const t = useTicket()
  const [type, setType] = useState<OType>('market')
  const [price, setPrice] = useState('')
  const [trigger, setTrigger] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const lev = settings?.paper.leverage ?? 1
  const tk = inst ? tickerFor(inst) : null
  const base = Number((type === 'limit' || type === 'stop_limit' ? price : type === 'stop_market' ? trigger : '').replace(',', '.')) || tk?.last || 0
  const n = (s: string) => (s.trim() ? Number(s.replace(',', '.')) : null)
  const feeRate = (type === 'limit' ? settings?.paper.maker_fee : settings?.paper.taker_fee) ?? 0.05
  const takerRate = settings?.paper.taker_fee ?? 0.05
  const stop = n(t.sl)
  const real = account === 'okx_real'
  // con lo stop sotto il prezzo ha senso solo il long, sopra solo lo short
  const stopSide = stop && base ? (stop < base ? 'buy' : stop > base ? 'sell' : null) : null
  // a mercato si entra al book (vendi al bid, compri all'ask), non all'ultimo prezzo: quantità e perdita allo stop
  // si calcolano lì. Il replay e il paper con "ordini al miglior bid/ask" spento entrano all'ultimo prezzo
  const atBook = type === 'market' && !!tk && (real || (account === 'live' && settings?.paper.market_at_book !== false))
  const ref = atBook ? marketEntry(stopSide, base, tk?.bid, tk?.ask) : base
  // ultimo prezzo vecchio e book già oltre lo stop: l'ordine entrerebbe dal lato sbagliato dello stop
  const stopBeyond = !!stop && !!ref && stopSide != null && (stopSide === 'sell' ? stop <= ref : stop >= ref)
  const byRisk = t.sizeMode === 'rischio'
  // modalità Rischio: la quantità nasce da quanto vuoi perdere se il prezzo arriva allo stop
  const q = byRisk ? (stop ? sizeFromRisk(t.risk, ref, stop, takerRate) : 0) : ref ? t.usd / ref : 0
  const notional = q * ref
  const margin = notional / lev
  const fee = (notional * feeRate) / 100
  const avail = acc?.available ?? 0
  const equity = acc?.equity ?? 0
  const tooBig = margin + fee > avail
  const ro = real && acc?.can_trade === false
  const allowed = useStore((s) => s.okxStatus?.tradable ?? null)
  const notOnAccount = real && !!inst && allowed != null && !allowed.includes(inst)
  const cap = settings?.okx?.max_order_usdt ?? 10
  const overCap = real && notional > cap + 1e-9
  const loss = stop && q > 0 && !stopBeyond ? lossAtStop(q, ref, stop, takerRate) : null

  const send = async (side: 'buy' | 'sell') => {
    if (!inst) return
    setErr(null)
    const order = {
      account, inst, side, type, qty: q,
      px: type === 'limit' || type === 'stop_limit' ? n(price) : null,
      trigger: type === 'stop_market' || type === 'stop_limit' ? n(trigger) : null,
      sl: n(t.sl), tp: n(t.tp),
    }
    if (real && !(await confirmRealOrder({ ...order, ref }))) return
    setBusy(side)
    try {
      await link.call('order', real ? { ...order, confirmed: true } : order)
      if (type === 'market') toast({ kind: 'fill', title: `${side === 'buy' ? 'Acquisto' : 'Vendita'} ${shortInst(inst)}${account === 'replay' ? ' (replay)' : ''}`, body: `${fq(q)} a mercato` }, 3500)
      ticket.set({ sl: '', tp: '' })
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(null)
    }
  }

  const setLev = (v: number) => link.call('settings', { patch: { paper: { leverage: v } } })
  const setMode = (v: string) => link.call('settings', { patch: { paper: { margin_mode: v } } })

  return (
    <div className="ticket">
      <Seg full value={type} onChange={setType} options={[
        { v: 'market', label: 'Mercato' }, { v: 'limit', label: 'Limite' }, { v: 'stop_market', label: 'Stop' }, { v: 'stop_limit', label: 'Stop lim.' },
      ]} />
      <div className="grid2">
        {(type === 'stop_market' || type === 'stop_limit') && (
          <label className="field"><span className="label">Attivazione</span>
            <input className="input num" value={trigger} onChange={(e) => setTrigger(e.target.value)} placeholder={px(tk?.last, instrument?.tickSz)} inputMode="decimal" />
          </label>
        )}
        {(type === 'limit' || type === 'stop_limit') && (
          <label className="field"><span className="label">Prezzo limite</span>
            <input className="input num" value={price} onChange={(e) => setPrice(e.target.value)} placeholder={px(tk?.last, instrument?.tickSz)} inputMode="decimal" />
          </label>
        )}
      </div>
      <div className="field">
        <span className="label">Dimensione</span>
        <Seg full value={t.sizeMode} onChange={(v) => ticket.set({ sizeMode: v })} options={[
          { v: 'importo', label: 'Importo', title: 'Decidi quanto investire (nozionale)' },
          { v: 'rischio', label: 'Rischio', title: 'Decidi quanto perdere se il prezzo arriva allo stop: la quantità la calcolo io' },
        ]} />
      </div>
      {byRisk ? (
        <>
          <label className="field">
            <span className="label">Perdita massima allo stop</span>
            <div className="input-wrap">
              <input className="input num" value={t.risk} inputMode="decimal"
                onChange={(e) => ticket.set({ risk: Number(e.target.value.replace(',', '.')) || 0 })} />
              <span className="suffix">USDT</span>
            </div>
          </label>
          <div className="quick">
            {[0.0025, 0.005, 0.01, 0.02].map((f) => (
              <button key={f} className="btn sm ghost" title={`${f * 100}% del capitale`}
                onClick={() => ticket.set({ risk: Math.round(equity * f * 100) / 100 })}>{(f * 100).toLocaleString('it-IT')}%</button>
            ))}
          </div>
        </>
      ) : (
        <>
          <label className="field">
            <span className="label">Importo (nozionale)</span>
            <div className="input-wrap">
              <input className={`input num ${tooBig ? 'invalid' : ''}`} value={t.usd} inputMode="decimal"
                onChange={(e) => ticket.set({ usd: Number(e.target.value.replace(',', '.')) || 0 })} />
              <span className="suffix">USDT</span>
            </div>
          </label>
          <div className="quick">
            {[0.1, 0.25, 0.5, 1].map((f) => (
              <button key={f} className="btn sm ghost" onClick={() => ticket.set({ usd: Math.floor(avail * lev * f * 0.995) })}>{f * 100}%</button>
            ))}
          </div>
        </>
      )}
      <div className="grid2">
        <label className="field"><span className="label">Stop loss{byRisk ? ' · serve' : ''}</span>
          <input className={`input num ${byRisk && !stop ? 'invalid' : ''}`} value={t.sl} onChange={(e) => ticket.set({ sl: e.target.value })}
            placeholder={byRisk ? 'prezzo o dal grafico' : 'facoltativo'} inputMode="decimal" />
        </label>
        <label className="field"><span className="label">Target</span>
          <input className="input num" value={t.tp} onChange={(e) => ticket.set({ tp: e.target.value })} placeholder="facoltativo" inputMode="decimal" />
        </label>
      </div>
      <div className="grid2">
        <div className="field"><span className="label">Leva</span>
          <select className="select num" value={lev} onChange={(e) => setLev(Number(e.target.value))}>
            {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((v) => <option key={v} value={v}>{v}x</option>)}
          </select>
        </div>
        <div className="field"><span className="label">Margine</span>
          <Seg full value={settings?.paper.margin_mode ?? 'isolated'} onChange={setMode} options={[{ v: 'isolated', label: 'Isolato' }, { v: 'cross', label: 'Cross' }]} />
        </div>
      </div>
      {byRisk && !stop && (
        <div className="ticket-note">Metti lo stop loss (qui, o col tasto destro / trascinando sul grafico): calcolo la quantità per perdere al massimo {num(t.risk, 2)} USDT se il prezzo ci arriva.</div>
      )}
      <dl className="kv num">
        <dt>Quantità</dt><dd>{q ? fq(q) : '–'} {instrument?.base}</dd>
        {byRisk && <><dt>Nozionale</dt><dd>{num(notional, 2)} USDT</dd></>}
        {atBook && stopSide && !stopBeyond && <><dt title="Un ordine a mercato vende al bid e compra all'ask: quantità e perdita allo stop sono calcolate su questo prezzo, non sull'ultimo scambio">Ingresso stimato</dt><dd>{px(ref, instrument?.tickSz)} · {stopSide === 'sell' ? 'bid' : 'ask'}</dd></>}
        {loss && <>
          <dt>Perdita allo stop</dt><dd className="down">−{num(loss.total, 2)} USDT · {pct(-loss.total / (equity || 1), 2)} del conto</dd>
          <dt className="sub">per il prezzo</dt><dd className="sub">−{num(loss.price, 2)} USDT</dd>
          <dt className="sub">per le commissioni</dt><dd className="sub">−{num(loss.fees, 2)} USDT</dd>
        </>}
        <dt>Margine richiesto</dt><dd className={tooBig ? 'down' : ''}>{num(margin, 2)} USDT</dd>
        <dt>Commissione stimata</dt><dd>{num(fee, 2)} USDT</dd>
        <dt>Disponibile</dt><dd>{num(avail, 2)} {acc?.ccy ?? 'USDT'}</dd>
      </dl>
      {stopBeyond && <div className="form-error">Lo stop a {px(stop, instrument?.tickSz)} è già oltre il prezzo a cui entreresti ({stopSide === 'sell' ? 'bid' : 'ask'} {px(ref, instrument?.tickSz)}): l’ultimo scambio è lontano dal book. Sposta lo stop.</div>}
      {notOnAccount && !ro &&<div className="ticket-note real-note">{shortInst(inst!)} non è tradabile con il tuo conto OKX (OKX Europa): qui puoi solo seguirne il grafico.</div>}
      {ro && <div className="ticket-note real-note">Chiave in sola lettura: vedi il conto OKX ma non puoi inviare ordini. Abilita il permesso Trade sulla chiave in OKX.</div>}
      {overCap && <div className="form-error">Ordine di {num(notional, 2)} USDT oltre il tetto di {num(cap, 2)} USDT per ordine (Impostazioni).</div>}
      {err && <div className="form-error">{err}</div>}
      <div className="grid2">
        <button className={`btn buy big ${busy === 'buy' ? 'loading' : ''}`} disabled={!inst || !q || tooBig || stopSide === 'sell' || stopBeyond || ro || overCap || notOnAccount}
          title={stopSide === 'sell' ? 'Lo stop è sopra il prezzo: vale solo per uno short' : undefined} onClick={() => send('buy')}>Compra · Long{real && <span className="real-tag">REALE</span>}</button>
        <button className={`btn sell big ${busy === 'sell' ? 'loading' : ''}`} disabled={!inst || !q || tooBig || stopSide === 'buy' || stopBeyond || ro || overCap || notOnAccount}
          title={stopSide === 'buy' ? 'Lo stop è sotto il prezzo: vale solo per un long' : undefined} onClick={() => send('sell')}>Vendi · Short{real && <span className="real-tag">REALE</span>}</button>
      </div>
      {tk && <div className="spread faint num">Bid {px(tk.bid, instrument?.tickSz)} · Ask {px(tk.ask, instrument?.tickSz)}</div>}
    </div>
  )
}
