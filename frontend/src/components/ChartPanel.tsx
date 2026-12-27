import { useEffect, useMemo, useState, useSyncExternalStore } from 'react'
import { ChevronDown, FastForward, History, Layers, Minus, Pause, Play, AlignJustify, RectangleHorizontal, Ruler, Search, SkipForward, Spline, X } from 'lucide-react'
import type { DrawKind } from '../lib/drawings'
import { Chart, type Indicators } from '../chart/Chart'
import { BAR_MS, chart as store, loadChart, loadReplay, setEmaLen } from '../lib/chartData'
import { DEFAULT_PARAMS, HL_SESSION, HL_TFS, P, PARAM_SPECS, clampParam, cleanParams, setParams, withHlRules, type IndParams } from '../lib/indParams'
import { oiReading, sessionOf, sessionStats } from '../lib/orderflow'
import { NO_FAVS, select, toast, useStore } from '../lib/store'
import { link } from '../lib/ws'
import { ticket } from '../lib/ticket'
import { profileShort } from '../lib/profiles'
import { compact, ddhhmm, decimalsFor, hhmm, instKind, num, pct, px, shortInst } from '../lib/format'
import { FavStar, Popover, Seg, useNow } from './ui'
import { NewsPanel } from './NewsPanel'
import { HelpButton, HelpView } from './HelpView'
import { ReplayStart } from './ReplayStart'

const DEFAULT_IND: Indicators = {
  ema: true, vwap: true, volume: true, markers: true, cvd: true, footprint: false, fpMode: 'bidask', volFootprint: false, profile: true,
  deltaProfile: false, tpo: false, bigTrades: true, icebergs: false, divergences: true, effort: false, zones: false,
  walls: true, heatmap: true, sessionStats: true,
  liquidations: true, vwapBands: false, prevDay: true, oi: true, alphaTrend: false, emaCloud: false, hlAvg: true, ctx4h: true, pivots: false, tradeMarks: true, params: DEFAULT_PARAMS,
}

function useChart() {
  return useSyncExternalStore(store.subscribe, () => store.get().version)
}

