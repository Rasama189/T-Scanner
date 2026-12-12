// Trade del conto (paper, replay o reale) da segnare sul grafico: ingressi e uscite con motivo e risultato.
import type { TradeMark } from '../chart/draw'
import type { AccountName, Position } from './types'
import { getState } from './store'
import { link } from './ws'

let marks: TradeMark[] = []
let seq = 0

export const tradeMarks = { get: () => marks }

/** Rilegge dal diario le operazioni chiuse del conto (tutte le coppie: il grafico filtra la sua). */
export async function loadTradeMarks(account: AccountName): Promise<void> {
  const id = ++seq
  try {
    const r: any = await link.call('journal', { account })
    if (id !== seq) return
    // nel replay solo le operazioni di questa sessione: quelle di una prova precedente sugli stessi giorni confonderebbero
    const from = account === 'replay' ? getState().replay.journal_from : 0
    marks = (r?.trades ?? []).filter((t: any) => t.inst && t.open_ts && t.entry_px && t.id > from).map((t: any): TradeMark => ({
      inst: t.inst, side: t.side === 'short' ? 'short' : 'long', openTs: t.open_ts, entry: t.entry_px,
      closeTs: t.close_ts ?? null, exit: t.exit_px ?? null, pnl: t.pnl ?? null, reason: t.reason ?? null,
    }))
  } catch {
    // diario non disponibile: restano i segni che c'erano
  }
}

// ----------------------------------------------------------------- stop e target visti sul conto reale
// OKX nello storico posizioni dice solo "chiusura": per sapere se è scattato lo stop o il target
// ricordiamo gli ultimi stop e target visti su ogni posizione reale e li confrontiamo col prezzo d'uscita.
const MEM_KEY = 'realSlTp'
type Mem = Record<string, { inst: string; side: string; open: number; sl: number | null; tp: number | null }>
let mem: Mem = (() => {
  try {
    return JSON.parse(localStorage.getItem(MEM_KEY) || '{}')
  } catch {
    return {}
  }
})()

export function rememberSlTp(positions: Position[] | undefined) {
  if (!positions?.length) return
  let changed = false
  for (const p of positions) {
    if (p.sl == null && p.tp == null) continue
    const k = `${p.inst}|${p.side}|${p.open_ts}`
    const old = mem[k]
    if (old && old.sl === p.sl && old.tp === p.tp) continue
    // uno stop o un target tolto resta quello di prima: conta l'ultimo che c'era
    mem[k] = { inst: p.inst, side: p.side, open: p.open_ts, sl: p.sl ?? old?.sl ?? null, tp: p.tp ?? old?.tp ?? null }
    changed = true
  }
  if (!changed) return
  const keys = Object.keys(mem)
  if (keys.length > 300) for (const k of keys.sort((a, b) => mem[a].open - mem[b].open).slice(0, keys.length - 300)) delete mem[k]
  localStorage.setItem(MEM_KEY, JSON.stringify(mem))
}

const near = (a: number, b: number) => Math.abs(a - b) / Math.max(1e-12, Math.abs(b)) < 0.003

/** Motivo dell'uscita in parole brevi: TP preso, SL preso, chiusa a mano… */
export function exitReason(t: TradeMark): string {
  const r = (t.reason ?? '').toLowerCase()
  if (r === 'take profit') return 'TP preso'
  if (r === 'stop loss' || r === 'stop') return 'SL preso'
  if (r.startsWith('liquidazione')) return 'liquidata'
  if (r === 'adl') return 'ADL'
  if (r === 'chiusura manuale') return 'chiusa a mano'
  if (r === 'mercato') return 'chiusa a mercato'
  if (r === 'limite') return 'chiusa al limite'
  if (r === 'fine replay') return 'fine replay'
  // conto reale: confronto con l'ultimo stop / target visto su quella posizione
  const pnl = t.pnl ?? 0
  if (t.exit != null) {
    const m = Object.values(mem).find((x) => x.inst === t.inst && x.side === t.side && Math.abs(x.open - t.openTs) < 120_000)
    if (m) {
      if (m.sl != null && near(t.exit, m.sl)) return 'SL preso'
      if (m.tp != null && near(t.exit, m.tp)) return 'TP preso'
      return 'chiusa a mano'
    }
  }
  // nessuno stop o target visto: si deduce dal risultato
  return pnl >= 0 ? 'TP preso' : 'SL preso'
}
