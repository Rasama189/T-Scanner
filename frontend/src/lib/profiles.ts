// Profili segnale: nomi e testi condivisi dalla dashboard (le regole vere sono in backend/scanner/profiles.py).
import { px } from './format'
import type { Tracked } from './types'

export type ProfileId = 'ema_vwap_3m' | 'trend_1h' | 'soldiers_15m'

export const PROFILES: { id: ProfileId; name: string; short: string; desc: string }[] = [
  { id: 'ema_vwap_3m', name: 'EMA9/VWAP 3m', short: '3m', desc: 'Incrocio EMA9/VWAP sul 3m confermato in chiusura. Uscita quando una candela chiude oltre l’EMA9.' },
  { id: 'trend_1h', name: 'Trend 1h', short: '1h', desc: 'Incrocio EMA/VWAP sull’1h confermato in chiusura, solo a favore del trend (EMA lunga) e con il VWAP inclinato nello stesso verso. Uscita con stop mobile: parte a N×ATR(14) dall’ingresso e a ogni chiusura dell’ora segue il prezzo a N×ATR dal massimo (long) o dal minimo (short) raggiunto, mai all’indietro (N = 2 di default).' },
  { id: 'soldiers_15m', name: '3 soldati/corvi 15m', short: '15m', desc: 'Three White Soldiers (long) o Three Black Crows (short) sulle candele da 15 minuti: tre candele forti dello stesso colore, corpo ≥ 0,6 ATR, ombra contraria ≤ 50%, volume ≥ 1,5× la media. Stop oltre l’estremo delle tre candele, target a 2 volte il rischio.' },
]

/** Profili con stop (e target) propri, controllati dallo scanner. */
export const LEVEL_PROFILES = ['trend_1h', 'soldiers_15m']
export const profileShort = (id?: string) => PROFILES.find((p) => p.id === id)?.short

export const profileName = (id?: string) => PROFILES.find((p) => p.id === id)?.name ?? 'EMA9/VWAP 3m'

/** Descrizione del segnale di uscita di una posizione seguita. */
export function exitText(t: Tracked): string {
  const r = t.exit_reason
  if (r && r.startsWith('stop mobile')) return `Stop mobile toccato a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  if (r && r.startsWith('stop')) return `Stop toccato a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  if (r && r.startsWith('target')) return `Target raggiunto a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  return `Chiusura a ${px(t.exit_signal_px)} oltre l’EMA9`
}

/** Livelli del Trend 1h in breve: stop mobile, oppure stop e target fissi. */
export function levelsText(t: Pick<Tracked, 'stop' | 'target'>): string {
  return t.target == null ? `stop mobile ${px(t.stop)}` : `stop ${px(t.stop)} · target ${px(t.target)}`
}

/** Cosa fa lo scanner dopo "Entrato" su questa posizione. */
export function exitRule(t: Pick<Tracked, 'profile' | 'stop' | 'target'>): string {
  if (t.profile && LEVEL_PROFILES.includes(t.profile) && t.stop != null) {
    return t.target == null
      ? `Stop mobile a ${px(t.stop)}: a ogni chiusura dell’ora lo avvicino seguendo il prezzo e ti avviso quando viene toccato.`
      : `Ti avviso allo stop (${px(t.stop)}) o al target (${px(t.target)}).`
  }
  return 'Ti avviso quando una candela chiude oltre l’EMA9.'
}
