import { useEffect, useState } from 'react'
import { BrainCircuit, X } from 'lucide-react'
import { link } from '../../lib/ws'
import { getState, setState, useStore, type RichiestaAnalisi } from '../../lib/store'
import { activeAccount } from '../../lib/account'
import { chart, tickerFor } from '../../lib/chartData'
import { marketEntry, ticket } from '../../lib/ticket'
import { num, pct, px, shortInst } from '../../lib/format'
import { Dir, Popover } from '../ui'
import { Bilancia } from './grafici'
import { centesimi, mila, perc, soldi, usd, verso } from './testi'
import type { Parere } from './tipi'
import './ml.css'

const numero = (s: string) => Number(s.trim().replace(',', '.')) || null

/** Il trade da analizzare: la posizione aperta su questo strumento o, se non c'è, il prossimo ordine del ticket. */
export function daAnalizzare(): { ok: Omit<RichiestaAnalisi, 'x' | 'y'> } | { manca: string } {
  const s = getState(), account = activeAccount(s), inst = chart.get().inst
  if (!inst) return { manca: 'apri prima un grafico' }
  if (account === 'replay') return { manca: 'non nel replay' }
  const tk = tickerFor(inst)
  if (!tk?.last) return { manca: 'aspetto il prezzo' }
  const spread_pct = tk.bid && tk.ask && tk.ask > tk.bid ? (200 * (tk.ask - tk.bid)) / (tk.ask + tk.bid) : null
  const pos = s.paper[account]?.positions.find((p) => p.inst === inst)
  if (pos) {
    if (!pos.sl) return { manca: 'metti prima lo stop alla posizione' }
    const lato = pos.side === 'long' ? 1 : -1
    return { ok: { inst, lato, prezzo: tk.last, sl: pos.sl, tp: pos.tp ?? null, rischio: Math.abs(tk.last - pos.sl) * pos.qty, spread_pct, aperta: true } }
  }
  const t = ticket.get(), sl = numero(t.sl)
  if (!sl) return { manca: 'metti prima lo stop loss' }
  const lato = sl < tk.last ? 1 : -1
  const prezzo = marketEntry(lato > 0 ? 'buy' : 'sell', tk.last, tk.bid, tk.ask)
  const rischio = t.sizeMode === 'rischio' ? t.risk : (t.usd / prezzo) * Math.abs(prezzo - sl)
  return { ok: { inst, lato, prezzo, sl, tp: numero(t.tp), rischio, spread_pct, aperta: false } }
}

/** Voce del menu del tasto destro sul grafico. */
export function VoceAnalizza({ x, y, onClose }: { x: number; y: number; onClose: () => void }) {
  const r = daAnalizzare()
  return (
    <button className="menu-item" disabled={'manca' in r} onClick={() => { if ('ok' in r) { onClose(); setState({ mlAnalisi: { ...r.ok, x, y } }) } }}>
      <BrainCircuit size={14} /><span>Analizza il trade</span>
      <span className="hint">{'manca' in r ? r.manca : `${verso(r.ok.lato)}, ${r.ok.aperta ? 'posizione aperta' : r.ok.tp ? 'con stop e target' : 'senza target'}`}</span>
    </button>
  )
}

export function AnalisiHost() {
  const q = useStore((s) => s.mlAnalisi)
  if (!q) return null
  return <Popup key={`${q.inst}${q.sl}${q.tp}${q.x}${q.y}`} q={q} />
}

function Popup({ q }: { q: RichiestaAnalisi }) {
  const [p, setP] = useState<Parere | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const chiudi = () => setState({ mlAnalisi: null })
  useEffect(() => {
    let vivo = true
    link.call<Parere>('ml_analizza', { inst: q.inst, lato: q.lato, prezzo: q.prezzo, sl: q.sl, tp: q.tp, rischio: q.rischio, spread_pct: q.spread_pct })
      .then((r) => vivo && setP(r)).catch((e) => vivo && setErr(e.message))
    return () => { vivo = false }
  }, [q])
  return (
    <Popover key={p ? 'pronto' : 'attesa'} anchor={{ x: q.x, y: q.y }} onClose={chiudi} width={Math.min(468, window.innerWidth - 16)}>
      <div className="ml-an">
        <header>
          <h2>{shortInst(q.inst)} <Dir side={verso(q.lato)} /></h2>
          <span className="faint">{q.aperta ? 'posizione aperta, da adesso in poi' : 'prossimo ordine, a mercato'}</span>
          <button className="btn ghost sm icon" onClick={chiudi} title="Chiudi" aria-label="Chiudi"><X size={14} /></button>
        </header>
        <dl className="ml-an-livelli num">
          <div><dt>{q.aperta ? 'Prezzo adesso' : 'Ingresso'}</dt><dd>{px(q.prezzo)}</dd></div>
          <div><dt>Stop loss</dt><dd>{px(q.sl)} <span className="faint">{pct(q.sl / q.prezzo - 1, 1)}</span></dd></div>
          <div><dt>Target</dt><dd>{q.tp ? <>{px(q.tp)} <span className="faint">{pct(q.tp / q.prezzo - 1, 1)}</span></> : 'nessuno'}</dd></div>
          <div><dt>Rischio</dt><dd>{q.rischio < 100 ? num(q.rischio, 2) : mila(q.rischio)} $</dd></div>
        </dl>
        {err ? <p className="ml-nota" role="alert">{err}</p> : !p ? (
          <div className="ml-attesa" aria-label="Il modello sta analizzando il trade">{[88, 60, 100].map((w, i) => <div key={i} className="skeleton" style={{ width: `${w}%`, height: i < 2 ? 18 : 90 }} />)}</div>
        ) : <Esito p={p} />}
      </div>
    </Popover>
  )
}

