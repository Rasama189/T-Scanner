import { useEffect, useMemo, useState } from 'react'
import { Newspaper, Search, SlidersHorizontal, Star } from 'lucide-react'
import { select, setState, toast, useStore } from '../lib/store'
import { link } from '../lib/ws'
import { compact, hhmm, ddhhmm, pct, px, shortInst } from '../lib/format'
import type { Signal, SoldiersProfile, TrendProfile } from '../lib/types'
import { LEVEL_PROFILES, PROFILES, isTrsi, profileShort, trailsWithTarget, type ProfileId } from '../lib/profiles'
import { Ctx4h, Dir, FavStar, Seg, Tick, useNow } from './ui'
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
        <button className={`tab ${tab === 'filters' ? 'on' : ''}`} onClick={() => setTab('filters')} title="Profili segnale e filtri">
          <SlidersHorizontal size={13} />
        </button>
      </div>

      {tab !== 'filters' && (
        <div className="sig-search">
          <Search size={13} className="faint" />
          <input className="sig-search-input" placeholder={tab === 'favorites' ? 'Cerca o aggiungi (es. SOL)' : 'Cerca strumento (es. SOL)'} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Cerca strumento" />
        </div>
      )}

      {(tab === 'active' || tab === 'history') && <ProfileBar />}

      {tab === 'filters' ? (
        <ProfilesPanel />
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
                    : `Lo scanner controlla ${status?.ready ?? 0} perpetual a ogni chiusura dei 15 minuti (3 soldati/corvi, ORB NY), di ogni ora (Trend 1h, Ritorno VWAP), delle 4 ore (AlphaTrend 4h, sulle 100 crypto più scambiate) e del giorno alle 00:00 UTC (Triple RSI). Un segnale resta attivo fino alla chiusura successiva del suo timeframe.`}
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
  const trend = !!s.profile && LEVEL_PROFILES.includes(s.profile)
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
          {trend ? <span className="mtf"><span className="mtf-chip prof" title={`Profilo ${PROFILES.find((p) => p.id === s.profile)?.name}`}>{profileShort(s.profile)}</span></span>
            : s.confirmed ? <Mtf mtf={s.mtf} side={s.side} closeTs={s.close_ts} /> : null}
          {s.ctx4h != null && <span className="mtf"><Ctx4h state={s.ctx4h} side={s.side} when="alla chiusura del segnale" /></span>}
          <span className="grow" />
          <span className="faint num" title={new Date(s.ts).toLocaleString('it-IT')}>
            {active ? hhmm(s.close_ts) : now - s.close_ts > 20 * 3600_000 ? ddhhmm(s.close_ts) : hhmm(s.close_ts)}
          </span>
        </div>
        <div className="sig-line sub">
          <span className="num">{px(s.price, tick)}</span>
          {trend && s.stop == null ? (
            <span className="num faint sig-shrink" title="Nessuno stop: uscita quando l’RSI giornaliero torna sopra la soglia">uscita RSI</span>
          ) : trend && s.stop != null && s.target == null ? (
            <span className="num faint sig-shrink" title={`Stop mobile iniziale ${px(s.stop, tick)}: segue il prezzo a ogni chiusura dell’ora`}>
              <span className="down">{pct((s.stop - s.price) / s.price * (s.side === 'long' ? 1 : -1), 1)}</span> mobile
            </span>
          ) : trend && s.stop != null && s.target != null ? (
            <span className="num faint sig-shrink" title={`${trailsWithTarget(s.profile) ? 'Stop mobile iniziale' : 'Stop'} ${px(s.stop, tick)} · target ${px(s.target, tick)}`}>
              <span className="down">{pct((s.stop - s.price) / s.price * (s.side === 'long' ? 1 : -1), 1)}</span> / <span className="up">{pct((s.target - s.price) / s.price * (s.side === 'long' ? 1 : -1), 1)}</span>
            </span>
          ) : (
            <span className="num faint sig-shrink" title="Distanza EMA9 / VWAP">{pct(dist, 2)}</span>
          )}
          <span className="faint num sig-shrink" title="Volume scambiato nelle ultime 24 ore, in dollari"><span className="sig-vol-lbl">Vol. 24h </span>{compact(s.vol24h)}</span>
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

async function saveProfile(id: ProfileId, patch: Record<string, unknown>) {
  await link.call('settings', { patch: { profiles: { [id]: patch } } })
}

/** Interruttori rapidi dei profili, sopra l'elenco dei segnali. */
function ProfileBar() {
  const profiles = useStore((s) => s.settings?.profiles)
  return (
    <div className="prof-bar" role="group" aria-label="Profili segnale">
      {PROFILES.map((p) => {
        const on = profiles?.[p.id]?.enabled ?? true
        return (
          <button key={p.id} className={`prof-pill ${on ? 'on' : ''}`} aria-pressed={on}
            title={`${p.name}: ${on ? 'acceso, clic per spegnere' : 'spento, clic per accendere'}\n${p.desc}`}
            onClick={() => saveProfile(p.id, { enabled: !on })}>
            <span className="prof-dot" />{p.pill ?? p.name}
          </button>
        )
      })}
    </div>
  )
}

/** Scheda Profili: accensione e parametri di ogni profilo segnale. */
function ProfilesPanel() {
  const profiles = useStore((s) => s.settings?.profiles)
  const tr = profiles?.trend_1h
  const setTr = (patch: Partial<TrendProfile>) => saveProfile('trend_1h', patch)
  const so = profiles?.soldiers_15m
  const setSo = (patch: Partial<SoldiersProfile>) => saveProfile('soldiers_15m', patch)
  return (
    <div className="scroll grow-1" style={{ padding: 12 }}>
      <span className="label">Profili segnale</span>
      <p className="muted" style={{ margin: '4px 0 10px', lineHeight: 1.5 }}>
        Ogni profilo è un insieme di regole d’ingresso e d’uscita applicato ai perpetual OKX (i Triple RSI solo alle crypto o solo alle azioni). Spento, non genera segnali né notifiche.
      </p>
      {PROFILES.map((p) => {
        const on = profiles?.[p.id]?.enabled ?? true
        return (
          <div key={p.id} className="prof-card">
            <label className="prof-head">
              <span className="strong">{p.name}</span>
              <span className="grow" />
              <span className={`switch ${on ? 'on' : ''}`} role="switch" aria-checked={on}>
                <input type="checkbox" checked={on} onChange={(e) => saveProfile(p.id, { enabled: e.target.checked })} />
                <span />
              </span>
            </label>
            <p className="faint prof-desc">{p.desc}</p>
            {p.stats && (
              <div className="prof-params">
                <p className={`prof-desc ${p.stats.robust ? '' : 'prof-warn'}`}>
                  {p.stats.robust ? 'Backtest' : 'Non ha retto la verifica del Backtest'} · selezione: {p.stats.is} · verifica: {p.stats.oos}
                </p>
                {!isTrsi(p.id) && <Seg full size="sm" value={profiles?.[p.id]?.sides ?? 'both'} onChange={(v) => saveProfile(p.id, { sides: v })} options={[
                  { v: 'both', label: 'Entrambi' }, { v: 'long', label: 'Long', title: 'Solo long' }, { v: 'short', label: 'Short', title: 'Solo short' },
                ]} />}
              </div>
            )}
            {p.id === 'trend_1h' && tr && (
              <div className="prof-params">
                <ParamNum label="EMA d'ingresso" value={tr.ema_len} onCommit={(v) => setTr({ ema_len: v })} />
                <ParamNum label="Trend EMA" hint="0 = spento" value={tr.trend_len} onCommit={(v) => setTr({ trend_len: v })} />
                <Seg full size="sm" value={tr.exit ?? 'trail'} onChange={(v) => setTr({ exit: v })} options={[
                  { v: 'trail', label: 'Stop mobile', title: 'Chandelier: lo stop segue il prezzo a N×ATR dall’estremo raggiunto, aggiornato a ogni chiusura dell’ora' },
                  { v: 'atr', label: 'Stop/target', title: 'Stop e target fissi in multipli di ATR(14)' },
                ]} />
                {(tr.exit ?? 'trail') === 'trail' ? (
                  <ParamNum label="Stop mobile × ATR" value={tr.trail_atr ?? 2} step={0.25} onCommit={(v) => setTr({ trail_atr: v })} />
                ) : (
                  <>
                    <ParamNum label="Stop × ATR" value={tr.atr_stop} step={0.1} onCommit={(v) => setTr({ atr_stop: v })} />
                    <ParamNum label="Target × ATR" value={tr.atr_target} step={0.1} onCommit={(v) => setTr({ atr_target: v })} />
                  </>
                )}
                <Seg full size="sm" value={tr.sides} onChange={(v) => setTr({ sides: v })} options={[
                  { v: 'both', label: 'Entrambi' }, { v: 'long', label: 'Long', title: 'Solo long' }, { v: 'short', label: 'Short', title: 'Solo short' },
                ]} />
                <label className="check"><input type="checkbox" checked={tr.vwap_slope} onChange={(e) => setTr({ vwap_slope: e.target.checked })} />VWAP inclinato a favore</label>
                <p className="faint prof-desc">Valori consigliati dal test su 18 perpetual e 400 giorni: EMA 9, Trend 200, stop mobile 2×ATR, entrambe le direzioni, VWAP inclinato. Le modifiche valgono dalla prossima chiusura dell’ora; le posizioni già seguite tengono l’uscita con cui sono entrate.</p>
              </div>
            )}
            {p.id === 'soldiers_15m' && so && (
              <div className="prof-params">
                <ParamNum label="Corpo minimo × ATR" value={so.body_atr} step={0.1} onCommit={(v) => setSo({ body_atr: v })} />
                <ParamNum label="Ombra contraria max." hint="%" value={Math.round(so.wick_max * 100)} step={5} onCommit={(v) => setSo({ wick_max: Math.min(100, v) / 100 })} />
                <ParamNum label="Volume relativo min." hint="0 = spento" value={so.rvol_min} step={0.1} onCommit={(v) => setSo({ rvol_min: v })} />
                <ParamNum label="Target × rischio" value={so.r_target} step={0.5} onCommit={(v) => setSo({ r_target: v })} />
                <Seg full size="sm" value={so.sides} onChange={(v) => setSo({ sides: v })} options={[
                  { v: 'both', label: 'Entrambi' }, { v: 'long', label: 'Long', title: 'Solo soldati (long)' }, { v: 'short', label: 'Short', title: 'Solo corvi (short)' },
                ]} />
                <label className="check"><input type="checkbox" checked={so.context === 'pullback'} onChange={(e) => setSo({ context: e.target.checked ? 'pullback' : 'none' })} />Solo dopo un movimento contrario</label>
                <p className="faint prof-desc">Valori della combinazione migliore del Backtest su un anno di BTC: corpo 0,6, ombra 50%, volume 1,5×, target 2R, entrambe le direzioni. Testata solo su BTC: sulle altre coppie è da verificare. Le modifiche valgono dalla prossima chiusura dei 15 minuti.</p>
              </div>
            )}
          </div>
        )
      })}
      <span className="label" style={{ display: 'block', marginTop: 14 }}>Filtri</span>
      <FiltersStub />
    </div>
  )
}

function ParamNum({ label, hint, value, step, onCommit }: { label: string; hint?: string; value: number; step?: number; onCommit: (v: number) => void }) {
  const [v, setV] = useState(String(value))
  useEffect(() => setV(String(value)), [value])
  const commit = () => {
    const n = Number(v.replace(',', '.'))
    if (isFinite(n) && n >= 0 && n !== value) onCommit(n)
    else setV(String(value))
  }
  return (
    <label className="prof-num">
      <span>{label}{hint && <span className="faint"> · {hint}</span>}</span>
      <input className="input num" inputMode="decimal" step={step} value={v} onChange={(e) => setV(e.target.value)}
        onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && (e.currentTarget as HTMLInputElement).blur()} />
    </label>
  )
}

