import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { chart } from '../lib/chartData'
import { aggregate, bucketOf, liquidityWalls, niceStep, sessionOf } from '../lib/orderflow'
import { compact, px } from '../lib/format'
import { link } from '../lib/ws'
import { toast, useStore } from '../lib/store'
import { ticket } from '../lib/ticket'
import { Seg } from './ui'
import { confirmRealOrder } from './ConfirmOrder'
import type { AccountName } from '../lib/types'

const ROWS = 15 // per lato

/** DOM: scala prezzi con bid, ask e volume scambiato nella sessione. Clic per ordini limite paper; Maiusc+clic per stop. */
export function Dom({ account }: { account: AccountName }) {
  useSyncExternalStore(chart.subscribe, () => chart.get().version)
  const d = chart.get()
  const [mult, setMult] = useState('1')
  const acc = useStore((s) => s.paper[account])
  const tick = d.instrument?.tickSz ?? 0.01
  const book = d.book
  const mid = book.bids.length && book.asks.length ? (book.bids[0][0] + book.asks[0][0]) / 2 : d.ticker?.last ?? 0
  const step = useMemo(() => {
    const base = niceStep(mid * 0.00005, tick)
    return base * Number(mult)
  }, [mid > 0 ? Math.round(Math.log10(mid)) : 0, tick, mult])

  const rows = useMemo(() => {
    if (!mid) return []
    const bids = new Map<number, number>()
    const asks = new Map<number, number>()
    for (const [p, s] of book.bids) bids.set(bucketOf(p, step), (bids.get(bucketOf(p, step)) ?? 0) + s)
    for (const [p, s] of book.asks) {
      const k = bucketOf(p + step - tick * 0.5, step)
      asks.set(k, (asks.get(k) ?? 0) + s)
    }
    // volume scambiato in sessione per livello (dai trade registrati)
    const traded = new Map<number, number>()
    const last = d.candles[d.candles.length - 1]
    if (last) {
      const sess = sessionOf(last.ts)
      for (const [ts, lv] of d.fp) {
        if (sessionOf(ts) !== sess) continue
        for (const [p, [b, s]] of aggregate(lv, step)) traded.set(p, (traded.get(p) ?? 0) + b + s)
      }
    }
    const center = bucketOf(mid, step)
    const out: { p: number; bid: number; ask: number; traded: number }[] = []
    for (let i = ROWS; i >= -ROWS; i--) {
      const p = Math.round((center + i * step) * 1e10) / 1e10
      out.push({ p, bid: bids.get(p) ?? 0, ask: asks.get(p) ?? 0, traded: traded.get(p) ?? 0 })
    }
    return out
  }, [d.version, step])

  const maxSz = Math.max(1, ...rows.map((r) => Math.max(r.bid, r.ask)))
  const maxTr = Math.max(1, ...rows.map((r) => r.traded))
  // stessi muri del grafico: una riga è in grassetto se cade dentro un muro (stessa regola, stesso book)
  const wallList = useMemo(() => liquidityWalls(d.heat), [d.version])
  // riga bid = [p, p+passo), riga ask = (p−passo, p] (gli ask sono arrotondati per eccesso)
  const inWall = (p: number, side: 'bid' | 'ask') => wallList.some((w) => w.side === side && (side === 'bid' ? p + step > w.lo && p < w.hi : p > w.lo && p - step < w.hi))
  const pos = acc?.positions.find((p) => p.inst === d.inst)
  const box = useRef<HTMLDivElement>(null)
  const centered = useRef('')
  useEffect(() => {
    // centra la scala sul prezzo alla prima apertura di ogni strumento
    const key = `${d.inst}|${step}`
    if (!rows.length || centered.current === key || !box.current) return
    centered.current = key
    const mid = box.current.querySelector('.dom-row.mid') as HTMLElement | null
    if (mid) box.current.scrollTop = mid.offsetTop - box.current.clientHeight / 2
  }, [rows.length, d.inst, step])
  const orders = acc?.orders.filter((o) => o.inst === d.inst) ?? []

  const click = async (p: number, side: 'buy' | 'sell', stop: boolean) => {
    const usd = ticket.get().usd
    const q = usd / p
    const args: any = { account, inst: d.inst, side, qty: q }
    if (stop) Object.assign(args, { type: 'stop_market', trigger: p })
    else Object.assign(args, { type: 'limit', px: p })
    if (account === 'okx_real') {
      if (acc?.can_trade === false) return toast({ kind: 'error', title: 'Chiave in sola lettura', body: 'Abilita il permesso Trade sulla chiave in OKX.' })
      if (!(await confirmRealOrder({ ...args, ref: p }))) return
      args.confirmed = true
    }
    try {
      await link.call('order', args)
    } catch (e: any) {
      toast({ kind: 'error', title: 'Ordine rifiutato', body: e.message })
    }
  }

  if (d.mode === 'replay') return <div className="empty"><strong>DOM non disponibile nel replay.</strong>OKX non fornisce lo storico del book: il DOM funziona solo in tempo reale.</div>
  if (!rows.length) return <div className="empty"><strong>In attesa del book…</strong>Il DOM si riempie appena arrivano i primi livelli da OKX.</div>

  return (
    <div className="dom">
      <div className="dom-head">
        <span className="label">Raggruppa</span>
        <Seg value={mult} onChange={setMult} options={[{ v: '1', label: '1×' }, { v: '2', label: '2×' }, { v: '5', label: '5×' }, { v: '10', label: '10×' }]} />
        <span className="grow" />
        <span className="faint" title="Clic: ordine limite · Maiusc+clic: ordine stop">clic = limite · ⇧ = stop</span>
      </div>
      <div className="dom-cols label"><span>Bid</span><span>Prezzo</span><span>Ask</span><span>Scambiato</span></div>
      <div className="dom-rows" ref={box}>
        {rows.map((r) => {
          const isMid = r.p === bucketOf(mid, step)
          const mark = pos && bucketOf(pos.entry, step) === r.p ? 'entry' : orders.some((o) => bucketOf((o.px ?? o.trigger)!, step) === r.p) ? 'order' : ''
          const wallB = r.bid > 0 && inWall(r.p, 'bid')
          const wallA = r.ask > 0 && inWall(r.p, 'ask')
          return (
            <div key={r.p} className={`dom-row ${isMid ? 'mid' : ''}`}>
              <button className={`dom-cell bid ${wallB ? 'wall' : ''}`} onClick={(e) => click(r.p, 'buy', e.shiftKey)} title={`Compra ${px(r.p, tick)}`}>
                <span className="dom-bar" style={{ width: `${(r.bid / maxSz) * 100}%` }} />
                <span className="num">{r.bid ? compact(r.bid) : ''}</span>
              </button>
              <span className={`dom-px num ${mark}`}>{px(r.p, tick)}</span>
              <button className={`dom-cell ask ${wallA ? 'wall' : ''}`} onClick={(e) => click(r.p, 'sell', e.shiftKey)} title={`Vendi ${px(r.p, tick)}`}>
                <span className="dom-bar" style={{ width: `${(r.ask / maxSz) * 100}%` }} />
                <span className="num">{r.ask ? compact(r.ask) : ''}</span>
              </button>
              <span className="dom-traded num">
                <span className="dom-bar tr" style={{ width: `${(r.traded / maxTr) * 100}%` }} />
                <span>{r.traded ? compact(r.traded) : ''}</span>
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

