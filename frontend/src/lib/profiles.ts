// Profili segnale: nomi e testi condivisi dalla dashboard (le regole vere sono in backend/scanner/profiles.py).
import { px } from './format'
import type { Tracked } from './types'

export type ProfileId = string

/** Risultato del Backtest con cui è stato scelto un profilo della libreria (selezione / verifica). */
export interface LibStats {
  robust: boolean
  is: string
  oos: string
}

/** Profili della libreria di strategie (stesse regole di backend/scanner/profiles.py, LIB_PROFILES). */
export const LIB_PROFILES: { id: string; name: string; short: string; pill: string; desc: string; stats: LibStats }[] = [
  {
    id: 'orb_ny_15m', name: 'ORB New York 15m', short: 'ORB 15m', pill: 'ORB NY',
    desc: 'Opening range breakout sull’apertura di Wall Street: massimo e minimo dei primi 30 minuti dalle 9:30 di New York (due candele da 15 minuti, ora legale compresa). Segnale alla prima chiusura oltre il range entro 2 ore, dal lato giusto del VWAP e con volume ≥ 1,5× la media. Stop al lato opposto del range, target a 2 volte il rischio.',
    stats: { robust: true, is: 'PF 1,22 su 888 trade', oos: 'PF 1,23 su 502 trade, win 41%, 8 coppie su 10 in utile, Monte Carlo 97%' },
  },
  {
    id: 'revert_1h', name: 'Ritorno al VWAP 1h', short: 'Ritorno 1h', pill: 'Ritorno VWAP',
    desc: 'Ritorno alla media solo a favore del trend: con il prezzo dal lato giusto dell’EMA200, una candela 1h si spinge oltre 2 ATR dal VWAP e chiude girando verso il VWAP. Target al VWAP, stop 0,5 ATR oltre l’estremo; scartato se il guadagno atteso è meno del rischio.',
    stats: { robust: true, is: 'PF 1,19 su 236 trade', oos: 'PF 1,16 su 147 trade, win 44%, 7 su 10, Monte Carlo 77% (campione piccolo)' },
  },
  {
    id: 'ribbon_1h', name: 'Ventaglio EMA 1h', short: 'Ventaglio 1h', pill: 'Ventaglio',
    desc: 'L’EMA12 incrocia l’EMA26 con entrambe dal lato giusto dell’EMA100, il 4h allineato (chiusura ed EMA9 oltre il VWAP) e volume ≥ 1,2×. Stop a 2 ATR, target a 2 volte il rischio.',
    stats: { robust: true, is: 'PF 1,07 su 178 trade', oos: 'PF 1,13 su 105 trade, 6 su 10, Monte Carlo 71%: margine sottile, spento di default' },
  },
  {
    id: 'breakout_1h', name: 'Breakout 1h', short: 'Breakout 1h', pill: 'Breakout',
    desc: 'Chiusura oltre il massimo o il minimo delle ultime 20 candele 1h dopo una compressione (range ≤ 6 ATR), volume ≥ 1,5×. Stop a 2 ATR, target a 3 volte il rischio.',
    stats: { robust: false, is: 'PF 1,13 su 1112 trade', oos: 'PF 0,87 su 666 trade, 3 su 10 in utile' },
  },
  {
    id: 'pullback_1h', name: 'Pullback al VWAP 1h', short: 'Pullback 1h', pill: 'Pullback',
    desc: 'Nel trend (EMA200, VWAP inclinato, EMA9 oltre il VWAP) il prezzo torna a toccare il VWAP e la candela chiude di nuovo dal lato del trend. Stop 0,5 ATR oltre l’estremo, target a 3 volte il rischio.',
    stats: { robust: false, is: 'PF 0,95 su 1276 trade (nessuna delle 144 combinazioni in utile)', oos: 'PF 0,88 su 700 trade' },
  },
]

export const PROFILES: { id: ProfileId; name: string; short: string; desc: string; pill?: string; stats?: LibStats }[] = [
  { id: 'ema_vwap_3m', name: 'EMA9/VWAP 3m', short: '3m', desc: 'Incrocio EMA9/VWAP sul 3m confermato in chiusura. Uscita quando una candela chiude oltre l’EMA9.' },
  { id: 'trend_1h', name: 'Trend 1h', short: '1h', desc: 'Incrocio EMA/VWAP sull’1h confermato in chiusura, solo a favore del trend (EMA lunga) e con il VWAP inclinato nello stesso verso. Uscita con stop mobile: parte a N×ATR(14) dall’ingresso e a ogni chiusura dell’ora segue il prezzo a N×ATR dal massimo (long) o dal minimo (short) raggiunto, mai all’indietro (N = 2 di default).' },
  { id: 'soldiers_15m', name: '3 soldati/corvi 15m', short: '15m', desc: 'Three White Soldiers (long) o Three Black Crows (short) sulle candele da 15 minuti: tre candele forti dello stesso colore, corpo ≥ 0,6 ATR, ombra contraria ≤ 50%, volume ≥ 1,5× la media. Stop oltre l’estremo delle tre candele, target a 2 volte il rischio.' },
  ...LIB_PROFILES,
]

/** Profili con stop (e target) propri, controllati dallo scanner. */
export const LEVEL_PROFILES = ['trend_1h', 'soldiers_15m', ...LIB_PROFILES.map((p) => p.id)]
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
