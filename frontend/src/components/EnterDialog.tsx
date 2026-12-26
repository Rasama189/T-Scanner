import { useState } from 'react'
import { link } from '../lib/ws'
import { toast, useStore } from '../lib/store'
import { decimalsFor, num, pct, px, shortInst } from '../lib/format'
import { tickerFor } from '../lib/chartData'
import type { Signal } from '../lib/types'
import { Dir, Popover } from './ui'
import { LEVEL_PROFILES, exitRule, trailsWithTarget } from '../lib/profiles'

function localInput(ts: number) {
  const d = new Date(ts)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

/** Finestrella "Entrato": prezzo e orario precompilati, opzione per aprire anche la posizione paper. */
export function EnterDialog({ anchor, signal, onClose }: { anchor: DOMRect; signal: Signal; onClose: () => void }) {
  const tick = useStore((s) => s.instruments[signal.inst]?.tickSz) ?? 0.0001
  const lev = useStore((s) => s.settings?.paper.leverage ?? 1)
  const avail = useStore((s) => s.paper.live?.available ?? 0)
  const live = tickerFor(signal.inst)
  const [price, setPrice] = useState(String(Number((live?.last ?? signal.price).toFixed(decimalsFor(tick)))))
  const [time, setTime] = useState(localInput(Date.now()))
  const [paper, setPaper] = useState(false)
  const [usd, setUsd] = useState('1000')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const p = Number(price.replace(',', '.'))
  const u = Number(usd.replace(',', '.'))
  // stop e target del segnale rispetto al prezzo d'ingresso scritto qui
  const dir = signal.side === 'long' ? 1 : -1
  const slPct = signal.stop != null && p > 0 ? (dir * (signal.stop - p)) / p : null
  const tpPct = signal.target != null && p > 0 ? (dir * (signal.target - p)) / p : null
  // margine isolato: la liquidazione arriva a circa 1/leva meno il mantenimento. Oltre, lo stop non serve a niente
  const maxLev = slPct != null && slPct < 0 ? Math.max(1, Math.floor(1 / (-slPct + 0.005))) : null
  const valid = p > 0 && (!paper || (u > 0 && u / lev <= avail))

  const submit = async () => {
    setBusy(true)
    setErr(null)
    try {
      await link.call('enter', {
        inst: signal.inst, side: signal.side, entry_px: p, entry_ts: new Date(time).getTime(),
        signal_id: signal.id, paper_usd: paper ? u : null,
      })
      toast({ kind: 'info', title: `Seguo ${shortInst(signal.inst)}`, body: exitRule(signal) + (paper && signal.profile && LEVEL_PROFILES.includes(signal.profile) ? (signal.stop == null ? '' : signal.target == null || trailsWithTarget(signal.profile) ? ' Lo stop loss della posizione paper segue lo stop mobile.' : ' Stop e target anche sulla posizione paper.') : '') }, 5000)
      onClose()
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Popover anchor={anchor} onClose={onClose} align="left" width={268}>
      <div className="dlg" onClick={(e) => e.stopPropagation()}>
        <div className="dlg-head">
          <span className="strong">{shortInst(signal.inst)}</span>
          <Dir side={signal.side} />
          <span className="grow" />
          <span className="faint">Entrato</span>
        </div>
        <div className="dlg-body">
          <label className="field">
            <span className="label">Prezzo di ingresso</span>
            <input className={`input num ${p > 0 ? '' : 'invalid'}`} value={price} onChange={(e) => setPrice(e.target.value)} inputMode="decimal" autoFocus />
          </label>
          <label className="field">
            <span className="label">Orario di ingresso</span>
            <input className="input num" type="datetime-local" value={time} onChange={(e) => setTime(e.target.value)} />
          </label>
          {(slPct != null || tpPct != null) && (
            <div className="num">
              {slPct != null && <>Stop {px(signal.stop, tick)} <span className="down">{pct(slPct, 1)}</span></>}
              {slPct != null && tpPct != null && ' · '}
              {tpPct != null && <>Target {px(signal.target, tick)} <span className="up">{pct(tpPct, 1)}</span></>}
            </div>
          )}
          {maxLev != null && maxLev < lev && (
            <div className="form-error">A {lev}x con margine isolato verresti liquidato prima dello stop: per questo segnale usa al massimo {maxLev}x.</div>
          )}
          <label className="check">
            <input type="checkbox" checked={paper} onChange={(e) => setPaper(e.target.checked)} />
            Apri anche la posizione in paper trading
          </label>
          {paper && (
            <label className="field">
              <span className="label">Importo (nozionale)</span>
              <div className="input-wrap">
                <input className={`input num ${u > 0 && u / lev <= avail ? '' : 'invalid'}`} value={usd} onChange={(e) => setUsd(e.target.value)} inputMode="decimal" />
                <span className="suffix">USDT</span>
              </div>
              <span className="faint" style={{ fontSize: 11 }}>
                A mercato, leva {lev}x · margine {num(u / lev, 2)} su {num(avail, 2)} disponibili
              </span>
            </label>
          )}
          {err && <div className="form-error">{err}</div>}
        </div>
        <div className="dlg-foot">
          <button className="btn ghost" onClick={onClose}>Annulla</button>
          <button className={`btn primary ${busy ? 'loading' : ''}`} disabled={!valid} onClick={submit}>Segui la posizione</button>
        </div>
      </div>
    </Popover>
  )
}
