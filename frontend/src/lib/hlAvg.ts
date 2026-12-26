// Canale medio: media dei minimi e media dei massimi per ogni candela del grafico, sul timeframe del grafico, dall'inizio
// della sessione o su un altro timeframe. Ogni valore usa solo dati già noti alla fine di quella candela.
// Senza import, così si può provare da solo.
export interface HlCandle { ts: number; h: number; l: number }
export type HlBar = [number, number, number] // apertura, massimo, minimo di una candela chiusa
export interface HlLines { lo: number[]; hi: number[] }

const DAY = 86_400_000

const blank = (n: number): HlLines => ({ lo: new Array<number>(n).fill(NaN), hi: new Array<number>(n).fill(NaN) })

/** Le candele del timeframe T si ricavano da quelle del grafico? Altrimenti (più corto, o 5m su un grafico 3m) servono le sue. */
export const fromChart = (B: number, T: number) => T >= B && T % B === 0

/** Prima candela di T di cui il grafico ha tutte le parti: quelle prima vanno chieste a parte. */
export const firstFull = (cs: HlCandle[], T: number) => Math.ceil(cs[0].ts / T) * T

/** Media dall'inizio della sessione (00:00 UTC). La sessione di cui manca l'inizio resta vuota. */
export function hlSession(cs: HlCandle[]): HlLines {
  const out = blank(cs.length)
  let sess = -1
  let n = 0
  let lo = 0
  let hi = 0
  for (let i = 0; i < cs.length; i++) {
    const s = cs[i].ts - (cs[i].ts % DAY)
    if (s !== sess) {
      sess = s
      n = lo = hi = 0
      if (i === 0 && cs[0].ts !== s) n = NaN
    }
    n++
    lo += cs[i].l
    hi += cs[i].h
    out.lo[i] = lo / n
    out.hi[i] = hi / n
  }
  return out
}

/** Media delle ultime n candele di T, multiplo del timeframe del grafico: n-1 chiuse più quella in corso, com'era alla
 * fine di ogni candela del grafico. `older` = candele chiuse di T prima di quelle che il grafico copre per intero. */
export function hlHigher(cs: HlCandle[], T: number, n: number, older: HlBar[]): HlLines {
  const out = blank(cs.length)
  if (!cs.length) return out
  const f0 = firstFull(cs, T)
  const closed = older.filter((b) => b[0] < f0)
  let lo = 0
  let hi = 0
  for (const b of closed.slice(-(n - 1) || closed.length)) {
    hi += b[1]
    lo += b[2]
  }
  const add = (b: HlBar) => {
    closed.push(b)
    hi += b[1]
    lo += b[2]
    if (closed.length > n - 1) {
      const old = closed[closed.length - n]
      hi -= old[1]
      lo -= old[2]
    }
  }
  let cur: HlBar | null = null
  for (let i = 0; i < cs.length; i++) {
    const c = cs[i]
    if (c.ts < f0) continue
    const b0 = c.ts - (c.ts % T)
    if (!cur || cur[0] !== b0) {
      if (cur) add(cur)
      cur = [b0, c.h, c.l]
    } else {
      cur[1] = Math.max(cur[1], c.h)
      cur[2] = Math.min(cur[2], c.l)
    }
    if (closed.length < n - 1) continue
    out.hi[i] = (hi + cur[1]) / n
    out.lo[i] = (lo + cur[2]) / n
  }
  return out
}

/** Media delle ultime n candele chiuse di T entro la fine di ogni candela del grafico (B = durata di quelle del grafico). */
export function hlClosed(cs: HlCandle[], B: number, T: number, n: number, bars: HlBar[]): HlLines {
  const out = blank(cs.length)
  let lo = 0
  let hi = 0
  let j = 0
  for (let i = 0; i < cs.length; i++) {
    const end = cs[i].ts + B
    let fresh = false
    for (; j < bars.length && bars[j][0] + T <= end; j++) {
      hi += bars[j][1]
      lo += bars[j][2]
      if (j >= n) {
        hi -= bars[j - n][1]
        lo -= bars[j - n][2]
      }
      fresh = true
    }
    // senza candele nuove da più di una candela del grafico i dati non coprono questo tratto
    if (j < n || (!fresh && end - (bars[j - 1][0] + T) > Math.max(B, T))) continue
    out.hi[i] = hi / n
    out.lo[i] = lo / n
  }
  return out
}

export interface HlSigCandle { c: number; vol: number; confirm: boolean }

/** Segnali del canale. dir 1 = long: la candela chiude sopra `line` (media dei massimi) mentre la precedente no;
 * dir -1 = short: chiude sotto `line` (media dei minimi). Su quella candela di rottura o su una delle `after` successive
 * il volume supera `mult` volte la media delle `volN` candele prima di lei. Conta la prima candela che lo fa, una per
 * rottura; se il prezzo richiude dall'altra parte della linea la rottura è finita.
 * Solo candele chiuse: un segnale comparso non sparisce. Dà gli indici delle candele. */
export function hlSignals(cs: HlSigCandle[], line: number[], dir: 1 | -1, after: number, volN: number, mult: number): number[] {
  const out: number[] = []
  let sum = 0 // volume delle volN candele prima di i
  let left = 0 // candele in cui la rottura vale ancora, compresa questa
  for (let i = 0; i < cs.length; i++) {
    const c = cs[i]
    if (!c.confirm) break
    const broken = (c.c - line[i]) * dir > 0
    if (!broken) left = 0
    else if (i && (cs[i - 1].c - line[i - 1]) * dir <= 0) left = after + 1
    if (left > 0) {
      if (i >= volN && c.vol > (sum / volN) * mult) {
        out.push(i)
        left = 0
      } else left--
    }
    sum += c.vol
    if (i >= volN) sum -= cs[i - volN].vol
  }
  return out
}

/** Bordo esterno di più linee: la più alta (dir 1) o la più bassa (dir -1) a ogni candela. Vuoto dove ne manca una. */
export function hlOuter(lines: number[][], dir: 1 | -1): number[] {
  return lines[0].map((_, i) => (dir > 0 ? Math.max : Math.min)(...lines.map((s) => s[i])))
}

/** Un'operazione alla volta: da un segnale fino alla sua uscita gli altri segnali si scartano. Un long si chiude quando una
 * candela chiude di nuovo sotto `up` (la media dei massimi scelta per l'uscita), uno short quando chiude sopra `dn` (dei
 * minimi); sulla candela d'uscita può già partire il segnale contrario. `state` = cosa resta aperto dopo ogni candela. */
export function hlTrades(cs: HlSigCandle[], up: number[], dn: number[], longs: number[], shorts: number[]) {
  const state = new Array<number>(cs.length).fill(0)
  const exits: { i: number; dir: number }[] = []
  const entries: { i: number; dir: number }[] = []
  const at = new Map<number, number>([...longs.map((i): [number, number] => [i, 1]), ...shorts.map((i): [number, number] => [i, -1])])
  let dir = 0
  for (let i = 0; i < cs.length; i++) {
    if (cs[i].confirm && (dir > 0 ? cs[i].c < up[i] : dir < 0 && cs[i].c > dn[i])) {
      exits.push({ i, dir })
      dir = 0
    }
    const s = at.get(i)
    if (!dir && s) {
      dir = s
      entries.push({ i, dir })
    }
    state[i] = dir
  }
  return { state, exits, entries }
}
