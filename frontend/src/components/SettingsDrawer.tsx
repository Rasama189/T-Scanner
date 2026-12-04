import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { link } from '../lib/ws'
import { setState, toast, useStore } from '../lib/store'
import { askPermission, beep } from '../lib/alerts'
import type { CandleColors, Settings } from '../lib/types'
import { candleColors, DEFAULT_CANDLES } from '../lib/candleColors'
import { Seg } from './ui'

export function SettingsDrawer() {
  const open = useStore((s) => s.settingsOpen)
  const s = useStore((st) => st.settings)
  const [token, setToken] = useState('')
  const [reset, setReset] = useState<string | null>(null)
  const close = () => setState({ settingsOpen: false })
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && close()
    if (open) window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open])
  if (!open || !s) return null

  const save = async (patch: any) => {
    try {
      await link.call('settings', { patch })
    } catch (e: any) {
      toast({ kind: 'error', title: 'Impostazione non salvata', body: e.message })
    }
  }
  const P = (k: keyof Settings['paper'], v: any) => save({ paper: { [k]: v } })
  const N = (k: keyof Settings['notifications'], v: boolean) => save({ notifications: { [k]: v } })
  const O = (k: keyof Settings['orderflow'], v: number) => save({ orderflow: { [k]: v } })
  const perm = 'Notification' in window ? Notification.permission : 'denied'

  return (
    <>
      <div className="scrim" onClick={close} />
      <aside className="drawer" role="dialog" aria-label="Impostazioni">
        <div className="section-head">
          <span className="strong" style={{ fontSize: 13 }}>Impostazioni</span>
          <span className="grow" />
          <button className="btn ghost icon" onClick={close} title="Chiudi"><X size={15} /></button>
        </div>
        <div className="scroll grow-1 drawer-body">
          <section className="set-group">
            <h3 className="label">Conto paper</h3>
            <Row label="Saldo iniziale" hint="Vale al prossimo reset del conto">
              <NumInput value={s.paper.initial_balance} suffix="USDT" onCommit={(v) => P('initial_balance', v)} />
            </Row>
            <Row label="Leva" hint="Massimo 10x, come OKX Europe per gli utenti italiani">
              <select className="select num" value={s.paper.leverage} onChange={(e) => P('leverage', Number(e.target.value))}>
                {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((v) => <option key={v} value={v}>{v}x</option>)}
              </select>
            </Row>
            <Row label="Modalità margine">
              <Seg full value={s.paper.margin_mode} onChange={(v) => P('margin_mode', v)} options={[{ v: 'isolated', label: 'Isolato' }, { v: 'cross', label: 'Cross' }]} />
            </Row>
            <Row label="Commissione maker" hint="Livello base OKX: verifica il tuo sul sito">
              <NumInput value={s.paper.maker_fee} suffix="%" step={0.001} onCommit={(v) => P('maker_fee', v)} />
            </Row>
            <Row label="Commissione taker">
              <NumInput value={s.paper.taker_fee} suffix="%" step={0.001} onCommit={(v) => P('taker_fee', v)} />
            </Row>
            <Toggle label="Applica il funding reale" hint="Ogni 8 ore, al tasso dello strumento" on={s.paper.funding} set={(v) => P('funding', v)} />
            <Toggle label="Ordini a mercato al miglior bid/ask" hint="Altrimenti all’ultimo prezzo" on={s.paper.market_at_book} set={(v) => P('market_at_book', v)} />
            <Row label="Reset conto" hint="Azzera saldo, posizioni e storico">
              <div className="row-actions">
                {(['live', 'replay'] as const).map((a) => reset === a ? (
                  <button key={a} className="btn sm sell" onClick={async () => { setReset(null); await link.call('paper_reset', { account: a }); toast({ kind: 'info', title: `Conto ${a === 'live' ? 'paper' : 'replay'} azzerato` }, 3000) }}>Conferma</button>
                ) : (
                  <button key={a} className="btn sm danger" onClick={() => setReset(a)}>{a === 'live' ? 'Conto paper' : 'Conto replay'}</button>
                ))}
              </div>
            </Row>
          </section>

          <section className="set-group">
            <h3 className="label">Conto OKX reale</h3>
            <Row label="Tetto per ordine" hint="Valore massimo di un ordine che apre o aumenta una posizione sul conto reale. Controllato dal programma: oltre il tetto l’ordine non parte. Leva e margine sono quelli del conto paper qui sopra.">
              <NumInput value={s.okx?.max_order_usdt ?? 10} suffix="USDT" onCommit={(v) => link.call('settings', { patch: { okx: { max_order_usdt: v } } }).catch((e) => toast({ kind: 'error', title: 'Tetto non salvato', body: e.message }))} />
            </Row>
            <Row label="Chiave API" hint="Salvata cifrata solo su questo PC">
              <button className="btn sm" onClick={() => setState({ okxLinkOpen: true })}>Collega account OKX</button>
            </Row>
          </section>

          <section className="set-group">
            <h3 className="label">Notifiche</h3>
            {perm !== 'granted' && (
              <div className="callout">
                Le notifiche del browser servono quando la dashboard è in un’altra scheda.
                <button className="btn sm" onClick={askPermission} disabled={perm === 'denied'}>{perm === 'denied' ? 'Bloccate dal browser' : 'Attiva le notifiche'}</button>
              </div>
            )}
            <Toggle label="Nuovo segnale" on={s.notifications.new_signal} set={(v) => N('new_signal', v)} />
            <Toggle label="Segnale di uscita su posizione seguita" on={s.notifications.exit_signal} set={(v) => N('exit_signal', v)} />
            <Toggle label="Stop o target paper eseguito" on={s.notifications.paper_fill} set={(v) => N('paper_fill', v)} />
            <Toggle label="Prezzo su una linea disegnata" on={s.notifications.line_alert ?? true} set={(v) => N('line_alert', v)} />
            <Toggle label="Disconnessione da OKX" on={s.notifications.disconnect} set={(v) => N('disconnect', v)} />
            <Toggle label="Suono" on={s.notifications.sound} set={(v) => N('sound', v)} />
            <div className="row-actions" style={{ paddingTop: 6 }}>
              <button className="btn sm" onClick={() => beep('new_signal')}>Prova suono segnale</button>
              <button className="btn sm" onClick={() => beep('exit_signal')}>Prova suono uscita</button>
            </div>
          </section>

          <section className="set-group">
            <h3 className="label">News</h3>
            <p className="muted set-p">
              Le news arrivano gratis, senza chiavi, da Google News e dai feed di CoinDesk, Cointelegraph, Decrypt, The Block e CryptoSlate. Restano solo i titoli che nominano la moneta (per nome completo o ticker) nelle ultime 24 ore.
            </p>
            <p className="faint set-p">
              CryptoPanic ora è solo a pagamento (dal piano Growth). Se un giorno lo attivi, incolla qui il suo auth_token: aggiunge le sue news e il sentiment. Non serve per usare il programma.
            </p>
            <div className="row-actions">
              <input className="input" type="password" placeholder={s.cryptopanic_token_set ? 'Token salvato · incolla per sostituirlo' : 'Token CryptoPanic (facoltativo, a pagamento)'} value={token} onChange={(e) => setToken(e.target.value)} />
              <button className="btn" disabled={!token.trim()} onClick={async () => { await save({ cryptopanic_token: token.trim() }); setToken(''); toast({ kind: 'info', title: 'Token salvato' }, 2500) }}>Salva</button>
              {s.cryptopanic_token_set && <button className="btn ghost" onClick={() => save({ cryptopanic_token: '' })}>Rimuovi</button>}
            </div>
          </section>

          <section className="set-group">
            <h3 className="label">Order flow</h3>
            <Toggle label="Soglia big trades automatica" hint="Per ogni coppia: l’1% delle esecuzioni più grandi delle ultime 3 ore (500 USDT su una moneta piccola, centinaia di migliaia su BTC)"
              on={s.orderflow.big_trade_auto ?? true} set={(v) => save({ orderflow: { big_trade_auto: v } })} />
            <Row label="Soglia fissa big trades" hint={s.orderflow.big_trade_auto ?? true ? 'Usata solo con la soglia automatica spenta' : 'Uguale per tutte le coppie'}>
              <NumInput value={s.orderflow.big_trade_usd} suffix="USDT" onCommit={(v) => O('big_trade_usd', v)} />
            </Row>
            <Row label="Periodo velocità nastro">
              <NumInput value={s.orderflow.tape_speed_seconds} suffix="s" onCommit={(v) => O('tape_speed_seconds', Math.max(1, Math.round(v)))} />
            </Row>
            <Row label="Conserva le registrazioni" hint="Trade e book occupano spazio su disco">
              <NumInput value={s.orderflow.retention_days} suffix="giorni" onCommit={(v) => O('retention_days', Math.max(1, Math.round(v)))} />
            </Row>
          </section>

          <ChartSection save={save} />

          <ProgramSection />

          <section className="set-group">
            <h3 className="label">Universo</h3>
            <p className="muted set-p">Con la chiave OKX collegata lo scanner segue solo gli strumenti che il tuo conto può tradare (X-Perp e future in USD); senza chiave, tutti i perpetual OKX in {s.quote_ccys.join(' e ')}. Per escluderne alcuni scrivili qui, separati da virgola. Vale dal prossimo aggiornamento orario dell’elenco.</p>
            <ExcludeInput value={s.excluded_instruments} onCommit={(v) => save({ excluded_instruments: v })} />
          </section>
        </div>
      </aside>
    </>
  )
}

