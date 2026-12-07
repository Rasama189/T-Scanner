import { useSyncExternalStore } from 'react'
import { BellRing } from 'lucide-react'
import { select, useStore } from '../lib/store'
import { chart, tickerFor } from '../lib/chartData'
import { duration, pct, px, shortInst, signed } from '../lib/format'
import { LEVEL_PROFILES, exitText, levelsText, profileName } from '../lib/profiles'
import type { Tracked } from '../lib/types'
import { Tick, useNow } from './ui'

/**
 * Le coppie che stai tradando restano sempre in cima alla colonna sinistra, qualunque scheda sia aperta.
 * Una posizione aperta, paper o sul conto reale, diventa "Entrato" da sola; quando si chiude, esce da qui.
 * L'etichetta dice su quale conto è aperta.
 */
export function InPosition() {
  const tracked = useStore((s) => s.tracked)
  useSyncExternalStore(chart.subscribe, () => chart.get().version)
  useNow(5000)
  if (!tracked.length) return null
  const exits = tracked.filter((t) => t.exit_signal_ts).length
  return (
    <section className="inpos" aria-label="Coppie in posizione">
      <div className="inpos-head">
        <span className="label">In posizione</span>
        <span className="count">{tracked.length}</span>
        {exits > 0 && <span className="count ev" title="Segnali di uscita da gestire">{exits} uscit{exits === 1 ? 'a' : 'e'}</span>}
      </div>
      <div className="inpos-list">
        {tracked.map((t) => <InPosRow key={t.id} t={t} />)}
      </div>
    </section>
  )
}

function InPosRow({ t }: { t: Tracked }) {
  const selected = useStore((s) => s.selected === t.inst)
  const price = useStore((s) => s.prices[t.inst])
  const pos = useStore((s) => (t.real_pos ? s.paper.okx_real : s.paper.live)?.positions.find((p) => p.inst === t.inst && p.side === t.side))
  const last = pos?.mark ?? (tickerFor(t.inst) ?? price)?.last
  const move = last ? (last / t.entry_px - 1) * (t.side === 'long' ? 1 : -1) : null
  const exit = !!t.exit_signal_ts
  const [base, quote] = shortInst(t.inst).split('-')
  return (
    <div className={`inpos-row ${selected ? 'sel' : ''} ${exit ? 'exit' : ''}`} role="button" tabIndex={0}
      onClick={() => select(t.inst)} onKeyDown={(e) => e.key === 'Enter' && select(t.inst)}
      title={exit ? `Segnale di uscita: ${exitText(t)}` : `Entrato ${duration(Date.now() - t.entry_ts)} fa${t.profile && LEVEL_PROFILES.includes(t.profile) ? ` · ${profileName(t.profile)}, ${levelsText(t)}` : ''}`}>
      <Tick state={exit ? 'new' : 'active'} color={exit ? 'var(--sodium)' : t.side === 'long' ? 'var(--long)' : 'var(--short)'} />
      <span className="inpos-name"><span className="strong">{base}</span><span className="faint">-{quote}</span></span>
      <span className={`tag ${t.side}`}>{t.side === 'long' ? 'L' : 'S'}</span>
      {t.real_pos ? <span className="tag acct-real" title="Posizione aperta sul conto OKX reale">Reale</span> : null}
      {t.paper_pos ? <span className="tag acct-paper" title="Posizione aperta sul conto paper">Paper</span> : null}
      {exit && <BellRing size={12} className="ev" />}
      <span className="grow" />
      {pos && <span className="num faint inpos-upnl" title={`P&L non realizzato sul conto ${t.real_pos ? 'reale' : 'paper'}`}>{signed(pos.upnl, 2)}</span>}
      <span className={`num strong inpos-pct ${move == null ? 'faint' : move >= 0 ? 'up' : 'down'}`}>{pct(move)}</span>
    </div>
  )
}
