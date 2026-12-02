import { useEffect, useMemo, useState } from 'react'
import { Newspaper, Search, SlidersHorizontal, Star } from 'lucide-react'
import { select, setState, useStore } from '../lib/store'
import { link } from '../lib/ws'
import { compact, hhmm, ddhhmm, pct, px, shortInst } from '../lib/format'
import type { Signal } from '../lib/types'
import { Dir, FavStar, Tick, useNow } from './ui'
import { FavoritesList } from './Favorites'
import { InPosition } from './InPosition'
import { EnterDialog } from './EnterDialog'

type Tab = 'active' | 'favorites' | 'history' | 'filters'

export function SignalsPanel() {
  const [tab, setTab] = useState<Tab>(() => (localStorage.getItem('signals.tab') as Tab) || 'active')
  useEffect(() => localStorage.setItem('signals.tab', tab), [tab])
  const favCount = useStore((s) => s.settings?.favorites?.length ?? 0)
  const [q, setQ] = useState('')
  const active = useStore((s) => s.active)
  const history = useStore((s) => s.history)
  const status = useStore((s) => s.status)
  const [unconf, setUnconf] = useState(false)
  const [extra, setExtra] = useState<Signal[] | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)

  useEffect(() => {
    if (!unconf) return setExtra(null)
    link.call('signals', { include_unconfirmed: true, limit: 400 }).then(setExtra).catch(() => {})
  }, [unconf, history.length])

  const list = tab === 'active' ? active : extra ?? history
  const filtered = useMemo(() => {
    const qq = q.trim().toUpperCase()
    return qq ? list.filter((s) => s.inst.includes(qq)) : list
  }, [list, q])

  const more = async () => {
    const last = (extra ?? history)[(extra ?? history).length - 1]
    if (!last) return
    setLoadingMore(true)
    try {
      const rows: Signal[] = await link.call('signals', { include_unconfirmed: unconf, before: last.ts, limit: 300 })
      if (unconf) setExtra((e) => [...(e ?? []), ...rows])
      else setState((s) => ({ history: [...s.history, ...rows.filter((r) => !s.history.some((h) => h.id === r.id))] }))
    } finally {
      setLoadingMore(false)
    }
  }

  return (
    <aside className="col col-left" aria-label="Segnali">
      <InPosition />
      <div className="tabs">
        <button className={`tab ${tab === 'active' ? 'on' : ''}`} onClick={() => setTab('active')}>
          Attivi <span className={`count ${active.length ? 'ev' : ''}`}>{active.length}</span>
        </button>
        <button className={`tab ${tab === 'favorites' ? 'on' : ''}`} onClick={() => setTab('favorites')} title="Preferiti">
          <Star size={12} strokeWidth={2} /> {favCount > 0 && <span className="count">{favCount}</span>}
        </button>
        <button className={`tab ${tab === 'history' ? 'on' : ''}`} onClick={() => setTab('history')}>Storico</button>
        <span style={{ flex: 1 }} />
        <button className={`tab ${tab === 'filters' ? 'on' : ''}`} onClick={() => setTab('filters')} title="Filtri">
          <SlidersHorizontal size={13} />
        </button>
      </div>

      {tab !== 'filters' && (
        <div className="sig-search">
          <Search size={13} className="faint" />
          <input className="sig-search-input" placeholder={tab === 'favorites' ? 'Cerca o aggiungi (es. SOL)' : 'Cerca strumento (es. SOL)'} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Cerca strumento" />
        </div>
      )}

      {tab === 'filters' ? (
        <FiltersStub />
      ) : tab === 'favorites' ? (
        <FavoritesList q={q} />
      ) : (
        <div className="scroll grow-1" role="list">
          {filtered.map((s) => <SignalRow key={s.id} s={s} active={tab === 'active'} />)}
          {!filtered.length && (
            <div className="empty">
              {q ? (
                <>
                  <strong>Nessun segnale per “{q}”.</strong>Prova con la sola valuta base, per esempio BTC o SOL.
                </>
              ) : tab === 'active' ? (
                <>
                  <strong>Nessun segnale su questa candela.</strong>
                  {status && status.warm_done < status.warm_total
                    ? `Sto preparando gli indicatori: ${status.warm_done} di ${status.warm_total} strumenti.`
                    : `Lo scanner controlla ${status?.ready ?? 0} perpetual a ogni chiusura dei 3 minuti. I segnali compaiono qui e restano attivi fino alla chiusura successiva.`}
                </>
              ) : (
                <>
                  <strong>Lo storico è vuoto.</strong>Ogni segnale confermato finisce qui dopo la chiusura della candela successiva.
                </>
              )}
            </div>
          )}
          {tab === 'history' && filtered.length >= 50 && !q && (
            <div style={{ padding: 10, textAlign: 'center' }}>
              <button className={`btn sm ${loadingMore ? 'loading' : ''}`} onClick={more}>Carica segnali precedenti</button>
            </div>
          )}
        </div>
      )}
      {tab === 'history' && (
        <div className="sig-foot">
          <label className="check">
            <input type="checkbox" checked={unconf} onChange={(e) => setUnconf(e.target.checked)} />
            Mostra incroci non confermati
          </label>
        </div>
      )}
    </aside>
  )
}

