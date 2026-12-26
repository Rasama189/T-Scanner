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
