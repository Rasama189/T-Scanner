import { ChartNoAxesCombined, FlaskConical, PanelLeft, PanelRight, Settings2 } from 'lucide-react'
import { setState, useStore } from '../lib/store'
import { num, signed, hhmm } from '../lib/format'
import { useNow } from './ui'
import { DrumRail } from './DrumRail'

export function TopBar({ left, right, onLeft, onRight }: { left: boolean; right: boolean; onLeft: () => void; onRight: () => void }) {
  const status = useStore((s) => s.status)
  const linkOk = useStore((s) => s.link)
  const acc = useStore((s) => s.paper.live)
  const replay = useStore((s) => s.replay)
  useNow(1000)

  const okx = linkOk && status?.connected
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
          <div className="brand-sub">EMA9 × VWAP · 3 min</div>
        </div>
      </div>

      <div className={`conn ${okx ? 'ok' : 'bad'}`} title={stateLabel}>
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

      {replay.active && <span className="tag replay" title="Il replay usa un conto separato">Replay attivo</span>}

      <div className="tb-stat right">
        <span className="label">Saldo paper</span>
        <span className="num strong">{acc ? num(acc.equity, 2) : '–'} <span className="faint">USDT</span></span>
      </div>
      <div className="tb-stat right">
        <span className="label">P&amp;L oggi</span>
        <span className={`num strong ${acc && acc.day_pnl > 0 ? 'up' : acc && acc.day_pnl < 0 ? 'down' : ''}`}>{acc ? signed(acc.day_pnl, 2) : '–'}</span>
      </div>
      <button className="btn ghost sm" title="Metriche del conto: storico del saldo, win rate, drawdown e collegamento del conto OKX" onClick={() => setState({ metricsOpen: true })}>
        <ChartNoAxesCombined size={14} /> Metriche
      </button>
      <button className="btn ghost sm" title="Backtest: prova le regole dello scanner sullo storico" onClick={() => setState({ backtestOpen: true })}>
        <FlaskConical size={14} /> Backtest
      </button>
      <button className="btn ghost icon" title="Impostazioni" onClick={() => setState({ settingsOpen: true })}>
        <Settings2 size={15} />
      </button>
      <button className="btn ghost icon" onClick={onRight} title={right ? 'Nascondi conto' : 'Mostra conto'} aria-pressed={right}>
        <PanelRight size={15} />
      </button>
    </header>
  )
}