function SignalRow({ s, active }: { s: Signal; active: boolean }) {
  const selected = useStore((st) => st.selected === s.inst)
  const seen = useStore((st) => st.seen[s.id])
  const tick = useStore((st) => st.instruments[s.inst]?.tickSz)
  const [enter, setEnter] = useState<DOMRect | null>(null)
  const now = useNow(15000)
  const dist = s.vwap ? (s.ema - s.vwap) / s.vwap : null
  const state = !s.confirmed ? 'pending' : active ? (seen ? 'active' : 'new') : 'past'
  const color = s.side === 'long' ? 'var(--long)' : 'var(--short)'
  const [base, quote] = shortInst(s.inst).split('-')

  const open = () => {
    select(s.inst)
    setState((st) => ({ seen: { ...st.seen, [s.id]: true } }))
  }

  return (
    <div role="listitem" className={`sig-row ${selected ? 'sel' : ''} ${state === 'new' ? 'fresh' : ''} ${!s.confirmed ? 'unconf' : ''}`}
      onClick={open} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && open()}>
      <Tick state={state} color={state === 'pending' ? 'var(--bone-3)' : color} />
      <div className="sig-main">
        <div className="sig-line">
          <FavStar inst={s.inst} />
          <span className="sig-name"><span className="strong">{base}</span><span className="faint">-{quote}</span></span>
          <Dir side={s.side} />
          {!s.confirmed && <span className="tag" title="Incrocio senza chiusura oltre l'EMA9: nessun segnale, solo registrato">non conf.</span>}
          {s.confirmed ? <Mtf mtf={s.mtf} side={s.side} closeTs={s.close_ts} /> : null}
          <span className="grow" />
          <span className="faint num" title={new Date(s.ts).toLocaleString('it-IT')}>
            {active ? hhmm(s.close_ts) : now - s.close_ts > 20 * 3600_000 ? ddhhmm(s.close_ts) : hhmm(s.close_ts)}
          </span>
        </div>
        <div className="sig-line sub">
          <span className="num">{px(s.price, tick)}</span>
          <span className="num faint" title="Distanza EMA9 / VWAP">{pct(dist, 2)}</span>
          <span className="faint num" title="Volume 24 ore">{compact(s.vol24h)}</span>
          <span className="grow" />
          <span className={`sig-news ${s.news?.length ? '' : 'faint'}`} title={s.news == null ? 'Ricerca news in corso' : `${s.news.length} news nelle ultime 24 ore`}>
            <Newspaper size={12} /> {s.news == null ? '…' : s.news.length}
          </span>
          {s.confirmed ? (
            <button className="btn sm" onClick={(e) => {
              e.stopPropagation()
              setEnter((e.currentTarget as HTMLElement).getBoundingClientRect())
            }}>Entrato</button>
          ) : null}
        </div>
      </div>
      {enter && <EnterDialog anchor={enter} signal={s} onClose={() => setEnter(null)} />}
    </div>
  )
}

const MTF_TEXT = { pro: 'a favore', contro: 'contro', misto: 'misto' }

/** Allineamento con 15 minuti e 1 ora: chiusura ed EMA9 dalla stessa parte del VWAP del segnale? */
function Mtf({ mtf, side, closeTs }: { mtf?: Signal['mtf']; side: 'long' | 'short'; closeTs: number }) {
  if (mtf == null && Date.now() - closeTs > 120_000) return null
  if (mtf == null) return <span className="mtf" title="Controllo 15m e 1h in corso"><span className="mtf-chip">…</span></span>
  const keys: [string, string][] = [['15m', '15m'], ['1H', '1h']]
  return (
    <span className="mtf">
      {keys.filter(([k]) => mtf[k]).map(([k, lbl]) => (
        <span key={k} className={`mtf-chip ${mtf[k]}`}
          title={`${lbl}: ${MTF_TEXT[mtf[k]]} del ${side === 'long' ? 'long' : 'short'} (chiusura ed EMA9 rispetto al VWAP)`}>{lbl}</span>
      ))}
    </span>
  )
}

function FiltersStub() {
  return (
    <div className="scroll grow-1" style={{ padding: 12 }}>
      <p className="muted" style={{ marginTop: 2, lineHeight: 1.55 }}>
        Nella v1 lo scanner non filtra nulla: ogni incrocio confermato diventa un segnale. I filtri sotto sono predisposti e arriveranno con una versione successiva.
      </p>
      <div className="filters-stub" aria-disabled="true">
        <div className="field">
          <span className="label">Volume minimo 24 h</span>
          <div className="input-wrap"><input className="input" disabled placeholder="es. 5 000 000" /><span className="suffix">USDT</span></div>
        </div>
        <div className="field">
          <span className="label">Quotazione</span>
          <div className="seg full"><button disabled className="on">Tutte</button><button disabled>Solo USDT</button><button disabled>Solo USDC</button></div>
        </div>
        <div className="field">
          <span className="label">Direzione</span>
          <div className="seg full"><button disabled className="on">Entrambe</button><button disabled>Solo long</button><button disabled>Solo short</button></div>
        </div>
      </div>
    </div>
  )
}
