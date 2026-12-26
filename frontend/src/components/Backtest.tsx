import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Play, Square, X } from 'lucide-react'
import { link } from '../lib/ws'
import { select, setState, useStore } from '../lib/store'
import { ddhhmm, duration, num, shortInst, signed } from '../lib/format'
import { Seg } from './ui'
import { PROFILE_PRESETS, STRATEGIES, isStrategy, strategyName, type StrategyId } from '../lib/strategies'
import './backtest.css'

type Universe = 'chart' | 'fav' | 'top' | 'list'
interface Form {
  universe: Universe
  top: number
  list: string
  days: number
  bar: string
  ema_len: number
  confirm: boolean
  sides: 'both' | 'long' | 'short'
  exit: 'ema' | 'vwap' | 'atr' | 'pattern' | 'trail' | 'levels' | 'strategy'
  entry: 'ema_vwap' | 'soldiers' | StrategyId
  sp: Record<string, Record<string, number | string | boolean>>
  body_atr: number
  wick_max: number
  context: 'none' | 'pullback'
  r_target: number
  atr_stop: number
  atr_target: number
  trail_atr: number
  trail_target: number
  max_bars: number
  fee_pct: number | null
  rvol_min: number
  trend_len: number
  vwap_slope: boolean
  atr_min_pct: number
  hours: boolean
  hour_from: number
  hour_to: number
  mtf: 'off' | '15m' | '1H' | 'both' | '4H'
  leverage: number
  margin_pct: number
}

const DEFAULT: Form = {
  universe: 'chart', top: 10, list: '', days: 30, bar: '3m', ema_len: 9, confirm: true, sides: 'both', exit: 'ema',
  atr_stop: 1.5, atr_target: 3, trail_atr: 2, trail_target: 0, max_bars: 0, fee_pct: null, rvol_min: 0, trend_len: 0, vwap_slope: false,
  atr_min_pct: 0, hours: false, hour_from: 13, hour_to: 21, mtf: 'off', leverage: 1, margin_pct: 100,
  entry: 'ema_vwap', body_atr: 0.5, wick_max: 0.35, context: 'none', r_target: 2, sp: {},
}

function loadForm(): Form {
  try {
    return { ...DEFAULT, ...JSON.parse(localStorage.getItem('bt.form') || '{}') }
  } catch {
    return DEFAULT
  }
}

const pctv = (v: number | null | undefined, d = 2) => (v == null || !isFinite(v) ? '–' : `${signed(v, d)}%`)
const pctu = (v: number | null | undefined, d = 1) => (v == null || !isFinite(v) ? '–' : `${num(v * 100, d)}%`)

