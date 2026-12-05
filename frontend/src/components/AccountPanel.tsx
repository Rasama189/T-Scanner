import { useState } from 'react'
import { HelpButton, HelpView } from './HelpView'
import { Popover } from './ui'
import { useStore } from '../lib/store'
import { num, shortInst, signed } from '../lib/format'
import { Ticket } from './Ticket'
import { Dom } from './Dom'
import { Tape } from './Tape'
import { Positions } from './Positions'
import { Journal } from './Journal'
import { activeAccount } from '../lib/account'

/** Colonna destra: ticket/DOM/nastro sopra, posizioni e diario sotto. */
export function AccountPanel() {
  const replay = useStore((s) => s.replay)
  const selected = useStore((s) => s.selected)
  const account = useStore(activeAccount)
  const real = account === 'okx_real'
  const acc = useStore((s) => s.paper[account])
  const tracked = useStore((s) => s.tracked)
  const exits = tracked.filter((t) => t.exit_signal_ts).length
  const [top, setTop] = useState<'ticket' | 'dom' | 'tape'>('ticket')
  const [bottom, setBottom] = useState<'pos' | 'journal'>('pos')
  const [help, setHelp] = useState<{ id: string; at: DOMRect } | null>(null)
  const inst = replay.active ? replay.inst : selected

  return (
    <aside className="col col-right" aria-label={real ? 'Conto OKX reale' : 'Conto paper'}>
      <div className={`acct-strip num ${replay.active ? 'replay' : ''} ${real ? 'real' : ''}`}>
        <div>
          <div className="label">{replay.active ? 'Conto replay' : real ? 'Conto OKX · REALE' : 'Conto paper'}</div>
          <div className="acct-eq">{acc ? num(acc.equity, 2) : '–'} <span className="faint">{acc?.ccy ?? 'USDT'}</span></div>
        </div>
        <div className="acct-kv">
          <span className="faint">Disponibile</span><span>{acc ? num(acc.available, 2) : '–'}</span>
          <span className="faint">Oggi</span><span className={acc && acc.day_pnl >= 0 ? 'up' : 'down'}>{acc ? signed(acc.day_pnl, 2) : '–'}</span>
        </div>
      </div>
      <div className="split">
        <div className="split-top">
          <div className="tabs">
            <button className={`tab ${top === 'ticket' ? 'on' : ''}`} onClick={() => setTop('ticket')}>Ticket</button>
            <button className={`tab ${top === 'dom' ? 'on' : ''}`} onClick={() => setTop('dom')}>DOM</button>
            <button className={`tab ${top === 'tape' ? 'on' : ''}`} onClick={() => setTop('tape')}>Nastro</button>
            <span className="grow" />
            {(top === 'dom' || top === 'tape') && (
              <span className="tab-help" onClick={(e) => setHelp({ id: top, at: (e.currentTarget as HTMLElement).getBoundingClientRect() })}>
                <HelpButton onClick={() => {}} label={top === 'dom' ? 'DOM' : 'Nastro'} />
              </span>
            )}
            <span className="tab-inst faint">{inst ? shortInst(inst) : ''}</span>
          </div>
          <div className="split-body">
            {top === 'ticket' && <div className="scroll grow-1"><Ticket account={account} inst={inst} /></div>}
            {top === 'dom' && <Dom account={account} />}
            {top === 'tape' && <Tape />}
          </div>
        </div>
        <div className="split-bottom">
          <div className="tabs">
            <button className={`tab ${bottom === 'pos' ? 'on' : ''}`} onClick={() => setBottom('pos')}>
              Posizioni {exits > 0 && <span className="count ev" title="Segnali di uscita">{exits}</span>}
            </button>
            <button className={`tab ${bottom === 'journal' ? 'on' : ''}`} onClick={() => setBottom('journal')}>Diario</button>
          </div>
          {bottom === 'pos' ? <Positions account={account} /> : <Journal defaultAccount={account === 'okx_real' ? 'live' : account} />}
        </div>
      </div>
      {help && (
        <Popover anchor={help.at} onClose={() => setHelp(null)} align="right" width={460}>
          <HelpView id={help.id} on={null} onToggle={() => {}} onBack={() => setHelp(null)} />
        </Popover>
      )}
    </aside>
  )
}
