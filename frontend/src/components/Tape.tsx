import { useEffect, useRef, useSyncExternalStore } from 'react'
import { chart } from '../lib/chartData'
import { compact, hhmmss, num, px } from '../lib/format'
import { useStore } from '../lib/store'

/** Time & Sales con Speed of Tape (esecuzioni al secondo sul periodo impostato). */
export function Tape() {
  useSyncExternalStore(chart.subscribe, () => chart.get().version)
  const d = chart.get()
  const bigSetting = useStore((s) => s.settings?.orderflow.big_trade_usd ?? 50000)
  const big = d.bigThreshold || bigSetting
  const period = useStore((s) => s.settings?.orderflow.tape_speed_seconds ?? 10)
  const tick = d.instrument?.tickSz
  const rows = d.big.slice(-120).reverse()
  // orologio reale (non l'ultimo trade): con il mercato fermo la velocità deve scendere a zero
  const now = Math.max(Date.now(), d.big.length ? d.big[d.big.length - 1].ts : 0)
  let count = 0
  let buy = 0
  let sell = 0
  for (let i = d.big.length - 1; i >= 0; i--) {
    const t = d.big[i]
    if (now - t.ts > period * 1000) break
    count++
    if (t.side > 0) buy += t.usd
    else sell += t.usd
  }
  const speed = count / period
  const hist = useRef<number[]>([])
  useEffect(() => {
    const id = setInterval(() => {
      const dd = chart.get()
      const n = Math.max(Date.now(), dd.big.length ? dd.big[dd.big.length - 1].ts : 0)
      let c = 0
      for (let i = dd.big.length - 1; i >= 0 && n - dd.big[i].ts <= 1000; i--) c++
      hist.current = [...hist.current.slice(-59), c]
    }, 1000)
    return () => clearInterval(id)
  }, [d.inst])
  const maxH = Math.max(1, ...hist.current)

  if (d.mode === 'replay') return <div className="empty"><strong>Nastro non disponibile nel replay.</strong>Le singole esecuzioni esistono solo in tempo reale e nelle registrazioni del footprint.</div>

  return (
    <div className="tape">
      <div className="tape-speed">
        <div>
          <div className="label">Velocità del nastro · {period} s</div>
          <div className="tape-speed-v num">{num(speed, 1)} <span className="faint">esecuzioni/s</span></div>
        </div>
        <div className="tape-bars" aria-label="Esecuzioni al secondo, ultimo minuto">
          {hist.current.map((v, i) => <span key={i} style={{ height: `${(v / maxH) * 100}%` }} />)}
        </div>
      </div>
      <div className="tape-flow num">
        <span className="up">Acq. {compact(buy)}</span>
        <span className="tape-flow-bar"><span style={{ width: `${buy + sell ? (buy / (buy + sell)) * 100 : 50}%` }} /></span>
        <span className="down">Vend. {compact(sell)}</span>
      </div>
      <div className="tape-thr faint" title="Le esecuzioni da questa cifra in su sono evidenziate qui e diventano bolle sul grafico">
        Big trade da {compact(big)} USDT {d.bigAuto ? '· automatica per questa coppia' : '· soglia fissa'}
      </div>
      <div className="tape-cols label"><span>Ora</span><span>Prezzo</span><span>Quantità</span><span>USDT</span></div>
      <div className="scroll tape-rows">
        {rows.map((t, i) => (
          <div key={`${t.ts}-${i}`} className={`tape-row ${t.side > 0 ? 'b' : 's'} ${t.usd >= big ? 'big' : ''}`}>
            <span className="faint">{hhmmss(t.ts)}</span>
            <span>{px(t.px, tick)}</span>
            <span>{compact(t.sz)}</span>
            <span>{compact(t.usd)}</span>
          </div>
        ))}
        {!rows.length && <div className="empty">In attesa delle prime esecuzioni…</div>}
      </div>
    </div>
  )
}