export function Backtest() {
  const open = useStore((s) => s.backtestOpen)
  const selected = useStore((s) => s.selected)
  const settings = useStore((s) => s.settings)
  const [f, setF] = useState<Form>(loadForm)
  const [res, setRes] = useState<any>(null)
  const [prev, setPrev] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [prog, setProg] = useState<Prog | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [shown, setShown] = useState(200)
  const close = () => setState({ backtestOpen: false })

  useEffect(() => localStorage.setItem('bt.form', JSON.stringify(f)), [f])
  useEffect(() => link.on('backtest_progress', setProg), [])
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && close()
    if (open) window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open])
  if (!open) return null

  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }))
  const fee = f.fee_pct ?? settings?.paper.taker_fee ?? 0.05

  const run = async () => {
    const favs = settings?.favorites ?? []
    let insts: string[] | undefined
    if (f.universe === 'chart') insts = selected ? [selected] : []
    else if (f.universe === 'fav') insts = favs
    else if (f.universe === 'list') insts = f.list.split(/[\s,;]+/).map((x) => x.trim().toUpperCase()).filter(Boolean).map((x) => (x.includes('-') ? x : `${x}-USDT-SWAP`))
    if (insts && !insts.length) {
      setErr(f.universe === 'fav' ? 'Non hai preferiti: scegli un altro gruppo di strumenti.' : 'Scegli almeno uno strumento.')
      return
    }
    const params = {
      bar: f.bar, ema_len: f.ema_len, confirm: f.confirm, sides: f.sides, exit: f.exit, atr_stop: f.atr_stop,
      atr_target: f.atr_target, trail_atr: f.trail_atr, trail_target: f.trail_target, max_bars: f.max_bars, fee_pct: fee, rvol_min: f.rvol_min, trend_len: f.trend_len,
      vwap_slope: f.vwap_slope, atr_min_pct: f.atr_min_pct, mtf: f.mtf, leverage: f.leverage, margin_pct: f.margin_pct,
      entry: f.entry, body_atr: f.body_atr, wick_max: f.wick_max, context: f.context, r_target: f.r_target,
      sp: isStrategy(f.entry) ? spOf(f, f.entry) : {},
      hour_from: f.hours ? f.hour_from : null, hour_to: f.hours ? f.hour_to : null,
    }
    setBusy(true)
    setErr(null)
    setProg(null)
    try {
      const r = await link.call('backtest', { params, insts, top: f.universe === 'top' ? f.top : 0, days: f.days })
      setPrev(res)
      setRes(r)
      setShown(200)
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
      setProg(null)
    }
  }
  const cancel = () => link.call('backtest_cancel').catch(() => {})

  return (
    <>
      <div className="scrim" onClick={close} />
      <section className="bt" role="dialog" aria-label="Backtest">
        <div className="section-head bt-head">
          <div>
            <span className="strong" style={{ fontSize: 13 }}>Backtest</span>
            <span className="faint bt-sub">Regole dello scanner su candele storiche OKX · risultati netti di commissioni, in % del margine, margine fisso</span>
          </div>
          <span className="grow" />
          <button className="btn ghost icon" onClick={close} title="Chiudi"><X size={15} /></button>
        </div>
        <div className="bt-body">
          <form className="bt-form scroll" onSubmit={(e) => { e.preventDefault(); if (!busy) run() }}>
            <Group title="Strumenti">
              <Seg full size="sm" value={f.universe} onChange={(v) => set('universe', v)} options={[
                { v: 'chart', label: 'Grafico', title: 'La coppia aperta nel grafico' }, { v: 'fav', label: 'Preferiti' }, { v: 'top', label: 'Top', title: 'Le più scambiate nelle ultime 24 ore' }, { v: 'list', label: 'Elenco' },
              ]} />
              {f.universe === 'chart' && <p className="faint bt-hint">{selected ? shortInst(selected) : 'Nessuna coppia aperta nel grafico'}</p>}
              {f.universe === 'fav' && <p className="faint bt-hint">{(settings?.favorites ?? []).map(shortInst).join(', ') || 'Nessun preferito'}</p>}
              {f.universe === 'top' && (
                <Field label="Quante" hint="Per volume nelle ultime 24 ore">
                  <select className="select num" value={f.top} onChange={(e) => set('top', Number(e.target.value))}>
                    {[5, 10, 15, 20, 25].map((v) => <option key={v} value={v}>{v}</option>)}
                  </select>
                </Field>
              )}
              {f.universe === 'list' && (
                <input className="input" placeholder="es. BTC, ETH, SOL-USDC-SWAP" value={f.list} onChange={(e) => set('list', e.target.value)} />
              )}
            </Group>
            <Group title="Periodo e timeframe">
              <Seg full size="sm" value={String(f.days)} onChange={(v) => set('days', Number(v))} options={[7, 30, 90, 180].map((d) => ({ v: String(d), label: `${d} g` }))} />
              <Seg full size="sm" value={f.bar} onChange={(v) => set('bar', v)} options={['3m', '5m', '15m', '30m', '1H', '4H'].map((b) => ({ v: b, label: b === '1H' ? '1h' : b === '4H' ? '4h' : b }))} />
              <p className="faint bt-hint">La prima volta scarica lo storico da OKX (circa 20 s per coppia ogni 30 giorni sul 3m), poi resta in cache.</p>
            </Group>
            <Group title="Ingresso">
              <select className="select" value={f.entry} aria-label="Regola d'ingresso" onChange={(e) => {
                const v = e.target.value as Form['entry']
                setF((x) => ({ ...x, entry: v, exit: v === 'alphatrend' ? 'strategy' : isStrategy(v) ? 'levels' : x.exit === 'levels' || x.exit === 'strategy' ? 'ema' : x.exit, mtf: x.mtf === '4H' && !isStrategy(v) ? 'off' : x.mtf }))
              }}>
                <option value="ema_vwap">Incrocio EMA/VWAP (scanner)</option>
                <option value="soldiers">3 soldati / 3 corvi</option>
                <optgroup label="Libreria di strategie">
                  {STRATEGIES.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                </optgroup>
              </select>
              {isStrategy(f.entry) ? (
                <>
                  <StratFields f={f} id={f.entry} onChange={(k, v) => setF((x) => ({ ...x, sp: { ...x.sp, [f.entry]: { ...spOf(x, f.entry as StrategyId), [k]: v } } }))} />
                  <button type="button" className="btn sm ghost" title="Timeframe, filtri e parametri del profilo segnale costruito su questa strategia" onClick={() => {
                    const pr = PROFILE_PRESETS[f.entry as StrategyId]
                    setF((x) => ({ ...x, bar: pr.bar, exit: pr.exit ?? 'levels', trail_atr: pr.trail_atr ?? x.trail_atr, sides: 'both', rvol_min: pr.filters.rvol_min ?? 0, trend_len: pr.filters.trend_len ?? 0,
                      mtf: pr.filters.mtf ?? 'off', vwap_slope: false, atr_min_pct: 0, hours: false, max_bars: 0, sp: { ...x.sp, [x.entry]: { ...pr.sp } } }))
                  }}>Parametri del profilo «{PROFILE_PRESETS[f.entry].profile}»</button>
                </>
              ) : f.entry === 'soldiers' ? (
                <>
                  <Field label="Corpo minimo" hint="Di ognuna delle tre candele, in ATR"><NumIn value={f.body_atr} step={0.1} suffix="×" onChange={(v) => set('body_atr', v)} /></Field>
                  <Field label="Ombra contraria max." hint="Quota del range della candela"><NumIn value={Math.round(f.wick_max * 100)} step={5} suffix="%" onChange={(v) => set('wick_max', Math.max(0, Math.min(100, v)) / 100)} /></Field>
                  <label className="check"><input type="checkbox" checked={f.context === 'pullback'} onChange={(e) => set('context', e.target.checked ? 'pullback' : 'none')} />Solo dopo un movimento contrario (inversione)</label>
                  <Field label="EMA" hint="Per l'uscita su EMA"><NumIn value={f.ema_len} onChange={(v) => set('ema_len', v)} /></Field>
                </>
              ) : (
                <>
                  <Field label="EMA"><NumIn value={f.ema_len} onChange={(v) => set('ema_len', v)} /></Field>
                  <label className="check"><input type="checkbox" checked={f.confirm} onChange={(e) => set('confirm', e.target.checked)} />Conferma in chiusura (come lo scanner)</label>
                </>
              )}
              <Seg full size="sm" value={f.sides} onChange={(v) => set('sides', v)} options={[{ v: 'both', label: 'Entrambi', title: 'Long e short' }, { v: 'long', label: 'Solo long' }, { v: 'short', label: 'Solo short' }]} />
            </Group>
            <Group title="Uscita (chiusura oltre la linea, o stop/target)">
              <Seg full size="sm" value={f.exit} onChange={(v) => set('exit', v)} options={[
                { v: 'ema', label: 'EMA', title: 'Regola attuale: una candela chiude oltre l’EMA' },
                { v: 'vwap', label: 'VWAP', title: 'Una candela chiude oltre il VWAP' },
                { v: 'atr', label: 'Stop/target', title: 'Stop e target in multipli di ATR(14)' },
                { v: 'trail', label: 'Stop mobile', title: 'Chandelier (uscita del profilo Trend 1h): stop a N×ATR(14) dall’estremo raggiunto, aggiornato a ogni chiusura e mai all’indietro' },
                { v: 'pattern', label: 'Pattern', title: 'Stop oltre l’estremo delle ultime tre candele, target in multipli del rischio' },
                ...(isStrategy(f.entry) && f.entry !== 'alphatrend' ? [{ v: 'levels' as const, label: 'Livelli', title: 'Stop e target indicati dalla strategia sulla candela del segnale' }] : []),
                ...(f.entry === 'alphatrend' ? [{ v: 'strategy' as const, label: 'AlphaTrend', title: 'Uscita di AlphaTrend: segnale opposto o chiusura oltre la linea (scegli sopra)' }] : []),
              ]} />
              {f.exit === 'levels' && <p className="faint bt-hint">Stop e target della strategia, come nel profilo segnale.</p>}
              {f.exit === 'pattern' && (
                <Field label="Target × rischio" hint="Stop oltre le tre candele del segnale"><NumIn value={f.r_target} step={0.5} onChange={(v) => set('r_target', v)} /></Field>
              )}
              {f.exit === 'trail' && (
                <div className="bt-two">
                  <Field label="Stop mobile × ATR" hint="Trend 1h: 2 · AlphaTrend 4h: 4"><NumIn value={f.trail_atr} step={0.25} onChange={(v) => set('trail_atr', v)} /></Field>
                  <Field label="Target × ATR" hint="0 = nessuno · AlphaTrend 4h: 8"><NumIn value={f.trail_target} step={0.5} onChange={(v) => set('trail_target', v)} /></Field>
                </div>
              )}
              {f.exit === 'atr' && (
                <div className="bt-two">
                  <Field label="Stop × ATR"><NumIn value={f.atr_stop} step={0.1} onChange={(v) => set('atr_stop', v)} /></Field>
                  <Field label="Target × ATR"><NumIn value={f.atr_target} step={0.1} onChange={(v) => set('atr_target', v)} /></Field>
                </div>
              )}
              <Field label="Uscita a tempo" hint="Dopo N candele, 0 = mai"><NumIn value={f.max_bars} onChange={(v) => set('max_bars', v)} /></Field>
              <Field label="Leva" hint={f.leverage > 1 ? `Margine isolato: liquidazione a circa −${num(100 / f.leverage - 0.5, 1)}% di prezzo` : 'Senza leva: rendimenti = movimento del prezzo'}>
                <select className="select num" value={f.leverage} onChange={(e) => set('leverage', Number(e.target.value))}>
                  {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((v) => <option key={v} value={v}>x{v}</option>)}
                </select>
              </Field>
              <Field label="Margine per trade" hint={`Quota del capitale impegnata e rischiabile; esposizione ${num(Math.min(100, f.margin_pct) * f.leverage, 0)}% del capitale`}>
                <NumIn value={f.margin_pct} step={5} suffix="%" onChange={(v) => set('margin_pct', Math.max(0.1, Math.min(100, v || 100)))} />
              </Field>
              <Field label="Commissione per lato" hint={f.fee_pct == null ? 'Dalla taker del conto paper' : 'Maker OKX base 0,02%, taker 0,05%'}>
                <NumIn value={fee} step={0.01} suffix="%" onChange={(v) => set('fee_pct', v)} />
              </Field>
            </Group>
            <Group title="Filtri sui segnali">
              <Field label="Volume relativo min." hint="Volume / media 20 candele, 0 = spento"><NumIn value={f.rvol_min} step={0.1} suffix="×" onChange={(v) => set('rvol_min', v)} /></Field>
              <Field label="Trend EMA" hint="Prezzo dal lato giusto, 0 = spento"><NumIn value={f.trend_len} onChange={(v) => set('trend_len', v)} /></Field>
              <Field label="Volatilità min." hint="ATR(14) in % del prezzo"><NumIn value={f.atr_min_pct} step={0.05} suffix="%" onChange={(v) => set('atr_min_pct', v)} /></Field>
              <label className="check"><input type="checkbox" checked={f.vwap_slope} onChange={(e) => set('vwap_slope', e.target.checked)} />VWAP inclinato a favore</label>
              <label className="check"><input type="checkbox" checked={f.hours} onChange={(e) => set('hours', e.target.checked)} />Solo in una fascia oraria (UTC)</label>
              {f.hours && (
                <div className="bt-two">
                  <Field label="Dalle"><HourSel value={f.hour_from} onChange={(v) => set('hour_from', v)} /></Field>
                  <Field label="Alle"><HourSel value={f.hour_to} onChange={(v) => set('hour_to', v)} /></Field>
                </div>
              )}
              <div>
                <span className="label">Allineamento timeframe superiori</span>
                <Seg full size="sm" value={f.mtf} onChange={(v) => set('mtf', v)} options={[{ v: 'off', label: 'No' }, { v: '15m', label: '15m' }, { v: '1H', label: '1h' }, { v: 'both', label: '15m+1h' }, { v: '4H', label: '4h' }]} />
              </div>
            </Group>
            <div className="bt-actions">
              <button type="button" className="btn sm ghost" onClick={() => setF({ ...DEFAULT, universe: f.universe, list: f.list, top: f.top })} disabled={busy}>Strategia attuale</button>
              <span className="grow" />
              {busy && <button key="cancel" type="button" className="btn sm ghost" onClick={cancel}><Square size={11} /> Annulla</button>}
              <button key="run" type="submit" className="btn primary" disabled={busy}><Play size={12} /> {busy ? 'In corso…' : 'Esegui'}</button>
            </div>
            {err && <p className="bt-err" role="alert">{err}</p>}
          </form>
          <div className="bt-res scroll">
            {busy && <Running prog={prog} />}
            {res ? <Results r={res} prev={prev} shown={shown} more={() => setShown((x) => x + 300)} onPick={(inst) => { select(inst); close() }} /> : (
              !busy && <div className="empty">
                <strong>Nessun test ancora.</strong>
                Scegli strumenti, periodo e timeframe e premi Esegui. Ingresso alla chiusura della candela del segnale, commissione su ingresso e uscita, nessuno slippage né funding: i risultati sono una stima ottimistica dell'esecuzione reale.
              </div>
            )}
          </div>
        </div>
      </section>
    </>
  )
}

