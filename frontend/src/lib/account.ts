import type { State } from './store'
import type { AccountName } from './types'

/** Conto su cui lavorano ticket, grafico e pannelli: il replay ha la precedenza, poi la scelta Paper / Reale. */
export function activeAccount(s: State): AccountName {
  if (s.replay.active) return 'replay'
  return s.trading === 'okx_real' ? 'okx_real' : 'live'
}

export const isReal = (a: string) => a === 'okx_real'
