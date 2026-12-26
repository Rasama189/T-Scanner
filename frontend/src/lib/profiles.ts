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
    id: 'alphatrend_4h', name: 'AlphaTrend 4h', short: 'AT 4h', pill: 'AlphaTrend 4h',
    desc: 'AlphaTrend (moltiplicatore 1,0, periodo 42, MFI) sulle candele da 4 ore, solo sulle 100 crypto più scambiate nelle 24 ore. Long al BUY e short al SELL, solo dal lato giusto dell’EMA200. Uscita con stop mobile: parte a 4×ATR(14) dall’ingresso e a ogni chiusura delle 4 ore segue il massimo (long) o il minimo (short) raggiunto, mai all’indietro. Target a 8×ATR, cioè 2 volte il rischio: lo raggiunge circa un trade su 7, gli altri escono sullo stop mobile. Un target più vicino nel test peggiorava la strategia.',
    stats: { robust: true, is: 'PF 1,35 su 3810 trade (tutte le crypto OKX, dic 2024 – dic 2025)', oos: 'PF 1,30 su 4926 trade (2026), win 40%, 7 trimestri su 8 e 170 crypto su 270 in utile; funding escluso. Numeri senza target: con il target a 8 ATR il risultato medio è lo stesso (169 crypto, 2022–26, costi doppi: PF 1,19 contro 1,16)' },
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
    desc: 'Solo perpetual azionari OKX, candele giornaliere dei giorni feriali (il weekend non conta), solo long. Ingresso alla chiusura quando l’RSI(5) è sotto 20, è sceso per 3 giorni di fila e 3 giorni prima era sotto 60. Uscita alla prima tra: RSI(5) sopra 60 in chiusura, target a 2 ATR, stop fisso a 5 ATR dall’ingresso, ma mai oltre il 20% (sui titoli molto volatili 5 ATR arrivava al −70%). Lo stop è largo apposta (di solito il 15–20%): la strategia compra mentre il titolo scende e uno stop vicino la butta fuori prima del rimbalzo. Va quindi usata con leva bassa.',
    stats: { robust: true, is: '216 titoli, 2010–19: PF 1,46, win 71%', oos: '2020–26 con il tetto allo stop al 20%: PF 1,32 su 4688 trade, win 68%, +1,3% a trade, l’1% peggiore −28% (senza tetto PF 1,47 ma −51%); dati OKX 2026: PF 1,6. Titoli scelti da OKX perché saliti: rendimenti gonfiati' },
  },
]

/** Profili tolti dalla dashboard: i nomi servono ancora per segnali e posizioni vecchie. */
const RETIRED: Record<string, string> = {
  ema_vwap_3m: 'EMA9/VWAP 3m', ribbon_1h: 'Ventaglio EMA 1h', breakout_1h: 'Breakout 1h', pullback_1h: 'Pullback al VWAP 1h',
  ib_ny_15m: 'Initial balance NY 15m', bigtrades_1h: 'Big trades 1h', cvd_div_15m: 'Divergenza CVD 15m',
  absorption_15m: 'Assorbimento 15m', va_reentry_15m: 'Rientro value area 15m',
}

export const PROFILES: { id: ProfileId; name: string; short: string; desc: string; pill?: string; stats?: LibStats }[] = [
  { id: 'trend_1h', name: 'Trend 1h', short: '1h', desc: 'Incrocio EMA/VWAP sull’1h confermato in chiusura, solo a favore del trend (EMA lunga) e con il VWAP inclinato nello stesso verso. Uscita con stop mobile: parte a N×ATR(14) dall’ingresso e a ogni chiusura dell’ora segue il prezzo a N×ATR dal massimo (long) o dal minimo (short) raggiunto, mai all’indietro (N = 2 di default).' },
  { id: 'soldiers_15m', name: '3 soldati/corvi 15m', short: '15m', desc: 'Three White Soldiers (long) o Three Black Crows (short) sulle candele da 15 minuti: tre candele forti dello stesso colore, corpo ≥ 0,6 ATR, ombra contraria ≤ 50%, volume ≥ 1,5× la media. Stop oltre l’estremo delle tre candele, target a 2 volte il rischio.' },
  ...LIB_PROFILES,
  ...TRSI_PROFILES,
]

/** Profili con regole d'uscita proprie (stop, target, RSI), controllate dallo scanner. */
export const LEVEL_PROFILES = ['trend_1h', 'soldiers_15m', ...LIB_PROFILES.map((p) => p.id), ...TRSI_PROFILES.map((p) => p.id)]
/** Profili con lo stop mobile anche quando il segnale ha un target. */
export const trailsWithTarget = (id?: string) => id === 'trsi_crypto' || id === 'alphatrend_4h'
export const isTrsi = (id?: string) => !!id && id.startsWith('trsi_')
export const profileShort = (id?: string) => PROFILES.find((p) => p.id === id)?.short

export const profileName = (id?: string) => PROFILES.find((p) => p.id === id)?.name ?? RETIRED[id ?? 'ema_vwap_3m'] ?? 'EMA9/VWAP 3m'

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
export function levelsText(t: Pick<Tracked, 'profile' | 'stop' | 'target'>): string {
  if (t.stop == null) return 'uscita sull’RSI giornaliero'
  return t.target == null ? `stop mobile ${px(t.stop)}` : `${trailsWithTarget(t.profile) ? 'stop mobile' : 'stop'} ${px(t.stop)} · target ${px(t.target)}`
}

/** Cosa fa lo scanner dopo "Entrato" su questa posizione. */
export function exitRule(t: Pick<Tracked, 'profile' | 'stop' | 'target'>): string {
  if (t.profile === 'trsi_stock') {
    return t.stop != null && t.target != null
      ? `Ti avviso al target (${px(t.target)}), allo stop (${px(t.stop)}) o quando l’RSI(5) chiude sopra 60.`
      : 'Ti avviso alla chiusura del giorno in cui l’RSI(5) torna sopra 60.'
  }
  if (t.profile === 'trsi_crypto' && t.stop != null) {
    return `Ti avviso al target (${px(t.target)}), allo stop mobile (${px(t.stop)}, lo alzo a ogni chiusura del giorno) o quando l’RSI(3) chiude sopra 70.`
  }
  if (t.profile === 'alphatrend_4h' && t.stop != null && t.target != null) {
    return `Ti avviso al target (${px(t.target)}) o allo stop mobile (${px(t.stop)}, lo avvicino a ogni chiusura delle 4 ore).`
  }
  if (t.profile && LEVEL_PROFILES.includes(t.profile) && t.stop != null) {
    return t.target == null
      ? `Stop mobile a ${px(t.stop)}: a ogni chiusura ${t.profile === 'alphatrend_4h' ? 'delle 4 ore' : 'dell’ora'} lo avvicino seguendo il prezzo e ti avviso quando viene toccato.`
      : `Ti avviso allo stop (${px(t.stop)}) o al target (${px(t.target)}).`
  }
  if (t.profile === 'manual') return 'Posizione aperta senza un segnale dello scanner: nessun avviso di uscita.'
  return 'Ti avviso quando una candela chiude oltre l’EMA9.'
}