function Results({ r, prev, shown, more, onPick }: { r: any; prev: any; shown: number; more: () => void; onPick: (inst: string) => void }) {
  const s = r.stats
  const p = prev?.stats
  const mc = r.monte_carlo
  const fn = r.funnel
  const blocked = Object.entries(fn.blocked as Record<string, number>).sort((a, b) => b[1] - a[1])
  const pf = (v: number | null) => (v == null ? '–' : num(v, 2))
  return (
    <div className="bt-results">
      <div className="bt-meta faint num">
        {r.insts.length === 1 ? shortInst(r.insts[0]) : `${r.insts.length} strumenti`} · {r.params.entry === 'soldiers' ? '3 soldati / 3 corvi · ' : strategyName(r.params.entry) ? `${strategyName(r.params.entry)} · ` : ''}{r.params.bar === '1H' ? '1h' : r.params.bar === '4H' ? '4h' : r.params.bar} · {r.days} giorni · leva x{num(r.params.leverage ?? 1, 0)} · margine {num(r.params.margin_pct ?? 100, 0)}% per trade · commissione {num(r.params.fee_pct, 3)}% per lato · {num(r.seconds, 1)} s
      </div>
      {Object.keys(r.errors).length > 0 && <p className="bt-err">Esclusi: {Object.entries(r.errors as Record<string, string>).map(([k, v]) => `${shortInst(k)} (${v})`).join(', ')}</p>}
      <div className="stats num bt-stats">
        <Stat label="Operazioni" v={String(s.count)} was={p && String(p.count)} />
        <Stat label="Win rate netto" v={pctu(s.win_rate)} was={p && pctu(p.win_rate)} sub={s.win_rate_ci ? `IC95 ${pctu(s.win_rate_ci[0], 0)}–${pctu(s.win_rate_ci[1], 0)}` : undefined} />
        <Stat label="Profit factor" v={pf(s.profit_factor)} cls={s.profit_factor >= 1 ? 'up' : 'down'} was={p && pf(p.profit_factor)} />
        <Stat label="Totale netto" v={pctv(s.total_net, 1)} cls={s.total_net >= 0 ? 'up' : 'down'} was={p && pctv(p.total_net, 1)} sub={`lordo ${pctv(s.total_gross, 1)}`} />
        <Stat label="Media per trade" v={pctv(s.avg_net, 3)} cls={(s.avg_net ?? 0) >= 0 ? 'up' : 'down'} was={p && pctv(p.avg_net, 3)} sub={`lordo ${pctv(s.avg_gross, 3)}`} />
        <Stat label="Drawdown max" v={pctv(-s.max_drawdown, 1)} was={p && pctv(-p.max_drawdown, 1)} />
        {(r.params.leverage ?? 1) > 1 && <Stat label="Liquidazioni" v={String(s.liquidations ?? 0)} cls={s.liquidations ? 'down' : undefined} was={p && String(p.liquidations ?? 0)} />}
        <Stat label="Capitale finale" v={s.ruined ? 'azzerato' : pctv(s.compound, 1)} cls={s.ruined || s.compound < 0 ? 'down' : 'up'} was={p && (p.ruined ? 'azzerato' : pctv(p.compound, 1))} sub={`margine ${num(r.params.margin_pct ?? 100, 0)}% per trade, composto`} />
        <Stat label="Drawdown capitale" v={pctv(-(s.capital_dd ?? 0), 1)} cls={(s.capital_dd ?? 0) > 30 ? 'down' : undefined} was={p && pctv(-(p.capital_dd ?? 0), 1)} />
        <Stat label="Media vinte / perse" v={`${pctv(s.avg_win, 2)} / ${pctv(s.avg_loss, 2)}`} />
        <Stat label="Durata media" v={s.avg_bars == null ? '–' : duration(s.avg_bars * barMs(r.params.bar))} sub={s.avg_mfe == null ? undefined : `escursione ${pctv(s.avg_mfe, 2)} / ${pctv(s.avg_mae, 2)}`} />
      </div>
      {mc && (
        <div className="bt-mc">
          <span className="label">Monte Carlo · {num(mc.sims, 0)} ricampionamenti dei trade</span>
          {s.count < 30 && <span className="bt-err" style={{ margin: 0 }}>Campione piccolo ({s.count} trade): il Monte Carlo è troppo ottimista, allarga periodo o strumenti prima di fidarti.</span>}
          <div className="num">
            Somma dei trade (in % del margine): probabilità di chiudere in utile <strong className={mc.p_profit >= 0.5 ? 'up' : 'down'}>{pctu(mc.p_profit, 0)}</strong>
            <span className="faint"> · risultato: 5% peggiore {pctv(mc.final_p5, 1)}, mediano {pctv(mc.final_p50, 1)}, 5% migliore {pctv(mc.final_p95, 1)} · drawdown mediano {pctv(-mc.dd_p50, 1)}, pessimo {pctv(-mc.dd_p95, 1)}</span>
          </div>
          {mc.p_ruin != null && (
            <div className="num">
              Sul capitale (margine {num(r.params.margin_pct ?? 100, 0)}% per trade): in utile <strong className={(mc.p_profit_capital ?? 0) >= 0.5 ? 'up' : 'down'}>{pctu(mc.p_profit_capital, 0)}</strong>, dimezzato almeno una volta <strong className={(mc.p_dd50 ?? 0) > 0.05 ? 'down' : undefined}>{pctu(mc.p_dd50, 0)}</strong>, azzerato <strong className={mc.p_ruin > 0 ? 'down' : undefined}>{pctu(mc.p_ruin, 1)}</strong>
              <span className="faint"> · capitale finale: 5% peggiore {pctv(mc.compound_p5, 1)}, mediano {pctv(mc.compound_p50, 1)}, 5% migliore {pctv(mc.compound_p95, 1)} · drawdown del capitale mediano {pctv(-(mc.capital_dd_p50 ?? 0), 1)}, pessimo {pctv(-(mc.capital_dd_p95 ?? 0), 1)}</span>
            </div>
          )}
        </div>
      )}
      <Curve curve={r.curve} label={`Capitale nel tempo · leva x${num(r.params.leverage ?? 1, 0)}, margine ${num(r.params.margin_pct ?? 100, 0)}% per trade, interesse composto`} />
      <div className="bt-cols">
        <div>
          <span className="label">Dai segnali ai trade</span>
          <table className="bt-table num">
            <tbody>
              <tr><td>Segnali nel periodo</td><td>{fn.signals}</td></tr>
              {blocked.map(([k, v]) => <tr key={k} className="faint"><td>− scartati da {k}</td><td>{v}</td></tr>)}
              <tr className="faint"><td>− con posizione già aperta</td><td>{fn.in_position}</td></tr>
              <tr><td className="strong">Trade eseguiti</td><td className="strong">{fn.taken}</td></tr>
            </tbody>
          </table>
          <span className="label">Long / short</span>
          <table className="bt-table num">
            <tbody>
              {(['long', 'short'] as const).map((k) => s[k] && (
                <tr key={k}><td><span className={`tag ${k}`}>{k === 'long' ? 'L' : 'S'}</span> {s[k].count} trade · win {pctu(s[k].win_rate, 0)}</td><td className={s[k].total_net >= 0 ? 'up' : 'down'}>{pctv(s[k].total_net, 1)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        <Hours data={r.by_hour} />
      </div>
      {r.per_inst.length > 1 && (
        <>
          <span className="label">Per strumento</span>
          <table className="bt-table num bt-inst">
            <thead><tr><th>Strumento</th><th>Trade</th><th>Win</th><th>PF</th><th>Media</th><th>Totale</th></tr></thead>
            <tbody>
              {r.per_inst.map((x: any) => (
                <tr key={x.inst} onClick={() => onPick(x.inst)} title="Apri nel grafico">
                  <td className="strong">{shortInst(x.inst)}</td><td>{x.count}</td><td>{pctu(x.win_rate, 0)}</td><td>{pf(x.profit_factor)}</td>
                  <td>{pctv(x.avg_net, 3)}</td><td className={x.total_net >= 0 ? 'up' : 'down'}>{pctv(x.total_net, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      <span className="label">Operazioni ({r.trades_total}{r.trades_total > r.trades.length ? `, ultime ${r.trades.length}` : ''})</span>
      <div className="jr-list">
        {r.trades.slice(0, shown).map((t: any, k: number) => (
          <div key={k} className="jr-row num bt-trade" onClick={() => onPick(t.inst)} title="Apri nel grafico">
            <div className="sig-line">
              <span className="strong">{shortInst(t.inst)}</span>
              <span className={`tag ${t.side}`}>{t.side === 'long' ? 'L' : 'S'}</span>
              <span className="faint">{ddhhmm(t.entry_ts)}</span>
              <span className="grow" />
              <span className={`strong ${t.net >= 0 ? 'up' : 'down'}`}>{pctv(t.net, 2)}</span>
            </div>
            <div className="sig-line sub faint">
              <span>{num(t.entry_px, t.entry_px >= 100 ? 2 : 5)} → {num(t.exit_px, t.exit_px >= 100 ? 2 : 5)}</span>
              <span>{duration(t.exit_ts - t.entry_ts)}</span>
              <span className="grow" />
              <span>{t.reason}</span>
            </div>
          </div>
        ))}
        {r.trades.length > shown && <button className="btn sm ghost" onClick={more}>Mostra altre</button>}
        {!r.trades.length && <div className="empty sm">Nessun trade con queste regole nel periodo.</div>}
      </div>
    </div>
  )
}

const barMs = (b: string) => ({ '3m': 180e3, '5m': 300e3, '15m': 900e3, '30m': 1800e3, '1H': 3600e3, '4H': 14400e3 } as Record<string, number>)[b] ?? 180e3

function Stat({ label, v, cls, was, sub }: { label: string; v: string; cls?: string; was?: string | null; sub?: string }) {
  return (
    <div className="stat">
      <span className="label">{label}</span>
      <span className={`stat-v ${cls ?? ''}`}>{v}</span>
      {(sub || was) && <span className="faint bt-was">{sub}{sub && was ? ' · ' : ''}{was ? `prima ${was}` : ''}</span>}
    </div>
  )
}

function spOf(f: Form, id: StrategyId) {
  return { ...STRATEGIES.find((x) => x.id === id)!.defaults, ...(f.sp?.[id] ?? {}) }
}

/** Parametri della strategia scelta, con la descrizione delle regole. */
function StratFields({ f, id, onChange }: { f: Form; id: StrategyId; onChange: (k: string, v: number | string | boolean) => void }) {
  const meta = STRATEGIES.find((x) => x.id === id)!
  const sp = spOf(f, id)
  return (
    <>
      <p className="faint bt-hint">{meta.desc}</p>
      {meta.orderflow && <p className="bt-hint prof-warn">Usa l’order flow registrato dallo scanner: solo le coppie e i periodi registrati (grafico aperto, preferiti, posizioni).</p>}
      {meta.fields.map((fd) => fd.kind === 'bool' ? (
        <label key={fd.key} className="check"><input type="checkbox" checked={!!sp[fd.key]} onChange={(e) => onChange(fd.key, e.target.checked)} />{fd.label}</label>
      ) : fd.kind === 'choice' ? (
        <Field key={fd.key} label={fd.label} hint={fd.hint}>
          <select className="select" value={String(sp[fd.key])} onChange={(e) => onChange(fd.key, e.target.value)}>
            {fd.choices!.map((c) => <option key={c.v} value={c.v}>{c.label}</option>)}
          </select>
        </Field>
      ) : (
        <Field key={fd.key} label={fd.label} hint={fd.hint}><NumIn value={Number(sp[fd.key])} step={fd.step} suffix={fd.suffix} onChange={(v) => onChange(fd.key, v)} /></Field>
      ))}
    </>
  )
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="bt-field">
      <span><span>{label}</span>{hint && <span className="faint bt-fhint">{hint}</span>}</span>
      {children}
    </label>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return <fieldset className="bt-group"><legend className="label">{title}</legend>{children}</fieldset>
}

function NumIn({ value, onChange, step, suffix }: { value: number; onChange: (v: number) => void; step?: number; suffix?: string }) {
  const [v, setV] = useState(String(value))
  useEffect(() => setV(String(value)), [value])
  const commit = () => {
    const n = Number(v.replace(',', '.'))
    if (isFinite(n) && n >= 0) onChange(n)
    else setV(String(value))
  }
  return (
    <div className="input-wrap">
      <input className="input num" value={v} step={step} inputMode="decimal" onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && commit()} />
      {suffix && <span className="suffix">{suffix}</span>}
    </div>
  )
}

function HourSel({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return (
    <select className="select num" value={value} onChange={(e) => onChange(Number(e.target.value))}>
      {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, '0')}:00</option>)}
    </select>
  )
}

/** Risultato cumulato netto, in punti percentuali: stessa traccia incisa del diario. */
function Curve({ curve, label }: { curve: [number, number][]; label: string }) {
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
    const pts: [number, number][] = [[curve[0]?.[0] ?? 0, 0], ...curve]
    if (pts.length < 2) return
    const vals = pts.map((p) => p[1])
    const lo = Math.min(0, ...vals)
    const hi = Math.max(0, ...vals)
    const pad = (hi - lo || 1) * 0.1
    const y = (v: number) => h - 6 - ((v - lo + pad) / (hi - lo + pad * 2)) * (h - 12)
    const x = (i: number) => 4 + (i / (pts.length - 1)) * (w - 8)
    g.strokeStyle = 'rgba(237,228,209,0.16)'
    g.setLineDash([1, 3])
    g.beginPath()
    g.moveTo(0, y(0))
    g.lineTo(w, y(0))
    g.stroke()
    g.setLineDash([])
    g.fillStyle = 'rgba(140,131,113,0.9)'
    g.font = '500 10px Archivo'
    g.fillText('0%', 6, y(0) - 4)
    g.strokeStyle = vals[vals.length - 1] >= 0 ? '#5cc98a' : '#f05d46'
    g.lineWidth = 1.5
    g.beginPath()
    pts.forEach((p, i) => (i ? g.lineTo(x(i), y(p[1])) : g.moveTo(x(i), y(p[1]))))
    g.stroke()
  }, [curve])
  return (
    <div className="equity bt-curve">
      <span className="label">{label}</span>
      <canvas ref={ref} />
    </div>
  )
}

/** Risultato per ora UTC della candela del segnale: barre sopra/sotto lo zero. */
function Hours({ data }: { data: { hour: number; count: number; total_net: number }[] }) {
  const max = useMemo(() => Math.max(0.0001, ...data.map((d) => Math.abs(d.total_net))), [data])
  return (
    <div className="bt-hours">
      <span className="label">Per ora del segnale (UTC)</span>
      <div className="bt-hgrid">
        {data.map((d) => (
          <div key={d.hour} className="bt-h" title={`${String(d.hour).padStart(2, '0')}:00 UTC · ${d.count} trade · ${signed(d.total_net, 2)}%`}>
            <div className="bt-hpos">{d.total_net > 0 && <span className="up-bg" style={{ height: `${(d.total_net / max) * 100}%` }} />}</div>
            <div className="bt-hneg">{d.total_net < 0 && <span className="down-bg" style={{ height: `${(-d.total_net / max) * 100}%` }} />}</div>
            <span className="faint">{d.hour % 3 === 0 ? d.hour : ''}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

type Prog = { done: number; total: number; inst: string | null; phase: string; frac?: number }

/** Avanzamento ben visibile nell'area dei risultati: la prima volta lo storico va scaricato da OKX. */
function Running({ prog }: { prog: Prog | null }) {
  const pct = prog ? ((prog.done + (prog.phase === 'dati' ? prog.frac ?? 0 : 0)) / Math.max(1, prog.total)) * 100 : 0
  const label = !prog ? 'Avvio del test…'
    : prog.phase === 'calcolo' ? 'Calcolo dei risultati…'
    : `Scarico lo storico di ${shortInst(prog.inst ?? '')} da OKX · strumento ${prog.done + 1} di ${prog.total}`
  return (
    <div className="bt-running" role="status">
      <div className="bt-running-head num">
        <strong>Test in corso</strong>
        <span className="faint">{Math.round(pct)}%</span>
      </div>
      <div className="bt-bar big"><span style={{ width: `${Math.max(2, pct)}%` }} /></div>
      <span className="faint">{label}</span>
      <span className="faint bt-hint">La prima volta lo storico arriva da OKX (circa 1 minuto per coppia ogni 30 giorni sul 3m e per i timeframe da 15m in su); poi resta salvato e i test durano meno di un secondo.</span>
    </div>
  )
}

/** Apre il backtest dalla barra in alto. */

