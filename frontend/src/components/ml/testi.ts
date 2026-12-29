// Le frasi della scheda: tutto ciò che il modello decide, detto in italiano semplice.
import { ddhhmm, num, px, signed } from '../../lib/format'
import { profileName } from '../../lib/profiles'
import type { DatiML, MotivoScarto, MotivoUscita, Trade } from './tipi'

/** Zero senza segno: mai "−0,00 R". */
export const R = (v: number, d = 2) => `${signed(Math.abs(v) < 0.5 / 10 ** d ? 0 : v, d)} R`
const intero = new Intl.NumberFormat('it-IT', { maximumFractionDigits: 0, useGrouping: 'always' })
/** Sempre col punto delle migliaia: 9.848, non 9848. */
export const mila = (v: number) => intero.format(v)
export const usd = (v: number, d = 0) => (d ? `${signed(v, d)} $` : `${Math.round(v) > 0 ? '+' : Math.round(v) < 0 ? '−' : ''}${mila(Math.abs(Math.round(v)))} $`)
export function durata(ms: number) {
  const m = Math.max(1, Math.round(ms / 60000)), h = Math.floor(m / 60)
  if (h < 1) return m === 1 ? '1 minuto' : `${m} minuti`
  if (h < 48) return h === 1 ? '1 ora' : `${h} ore`
  return `${Math.round(h / 24)} giorni`
}
export const verso = (lato: 1 | -1) => (lato > 0 ? 'long' : 'short')
export const segnale = (fonte: string) => profileName(fonte)
export const perc = (v: number, d = 0) => `${num(v * 100, d)}%`

/** Con rischi piccoli servono i centesimi, altrimenti si legge solo 0 $. */
export const centesimi = (rischio: number) => (rischio < 100 ? 2 : 0)
/** Soldi e R sempre insieme: "+12 $ (+0,12 R)". */
export const soldi = (r: number, rischio: number) => `${usd(r * rischio, centesimi(rischio))} (${R(r)})`

export const SCARTO: Record<MotivoScarto, { breve: string; lungo: string }> = {
  preso: { breve: 'Presa', lungo: 'Il guadagno atteso copriva i costi e c’era posto.' },
  poco: { breve: 'Guadagno atteso troppo basso', lungo: 'Tolti i costi si aspettava meno di 0,05 R: il conto principale non apre.' },
  doppio: { breve: 'Asset già aperto', lungo: 'C’era già un trade su questo asset: se ne tiene uno solo.' },
  posti: { breve: 'Posti finiti', lungo: 'Il conto principale aveva già 5 trade aperti.' },
  valore: { breve: 'Troppo valore in gioco', lungo: 'Con questo trade le posizioni avrebbero superato 3 volte il capitale.' },
  liquidita: { breve: 'Scambiato troppo poco', lungo: 'Volume o spread fuori dai limiti del conto principale.' },
  borsa: { breve: 'Borsa chiusa', lungo: 'Azioni ed ETF si aprono solo a borsa aperta.' },
  tardi: { breve: 'Vista troppo tardi', lungo: 'Erano passati più di 15 minuti dal segnale, per esempio perché il modulo era spento.' },
  sospeso: { breve: 'Modulo sospeso', lungo: 'I dati non erano affidabili: nessun nuovo ingresso.' },
  attesa: { breve: 'Aspetta l’apertura', lungo: 'Il segnale è arrivato a borsa chiusa: decide appena riapre.' },
  storia: { breve: 'Storia troppo corta', lungo: 'Meno di 6 mesi di dati, oppure un prezzo che non segue bene il titolo.' },
}

export function comeUscito(motivo: MotivoUscita, r: number): string {
  if (motivo === 'stop') return 'Il prezzo ha toccato lo stop.'
  if (motivo === 'target') return r >= 0 ? 'Il prezzo ha raggiunto il target.' : 'Il modello aveva abbassato il target sotto l’ingresso per limitare la perdita, e il prezzo lo ha toccato.'
  if (motivo === 'modello') return 'Il modello ha chiuso: da lì in poi si aspettava di perdere.'
  if (motivo === 'fermo') return 'Per 48 ore il prezzo non ha fatto un nuovo miglior livello.'
  if (motivo === 'tempo') return 'È arrivato al limite di 10 giorni.'
  return 'L’asset è stato tolto dal listino.'
}

export const USCITA: Record<MotivoUscita, string> = { stop: 'Stop', target: 'Target', modello: 'Chiuso dal modello', fermo: 'Fermo da 48 ore', tempo: '10 giorni', 'fuori listino': 'Fuori listino' }

const conta = (n: number, uno: string, tanti: string) => (n === 0 ? `nessun ${uno}` : n === 1 ? `1 ${uno}` : `${n} ${tanti}`)