const COLOR_ROWS: [keyof CandleColors, keyof CandleColors, string][] = [
  ['up_body', 'down_body', 'Corpo'],
  ['up_wick', 'down_wick', 'Wick'],
  ['up_border', 'down_border', 'Bordo'],
]

/** Colori delle candele: si applicano subito al grafico, il salvataggio in config.json parte dopo una breve pausa. */
function ChartSection({ save }: { save: (patch: any) => Promise<void> }) {
  const stored = useStore((st) => st.settings?.chart)
  const cc = candleColors(stored)
  const pending = useRef<Partial<CandleColors>>({})
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const change = (patch: Partial<CandleColors>) => {
    // aggiornamento immediato in locale (grafico e anteprima), poi un solo salvataggio
    setState((st) => (st.settings ? { settings: { ...st.settings, chart: { ...candleColors(st.settings.chart), ...patch } } } : {}))
    pending.current = { ...pending.current, ...patch }
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      const p = pending.current
      pending.current = {}
      save({ chart: p })
    }, 300)
  }
  const isDefault = (Object.keys(DEFAULT_CANDLES) as (keyof CandleColors)[]).every((k) => cc[k] === DEFAULT_CANDLES[k])
  return (
    <section className="set-group">
      <h3 className="label">Grafico</h3>
      <p className="faint set-p">Colori delle candele. Valgono subito, anche per le candele strette dei footprint e per le barre del volume footprint.</p>
      <div style={{ display: 'flex', gap: 14, alignItems: 'stretch' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="set-row" style={{ gridTemplateColumns: '1fr auto', paddingTop: 0, paddingBottom: 0 }}>
            <span />
            <div style={{ display: 'flex', gap: 10 }}>
              <span className="faint" style={{ width: 52, textAlign: 'center', fontSize: 11 }}>Rialzo</span>
              <span className="faint" style={{ width: 52, textAlign: 'center', fontSize: 11 }}>Ribasso</span>
            </div>
          </div>
          {COLOR_ROWS.map(([up, dn, label]) => (
            <div className="set-row" key={label} style={{ gridTemplateColumns: '1fr auto' }}>
              <div>{label}</div>
              <div style={{ display: 'flex', gap: 10 }}>
                <ColorInput value={cc[up]} label={`${label} rialzista`} onChange={(v) => change({ [up]: v })} />
                <ColorInput value={cc[dn]} label={`${label} ribassista`} onChange={(v) => change({ [dn]: v })} />
              </div>
            </div>
          ))}
        </div>
        <CandlePreview cc={cc} />
      </div>
      <div className="row-actions" style={{ paddingTop: 8 }}>
        <button className="btn sm" disabled={isDefault} onClick={() => change({ ...DEFAULT_CANDLES })}>Ripristina predefiniti</button>
        <button className="btn sm ghost" onClick={() => change({ up_wick: cc.up_body, down_wick: cc.down_body, up_border: cc.up_body, down_border: cc.down_body })}
          title="Wick e bordi dello stesso colore del corpo">Wick e bordi come il corpo</button>
      </div>
    </section>
  )
}

function ColorInput({ value, label, onChange }: { value: string; label: string; onChange: (v: string) => void }) {
  return (
    <label title={`${label}: ${value}`} style={{ position: 'relative', width: 52, height: 26, borderRadius: 6, border: '1px solid var(--seam-2)', background: value, cursor: 'pointer', display: 'block', boxShadow: 'inset 0 0 0 2px var(--soot-1)' }}>
      <input type="color" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}
        style={{ position: 'absolute', inset: 0, opacity: 0, width: '100%', height: '100%', cursor: 'pointer', border: 0, padding: 0 }} />
    </label>
  )
}