export function ChartPanel() {
  const selected = useStore((s) => s.selected)
  const replay = useStore((s) => s.replay)
  const instruments = useStore((s) => s.instruments)
  const linkOk = useStore((s) => s.link)
  const bigKey = useStore((s) => `${s.settings?.orderflow.big_trade_auto}|${s.settings?.orderflow.big_trade_usd}`)
  const [bar, setBar] = useState('3m')
  const [ind, setInd] = useState<Indicators>(() => {
    const saved = JSON.parse(localStorage.getItem('indicators') || '{}')
    return { ...DEFAULT_IND, ...saved, params: cleanParams(withHlRules(saved.params)) }
  })
  // i calcoli degli indicatori leggono i parametri correnti; l'EMA del grafico si ricalcola se cambia la lunghezza
  setParams(ind.params)
  useEffect(() => setEmaLen(ind.params.emaLen), [ind.params.emaLen])
  const [anchorTool, setAnchorTool] = useState(false)
  // profili ancorati per coppia, in orari assoluti [inizio, fine): restano su ogni timeframe e dopo un riavvio
  const [anchMap, setAnchMap] = useState<Record<string, [number, number][]>>(() => loadAnchored())
  useEffect(() => localStorage.setItem('anchored', JSON.stringify(anchMap)), [anchMap])
  const anchInst = replay.active ? replay.inst : selected
  const anchoredRanges = (anchInst && anchMap[anchInst]) || NO_RANGES
  const setAnchoredRanges = (r: [number, number][]) => {
    if (!anchInst) return
    setAnchMap((m) => {
      const next = { ...m }
      if (r.length) next[anchInst] = r
      else delete next[anchInst]
      return next
    })
  }
  const [anMenu, setAnMenu] = useState<DOMRect | null>(null)
  const [drawTool, setDrawTool] = useState<DrawKind | null>(null)
  useEffect(() => {
    if (!anchorTool && !drawTool) return
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setAnchorTool(false)
      setDrawTool(null)
    }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [anchorTool, drawTool])
  const pickTool = (t: DrawKind) => {
    setAnchorTool(false)
    setDrawTool((x) => (x === t ? null : t))
  }
  const [menu, setMenu] = useState<DOMRect | null>(null)
  const [pick, setPick] = useState<DOMRect | null>(null)
  const [rp, setRp] = useState<DOMRect | null>(null)
  useChart()
  const d = store.get()

  useEffect(() => localStorage.setItem('indicators', JSON.stringify(ind)), [ind])
  useEffect(() => {
    if (!selected || !linkOk || replay.active || !Object.keys(instruments).length) return
    loadChart(selected, bar)
  }, [selected, bar, linkOk, replay.active, Object.keys(instruments).length > 0, bigKey])
  // replay: strumento e timeframe li tiene il programma (anche dopo aver ricaricato la pagina)
  useEffect(() => {
    if (replay.active && replay.inst && linkOk) loadReplay(replay.inst, replay.bar)
  }, [replay.active, replay.inst, replay.session, replay.bar, linkOk])
  const pickBar = (v: string) => {
    if (!replay.active) return setBar(v)
    link.call('replay_control', { action: 'bar', value: v }).then(() => setBar(v)).catch((e) => toast({ kind: 'error', title: 'Timeframe non cambiato', body: e.message }))
  }

  const set = <K extends keyof Indicators>(k: K, v: Indicators[K]) => setInd((x) => {
    const next = { ...x, [k]: v }
    // i due footprint occupano lo stesso spazio accanto alle candele: uno alla volta
    if (k === 'footprint' && v) next.volFootprint = false
    if (k === 'volFootprint' && v) next.footprint = false
    return next
  })

  return (
    <main className="col col-center" aria-label="Grafico">
      <div className="chart-toolbar">
        <button className="inst-pick" onClick={(e) => setPick(e.currentTarget.getBoundingClientRect())} disabled={replay.active} title="Cambia strumento">
          <span className="inst-name">{replay.active && replay.inst ? shortInst(replay.inst) : selected ? shortInst(selected) : 'Scegli strumento'}</span>
          <ChevronDown size={13} className="faint" />
        </button>
        {selected && !replay.active && <FavStar inst={selected} size={15} />}
        {replay.active ? <span className="tag replay">Replay · conto separato</span> : <Quote inst={selected} />}
        <span className="grow" />
        <Seg value={replay.active ? replay.bar : bar} onChange={pickBar} options={[
          { v: '3m', label: '3m' }, { v: '5m', label: '5m' }, { v: '15m', label: '15m' }, { v: '30m', label: '30m' },
          { v: '1H', label: '1h' }, { v: '4H', label: '4h' }, { v: '1D', label: '1D', title: 'Giornaliero (UTC)' }, { v: '1W', label: '1W', title: 'Settimanale (da lunedì, UTC)' },
        ]} />
        <button className={`btn ghost sm ${menu ? 'on' : ''}`} onClick={(e) => setMenu(e.currentTarget.getBoundingClientRect())} title="Indicatori e livelli di order flow">
          <Layers size={13} /> <span className="tb-label">Indicatori</span>
        </button>
        <button className={`btn ghost sm ${drawTool === 'hline' ? 'on' : ''}`} onClick={() => pickTool('hline')} disabled={!selected}
          title="Linea orizzontale: clic sul prezzo. Con l'avviso attivo ti avviso quando il prezzo la tocca">
          <Minus size={13} /> <span className="tb-label tb-tool">Linea</span>
        </button>
        <button className={`btn ghost sm ${drawTool === 'trend' ? 'on' : ''}`} onClick={() => pickTool('trend')} disabled={!selected}
          title="Trendline: clic sul primo punto e sul secondo (o trascina). Si estende verso destra">
          <Spline size={13} /> <span className="tb-label tb-tool">Trendline</span>
        </button>
        <button className={`btn ghost sm ${drawTool === 'rect' ? 'on' : ''}`} onClick={() => pickTool('rect')} disabled={!selected}
          title="Rettangolo: clic su un angolo e su quello opposto (o trascina). Colore e opacità dalla barra che compare quando lo selezioni">
          <RectangleHorizontal size={13} /> <span className="tb-label tb-tool">Rettangolo</span>
        </button>
        <button className={`btn ghost sm ${drawTool === 'fib' ? 'on' : ''}`} onClick={() => pickTool('fib')} disabled={!selected}
          title="Ritracciamento di Fibonacci: clic dove inizia il movimento e dove finisce (o trascina). Livelli e colori dalla barra che compare quando lo selezioni">
          <AlignJustify size={13} /> <span className="tb-label tb-tool">Fibonacci</span>
        </button>
        <button className={`btn ghost sm ${anchorTool || anMenu ? 'on' : ''}`} disabled={!selected}
          onClick={(e) => { setDrawTool(null); if (anchorTool) setAnchorTool(false); else setAnMenu(e.currentTarget.getBoundingClientRect()) }}
          title="Profili di volume su intervalli scelti da te: aggiungine quanti vuoi, uno per giornata">
          <Ruler size={13} /> <span className="tb-label tb-tool">Profilo ancorato</span>
        </button>
        {!replay.active && (
          <button className="btn ghost sm" onClick={(e) => setRp(e.currentTarget.getBoundingClientRect())} disabled={!selected} title="Replay delle candele storiche">
            <History size={13} /> <span className="tb-label tb-tool">Replay</span>
          </button>
        )}
      </div>

      <div className="chart-area">
        {d.loading && <div className="chart-loading"><div className="skeleton" style={{ width: 180, height: 10 }} /><span className="faint">Carico le candele di {shortInst(d.inst)}…</span></div>}
        {d.more === 'busy' && <div className="chart-more faint">Carico le candele precedenti…</div>}
        {d.error && (
          <div className="chart-loading">
            <span className="down">Grafico non caricato: {d.error}</span>
            <button className="btn" onClick={() => (replay.active && replay.inst ? loadReplay(replay.inst, replay.bar) : selected && loadChart(selected, bar))}>Riprova</button>
          </div>
        )}
        <Chart ind={ind} anchorTool={anchorTool} onAnchorDone={() => setAnchorTool(false)} drawTool={drawTool} onDrawDone={() => setDrawTool(null)}
          anchoredRanges={anchoredRanges} onAnchoredChange={setAnchoredRanges} />
        {ind.sessionStats && <SessionBox />}
        {ind.oi && <OiBox />}
        <Coverage />
        {drawTool && <div className="chart-hint">{drawTool === 'hline' ? 'Clicca sul prezzo dove mettere la linea' : drawTool === 'fib' ? 'Clicca l’inizio e la fine del movimento (o trascina) · Ctrl: senza aggancio a massimi e minimi' : drawTool === 'rect' ? 'Clicca un angolo e poi quello opposto (o trascina)' : 'Clicca il primo punto e poi il secondo (o trascina)'} · Esc per annullare</div>}
        {anchorTool && <div className="chart-hint">Trascina sul grafico per scegliere l’intervallo del nuovo profilo · Esc per annullare</div>}
        {replay.active && <ReplayBar />}
      </div>

      <NewsPanel inst={replay.active ? replay.inst : selected} />

      {menu && (
        <IndicatorsMenu anchor={menu} ind={ind} set={set} onClose={() => setMenu(null)}
          anchoredCount={anchoredRanges.length} anchoredOn={anchoredRanges.length > 0 || anchorTool}
          onAnchored={(on) => {
            if (on) {
              setAnchorTool(true)
              setMenu(null) // chiude il menu: ora si trascina sul grafico
            } else {
              setAnchoredRanges([])
              setAnchorTool(false)
            }
          }} />
      )}
      {anMenu && (
        <Popover anchor={anMenu} onClose={() => setAnMenu(null)} align="right">
          <div className="menu" role="menu">
            <div className="menu-group label">{anchoredRanges.length ? `${anchoredRanges.length} ${anchoredRanges.length === 1 ? 'profilo ancorato' : 'profili ancorati'} su ${shortInst(anchInst ?? '')}` : 'Profilo ancorato'}</div>
            <button className="menu-item" onClick={() => { setAnMenu(null); setAnchorTool(true) }}>
              <span>Aggiungi profilo ancorato</span><span className="hint">trascina sull’intervallo</span>
            </button>
            <button className="menu-item" disabled={!anchoredRanges.length} onClick={() => { setAnMenu(null); setAnchoredRanges([]) }}>
              <span className={anchoredRanges.length ? 'down' : 'faint'}>Rimuovi tutti i profili ancorati</span>
            </button>
            {anchoredRanges.length > 0 && <div className="menu-note faint">Clic su un profilo per spostarlo o rimuoverlo da solo; trascinalo per spostarlo subito.</div>}
          </div>
        </Popover>
      )}
      {pick && <InstrumentPicker anchor={pick} onClose={() => setPick(null)} />}
      {rp && <ReplayStart anchor={rp} inst={selected} onClose={() => setRp(null)} />}
    </main>
  )
}