export function fraseAdesso(d: DatiML): [string, string] {
  const n = (c: string) => d.trade.filter((t) => t.conto === c && !t.uscita).length
  const p = n('principale')
  const prese = d.occasioni.filter((o) => o.conto === 'principale').length
  const tot = d.occasioni.length
  const e = n('esplorazione')
  const prima = p + e === 0 ? 'Non ho trade aperti: aspetto un’occasione che valga la pena.'
    : p === 0 ? `Nel conto principale non ho trade aperti. In esplorazione ne seguo ${e}.`
      : `Sto seguendo ${conta(p, 'trade', 'trade')} nel conto principale${e ? ` e ${e} in esplorazione` : ''}.`
  if (d.stato === 'SOSPESO') return [prima, `Per ora non apro niente di nuovo: ${d.perche_sospeso ?? 'i dati non sono affidabili'}. I trade aperti restano seguiti.`]
  const valutate = tot === 0 ? 'Nelle ultime 24 ore non è arrivata nessuna occasione.' : `Nelle ultime 24 ore ho valutato ${conta(tot, 'occasione', 'occasioni')} e per il conto principale ${prese === 0 ? 'non ne ho presa nessuna' : prese === 1 ? 'ne ho presa una' : `ne ho prese ${prese}`}.`
  return [prima, valutate + (p >= d.posti ? ' È pieno: finché un trade non si chiude non ne apre altri.' : '')]
}

export function fraseTrade(t: Trade): string {
  return `${t.lato > 0 ? 'Long' : 'Short'} su ${t.asset} a ${px(t.ingresso)}, il ${ddhhmm(t.t0).replace(', ', ' alle ')}. L’occasione veniva dal segnale ${segnale(t.fonte)}.`
}

/** Le parole per il giudizio all'ingresso: l'atteso è una media, la probabilità dice quanto spesso chiude in utile. */
export function frasePerche(t: Trade): string {
  const chance = `chiude in utile circa ${Math.round(t.prob * 100)} volte su 100`
  if (t.conto === 'esplorazione') return `Il giudice lo aveva scartato (si aspettava ${soldi(t.atteso, t.rischio)}). Il conto esplorazione lo ha preso lo stesso, scelto a caso, per controllare se il giudice sbaglia.`
  return `In media un trade così rende ${soldi(t.atteso, t.rischio)} dopo i costi: ${chance}, ma quando vince guadagna più di quanto rischia.`
}

export interface Tappa { t: number; titolo: string; testo: string; forte?: boolean }

/** I momenti che contano: ingresso, spostamenti di target di almeno mezzo R, uscita. */
export function tappe(t: Trade): Tappa[] {
  const rischioPx = Math.abs(t.ingresso - t.stop)
  const out: Tappa[] = [{ t: t.t0, titolo: 'Ingresso', testo: `Stop a ${px(t.stop)}${t.target0 ? `, target a ${px(t.target0)}` : ''}. Rischia ${mila(t.rischio)} $.`, forte: true }]
  let noto = t.target0
  const mosse: Tappa[] = []
  for (const d of t.decisioni) {
    if (noto == null) { noto = d.target; continue }
    const delta = (t.lato * (d.target - noto)) / rischioPx
    if (Math.abs(delta) >= 0.5) {
      mosse.push({ t: d.t, titolo: delta > 0 ? 'Target più lontano' : 'Target più vicino', testo: `Da ${px(noto)} a ${px(d.target)}: ora si aspetta ${delta > 0 ? 'più' : 'meno'} strada.` })
      noto = d.target
    }
  }
  if (mosse.length > 5) out.push(...mosse.slice(0, 2), { t: mosse[2].t, titolo: 'Altri spostamenti', testo: `Ha mosso il target altre ${mosse.length - 4} volte.` }, ...mosse.slice(-2))
  else out.push(...mosse)
  if (t.uscita) out.push({ t: t.uscita.t, titolo: `Uscita a ${px(t.uscita.prezzo)}`, testo: `${comeUscito(t.uscita.motivo, t.uscita.r)} Risultato ${soldi(t.uscita.r, t.rischio)}, costi compresi.`, forte: true })
  else {
    const u = t.decisioni.at(-1)
    if (t.usa_modello === false) out.push({ t: t.t0, titolo: 'In corso', testo: 'Esce allo stop, dopo 48 ore senza progressi o dopo 10 giorni.', forte: true })
    else if (u) out.push({ t: u.t, titolo: 'Ultimo controllo', testo: `Restare vale ancora ${soldi(u.residuo, t.rischio)}: tiene aperto.`, forte: true })
  }
  return out
}

export const GLOSSARIO: Record<string, string> = {
  R: 'Una R è quanto si rischia in un trade, cioè la perdita se tocca lo stop. +2 R vuol dire guadagnare il doppio di quanto si rischiava.',
  atteso: 'Quanto rende in media un trade con queste caratteristiche, tolti i costi. È una media su tanti trade: il singolo può andare molto diversamente.',
  stop: 'Prezzo a cui il trade si chiude in perdita. Sta a 2 ATR dall’ingresso, cioè due volte il movimento medio di una candela.',
  target: 'Fin dove il modello pensa che il prezzo possa spingersi. Un trade simile su quattro ci arriva o lo supera. Lo ricalcola a ogni candela chiusa.',
  esplorazione: 'Prende a caso, con un rischio quattro volte più piccolo, occasioni che il conto principale ha scartato. Serve a scoprire se il giudice scarta quelle buone.',
  casuali: 'Lo stesso numero di trade, sugli stessi asset e nella stessa direzione, ma entrando in un momento qualunque. Se il modulo non fa meglio, il merito è del mercato.',
  controllo: 'Lo stesso trade con l’uscita semplice: stop a 2 ATR e chiusura dopo 48 ore senza progressi. Serve a vedere se le uscite del modello aiutano davvero.',
  sigillo: 'Gli ultimi mesi di dati, messi da parte e mai guardati. Si aprono una volta sola, quando il giudice supera tutti i criteri.',
}
