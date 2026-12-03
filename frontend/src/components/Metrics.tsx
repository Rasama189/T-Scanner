import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link2, RefreshCw, ShieldCheck, X } from 'lucide-react'
import { link } from '../lib/ws'
import { setState, useStore } from '../lib/store'
import { duration, num, shortInst, signed } from '../lib/format'
import { profileName } from '../lib/profiles'
import { Seg } from './ui'
import './metrics.css'

type Acc = 'live' | 'replay'
type Pt = [number, number]

const pctu = (v: number | null | undefined, d = 1) => (v == null || !isFinite(v) ? '–' : `${num(v * 100, d)}%`)
const pctv = (v: number | null | undefined, d = 2) => (v == null || !isFinite(v) ? '–' : `${signed(v, d)}%`)
const usd = (v: number | null | undefined, d = 2) => (v == null || !isFinite(v) ? '–' : signed(v, d))
const ratio = (v: number | null | undefined, d = 2) => (v == null || !isFinite(v) ? '–' : num(v, d))
const dur = (ms: number | null | undefined) => (ms == null ? '–' : duration(ms))
const dateFmt = new Intl.DateTimeFormat('it-IT', { day: '2-digit', month: 'short', timeZone: 'UTC' })
const dtFmt = new Intl.DateTimeFormat('it-IT', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
const monthFmt = (k: string) => {
  const [y, m] = k.split('-').map(Number)
  return new Intl.DateTimeFormat('it-IT', { month: 'short', year: '2-digit', timeZone: 'UTC' }).format(Date.UTC(y, m - 1, 1))
}

/** Metriche del conto: storico del saldo, rendimento, rischio e scomposizione delle operazioni. */
export function Metrics() {
  const open = useStore((s) => s.metricsOpen)
  const ver = useStore((s) => s.journalVersion)
  const [account, setAccount] = useState<Acc>('live')
  const [m, setM] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [linkOpen, setLinkOpen] = useState(false)
  const close = () => setState({ metricsOpen: false })

  const load = () => {
    setBusy(true)
    link.call('account_metrics', { account }).then((r) => { setM(r); setErr(null) }).catch((e) => setErr(e.message)).finally(() => setBusy(false))
  }
  useEffect(() => { if (open) load() }, [open, account, ver])
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && (linkOpen ? setLinkOpen(false) : close())
    if (open) window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open, linkOpen])
  if (!open) return null

  return (
    <>
      <div className="scrim" onClick={close} />
      <section className="bt mx" role="dialog" aria-label="Metriche del conto">
        <div className="section-head bt-head">
          <div>
            <span className="strong" style={{ fontSize: 13 }}>Metriche conto</span>
            <span className="faint bt-sub">Operazioni chiuse dall’ultimo azzeramento · importi in USDT, al netto di commissioni e funding</span>
          </div>
          <span className="grow" />
          <Seg size="sm" value={account} onChange={setAccount} options={[{ v: 'live', label: 'Paper' }, { v: 'replay', label: 'Replay' }]} />
          <button className="btn ghost icon" onClick={load} title="Aggiorna" disabled={busy}><RefreshCw size={14} className={busy ? 'spin' : ''} /></button>
          <button className="btn sm mx-link" onClick={() => setLinkOpen(true)} title="Collega il tuo conto OKX reale">
            <Link2 size={13} /> Collega account
          </button>
          <button className="btn ghost icon" onClick={close} title="Chiudi"><X size={15} /></button>
        </div>
        <div className="mx-body scroll">
          {err && <p className="bt-err" role="alert">{err}</p>}
          {!m ? <div className="empty">Calcolo delle metriche…</div> : <Body m={m} />}
        </div>
        {linkOpen && <LinkDialog onClose={() => setLinkOpen(false)} />}
      </section>
    </>
  )
}

