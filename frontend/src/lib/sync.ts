import { profileShort } from './profiles'
// Collega gli aggiornamenti del programma allo stato della dashboard.
import { link } from './ws'
import { getState, setState, toast } from './store'
import { notify } from './alerts'
import { px, shortInst, signed } from './format'
import type { OkxStatus, Signal, Tracked } from './types'
import { exitText } from './profiles'
import { startDrawingsSync, type Drawing } from './drawings'

export async function loadState() {
  const s = await link.call('state')
  const instruments: Record<string, any> = {}
  for (const i of s.instruments) instruments[i.instId] = i
  setState({
    status: s.status,
    settings: s.settings,
    instruments,
    active: s.active,
    history: s.history,
    tracked: s.tracked,
    prices: s.prices,
    paper: s.paper,
    replay: s.replay,
    favorites: s.favorites ?? [],
  })
  if (s.okx_status) applyOkxStatus(s.okx_status.real)
  if (!getState().selected) {
    const scan = s.instruments.filter((i: any) => i.scan !== false)
    const btc = scan.find((i: any) => i.base === 'BTC' && i.instType !== 'FUTURES') ?? scan.find((i: any) => i.base === 'BTC') ?? scan[0]
    const first = s.active[0]?.inst ?? s.history[0]?.inst ?? btc?.instId ?? 'BTC-USDT-SWAP'
    setState({ selected: first })
  }
}

/** Stato del conto OKX: senza collegamento si torna sul paper e il conto sparisce dai pannelli.
 *  Mentre il programma si sta riavviando (pending) la scelta Reale resta: tornare su Paper da soli
 *  manderebbe sul conto paper le modifiche fatte credendo di essere sul reale. */
export function applyOkxStatus(real: OkxStatus | null) {
  setState((s) => {
    const usable = !!real?.set && !!real?.tested
    const paper = { ...s.paper }
    if (!real?.set) delete paper.okx_real
    return { okxStatus: real, paper, trading: usable || real?.pending ? s.trading : 'paper' }
  })
}