function Quote({ inst }: { inst: string | null }) {
  const [info, setInfo] = useState<any>(null)
  useChart()
  const d = store.get()
  useEffect(() => {
    if (!inst) return
    let alive = true
    const load = () => link.call('info', { inst }).then((r) => alive && setInfo(r)).catch(() => {})
    load()
    const t = setInterval(load, 10_000)
    return () => {
      alive = false
      clearInterval(t)
    }
  }, [inst])
  if (!inst) return null
  const last = d.inst === inst ? d.ticker?.last ?? d.candles[d.candles.length - 1]?.c : info?.ticker?.last
  const open = info?.ticker?.open24h
  const ch = last && open ? last / open - 1 : null
  const tick = d.instrument?.tickSz
  return (
    <div className="quote">
      <span className={`quote-last num ${ch != null ? (ch >= 0 ? 'up' : 'down') : ''}`}>{px(last, tick)}</span>
      <span className="quote-item"><span className="label">Da 00:00 UTC</span><span className={`num ${ch != null && ch >= 0 ? 'up' : 'down'}`}>{pct(ch)}</span></span>
      <span className="quote-item"><span className="label">Vol. 24h</span><span className="num">{compact(info?.vol24h)}</span></span>
      <span className="quote-item" title={info?.funding?.next ? `Prossimo regolamento alle ${hhmm(info.funding.next)}` : ''}>
        <span className="label">Funding</span><span className="num">{info?.funding ? pct(info.funding.rate, 4) : '–'}</span>
      </span>
      <span className="quote-item"><span className="label">Open interest</span><span className="num">{compact(info?.oi?.oi)}</span></span>
    </div>
  )
}

