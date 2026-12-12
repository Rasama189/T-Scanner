import { useMemo, useState } from 'react'
import { Search, X } from 'lucide-react'
import { chart } from '../lib/chartData'
import { NO_FAVS, toast, useStore } from '../lib/store'
import { link } from '../lib/ws'
import { ddhhmm, instKind, num, shortInst } from '../lib/format'
import { Popover, Seg } from './ui'

const pad = (n: number) => String(n).padStart(2, '0')
/** Data e ora locali nel formato del campo datetime-local. */
const localInput = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`

const PRESETS: { label: string; title: string; ms: number }[] = [
  { label: '6 ore', title: '6 ore fa', ms: 6 * 3_600_000 },
  { label: 'Ieri', title: '24 ore fa', ms: 86_400_000 },
  { label: '3 giorni', title: '3 giorni fa', ms: 3 * 86_400_000 },
  { label: '1 sett.', title: '7 giorni fa', ms: 7 * 86_400_000 },
  { label: '1 mese', title: '30 giorni fa', ms: 30 * 86_400_000 },
]

/**
 * Avvio del replay: scegli l'asset e da quando far partire la simulazione.
 * Durante un replay mostra su cosa sta girando e permette di uscirne.
 */
export function ReplayStart({ anchor, inst: initial, onClose, align = 'right' }: { anchor: DOMRect; inst: string | null; onClose: () => void; align?: 'left' | 'right' }) {
  const replay = useStore((s) => s.replay)
  const instruments = useStore((s) => s.instruments)
  const favs = useStore((s) => s.settings?.favorites ?? NO_FAVS)
  const [inst, setInst] = useState<string | null>(initial && instruments[initial] ? initial : null)
  const [q, setQ] = useState('')
  const [hl, setHl] = useState(0)
  const def = new Date(Date.now() - 86_400_000)
  def.setMinutes(0, 0, 0)
  const [when, setWhen] = useState(localInput(def))
  const [speed, setSpeed] = useState('1')
  const [busy, setBusy] = useState(false)
  const [reset, setReset] = useState(false)
  const balance = useStore((s) => s.paper.replay?.balance)

  const list = useMemo(() => {
    const qq = q.trim().toUpperCase()
    if (!qq) return []
    const all = [...favs.filter((f) => instruments[f]), ...Object.keys(instruments).filter((x) => !favs.includes(x) && instruments[x].scan !== false)]
    const name = (x: string) => shortInst(x).toUpperCase()
    return all.filter((x) => x.includes(qq) || name(x).includes(qq))
      .sort((a, b) => (name(a).startsWith(qq) ? -1 : 0) - (name(b).startsWith(qq) ? -1 : 0))
      .slice(0, 8)
  }, [q, instruments, favs])
  const choose = (x: string) => {
    setInst(x)
    setQ('')
    setHl(0)
  }

  const startTs = new Date(when).getTime()
  const bad = !isFinite(startTs) ? 'Scegli data e ora di partenza.' : startTs > Date.now() - 3_600_000 ? 'La partenza deve essere almeno un’ora fa.' : null
  // order flow passato: esiste solo da quando lo scanner lo registra (si sa solo per la coppia sul grafico)
  const flowFrom = inst && chart.get().inst === inst && !chart.get().loading ? chart.get().coverage.from : null
  const start = async () => {
    if (!inst || bad) return
    setBusy(true)
    try {
      // parte sul timeframe del grafico; il grafico si carica da sé quando il programma dice che il replay è attivo
      await link.call('replay_start', { inst, start_ts: startTs, speed: Number(speed), bar: chart.get().bar || '3m', reset })
      onClose()
    } catch (e: any) {
      toast({ kind: 'error', title: 'Replay non avviato', body: e.message })
    } finally {
      setBusy(false)
    }
  }
  const stop = async () => {
    setBusy(true)
    try {
      await link.call('replay_stop')
      onClose()
    } catch (e: any) {
      toast({ kind: 'error', title: 'Replay', body: e.message })
    } finally {
      setBusy(false)
    }
  }

  if (replay.active) {
    return (
      <Popover anchor={anchor} onClose={onClose} align={align} width={300}>
        <div className="dlg">
          <div className="dlg-head"><span className="strong">Replay in corso · {shortInst(replay.inst ?? '')}</span></div>
          <div className="dlg-body">
            <p className="faint" style={{ margin: 0, lineHeight: 1.5 }}>
              Play, pausa, velocità e “Pausa sui segnali” sono nella barra in basso sul grafico. Il ticket e le posizioni a destra lavorano sul conto replay.
              Per cambiare asset o data esci dal replay e avviane un altro.
            </p>
          </div>
          <div className="dlg-foot">
            <button className="btn ghost" onClick={onClose}>Chiudi</button>
            <button className={`btn ${busy ? 'loading' : ''}`} onClick={stop}><X size={13} /> Esci dal replay</button>
          </div>
        </div>
      </Popover>
    )
  }

  return (
    <Popover anchor={anchor} onClose={onClose} align={align} width={320}>
      <div className="dlg replay-start">
        <div className="dlg-head"><span className="strong">Replay</span><span className="faint">simulazione sullo storico</span></div>
        <div className="dlg-body">
          <div className="field">
            <span className="label">Asset</span>
            <div className="replay-asset">
              <Search size={13} className="faint" />
              <input className="sig-search-input" autoFocus={!inst} placeholder={inst ? `${shortInst(inst)} · cerca per cambiarlo` : 'Cerca l’asset (es. BTC)'} value={q}
                aria-label="Cerca l'asset del replay"
                onChange={(e) => { setQ(e.target.value); setHl(0) }}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowDown') setHl((x) => Math.min(list.length - 1, x + 1))
                  if (e.key === 'ArrowUp') setHl((x) => Math.max(0, x - 1))
                  if (e.key === 'Enter' && list[hl]) choose(list[hl])
                }} />
            </div>
            {list.length > 0 && (
              <div className="replay-list" role="listbox">
                {list.map((x, k) => {
                  const nm = shortInst(x)
                  const cut = nm.indexOf('-')
                  return (
                    <button key={x} role="option" aria-selected={k === hl} className={`menu-item ${k === hl ? 'hl' : ''}`} onClick={() => choose(x)} onMouseEnter={() => setHl(k)}>
                      <span className="strong">{cut > 0 ? nm.slice(0, cut) : nm}</span><span className="faint">{cut > 0 ? nm.slice(cut) : ''}</span>
                      <span className="hint">{instKind(x)}</span>
                    </button>
                  )
                })}
              </div>
            )}
            {q.trim() && !list.length && <span className="faint replay-none">Nessun asset corrisponde a “{q}”.</span>}
            {inst && !q && <span className="replay-chosen"><span className="strong">{shortInst(inst)}</span> <span className="faint">{instKind(inst)}</span></span>}
          </div>
          <label className="field"><span className="label">Parti dal</span>
            <input className="input num" type="datetime-local" value={when} max={localInput(new Date())} onChange={(e) => setWhen(e.target.value)} />
          </label>
          <div className="replay-presets">
            {PRESETS.map((p) => {
              const d = new Date(Date.now() - p.ms)
              d.setMinutes(0, 0, 0)
              return <button key={p.label} className="btn ghost sm" title={p.title} onClick={() => setWhen(localInput(d))}>{p.label}</button>
            })}
          </div>
          <div className="field"><span className="label">Velocità</span>
            <Seg full value={speed} onChange={setSpeed} options={[{ v: '1', label: '1x' }, { v: '2', label: '2x' }, { v: '5', label: '5x' }, { v: '10', label: '10x' }]} />
          </div>
          {bad && <p className="down" style={{ margin: 0 }}>{bad}</p>}
          <label className="check"><input type="checkbox" checked={reset} onChange={(e) => setReset(e.target.checked)} />Riparti dal saldo iniziale{balance != null && <span className="faint num">· ora {num(balance, 2)} USDT</span>}</label>
          {reset && <p className="faint" style={{ margin: 0, lineHeight: 1.5 }}>Cancella anche il diario e le metriche delle prove di replay precedenti.</p>}
          <p className="faint" style={{ margin: 0, lineHeight: 1.5 }}>Parte sul timeframe del grafico e arriva fino a oggi; 1x = una candela al secondo. Gli ordini vanno sul conto di replay, separato da Paper e Reale.</p>
          {flowFrom && !bad && startTs < flowFrom && <p className="faint" style={{ margin: 0, lineHeight: 1.5 }}>Footprint, delta, big trades e liquidazioni sono registrati dal {ddhhmm(flowFrom)}: prima di allora restano vuoti.</p>}
        </div>
        <div className="dlg-foot">
          <button className="btn ghost" onClick={onClose}>Annulla</button>
          <button className={`btn primary ${busy ? 'loading' : ''}`} disabled={!inst || !!bad} onClick={start}>Avvia replay</button>
        </div>
      </div>
    </Popover>
  )
}
