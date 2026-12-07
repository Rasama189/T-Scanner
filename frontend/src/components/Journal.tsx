import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import { link } from '../lib/ws'
import { useStore } from '../lib/store'
import { ddhhmm, duration, num, pct, px, shortInst, signed } from '../lib/format'
import { Ctx4h, Seg, ctxRel } from './ui'

type Acc = 'live' | 'replay' | 'tracked' | 'okx_real'

export function Journal({ defaultAccount }: { defaultAccount: 'live' | 'replay' | 'okx_real' }) {
  const [account, setAccount] = useState<Acc>(defaultAccount)
  const realSet = useStore((s) => !!s.okxStatus?.set)
  const [data, setData] = useState<{ trades: any[]; stats: any } | null>(null)
  const ver = useStore((s) => s.journalVersion)
  const tracked = useStore((s) => s.tracked.length)
  useEffect(() => {
    link.call('journal', { account }).then(setData).catch(() => {})
  }, [account, ver, tracked])
  const st = data?.stats
  return (
    <div className="scroll grow-1 journal">
      <div className="journal-head">
        <Seg value={account} onChange={setAccount} options={[...(realSet || account === 'okx_real' ? [{ v: 'okx_real' as Acc, label: 'Reale' }] : []), { v: 'live', label: 'Paper' }, { v: 'replay', label: 'Replay' }, { v: 'tracked', label: 'Seguite' }]} />
        <span className="grow" />
        {account !== 'tracked' && <a className="btn sm ghost" href={`/api/journal.csv?account=${account}`} download><Download size={12} /> CSV</a>}
      </div>
      {st && (
        <>
          <div className="stats num">
            <Stat label="Operazioni" v={String(st.count)} />
            <Stat label="Win rate" v={st.win_rate == null ? '–' : pct(st.win_rate, 0, false)} />
            <Stat label="Profit factor" v={st.profit_factor == null ? '–' : st.profit_factor === Infinity || st.profit_factor > 1e9 ? '∞' : num(st.profit_factor, 2)} />
            <Stat label="Netto" v={signed(st.net, 2)} cls={st.net >= 0 ? 'up' : 'down'} />
            <Stat label="Media vinte" v={st.avg_win == null ? '–' : signed(st.avg_win, 2)} cls="up" />
            <Stat label="Media perse" v={st.avg_loss == null ? '–' : signed(st.avg_loss, 2)} cls="down" />
            <Stat label="Drawdown max" v={pct(st.max_drawdown, 1, false)} />
            <Stat label="Commissioni" v={num(st.fees, 2)} />
          </div>
          <Equity curve={st.curve} />
        </>
      )}
      {data && <CtxSummary trades={data.trades} pctMode={account === 'tracked'} />}
      <div className="jr-list">
        {data?.trades.map((t) => {
          const isTracked = account === 'tracked'
          return (
            <div key={t.id} className="jr-row num">
              <div className="sig-line">
                <span className="strong">{shortInst(t.inst)}</span>
                <span className={`tag ${t.side}`}>{t.side === 'long' ? 'L' : 'S'}</span>
                <Ctx4h state={t.ctx4h} side={t.side} when="all’apertura" />
                <span className="faint">{ddhhmm(t.close_ts)}</span>
                <span className="grow" />
                <span className={`strong ${t.pnl >= 0 ? 'up' : 'down'}`}>{isTracked ? pct(t.pnl / 100) : signed(t.pnl, 2)}</span>
              </div>
              <div className="sig-line sub faint">
                <span>{px(t.entry_px)} → {px(t.exit_px)}</span>
                <span>{duration(t.close_ts - t.open_ts)}</span>
                <span className="grow" />
                <span>{t.reason}{t.signal_id ? ' · da segnale' : ''}</span>
              </div>
            </div>
          )
        })}
        {data && !data.trades.length && (
          account === 'okx_real'
            ? <div className="empty"><strong>Nessuna operazione reale chiusa.</strong>Qui compaiono le posizioni chiuse sul tuo conto OKX (anche quelle fatte direttamente su OKX, fino a 3 mesi fa), con il P&amp;L realizzato al netto di commissioni e funding. Le operazioni paper restano nel diario Paper.</div>
            : <div className="empty"><strong>Il diario è vuoto.</strong>Ogni operazione chiusa viene salvata qui con ingresso, uscita, durata, commissioni e P&amp;L.</div>
        )}
      </div>
    </div>
  )
}