function SessionBox() {
  useChart()
  const d = store.get()
  const st = useMemo(() => {
    const last = d.candles[d.candles.length - 1]
    return last && d.barMs <= 3_600_000 && d.barMs <= P().ibMin * 60_000 ? sessionStats(d.candles, sessionOf(last.ts), d.barMs) : null
  }, [d.version - (d.version % 8), d.structVersion])
  if (!st) return null
  const tick = d.instrument?.tickSz
  return (
    <div className="session-box num" aria-label="Statistiche di sessione">
      <div><span className="label">IB {st.ibDone ? '' : '(in corso)'}</span> {px(st.ibLow, tick)} – {px(st.ibHigh, tick)}</div>
      <div><span className="label">Range</span> {px(st.low, tick)} – {px(st.high, tick)}</div>
      <div><span className="label">Chiusure su</span> {num(st.upPct * 100, 0)}%</div>
      <div><span className="label">Estensione</span> <span className="up">↑{num(st.extUp, 1)}×</span> <span className="down">↓{num(st.extDown, 1)}×</span></div>
    </div>
  )
}

/** Lettura dell'open interest nell'ultima ora, rispetto al prezzo. */
function OiBox() {
  useChart()
  const d = store.get()
  if (d.oi.length < 3 || !d.candles.length) return null
  const now = d.oi[d.oi.length - 1]
  const back = d.oi.find((o) => o[0] >= now[0] - 3_600_000) ?? d.oi[0]
  // contratti aperti in quantità (moneta), non in dollari: in dollari l'OI salirebbe anche solo perché sale il prezzo
  const oiCh = back[1] ? now[1] / back[1] - 1 : 0
  // prezzo negli stessi istanti, dal rapporto dollari / quantità dell'OI: vale su ogni timeframe del grafico
  const prCh = back[1] && now[1] && back[2] ? (now[2] / now[1]) / (back[2] / back[1]) - 1 : 0
  const r = oiReading(prCh, oiCh)
  return (
    <div className={`oi-box ${r.tone}`} title="Open interest = contratti aperti in totale. Fonte: OKX, punti ogni 5 minuti">
      <span className="label">Open interest 1h</span>
      <span className="num"><b className={oiCh >= 0 ? 'up' : 'down'}>{pct(oiCh, 2)}</b> · prezzo <b className={prCh >= 0 ? 'up' : 'down'}>{pct(prCh, 2)}</b></span>
      <span className="oi-read">{r.text}</span>
    </div>
  )
}

function Coverage() {
  useChart()
  const d = store.get()
  if (d.loading) return null
  const from = d.coverage.from
  if (d.mode === 'replay') {
    const off = !from || d.simNow < from
    return (
      <div className="coverage" title="Trade, footprint, delta e liquidazioni passati esistono solo per i periodi in cui lo scanner era acceso e registrava. Candele, EMA, VWAP, volume profile, segnali e contesto 4h ci sono sempre.">
        <span className={`rec-dot ${off ? '' : 'on'}`} />
        {off ? `Order flow non registrato in questo periodo${from ? `: c’è dal ${ddhhmm(from)}` : ''}` : `Order flow registrato dal ${ddhhmm(from)}`}
      </div>
    )
  }
  return (
    <div className="coverage" title="Footprint, delta e big trades esistono solo per i periodi registrati: il programma registra sempre la coppia aperta, i preferiti e le coppie in posizione, finché è acceso. La heatmap solo la coppia aperta.">
      <span className={`rec-dot ${from ? 'on' : ''}`} />
      {from ? `Order flow registrato da ${ddhhmm(from)} · ${compact(d.coverage.trades)} trade` : 'Registrazione order flow avviata ora'}
      {d.ofSource && <span className="faint" title="Gli X-Perp hanno pochi scambi e OKX non ne dà le liquidazioni: trade, big trades, footprint, delta, liquidazioni e open interest vengono dal perpetual USDT della stessa moneta, con i prezzi riportati in scala. Candele, volume, book, DOM e heatmap restano dello strumento."> · dati da {shortInst(d.ofSource)}</span>}
    </div>
  )
}

const NO_RANGES: [number, number][] = []

/** Profili ancorati salvati: prima ce n'era uno per coppia ([inizio, fine]), ora una lista. */
function loadAnchored(): Record<string, [number, number][]> {
  let raw: Record<string, any> = {}
  try {
    raw = JSON.parse(localStorage.getItem('anchored') || '{}')
  } catch {
    return {}
  }
  const out: Record<string, [number, number][]> = {}
  for (const [k, v] of Object.entries(raw)) {
    if (!Array.isArray(v) || !v.length) continue
    const list = typeof v[0] === 'number' ? [v] : v
    const ok = list.filter((r: any) => Array.isArray(r) && typeof r[0] === 'number' && typeof r[1] === 'number' && r[1] > r[0])
    if (ok.length) out[k] = ok as [number, number][]
  }
  return out
}