/** Anteprima: qualche candela con i colori scelti, sullo sfondo del grafico. */
function CandlePreview({ cc }: { cc: CandleColors }) {
  const ks = [[30, 52, 22, 58], [52, 44, 38, 60], [44, 70, 40, 76], [70, 62, 56, 78], [62, 84, 58, 90], [84, 72, 66, 92]]
  const y = (v: number) => 104 - v
  return (
    <svg width={104} height={112} viewBox="0 0 104 112" role="img" aria-label="Anteprima delle candele"
      style={{ flex: 'none', background: 'var(--soot-0)', border: '1px solid var(--seam)', borderRadius: 6 }}>
      {ks.map(([o, c, l, h], i) => {
        const up = c >= o
        const x = 12 + i * 16
        return (
          <g key={i}>
            <line x1={x} x2={x} y1={y(h)} y2={y(l)} stroke={up ? cc.up_wick : cc.down_wick} strokeOpacity={0.85} />
            <rect x={x - 4.5} y={y(Math.max(o, c)) + 0.5} width={9} height={Math.abs(o - c) - 1}
              fill={up ? cc.up_body : cc.down_body} stroke={up ? cc.up_border : cc.down_border} />
          </g>
        )
      })}
    </svg>
  )
}

function ProgramSection() {
  const [h, setH] = useState<{ uptime_s: number; restarts: Record<string, number>; connected: boolean; ready: number } | null>(null)
  const [confirm, setConfirm] = useState(false)
  useEffect(() => {
    const load = () => link.call('health').then(setH).catch(() => {})
    load()
    const t = setInterval(load, 10_000)
    return () => clearInterval(t)
  }, [])
  const up = h ? h.uptime_s : 0
  const d = Math.floor(up / 86400)
  const hh = Math.floor((up % 86400) / 3600)
  const mm = Math.floor((up % 3600) / 60)
  const rs = h ? Object.entries(h.restarts) : []
  return (
    <section className="set-group">
      <h3 className="label">Programma</h3>
      <Row label="Acceso da" hint="Si riavvia da solo se si chiude per un errore">
        <span className="num">{h ? `${d ? d + ' g ' : ''}${hh} h ${mm} min` : '–'}</span>
      </Row>
      <Row label="Errori recuperati" hint={rs.length ? rs.map(([k, v]) => `${k}: ${v}`).join(' · ') : 'Nessuno: tutte le parti lavorano'}>
        <span className={`num ${rs.length ? 'ev' : ''}`}>{rs.reduce((a, [, v]) => a + v, 0)}</span>
      </Row>
      <p className="faint set-p">Registro dettagliato in <code>data/logs/scanner.log</code>.</p>
      <div className="row-actions">
        {confirm ? (
          <>
            <button className="btn sell" onClick={() => link.call('shutdown')}>Sì, spegni</button>
            <button className="btn ghost" onClick={() => setConfirm(false)}>Annulla</button>
          </>
        ) : (
          <button className="btn danger" onClick={() => setConfirm(true)}>Spegni il programma</button>
        )}
      </div>
      {confirm && <p className="faint set-p" style={{ marginTop: 8 }}>Lo scanner smette di scansionare e registrare. Per riaccenderlo: avvio.bat o avvio-silenzioso.vbs.</p>}
    </section>
  )
}