export function startSync() {
  link.on('_link', (ok: boolean) => {
    setState(ok ? { link: ok, stopped: false } : { link: ok })
    if (ok) loadState().catch(() => {})
  })
  // l'universo dello scanner cambia (elenco del conto OKX letto, strumenti nuovi o scaduti)
  link.on('instruments', (list: any[]) => {
    const instruments: Record<string, any> = {}
    for (const i of list) instruments[i.instId] = i
    setState({ instruments })
  })
  link.on('status', (st) => setState((s) => ({ status: { ...s.status, ...st } })))
  link.on('settings', (settings) => setState({ settings }))
  let wasDown = false
  link.on('connection', ({ connected }) => {
    setState((s) => ({ status: s.status ? { ...s.status, connected } : s.status }))
    if (!connected) {
      wasDown = true
      notify('disconnect', 'Connessione OKX persa', 'Riconnessione automatica in corso')
      toast({ kind: 'error', title: 'Connessione OKX persa', body: 'Riconnessione automatica in corso…' })
    } else if (wasDown) {
      wasDown = false
      toast({ kind: 'info', title: 'OKX di nuovo collegato' }, 3000)
    }
  })
  link.on('active', (active: Signal[]) => setState({ active }))
  link.on('scan', ({ signals, active }: { signals: Signal[]; active?: Signal[] }) => {
    setState((s) => ({
      active: active ?? signals,
      history: [...signals, ...s.history.filter((h) => !signals.some((n) => n.id === h.id))].slice(0, 500),
    }))
    if (signals.length) {
      const names = signals.slice(0, 4).map((x) => `${shortInst(x.inst)} ${x.side === 'long' ? '▲' : '▼'}${x.profile && x.profile !== 'ema_vwap_3m' ? ` ${profileShort(x.profile)}` : ''}`).join(' · ')
      notify('new_signal', `${signals.length} nuov${signals.length === 1 ? 'o segnale' : 'i segnali'}`, names)
      toast({ kind: 'signal', title: signals.length === 1 ? 'Nuovo segnale' : `${signals.length} nuovi segnali`, body: names, inst: signals[0].inst })
    }
  })
  link.on('signal_news', ({ id, news }) => {
    const upd = (arr: Signal[]) => arr.map((x) => (x.id === id ? { ...x, news } : x))
    setState((s) => ({ active: upd(s.active), history: upd(s.history) }))
  })
  link.on('signal_mtf', ({ id, mtf }) => {
    const upd = (arr: Signal[]) => arr.map((x) => (x.id === id ? { ...x, mtf } : x))
    setState((s) => ({ active: upd(s.active), history: upd(s.history) }))
  })
  link.on('tracked', (tracked: Tracked[]) => setState({ tracked }))
  link.on('exit_signal', (t: Tracked) => {
    notify('exit_signal', `Segnale di uscita · ${shortInst(t.inst)}`, exitText(t))
    toast({ kind: 'exit', title: `Uscita: ${shortInst(t.inst)}`, body: exitText(t), inst: t.inst }, 15000)
  })
  link.on('prices', (p) => setState((s) => ({ prices: { ...s.prices, ...p } })))
  link.on('paper', (acc) => setState((s) => ({ paper: { ...s.paper, [acc.name]: acc } })))
  link.on('okx_status', ({ real }) => applyOkxStatus(real))
  // nuove operazioni nel diario reale (lette dallo storico posizioni di OKX)
  // contesto 4h arrivato dopo per operazioni su strumenti che lo scanner non segue: il diario aperto si ricarica
  link.on('journal_ctx', () => setState((s) => ({ journalVersion: s.journalVersion + 1 })))
  link.on('journal_add', ({ account }) => { if (account === 'okx_real') setState((s) => ({ journalVersion: s.journalVersion + 1 })) })
  link.on('paper_event', ({ account, kind, data }) => {
    const label = account === 'replay' ? ' (replay)' : account === 'okx_real' ? ' · REALE' : ''
    if (kind === 'closed') {
      const reason = data.reason as string
      const auto = ['stop loss', 'take profit', 'liquidazione'].includes(reason)
      if (auto) notify('paper_fill', `${reason[0].toUpperCase() + reason.slice(1)}${label}`, `${shortInst(data.inst)} · P&L ${signed(data.pnl)} USDT`)
      toast({ kind: data.pnl >= 0 ? 'fill' : 'error', title: `Chiusa ${shortInst(data.inst)}${label}`, body: `${reason} · P&L ${signed(data.pnl)} USDT` })
      setState((s) => ({ journalVersion: s.journalVersion + 1 }))
    } else if (kind === 'fill') {
      if (data.reason !== 'mercato') notify('paper_fill', `Ordine eseguito${label}`, `${shortInst(data.inst)} ${data.side === 'buy' ? 'acquisto' : 'vendita'} a ${px(data.px)}`)
    } else if (kind === 'auto_track') {
      toast({ kind: 'info', title: `Entrato su ${shortInst(data.inst)}`, body: `${data.side === 'long' ? 'Long' : 'Short'} paper seguito in automatico.`, inst: data.inst }, 4500)
    } else if (kind === 'sltp_moved') {
      toast({ kind: 'info', title: `Stop mobile spostato · ${shortInst(data.inst)}${label}`, body: `Stop loss su OKX da ${px(data.old)} a ${px(data.sl)}`, inst: data.inst }, 8000)
    } else if (kind === 'reject') {
      toast({ kind: 'error', title: 'Ordine rifiutato', body: data.error })
    }
  })
  link.on('favorites', (favorites) => setState({ favorites }))
  startDrawingsSync()
  link.on('drawing_alert', ({ inst, drawing, px: price }: { inst: string; drawing: Drawing & { line_px: number }; px: number }) => {
    const what = drawing.kind === 'hline' ? 'la linea' : 'la trendline'
    const body = `Il prezzo ha toccato ${what} a ${px(drawing.line_px)} (ultimo ${px(price)})`
    notify('line_alert', `${shortInst(inst)} sulla linea`, body)
    toast({ kind: 'signal', title: `${shortInst(inst)}: prezzo sulla linea`, body, inst }, 15000)
  })
  link.on('shutdown', () => setState({ stopped: true }))
  link.on('replay_state', (replay) => setState({ replay }))
  link.connect()
}