function FiltersStub() {
  const minVol = useStore((s) => s.settings?.filters?.min_vol24h ?? 150000)
  const saveMinVol = (v: number) => link.call('settings', { patch: { filters: { min_vol24h: v } } })
    .catch((e: any) => toast({ kind: 'error', title: 'Filtro non salvato', body: e.message }))
  return (
    <div>
      <p className="muted" style={{ marginTop: 2, lineHeight: 1.55 }}>
        Filtri comuni a tutti i profili.
      </p>
      <div className="prof-card">
        <div className="prof-params" style={{ marginTop: 0, paddingTop: 0, borderTop: 0 }}>
          <ParamNum label="Volume minimo 24 h" hint="in dollari, 0 = spento" value={minVol} step={10000} onCommit={saveMinVol} />
          <p className="faint prof-desc">
            {minVol > 0
              ? `Passano solo i segnali su strumenti che nelle ultime 24 ore hanno scambiato almeno ${compact(minVol)} di dollari: sotto questa soglia lo scanner non crea il segnale né la notifica. I segnali attivi sotto soglia escono subito dall’elenco; lo storico resta com’è.`
              : 'Spento: passano i segnali di tutti gli strumenti, anche quelli che scambiano pochissimo.'}
          </p>
        </div>
      </div>
      <p className="muted" style={{ marginTop: 12, lineHeight: 1.55 }}>Predisposti, arriveranno con una versione successiva:</p>
      <div className="filters-stub" aria-disabled="true">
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