export function verdetto(p: Parere): string {
  if (p.netto >= 0.05) return `Il modello è favorevole: in media un trade così rende ${usd(p.netto * p.rischio, centesimi(p.rischio))}.`
  if (p.netto > -0.05) return 'Per il modello è circa alla pari, dopo i costi.'
  return `Il modello è contrario: in media un trade così perde ${num(Math.abs(p.netto * p.rischio), centesimi(p.rischio))} $.`
}

function Esito({ p }: { p: Parere }) {
  const [tutti, setTutti] = useState(false)
  const c = centesimi(p.rischio)
  const voci = p.motivi ? { ...p.motivi, voci: tutti ? p.motivi.voci : p.motivi.voci.slice(0, 4) } : null
  const resto = p.motivi && !tutti ? p.motivi.voci.slice(4).reduce((a, v) => a + v.r, 0) : 0
  if (voci && !tutti) voci.voci = [...voci.voci, { gruppo: 'resto', nome: 'Tutto il resto', r: resto, soprattutto: `altri ${p.motivi!.voci.length - 4} gruppi` }]
  return (
    <>
      <p className="ml-an-frase">{verdetto(p)}</p>
      {!p.utile && <p className="ml-nota">Su azioni, indici e materie prime il modello non ha dimostrato di riconoscere i momenti buoni. Qui contano solo la distanza dei livelli e i costi.</p>}
      {p.sl_atr < 1 && <p className="ml-nota">Lo stop è molto vicino: {num(p.sl_atr, 1)} volte il movimento medio di un’ora. Può bastare il normale su e giù del prezzo a toccarlo.</p>}
      {p.fuori_misura && <p className="ml-nota">Questi livelli sono più lontani o più vicini di quelli su cui il modello ha studiato: prendi il parere con più cautela.</p>}

      <h3>Quante volte chiude in utile</h3>
      <div className="ml-cal-asse ml-an-asse" role="img" aria-label={`Modello ${perc(p.prob)}${p.caso != null ? `, a caso ${perc(p.caso)}` : ''}`}>
        {p.caso != null && <><i className="tratto" style={{ left: `${Math.min(p.caso, p.prob) * 100}%`, width: `${Math.abs(p.caso - p.prob) * 100}%` }} /><i className="detto" style={{ left: `${p.caso * 100}%` }} /></>}
        <i className="vero" style={{ left: `${p.prob * 100}%` }} />
      </div>
      <p className="ml-legenda faint"><i className="l-vero" /> per il modello <strong className="num">{perc(p.prob)}</strong>{p.caso != null && <> <i className="l-detto" /> tirando a caso, con questi livelli, <strong className="num">{perc(p.caso)}</strong></>}</p>
      <p className="faint">Nella prova, quando diceva circa {perc(p.reale.dichiarata)}, è successo {perc(p.reale.reale)} delle volte.</p>

      <h3>Quanto rende in media</h3>
      <dl className="ml-an-conti num">
        <div><dt>Movimento del prezzo</dt><dd>{p.utile ? soldi(p.lordo, p.rischio) : 'nessun vantaggio (0 R)'}</dd></div>
        <div><dt>Commissioni e spread</dt><dd>{soldi(-p.costo, p.rischio)}</dd></div>
        <div className="somma"><dt>In tutto</dt><dd>{soldi(p.netto, p.rischio)}</dd></div>
      </dl>

      {voci && <>
        <h3>Perché</h3>
        <Bilancia motivi={voci} somma={p.lordo} partenza="Un ingresso qualunque" arrivo="Movimento atteso" />
        {!tutti && <button className="ml-vai" style={{ margin: 0 }} onClick={() => setTutti(true)}>Mostra tutti i motivi</button>}
      </>}

      {p.alternative.length > 0 && <>
        <h3>E con lo stop più lontano?</h3>
        <table className="ml-tab"><thead><tr><th>Stop</th><th className="n">In utile</th><th className="n">Costi</th><th className="n">In media</th></tr></thead>
          <tbody>
            <tr><td className="num"><strong>{px(p.sl)}</strong> il tuo</td><td className="n num">{perc(p.prob)}</td><td className="n num">{usd(-p.costo * p.rischio, c)}</td><td className="n num">{usd(p.netto * p.rischio, c)}</td></tr>
            {p.alternative.map((a) => <tr key={a.sl}><td className="num">{px(a.sl)}</td><td className="n num">{perc(a.prob)}</td><td className="n num">{usd(-a.costo * p.rischio, c)}</td><td className="n num">{usd(a.netto * p.rischio, c)}</td></tr>)}
          </tbody></table>
        <p className="faint">Stessi soldi a rischio e stesso target: la posizione diventa più piccola.</p>
      </>}
      <p className="faint ml-an-fine">È una media su trade simili del passato, non una previsione né un consiglio. Il modello non conosce le notizie né il motivo per cui vuoi entrare.</p>
    </>
  )
}
