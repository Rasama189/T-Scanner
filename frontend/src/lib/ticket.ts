// Stato condiviso del ticket d'ordine (usato anche dal grafico e dal DOM).
import { useSyncExternalStore } from 'react'

export interface TicketState {
  usd: number // nozionale in USDT (modalità Importo)
  sl: string
  tp: string
  sizeMode: 'importo' | 'rischio' // come si decide la quantità
  risk: number // USDT persi se si arriva allo stop (modalità Rischio)
}

let st: TicketState = {
  usd: Number(localStorage.getItem('ticket.usd')) || 1000,
  sl: '',
  tp: '',
  sizeMode: (localStorage.getItem('ticket.mode') as TicketState['sizeMode']) || 'importo',
  risk: Number(localStorage.getItem('ticket.risk')) || 50,
}
const subs = new Set<() => void>()

export const ticket = {
  get: () => st,
  set(p: Partial<TicketState>) {
    st = { ...st, ...p }
    if (p.usd != null) localStorage.setItem('ticket.usd', String(p.usd))
    if (p.sizeMode) localStorage.setItem('ticket.mode', p.sizeMode)
    if (p.risk != null) localStorage.setItem('ticket.risk', String(p.risk))
    subs.forEach((f) => f())
  },
}

export function useTicket() {
  return useSyncExternalStore((cb) => {
    subs.add(cb)
    return () => {
      subs.delete(cb)
    }
  }, () => st)
}

/**
 * Quantità per rischiare una cifra fissa: se il prezzo arriva allo stop si perde `risk` USDT,
 * commissioni di entrata e uscita comprese.
 */
export function sizeFromRisk(risk: number, entry: number, stop: number, feePct: number) {
  const dist = Math.abs(entry - stop)
  if (!(risk > 0) || !(entry > 0) || !(dist > 0)) return 0
  const fees = entry * (feePct / 100) + stop * (feePct / 100)
  return risk / (dist + fees)
}
