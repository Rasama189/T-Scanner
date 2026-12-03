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

/** Triple RSI sul giornaliero, solo long (stesse regole di backend/scanner/triple_rsi.py). */
export const TRSI_PROFILES: { id: string; name: string; short: string; pill: string; desc: string; stats: LibStats }[] = [
  {
    id: 'trsi_crypto', name: 'Triple RSI crypto 1D', short: 'RSI 1D', pill: 'Triple RSI crypto',
    desc: 'Solo perpetual crypto, candele giornaliere UTC, solo long. Ingresso alla chiusura del giorno quando l’RSI(3) è sotto 35 ed è sceso per 3 giorni di fila, con il prezzo sopra la SMA150. Uscita alla prima tra: RSI(3) sopra 70 in chiusura, target a 2 ATR, stop mobile a 3 ATR dalla chiusura più alta raggiunta (aggiornato a ogni chiusura del giorno).',
    stats: { robust: true, is: 'BTC 2018–23: 30 trade, win 80%, PF 5,6', oos: 'BTC 2024–26: 23 trade, win 83%, PF 4,2; in tutto CAGR 21%, drawdown 16%, investito il 10% del tempo (campione piccolo)' },
  },
  {
    id: 'trsi_stock', name: 'Triple RSI azioni 1D', short: 'RSI az. 1D', pill: 'Triple RSI azioni',
    desc: 'Solo perpetual azionari OKX, candele giornaliere dei giorni feriali (il weekend non conta), solo long. Ingresso alla chiusura quando l’RSI(5) è sotto 20, è sceso per 3 giorni di fila e 3 giorni prima era sotto 60. Nessuno stop: uscita alla chiusura del giorno in cui l’RSI(5) torna sopra 60.',
    stats: { robust: true, is: '213 titoli, 2010–19: PF 1,7, win 70%', oos: '2020–26: PF 1,62 su 4036 trade, win 69%, +2% a trade; dati OKX 2026: PF 2,0. Titoli scelti da OKX perché saliti: rendimenti gonfiati' },
  },
]

export const PROFILES: { id: ProfileId; name: string; short: string; desc: string; pill?: string; stats?: LibStats }[] = [
  { id: 'ema_vwap_3m', name: 'EMA9/VWAP 3m', short: '3m', desc: 'Incrocio EMA9/VWAP sul 3m confermato in chiusura. Uscita quando una candela chiude oltre l’EMA9.' },
  { id: 'trend_1h', name: 'Trend 1h', short: '1h', desc: 'Incrocio EMA/VWAP sull’1h confermato in chiusura, solo a favore del trend (EMA lunga) e con il VWAP inclinato nello stesso verso. Uscita con stop mobile: parte a N×ATR(14) dall’ingresso e a ogni chiusura dell’ora segue il prezzo a N×ATR dal massimo (long) o dal minimo (short) raggiunto, mai all’indietro (N = 2 di default).' },
  { id: 'soldiers_15m', name: '3 soldati/corvi 15m', short: '15m', desc: 'Three White Soldiers (long) o Three Black Crows (short) sulle candele da 15 minuti: tre candele forti dello stesso colore, corpo ≥ 0,6 ATR, ombra contraria ≤ 50%, volume ≥ 1,5× la media. Stop oltre l’estremo delle tre candele, target a 2 volte il rischio.' },
  ...LIB_PROFILES,
  ...TRSI_PROFILES,
]

/** Profili con regole d'uscita proprie (stop, target, RSI), controllate dallo scanner. */
export const LEVEL_PROFILES = ['trend_1h', 'soldiers_15m', ...LIB_PROFILES.map((p) => p.id), ...TRSI_PROFILES.map((p) => p.id)]
export const isTrsi = (id?: string) => !!id && id.startsWith('trsi_')
export const profileShort = (id?: string) => PROFILES.find((p) => p.id === id)?.short

export const profileName = (id?: string) => PROFILES.find((p) => p.id === id)?.name ?? 'EMA9/VWAP 3m'

/** Descrizione del segnale di uscita di una posizione seguita. */
export function exitText(t: Tracked): string {
  const r = t.exit_reason
  if (r && r.startsWith('stop mobile')) return `Stop mobile toccato a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  if (r && r.startsWith('stop')) return `Stop toccato a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  if (r && r.startsWith('target')) return `Target raggiunto a ${px(t.exit_signal_px)}${r.includes('gap') ? ' (in gap)' : ''}`
  if (r && r.startsWith('RSI')) return `${r} alla chiusura del giorno, a ${px(t.exit_signal_px)}`
  return `Chiusura a ${px(t.exit_signal_px)} oltre l’EMA9`
}

/** Livelli del Trend 1h in breve: stop mobile, oppure stop e target fissi. */
export function levelsText(t: Pick<Tracked, 'stop' | 'target'>): string {
  if (t.stop == null) return 'uscita sull’RSI giornaliero'
  return t.target == null ? `stop mobile ${px(t.stop)}` : `stop ${px(t.stop)} · target ${px(t.target)}`
}

/** Cosa fa lo scanner dopo "Entrato" su questa posizione. */
export function exitRule(t: Pick<Tracked, 'profile' | 'stop' | 'target'>): string {
  if (t.profile === 'trsi_stock') return 'Ti avviso alla chiusura del giorno in cui l’RSI(5) torna sopra 60.'
  if (t.profile === 'trsi_crypto' && t.stop != null) {
    return `Ti avviso al target (${px(t.target)}), allo stop mobile (${px(t.stop)}, lo alzo a ogni chiusura del giorno) o quando l’RSI(3) chiude sopra 70.`
  }
  if (t.profile && LEVEL_PROFILES.includes(t.profile) && t.stop != null) {
    return t.target == null
      ? `Stop mobile a ${px(t.stop)}: a ogni chiusura dell’ora lo avvicino seguendo il prezzo e ti avviso quando viene toccato.`
      : `Ti avviso allo stop (${px(t.stop)}) o al target (${px(t.target)}).`
  }
  return 'Ti avviso quando una candela chiude oltre l’EMA9.'
}