function Body({ m }: { m: any }) {
  const curve: Pt[] = useMemo(() => {
    const all: Pt[] = [...m.balance_curve, ...m.equity_curve].sort((a: Pt, b: Pt) => a[0] - b[0])
    return all
  }, [m])
  const small = m.count < 30
  return (
    <div className="mx-grid">
      <div className="mx-hero">
        <div>
          <span className="label">Equity</span>
          <div className="mx-big num">{num(m.equity, 2)} <span className="faint">USDT</span></div>
          <span className="faint num">saldo {num(m.balance, 2)} · non realizzato {usd(m.upnl)} · {m.open_positions} posizioni aperte</span>
        </div>
        <div>
          <span className="label">Rendimento</span>
          <div className={`mx-big num ${m.total_return >= 0 ? 'up' : 'down'}`}>{pctv(m.total_return)}</div>
          <span className="faint num">da {num(m.initial, 0)} USDT iniziali{m.reset_ts ? ` · azzerato il ${dtFmt.format(m.reset_ts)}` : ''}</span>
        </div>
        <div>
          <span className="label">P&amp;L realizzato</span>
          <div className={`mx-big num ${m.net >= 0 ? 'up' : 'down'}`}>{usd(m.net)}</div>
          <span className="faint num">commissioni {num(m.fees, 2)} · funding {usd(-m.funding)}</span>
        </div>
      </div>

      {small && (
        <p className="mx-note">
          {m.count === 0 ? 'Nessuna operazione chiusa ancora: le metriche si riempiono man mano che chiudi trade sul conto paper.'
            : `Campione piccolo (${m.count} operazioni): win rate, profit factor e rapporti sono ancora molto incerti. Servono almeno 30–50 operazioni per giudicare.`}
        </p>
      )}

      <Block title="Rendimento e qualità dei trade">
        <div className="stats num mx-stats">
          <Stat label="Operazioni" v={String(m.count)} sub={m.trades_per_day != null ? `${num(m.trades_per_day, 1)} al giorno` : undefined} />
          <Stat label="Win rate" v={pctu(m.win_rate)} sub={m.win_rate_ci ? `IC95 ${pctu(m.win_rate_ci[0], 0)}–${pctu(m.win_rate_ci[1], 0)}` : undefined} />
          <Stat label="Profit factor" v={ratio(m.profit_factor)} cls={m.profit_factor == null ? '' : m.profit_factor >= 1 ? 'up' : 'down'} sub={`vinto ${num(m.gross_win, 0)} / perso ${num(m.gross_loss, 0)}`} />
          <Stat label="Attesa per trade" v={usd(m.expectancy)} cls={(m.expectancy ?? 0) >= 0 ? 'up' : 'down'} sub="media netta per operazione" />
          <Stat label="Media vinte / perse" v={`${usd(m.avg_win)} / ${usd(m.avg_loss)}`} sub={`payoff ${ratio(m.payoff)}`} />
          <Stat label="Migliore / peggiore" v={`${usd(m.best)} / ${usd(m.worst)}`} />
          <Stat label="Durata media" v={dur(m.avg_hold_ms)} sub={`vinte ${dur(m.avg_hold_win_ms)} · perse ${dur(m.avg_hold_loss_ms)}`} />
          <Stat label="Serie" v={`${m.max_win_streak} V / ${m.max_loss_streak} P`} sub={m.current_streak ? `in corso: ${Math.abs(m.current_streak)} ${m.current_streak > 0 ? 'vinte' : 'perse'} di fila` : 'più lunghe di fila'} />
        </div>
      </Block>

      <Block title="Rischio">
        <div className="stats num mx-stats">
          <Stat label="Drawdown max" v={pctv(-m.max_drawdown)} cls={m.max_drawdown > 10 ? 'down' : ''} sub={`${num(m.max_drawdown_abs, 2)} USDT dal picco`} />
          <Stat label="Drawdown attuale" v={pctv(-m.current_drawdown)} sub={m.current_drawdown > 0 ? 'sotto il massimo' : 'sul massimo'} />
          <Stat label="Tempo sott’acqua" v={dur(m.longest_underwater_ms)} sub="periodo più lungo sotto il picco" />
          <Stat label="Recovery factor" v={ratio(m.recovery_factor)} sub="netto / drawdown max" />
          <Stat label="Sharpe" v={ratio(m.sharpe)} sub="giornaliero, annualizzato" />
          <Stat label="Sortino" v={ratio(m.sortino)} sub="solo la volatilità al ribasso" />
          <Stat label="Calmar" v={ratio(m.calmar)} sub={m.calmar == null ? 'dopo 30 giorni' : 'rendimento annuo / drawdown'} />
          <Stat label="Giorni in utile" v={m.days_traded ? `${m.days_positive} di ${m.days_traded}` : '–'} sub={m.best_day ? `migliore ${usd(m.best_day.pnl)} · peggiore ${usd(m.worst_day.pnl)}` : undefined} />
        </div>
      </Block>

      <Block title="Storico dell’equity" wide>
        <LineChart pts={curve} base={m.initial} fmt={(v) => `${num(v, 2)} USDT`} />
        <span className="label">Drawdown dal picco</span>
        <LineChart pts={m.drawdown} base={0} fmt={(v) => `${num(v, 2)}%`} area="down" h={90} />
      </Block>

      <Block title="P&amp;L giornaliero (UTC)" wide>
        <Bars data={m.daily.map((d: any) => ({ k: dateFmt.format(d.ts), v: d.pnl, tip: `${dateFmt.format(d.ts)} · ${usd(d.pnl)} USDT (${pctv(d.ret)})` }))} empty="Nessun giorno con operazioni chiuse." />
      </Block>

      <Block title="Per profilo di segnale">
        <GroupTable rows={m.by_profile} name={(k) => (k === 'manuale' ? 'Senza segnale' : profileName(k))} />
      </Block>
      <Block title="Per motivo di uscita">
        <GroupTable rows={m.by_reason} name={(k) => k} />
      </Block>
      <Block title="Per strumento">
        <GroupTable rows={m.by_inst} name={shortInst} />
      </Block>
      <Block title="Long / short">
        <GroupTable rows={[m.long, m.short].filter(Boolean)} name={(k) => (k === 'long' ? 'Long' : 'Short')} />
        <span className="label" style={{ marginTop: 10 }}>Mesi</span>
        <table className="bt-table num">
          <tbody>
            {m.monthly.map((x: any) => <tr key={x.month}><td>{monthFmt(x.month)}</td><td className={x.pnl >= 0 ? 'up' : 'down'}>{usd(x.pnl)}</td></tr>)}
            {!m.monthly.length && <tr><td className="faint">Nessun mese ancora</td><td /></tr>}
          </tbody>
        </table>
      </Block>

      <Block title="Per ora di apertura (UTC)">
        <Bars data={m.by_hour.map((d: any) => ({ k: d.hour % 3 === 0 ? String(d.hour) : '', v: d.net, tip: `${String(d.hour).padStart(2, '0')}:00 UTC · ${d.count} trade · ${usd(d.net)} USDT` }))} h={90} />
      </Block>
      <Block title="Per giorno della settimana">
        <Bars data={m.by_weekday.map((d: any) => ({ k: d.day, v: d.net, tip: `${d.day} · ${d.count} trade · ${usd(d.net)} USDT` }))} h={90} />
      </Block>
      <Block title="Distribuzione dei risultati" wide>
        <Hist bins={m.hist} />
      </Block>
    </div>
  )
}