// cambiare il valore di una banda del VWAP spenta la accende: altrimenti la modifica non si vede
const BAND_ON: Record<string, string> = { bandK2: 'vbOuter', bandK3: 'vbThird' }
const bandOn = (key: string, changed: boolean): Partial<IndParams> => (changed && BAND_ON[key] ? { [BAND_ON[key]]: 1 } : {})

function IndicatorsMenu({ anchor, ind, set, onClose, anchoredOn, anchoredCount, onAnchored }: { anchor: DOMRect; ind: Indicators; set: <K extends keyof Indicators>(k: K, v: Indicators[K]) => void; onClose: () => void; anchoredOn: boolean; anchoredCount: number; onAnchored: (on: boolean) => void }) {
  const [help, setHelp] = useState<string | null>(null)
  const [edit, setEdit] = useState<string | null>(null)
  const C = ({ k, label, hint }: { k: keyof Indicators; label: string; hint?: string }) => (
    <div className="ind-row">
      <label className="check"><input type="checkbox" checked={!!ind[k]} onChange={(e) => set(k, e.target.checked as any)} />{label}</label>
      {hint && <span className="faint ind-hint">{hint}</span>}
      {PARAM_SPECS[k] ? <button className="ind-edit" onClick={() => setEdit(k)} title={`Modifica i parametri: ${label}`}>Modifica</button> : <span />}
      <HelpButton onClick={() => setHelp(k)} label={label} />
    </div>
  )
  const pp = ind.params
  const nb = (v: number) => String(v).replace('.', ',')
  return (
    <Popover anchor={anchor} onClose={onClose} align="right" width={help ? 460 : 360}>
      {edit ? (
        <ParamEditor id={edit} params={pp} onChange={(p) => set('params', p)} onBack={() => setEdit(null)}
          ind={ind} onToggle={(k, v) => set(k as keyof Indicators, v as any)} />
      ) : help ? (
        <HelpView id={help} on={help in ind ? !!ind[help as keyof Indicators] : null}
          onToggle={(v) => set(help as keyof Indicators, v as any)} onBack={() => setHelp(null)} />
      ) : (
        <div className="ind-menu">
          <div className="ind-group">
            <div className="label">Prezzo</div>
            <C k="ema" label={`EMA ${pp.emaLen}`} />
            <div className="ind-row">
              <label className="check"><input type="checkbox" checked={ind.vwap} onChange={(e) => set('vwap', e.target.checked)} />VWAP e bande</label>
              <button className={`ind-chip ${ind.vwapBands ? 'on' : ''}`} onClick={() => set('vwapBands', !ind.vwapBands)} aria-pressed={ind.vwapBands}
                title={ind.vwapBands ? 'Bande accese: clic per spegnerle' : 'Bande spente: clic per accenderle'}>
                bande ±{nb(pp.bandK1)}σ{pp.vbOuter ? ` ±${nb(pp.bandK2)}σ` : ''}{pp.vbThird ? ` ±${nb(pp.bandK3)}σ` : ''}
              </button>
              <button className="ind-edit" onClick={() => setEdit('vwap')} title="Modifica i parametri: VWAP e bande">Modifica</button>
              <HelpButton onClick={() => setHelp('vwap')} label="VWAP e bande" />
            </div>
            <C k="volume" label="Volume" />
            <C k="markers" label="Segnali, ingressi e uscite" />
            <C k="tradeMarks" label="Trade eseguiti" hint="Entry · Exit · P&L" />
            <C k="emaCloud" label="EMA cloud" hint={`${pp.ecFast1}/${pp.ecFast2} · ${pp.ecSlow1}/${pp.ecSlow2}`} />
            <C k="hlAvg" label="Canale medio" hint={pp.hlTf === HL_SESSION ? 'sessione' : `${pp.hlLen} candele${pp.hlTf ? ` · ${HL_TFS.find((x) => x.v === pp.hlTf)?.label ?? ''}` : ''}`} />
            <C k="alphaTrend" label="AlphaTrend" hint={`${nb(pp.atMult)} · ${pp.atPeriod}`} />
            <C k="pivots" label="Pivot swing" hint={`${pp.pvLeft} · ${pp.pvRight}`} />
            <C k="ctx4h" label="Contesto 4h" hint="EMA200 · AlphaTrend" />
          </div>
          <div className="ind-group">
            <div className="label">Order flow</div>
            <C k="footprint" label="Footprint" hint="ingrandisci" />
            {ind.footprint && (
              <div style={{ padding: '2px 0 6px 21px' }}>
                <Seg value={ind.fpMode} onChange={(v) => set('fpMode', v)} options={[
                  { v: 'bidask', label: 'Bid/Ask' }, { v: 'volume', label: 'Volume' }, { v: 'delta', label: 'Delta' },
                ]} />
              </div>
            )}
            <C k="volFootprint" label="Volume footprint" hint="istogramma" />
            <C k="cvd" label="Delta e CVD" />
            <C k="divergences" label="Divergenze di delta" hint={`${pp.divK} candele`} />
            <C k="bigTrades" label="Big trades" />
            <C k="icebergs" label="Iceberg" hint={`stima · ${nb(pp.iceMult)}×`} />
            <C k="effort" label="Sforzo sul volume" hint={`stima · ${nb(pp.effortVol)}×`} />
            <C k="liquidations" label="Liquidazioni" hint="dati OKX" />
            <C k="oi" label="Open interest" hint="pannello" />
          </div>
          <div className="ind-group">
            <div className="label">Profili e sessione</div>
            <C k="profile" label="Volume profile" hint={`POC · VA ${pp.vaPct}%`} />
            <C k="deltaProfile" label="Delta profile" />
            <C k="tpo" label="TPO" hint={`${pp.tpoMin} min`} />
            <C k="sessionStats" label="Statistiche di sessione" hint={`IB ${pp.ibMin} min`} />
            <C k="prevDay" label="Livelli di ieri" hint="max, min, POC" />
            <div className="ind-row">
              <label className="check"><input type="checkbox" checked={anchoredOn} onChange={(e) => onAnchored(e.target.checked)} />Profilo ancorato</label>
              <span className="faint ind-hint">{anchoredOn ? (anchoredCount > 1 ? `${anchoredCount} · togli per rimuoverli` : 'togli per rimuoverlo') : 'spunta e trascina'}{pp.lvnPct > 0 ? ` · LVN ${pp.lvnPct}%` : ''}{pp.hvnPct > 0 ? ` · HVN` : ''}</span>
              <button className="ind-edit" onClick={() => setEdit('anchored')} title="Modifica i parametri: Profilo ancorato">Modifica</button>
              <HelpButton onClick={() => setHelp('anchored')} label="Profilo ancorato" />
            </div>
          </div>
          <div className="ind-group">
            <div className="label">Liquidità</div>
            <C k="heatmap" label="Heatmap della liquidità" />
            <C k="walls" label="Muri di liquidità" hint={`${nb(pp.wallsK)}× · ${pp.wallsSec} s`} />
            <C k="zones" label="Zone di liquidità" hint={`stima · ${pp.zonesMin} min`} />
          </div>
        </div>
      )}
    </Popover>
  )
}