function Row({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="set-row">
      <div><div>{label}</div>{hint && <div className="faint set-hint">{hint}</div>}</div>
      <div className="set-ctl">{children}</div>
    </div>
  )
}

function Toggle({ label, hint, on, set }: { label: string; hint?: string; on: boolean; set: (v: boolean) => void }) {
  return (
    <label className="set-row toggle">
      <div><div>{label}</div>{hint && <div className="faint set-hint">{hint}</div>}</div>
      <span className={`switch ${on ? 'on' : ''}`} role="switch" aria-checked={on}>
        <input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)} />
        <span />
      </span>
    </label>
  )
}

function NumInput({ value, suffix, onCommit, step }: { value: number; suffix?: string; onCommit: (v: number) => void; step?: number }) {
  const [v, setV] = useState(String(value))
  useEffect(() => setV(String(value)), [value])
  const commit = () => {
    const n = Number(v.replace(',', '.'))
    if (isFinite(n) && n >= 0 && n !== value) onCommit(n)
    else setV(String(value))
  }
  return (
    <div className="input-wrap">
      <input className="input num" value={v} step={step} inputMode="decimal" onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && commit()} />
      {suffix && <span className="suffix">{suffix}</span>}
    </div>
  )
}

function ExcludeInput({ value, onCommit }: { value: string[]; onCommit: (v: string[]) => void }) {
  const [v, setV] = useState(value.join(', '))
  return (
    <div className="row-actions">
      <input className="input" placeholder="es. XYZ-USDT-SWAP, ABC-USDC-SWAP" value={v} onChange={(e) => setV(e.target.value)} />
      <button className="btn" onClick={() => onCommit(v.split(/[\s,;]+/).map((x) => x.trim().toUpperCase()).filter(Boolean))}>Salva</button>
    </div>
  )
}
