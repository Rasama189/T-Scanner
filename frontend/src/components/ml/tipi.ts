// Forma dei dati che la scheda riceve dal modulo ML (ml/vivo/api.py).
export type Conto = 'principale' | 'esplorazione'
/** ts, apertura, massimo, minimo, chiusura */
export type Candela = [number, number, number, number, number]
export type MotivoUscita = 'stop' | 'target' | 'modello' | 'fermo' | 'tempo' | 'fuori listino'
export type MotivoScarto = 'preso' | 'poco' | 'doppio' | 'posti' | 'valore' | 'liquidita' | 'borsa' | 'tardi' | 'sospeso' | 'storia' | 'attesa'

export interface Voce { gruppo: string; nome: string; r: number; soprattutto: string }
export interface Decisione { t: number; residuo: number; target: number }
export interface Trade {
  id: number
  conto: Conto
  asset: string
  lato: 1 | -1
  fonte: string
  rif: string
  t0: number
  ingresso: number
  stop: number
  target0: number | null
  /** soldi persi se tocca lo stop, prima dei costi */
  rischio: number
  valore: number
  atteso: number
  prob: number
  motivi: { base: number; voci: Voce[] }
  decisioni: Decisione[]
  candele: Candela[]
  ora_r: number
  uscita: { t: number; prezzo: number; motivo: MotivoUscita; r: number; costi: number; funding: number } | null
  controllo: { t: number; motivo: MotivoUscita; r: number } | null
  ricostruito?: boolean
  /** falso: su questo trade vale l'uscita semplice, senza target */
  usa_modello?: boolean
}
export interface Occasione {
  t: number; asset: string; lato: 1 | -1; fonte: string; atteso: number; prob: number
  conto: Conto | null; motivo: MotivoScarto; id: number | null
}
export interface StatoConto { capitale: number; iniziale: number; chiusi: number; vinti: number; curva: [number, number][] }
export interface Criterio { nome: string; serve: string; ottenuto: string; passa: boolean }
export interface TuoTrade { t: number; asset: string; lato: 1 | -1; atteso: number; prob: number; r: number | null }
export interface Versione { nome: string; nata: number; esempi: number; dal: number; al: number; note: string[]; in_uso: boolean }
export interface Alternativa { sl: number; prob: number; netto: number; costo: number }
export interface Parere {
  inst: string; asset: string; classe: string; lato: 1 | -1; prezzo: number; sl: number; tp: number | null; rischio: number; atr: number
  prob: number; caso: number | null; lordo: number; costo: number; netto: number; sl_atr: number; tp_atr: number | null; rapporto: number | null
  fuori_misura: boolean; reale: { dichiarata: number; reale: number; trade: number }; utile: boolean; alto: number; basso: number; provati: number
  motivi: { base: number; voci: Voce[] } | null; alternative: Alternativa[]; candela: number
}
export interface DatiML {
  ora: number
  inizio: number
  stato: 'IN TEST' | 'NON SUPERATO' | 'IN OSSERVAZIONE' | 'VALIDATO' | 'SOSPESO'
  perche_sospeso: string | null
  posti: number
  conti: Record<Conto, StatoConto>
  trade: Trade[]
  occasioni: Occasione[]
  /** ts, conto, casuali peggiori 5%, metà, migliori 5% */
  storico: { curva: [number, number, number, number, number][] }
  casuali_vivo: [number, number, number][] | null
  criteri: { gruppo: string; nome: string; prova: string; voci: Criterio[] }[]
  tentativi: number
  tuoi: { esempio: boolean; voci: TuoTrade[] }
  versioni: Versione[]
  prossimo: string
  calibrazione: { dichiarata: number; reale: number; trade: number }[]
  importanza: { nome: string; quota: number }[]
  salute: { voci: { testo: string; ok: boolean }[] }
}