/** Le operazioni in elenco divise per contesto 4h all'apertura: a favore, contro, misto. */
function CtxSummary({ trades, pctMode }: { trades: any[]; pctMode: boolean }) {
  const g: Record<'pro' | 'contro' | 'misto', number[]> = { pro: [], contro: [], misto: [] }
  for (const t of trades) {
    const r = ctxRel(t.ctx4h, t.side)
    if (r) g[r].push(t.pnl ?? 0)
  }
  if (!g.pro.length && !g.contro.length && !g.misto.length) return null
  const cell = (label: string, v: number[]) => {
    const net = v.reduce((a, b) => a + b, 0)
    const wins = v.filter((x) => x > 0).length
    return (
      <div className="stat">
        <span className="label">{label} · {v.length}</span>
        <span className={`stat-v ${!v.length ? '' : net >= 0 ? 'up' : 'down'}`}>{!v.length ? '–' : pctMode ? pct(net / v.length / 100) : signed(net, 2)}</span>
        <span className="faint ctx-sub">{v.length ? `${Math.round((wins / v.length) * 100)}% vinte${pctMode ? ' · media' : ''}` : 'nessuna'}</span>
      </div>
    )
  }
  return (
    <div className="ctx-sum">
      <span className="label" title="Le operazioni in elenco divise secondo il contesto 4h al momento dell’apertura (prezzo rispetto all’EMA200 e verso di AlphaTrend sulle candele da 4 ore). Restano fuori quelle senza contesto: strumenti con meno di 200 candele 4h, o aperte più di 4 mesi fa.">
        Contesto 4h all’apertura · {pctMode ? 'risultato medio' : 'netto'}
      </span>
      <div className="stats ctx3 num">
        {cell('A favore', g.pro)}
        {cell('Contro', g.contro)}
        {cell('Misto', g.misto)}
      </div>
    </div>
  )
}

function Stat({ label, v, cls }: { label: string; v: string; cls?: string }) {
  return <div className="stat"><span className="label">{label}</span><span className={`stat-v ${cls ?? ''}`}>{v}</span></div>
}

/** Curva del capitale: incisa come una traccia sulla carta. */
function Equity({ curve }: { curve: { ts: number; equity: number }[] }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current
    if (!cv) return
    const dpr = window.devicePixelRatio || 1
    const w = cv.clientWidth
    const h = cv.clientHeight
    cv.width = w * dpr
    cv.height = h * dpr
    const g = cv.getContext('2d')!
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    g.clearRect(0, 0, w, h)
    if (curve.length < 2) {
      g.fillStyle = 'rgba(140,131,113,0.9)'
      g.font = '500 11px Archivo'
      g.fillText('La curva compare dalla prima operazione chiusa', 8, h / 2)
      return
    }
    const vals = curve.map((c) => c.equity)
    const lo = Math.min(...vals)
    const hi = Math.max(...vals)
    const pad = (hi - lo || 1) * 0.12
    const y = (v: number) => h - 6 - ((v - lo + pad) / (hi - lo + pad * 2)) * (h - 12)
    const x = (i: number) => 4 + (i / (curve.length - 1)) * (w - 8)
    g.strokeStyle = 'rgba(237,228,209,0.1)'
    g.setLineDash([1, 3])
    g.beginPath()
    g.moveTo(0, y(curve[0].equity))
    g.lineTo(w, y(curve[0].equity))
    g.stroke()
    g.setLineDash([])
    g.strokeStyle = vals[vals.length - 1] >= vals[0] ? '#5cc98a' : '#f05d46'
    g.lineWidth = 1.5
    g.beginPath()
    curve.forEach((c, i) => (i ? g.lineTo(x(i), y(c.equity)) : g.moveTo(x(i), y(c.equity))))
    g.stroke()
  }, [curve])
  return (
    <div className="equity">
      <span className="label">Curva del capitale</span>
      <canvas ref={ref} />
    </div>
  )
}
