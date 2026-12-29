import { useState } from 'react'
import { BrainCircuit, ChartNoAxesCombined, FlaskConical, History, PanelLeft, PanelRight, Settings2 } from 'lucide-react'
import { setState, useStore } from '../lib/store'
import { num, signed, hhmm } from '../lib/format'
import { useNow } from './ui'
import { DrumRail } from './DrumRail'
import { activeAccount } from '../lib/account'
import { ReplayStart } from './ReplayStart'

export function TopBar({ left, right, onLeft, onRight }: { left: boolean; right: boolean; onLeft: () => void; onRight: () => void }) {
  const status = useStore((s) => s.status)
  const linkOk = useStore((s) => s.link)
  const account = useStore(activeAccount)
  const acc = useStore((s) => s.paper[account])
  const trading = useStore((s) => s.trading)
  const okx = useStore((s) => s.okxStatus)
  const real = account === 'okx_real'
  const okxReady = !!okx?.set && !!okx?.tested
  const pick = (v: 'paper' | 'okx_real') => {
    if (v === 'okx_real' && !okxReady) return setState({ okxLinkOpen: true })
    setState({ trading: v })
  }
  const replay = useStore((s) => s.replay)
  const selected = useStore((s) => s.selected)
  const [rp, setRp] = useState<DOMRect | null>(null)
  useNow(1000)

  const okxOk = linkOk && status?.connected
  const warming = status && status.warm_done < status.warm_total
  let stateLabel = 'Collegamento…'
  if (!linkOk) stateLabel = 'Programma non raggiungibile'
  else if (status?.error) stateLabel = status.error
  else if (!status?.connected) stateLabel = 'OKX scollegato · riconnessione'
  else if (warming) stateLabel = `Riscaldamento ${status.warm_done}/${status.warm_total}`
  else stateLabel = 'OKX collegato'

  return (
    <header className="topbar">
      <button className="btn ghost icon" onClick={onLeft} title={left ? 'Nascondi segnali' : 'Mostra segnali'} aria-pressed={left}>
        <PanelLeft size={15} />
      </button>
      <div className="brand">
        <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true">
          <path d="M2 18h6l2-7 3 13 3-17 3 14 2-3h9" fill="none" stroke="var(--bone)" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
          <circle cx="16" cy="7" r="2.4" fill="var(--sodium)" />
        </svg>
        <div>
          <div className="brand-name">Scanner OKX</div>
        </div>
      </div>

      <div className={`conn ${okxOk ? 'ok' : 'bad'}`} title={stateLabel}>
        <span className="conn-dot" />
        <span className="conn-text">{stateLabel}</span>
      </div>

      <div className="tb-stat">
        <span className="label">Strumenti</span>
        <span className="num strong">{status ? status.ready : '–'}</span>
      </div>
      <div className="tb-stat" title={status?.last_scan?.ts ? `Ultima scansione: candela delle ${hhmm(status.last_scan.ts)}, ${status.last_scan.evaluated} strumenti in ${num(status.last_scan.seconds ?? 0, 1)} s` : 'Nessuna scansione ancora'}>
        <span className="label">Ultima scans.</span>
        <span className="num strong">{status?.last_scan?.ts ? `${num(status.last_scan.seconds ?? 0, 1)} s` : '–'}</span>
      </div>

      <DrumRail nextClose={status?.next_close ?? null} serverTime={status?.server_time ?? null} />

            <div className="acct-switch" role="radiogroup" aria-label="Conto su cui operare">
        <button role="radio" aria-checked={trading === 'paper'} className={trading === 'paper' ? 'on' : ''} onClick={() => pick('paper')}
          title="Conto paper: soldi finti, eseguiti simulati">Paper</button>
        <button role="radio" aria-checked={trading === 'okx_real'} className={`real ${trading === 'okx_real' ? 'on' : ''}`} onClick={() => pick('okx_real')}
          title={okxReady ? (okx?.can_trade ? 'Conto OKX reale: ordini veri' : 'Conto OKX reale in sola lettura') : 'Collega la chiave del conto OKX'}>
          Reale{okxReady && !okx?.can_trade ? ' · lettura' : ''}
        </button>
      </div>
      <div className="tb-stat right">
        <span className="label">{real ? 'Saldo OKX' : account === 'replay' ? 'Saldo replay' : 'Saldo paper'}</span>
        <span className="num strong">{acc ? num(acc.equity, 2) : '–'} <span className="faint">{acc?.ccy ?? 'USDT'}</span></span>
      </div>
      <div className="tb-stat right">
        <span className="label">P&amp;L oggi</span>
        <span className={`num strong ${acc && acc.day_pnl > 0 ? 'up' : acc && acc.day_pnl < 0 ? 'down' : ''}`}>{acc ? signed(acc.day_pnl, 2) : '–'}</span>
      </div>
      <button className="btn ghost sm" title="Modulo ML: i trade che fa da solo in paper, e perché" onClick={() => setState({ mlOpen: true })}>
        <BrainCircuit size={14} /> Modulo ML
      </button>
      <button className="btn ghost sm" title="Metriche del conto: storico del saldo, win rate, drawdown e collegamento del conto OKX" onClick={() => setState({ metricsOpen: true })}>
        <ChartNoAxesCombined size={14} /> Metriche
      </button>
      <button className="btn ghost sm" title="Backtest: prova le regole dello scanner sullo storico" onClick={() => setState({ backtestOpen: true })}>
        <FlaskConical size={14} /> Backtest
      </button>
      <button className={`btn ghost sm ${replay.active || rp ? 'on' : ''}`} onClick={(e) => setRp(e.currentTarget.getBoundingClientRect())}
        title={replay.active ? 'Replay in corso: clic per vedere su cosa gira o uscirne' : 'Replay: rivivi lo storico di un asset candela per candela, dalla data che scegli'}>
        <History size={14} /> {replay.active ? 'Replay attivo' : 'Replay'}
      </button>
      {rp && <ReplayStart anchor={rp} inst={selected} onClose={() => setRp(null)} />}
      <button className="btn ghost icon" title="Impostazioni" onClick={() => setState({ settingsOpen: true })}>
        <Settings2 size={15} />
      </button>
      <button className="btn ghost icon" onClick={onRight} title={right ? 'Nascondi conto' : 'Mostra conto'} aria-pressed={right}>
        <PanelRight size={15} />
      </button>
    </header>
  )
}