/** Parametri di un indicatore: campi numerici con limiti, ripristino dei predefiniti. */
function ParamEditor({ id, params, onChange, onBack, ind, onToggle }: { id: string; params: IndParams; onChange: (p: IndParams) => void; onBack: () => void; ind?: Indicators; onToggle?: (k: string, v: boolean) => void }) {
  const spec = PARAM_SPECS[id]
  // gruppi della finestra (es. VWAP e bande): titolo e casella per accendere l'indicatore
  const head = (f: (typeof spec.fields)[number]) => f.section && (
    <div key={`sec-${f.key}`} className="ind-param-sec">
      {f.section.toggle && ind && onToggle ? (
        <label className="check"><input type="checkbox" checked={!!ind[f.section.toggle as keyof Indicators]} onChange={(e) => onToggle(f.section!.toggle!, e.target.checked)} /><span className="strong">{f.section.title}</span></label>
      ) : <span className="label">{f.section.title}</span>}
    </div>
  )
  const isDefault = spec.fields.every((f) => params[f.key] === DEFAULT_PARAMS[f.key])
  return (
    <div className="ind-param">
      <div className="ind-param-head">
        <button className="btn ghost sm" onClick={onBack}>‹ Indicatori</button>
        <span className="strong">{spec.title}</span>
      </div>
      {spec.fields.filter((f) => !f.when || f.when(params)).flatMap((f) => [head(f), f.bool ? (
        <label key={f.key} className="check"><input type="checkbox" checked={!!params[f.key]} onChange={(e) => onChange({ ...params, [f.key]: e.target.checked ? 1 : 0 })} />{f.hint ? <span>{f.label}<span className="faint ind-param-hint">{f.hint}</span></span> : f.label}</label>
      ) : f.options && f.select ? (
        <label key={f.key} className="ind-param-row">
          <span><span>{f.label}</span>{f.hint && <span className="faint">{f.hint}</span>}</span>
          <select className="select" value={Number(params[f.key])} onChange={(e) => onChange({ ...params, [f.key]: Number(e.target.value) })}>
            {f.options.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
          </select>
        </label>
      ) : f.options ? (
        <div key={f.key} className="ind-param-opts">
          <span>{f.label}</span>
          <div className="seg full">
            {f.options.map((o) => <button key={o.v} className={params[f.key] === o.v ? 'on' : ''} onClick={() => onChange({ ...params, [f.key]: o.v })}>{o.label}</button>)}
          </div>
        </div>
      ) : f.color ? (
        <label key={f.key} className="ind-param-row">
          <span><span>{f.label}</span><span className="faint">{String(params[f.key]).toUpperCase()}</span></span>
          <input type="color" className="ind-color" value={String(params[f.key])} onChange={(e) => onChange({ ...params, [f.key]: e.target.value })} />
        </label>
      ) : (
        <ParamInput key={f.key} label={f.label} hint={f.hint} suffix={f.suffix} value={Number(params[f.key])}
          onCommit={(v) => Number.isFinite(v) && onChange({ ...params, [f.key]: clampParam(f, v), ...bandOn(f.key, clampParam(f, v) !== params[f.key]) })} range={`${String(f.min).replace('.', ',')}–${String(f.max).replace('.', ',')}`} />
      )])}
      {spec.note && <p className="faint ind-param-note">{spec.note}</p>}
      <div className="ind-param-foot">
        <span className="faint">{spec.fields.filter((f) => !f.bool && !f.color && !f.options).length > 4 ? 'Ripristina torna ai valori iniziali' : 'Predefiniti: '}{spec.fields.filter((f) => !f.bool && !f.color && !f.options).length > 4 ? '' : spec.fields.filter((f) => !f.bool && !f.color && !f.options).map((f) => `${String(DEFAULT_PARAMS[f.key]).replace('.', ',')}${f.suffix ? ` ${f.suffix}` : ''}`).join(' · ')}</span>
        <button className="btn sm ghost" disabled={isDefault}
          onClick={() => onChange({ ...params, ...Object.fromEntries(spec.fields.map((f) => [f.key, DEFAULT_PARAMS[f.key]])) })}>Ripristina</button>
      </div>
    </div>
  )
}

function ParamInput({ label, hint, suffix, value, range, onCommit }: { label: string; hint?: string; suffix?: string; value: number; range: string; onCommit: (v: number) => void }) {
  const [v, setV] = useState(String(value).replace('.', ','))
  useEffect(() => setV(String(value).replace('.', ',')), [value])
  const commit = () => {
    const n = Number(v.replace(',', '.'))
    if (isFinite(n) && v.trim() !== '') onCommit(n)
    else setV(String(value).replace('.', ','))
  }
  return (
    <label className="ind-param-row">
      <span><span>{label}</span><span className="faint">{hint ? `${hint} · ` : ''}{range}</span></span>
      <div className="input-wrap">
        <input className="input num" inputMode="decimal" value={v} onChange={(e) => setV(e.target.value)} onBlur={commit}
          onKeyDown={(e) => e.key === 'Enter' && (e.currentTarget as HTMLInputElement).blur()} autoFocus={false} />
        {suffix && <span className="suffix">{suffix}</span>}
      </div>
    </label>
  )
}

function InstrumentPicker({ anchor, onClose }: { anchor: DOMRect; onClose: () => void }) {
  const instruments = useStore((s) => s.instruments)
  const favs = useStore((s) => s.settings?.favorites ?? NO_FAVS)
  const real = useStore((s) => s.trading === 'okx_real')
  const allowedList = useStore((s) => s.okxStatus?.tradable ?? null)
  const allowed = useMemo(() => (real && allowedList ? new Set(allowedList) : null), [real, allowedList])
  const [q, setQ] = useState('')
  const [i, setI] = useState(0)
  const list = useMemo(() => {
    const qq = q.trim().toUpperCase()
    // solo l'universo dello scanner (sul conto reale: gli strumenti tradabili); i preferiti restano sempre
    let all = [...favs.filter((f) => instruments[f] && instruments[f].scan !== false), ...Object.keys(instruments).filter((x) => !favs.includes(x) && instruments[x].scan !== false)]
    // sul conto reale prima gli strumenti che il conto può tradare
    if (allowed) all = [...all.filter((x) => allowed.has(x)), ...all.filter((x) => !allowed.has(x))]
    const name = (x: string) => shortInst(x).toUpperCase()
    const hits = qq ? all.filter((x) => x.includes(qq) || name(x).includes(qq)).sort((a, b) => (name(a).startsWith(qq) ? -1 : 0) - (name(b).startsWith(qq) ? -1 : 0)) : all
    return hits.slice(0, 80)
  }, [q, instruments, favs, allowed])
  const choose = (inst: string) => {
    select(inst)
    onClose()
  }
  return (
    <Popover anchor={anchor} onClose={onClose} width={280}>
      <div className="picker">
        <div className="sig-search" style={{ borderBottom: '1px solid var(--seam)' }}>
          <Search size={13} className="faint" />
          <input autoFocus className="sig-search-input" placeholder={`Cerca tra ${Object.values(instruments).filter((x) => x.scan !== false).length} strumenti`} value={q}
            onChange={(e) => { setQ(e.target.value); setI(0) }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') setI((x) => Math.min(list.length - 1, x + 1))
              if (e.key === 'ArrowUp') setI((x) => Math.max(0, x - 1))
              if (e.key === 'Enter' && list[i]) choose(list[i])
            }} />
        </div>
        <div className="scroll" style={{ maxHeight: 320 }}>
          {list.map((x, k) => {
            const nm = shortInst(x)
            const cut = nm.indexOf('-')
            const off = allowed != null && !allowed.has(x)
            return (
              <button key={x} className={`menu-item ${k === i ? 'hl' : ''} ${off ? 'off' : ''}`} onClick={() => choose(x)} onMouseEnter={() => setI(k)}
                title={off ? 'Non tradabile con il tuo conto OKX: solo grafico' : x}>
                <FavStar inst={x} size={12} />
                <span className="strong">{nm.slice(0, cut)}</span><span className="faint">{nm.slice(cut)}</span>
                <span className="hint">{off ? 'non sul conto · ' : ''}{instKind(x)} · {instruments[x].lever}x</span>
              </button>
            )
          })}
          {!list.length && <div className="empty">Nessuno strumento corrisponde a “{q}”.</div>}
        </div>
      </div>
    </Popover>
  )
}

