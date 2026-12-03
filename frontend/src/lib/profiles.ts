// Profili segnale: nomi e testi condivisi dalla dashboard (le regole vere sono in backend/scanner/profiles.py).
import { px } from './format'
import type { Tracked } from './types'

export type ProfileId = 'ema_vwap_3m' | 'trend_1h'

export const PROFILES: { id: ProfileId; name: string; short: string; desc: string }[] = [
  { id: 'ema_vwap_3m', name: 'EMA9/VWAP 3m', short: '3m', desc: 'Incrocio EMA9/VWAP sul 3m confermato in chiusura. Uscita quando una candela chiude oltre l’EMA9.' },
  { id: 'trend_1h', name: 'Trend 1h', short: '1h', desc: 'Incrocio EMA/VWAP sull’1h confermato in chiusura, solo a favore del trend (EMA lunga) e con il VWAP inclinato nello stesso verso. Uscita a stop o target in multipli di ATR(14).' },
]

export const profileName = (id?: string) => PROFILES.find((p) => p.id === id)?.name ?? 'EMA9/VWAP 3m'

/** Descrizione del segnale di uscita di una posizione seguita. */
export function exitText(t: Tracked): string {
  const r = t.exit_reason
  if (r && r.startsWith('stop')) return `Stop toccato a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  if (r && r.startsWith('target')) return `Target raggiunto a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  return `Chiusura a ${px(t.exit_signal_px)} oltre l’EMA9`
}

/** Cosa fa lo scanner dopo "Entrato" su questa posizione. */
export function exitRule(t: Pick<Tracked, 'profile' | 'stop' | 'target'>): string {
  return t.profile === 'trend_1h' && t.stop != null
    ? `Ti avviso allo stop (${px(t.stop)}) o al target (${px(t.target)}).`
    : 'Ti avviso quando una candela chiude oltre l’EMA9.'
}