function Block({ title, children, wide }: { title: string; children: ReactNode; wide?: boolean }) {
  return (
    <div className={`mx-block ${wide ? 'wide' : ''}`}>
      <span className="label">{title}</span>
      {children}
    </div>
  )
}

function Stat({ label, v, cls, sub }: { label: string; v: string; cls?: string; sub?: string }) {
  return (
    <div className="stat">
      <span className="label">{label}</span>
      <span className={`stat-v ${cls ?? ''}`}>{v}</span>
      {sub && <span className="faint bt-was">{sub}</span>}
    </div>
  )
}

function GroupTable({ rows, name }: { rows: any[]; name: (k: string) => string }) {
  if (!rows.length) return <div className="empty sm">Nessuna operazione.</div>
  return (
    <table className="bt-table num mx-table">
      <thead><tr><th /><th>Trade</th><th>Win</th><th>PF</th><th>Netto</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <td className="strong">{name(r.key)}</td><td>{r.count}</td><td>{pctu(r.win_rate, 0)}</td><td>{ratio(r.profit_factor)}</td>
            <td className={r.net >= 0 ? 'up' : 'down'}>{usd(r.net)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** Linea con mirino e valore al passaggio del mouse. Una sola serie: il titolo del riquadro la nomina. */
function LineChart({ pts, base, fmt, area, h = 170 }: { pts: Pt[]; base: number; fmt: (v: number) => string; area?: 'down'; h?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(600)
  const [hover, setHover] = useState<number | null>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(() => setW(el.clientWidth))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  if (pts.length < 2) return <div className="empty sm">Lo storico si riempie con le operazioni chiuse e con un’istantanea ogni 5 minuti.</div>
  const t0 = pts[0][0], t1 = pts[pts.length - 1][0] || t0 + 1
  const vals = pts.map((p) => p[1])
  const lo = Math.min(base, ...vals), hi = Math.max(base, ...vals)
  const pad = (hi - lo || Math.abs(base) * 0.01 || 1) * 0.08
  const x = (t: number) => 44 + ((t - t0) / Math.max(1, t1 - t0)) * (w - 52)
  const y = (v: number) => 8 + (1 - (v - lo + pad) / (hi - lo + pad * 2)) * (h - 24)
  // a gradini: il valore resta quello dell'ultimo punto finché non ne arriva uno nuovo (nessuna interpolazione inventata)
  const d = pts.map((p, i) => (i ? `H${x(p[0]).toFixed(1)}V${y(p[1]).toFixed(1)}` : `M${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`)).join('')
  const last = vals[vals.length - 1]
  const stroke = area === 'down' ? 'var(--short)' : last >= base ? 'var(--long)' : 'var(--short)'
  const ticks = [hi, (hi + lo) / 2, lo]
  const onMove = (e: React.PointerEvent) => {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect()
    const t = t0 + ((e.clientX - r.left - 44) / Math.max(1, w - 52)) * (t1 - t0)
    let k = 0
    for (let i = 0; i < pts.length; i++) if (pts[i][0] <= t) k = i
    setHover(k)
  }
  const hp = hover != null ? pts[hover] : null
  return (
    <div className="mx-chart" ref={ref}>
      <svg width={w} height={h} onPointerMove={onMove} onPointerLeave={() => setHover(null)} role="img" aria-label="Grafico nel tempo">
        {ticks.map((v, i) => (
          <g key={i}>
            <line x1={44} x2={w - 8} y1={y(v)} y2={y(v)} className="mx-grid-line" />
            <text x={40} y={y(v) + 3} className="mx-axis" textAnchor="end">{Math.abs(v) >= 1000 ? num(v, 0) : num(v, 1)}</text>
          </g>
        ))}
        <line x1={44} x2={w - 8} y1={y(base)} y2={y(base)} className="mx-base" />
        <text x={44} y={h - 3} className="mx-axis">{dateFmt.format(t0)}</text>
        <text x={w - 8} y={h - 3} className="mx-axis" textAnchor="end">{dateFmt.format(t1)}</text>
        {area === 'down' && <path d={`${d}L${x(t1)},${y(0)}L${x(t0)},${y(0)}Z`} fill="var(--short)" opacity={0.14} />}
        <path d={d} fill="none" stroke={stroke} strokeWidth={2} strokeLinejoin="round" />
        {hp && (
          <g>
            <line x1={x(hp[0])} x2={x(hp[0])} y1={8} y2={h - 16} className="mx-cross" />
            <circle cx={x(hp[0])} cy={y(hp[1])} r={4} fill={stroke} stroke="var(--soot-1)" strokeWidth={2} />
          </g>
        )}
      </svg>
      {hp && (
        <div className="mx-tip num" style={{ left: Math.min(w - 170, Math.max(0, x(hp[0]) + 10)) }}>
          <span className="faint">{dtFmt.format(hp[0])}</span> <strong>{fmt(hp[1])}</strong>
        </div>
      )}
    </div>
  )
}

/** Barre sopra/sotto lo zero (verde in utile, rosso in perdita), valore al passaggio del mouse. */
function Bars({ data, h = 120, empty }: { data: { k: string; v: number; tip: string }[]; h?: number; empty?: string }) {
  const max = Math.max(1e-9, ...data.map((d) => Math.abs(d.v)))
  if (!data.length || !data.some((d) => d.v)) return <div className="empty sm">{empty ?? 'Nessuna operazione.'}</div>
  return (
    <div className={`mx-bars ${data.length < 20 ? 'few' : ''}`} style={{ height: h }}>
      {data.map((d, i) => (
        <div key={i} className="mx-bar" title={d.tip}>
          <div className="mx-bpos">{d.v > 0 && <span className="up-bg" style={{ height: `${(d.v / max) * 100}%` }} />}</div>
          <div className="mx-bneg">{d.v < 0 && <span className="down-bg" style={{ height: `${(-d.v / max) * 100}%` }} />}</div>
          <span className="faint">{d.k}</span>
        </div>
      ))}
    </div>
  )
}

function Hist({ bins }: { bins: { from: number; to: number; count: number }[] }) {
  if (!bins.length) return <div className="empty sm">Servono almeno due operazioni con risultati diversi.</div>
  const max = Math.max(...bins.map((b) => b.count))
  return (
    <div className="mx-hist">
      {bins.map((b, i) => (
        <div key={i} className="mx-hbin" title={`da ${usd(b.from)} a ${usd(b.to)} USDT · ${b.count} trade`}>
          <span className="mx-hcount num faint">{b.count || ''}</span>
          <span className={(b.from + b.to) / 2 >= 0 ? 'up-bg' : 'down-bg'} style={{ height: `${(b.count / max) * 100}%` }} />
        </div>
      ))}
      <div className="mx-hx num faint"><span>{usd(bins[0].from, 0)}</span><span>0</span><span>{usd(bins[bins.length - 1].to, 0)}</span></div>
    </div>
  )
}

/** Collegamento del conto OKX reale: percorso previsto, non ancora attivo. */
function LinkDialog({ onClose }: { onClose: () => void }) {
  const [st, setSt] = useState<{ linked: boolean; available: boolean } | null>(null)
  useEffect(() => { link.call('okx_link_status').then(setSt).catch(() => setSt({ linked: false, available: false })) }, [])
  return (
    <div className="mx-modal-wrap" onClick={onClose}>
      <div className="mx-modal" role="dialog" aria-label="Collega account OKX" onClick={(e) => e.stopPropagation()}>
        <div className="section-head">
          <span className="strong">Collega account OKX</span>
          <span className="grow" />
          <span className={`tag ${st?.linked ? 'long' : ''}`}>{st?.linked ? 'Collegato' : 'Non collegato'}</span>
          <button className="btn ghost icon" onClick={onClose} title="Chiudi"><X size={14} /></button>
        </div>
        <div className="mx-modal-body">
          <p className="mx-note">Il collegamento al conto reale arriva in una prossima versione. Per ora le metriche usano il conto paper.</p>
          <p>Quando sarà attivo, lo scanner leggerà dal tuo conto OKX saldo, posizioni e storico delle operazioni e calcolerà le stesse metriche di questa pagina sul conto vero.</p>
          <ol className="mx-steps">
            <li>Su OKX: <em>Profilo → API → Crea chiave API</em>, scegli <strong>solo lettura</strong> (Read). Niente permessi di trading né di prelievo.</li>
            <li>Limita la chiave all’indirizzo IP di questo PC.</li>
            <li>Incolla qui API key, secret e passphrase: restano salvati solo su questo PC, mai nel repository.</li>
          </ol>
          <div className="mx-form" aria-disabled="true">
            <label className="field"><span className="label">API key</span><input className="input" disabled placeholder="In arrivo" /></label>
            <label className="field"><span className="label">Secret</span><input className="input" type="password" disabled placeholder="In arrivo" /></label>
            <label className="field"><span className="label">Passphrase</span><input className="input" type="password" disabled placeholder="In arrivo" /></label>
          </div>
          <p className="faint mx-safe"><ShieldCheck size={13} /> Con una chiave in sola lettura lo scanner non potrà mai aprire ordini o spostare fondi.</p>
        </div>
        <div className="mx-modal-foot">
          <span className="grow" />
          <button className="btn sm ghost" onClick={onClose}>Chiudi</button>
          <button className="btn primary sm" disabled title="Disponibile in una prossima versione">Collega</button>
        </div>
      </div>
    </div>
  )
}