const fixTick = (v: number, tick?: number) => (tick ? v.toFixed(decimalsFor(tick)) : String(v))

function ReplayBar() {
  const r = useStore((s) => s.replay)
  const instrument = useStore((s) => (r.inst ? s.instruments[r.inst] : null))
  useNow(250)
  const d = store.get()
  const at = Math.max(r.cursor_ts ?? 0, d.mode === 'replay' ? d.simNow : 0)
  const left = r.end_ts ? Math.max(0, Math.floor((r.end_ts - at) / BAR_MS[r.bar])) : 0
  const sig = r.signal
  const tick = instrument?.tickSz
  // porta stop e target del segnale nel ticket: poi basta premere Compra o Vendi
  const signalToTicket = () => {
    if (!sig) return
    ticket.set({ sl: sig.stop ? fixTick(sig.stop, tick) : '', tp: sig.target ? fixTick(sig.target, tick) : '' })
    toast({ kind: 'info', title: `Livelli del segnale nel ticket`, body: `${sig.side === 'long' ? 'Compra · Long' : 'Vendi · Short'}${sig.target ? '' : ': lo stop è mobile, il target non c’è'}` }, 4000)
  }
  const ctl = (action: string, value?: number) => link.call('replay_control', { action, value }).catch((e) => toast({ kind: 'error', title: 'Replay', body: e.message }))
  const stop = async () => {
    await link.call('replay_stop')
  }
  return (
    <div className="replay-dock">
    {(sig || r.error) && (
      <div className={`replay-sig num ${r.error ? 'err' : sig!.side}`}>
        {r.error ? <span className="down">{r.error}</span> : <>
          <span className={`strong ${sig!.side === 'long' ? 'up' : 'down'}`}>{sig!.side === 'long' ? 'LONG' : 'SHORT'}</span>
          <span>{profileShort(sig!.profile) ?? 'segnale'} a {px(sig!.price, tick)}</span>
          <span className="faint">{ddhhmm(sig!.ts + BAR_MS[sig!.bar])}</span>
          {sig!.stop ? <span>SL {px(sig!.stop, tick)}</span> : null}
          {sig!.target ? <span>TP {px(sig!.target, tick)}</span> : null}
          <span className="grow" />
          {sig!.stop ? <button className="btn ghost sm" onClick={signalToTicket} title="Scrive stop e target del segnale nel ticket">Usa nel ticket</button> : null}
        </>}
      </div>
    )}
    <div className="replay-bar" role="toolbar" aria-label="Comandi replay">
      {r.playing ? (
        <button className="btn icon" onClick={() => ctl('pause')} title="Pausa"><Pause size={14} /></button>
      ) : (
        <button className="btn icon primary" onClick={() => ctl('play')} title="Riproduci" disabled={!left}><Play size={14} /></button>
      )}
      <button className="btn icon" onClick={() => ctl('step')} title="Avanza fino alla chiusura della candela" disabled={!left}><SkipForward size={14} /></button>
      <FastForward size={13} className="faint" />
      <Seg value={String(r.speed)} onChange={(v) => ctl('speed', Number(v))} options={[{ v: '1', label: '1x' }, { v: '2', label: '2x' }, { v: '5', label: '5x' }, { v: '10', label: '10x' }]} />
      <span className="num replay-time">{at ? ddhhmm(at) : '–'}</span>
      <label className="check replay-auto" title="Si ferma da solo quando un profilo acceso dà un segnale su questo timeframe">
        <input type="checkbox" checked={r.pause_on_signal} onChange={(e) => link.call('replay_control', { action: 'pause_on_signal', value: e.target.checked }).catch(() => {})} />Pausa sui segnali
      </label>
      <span className="grow" />
      <span className="faint num replay-left">{left.toLocaleString('it-IT')} candele fino a oggi</span>
      <button className="btn sm" onClick={stop} title="Esce dal replay: una posizione aperta si chiude all’ultimo prezzo"><X size={13} /> Esci</button>
    </div>
    </div>
  )
}
