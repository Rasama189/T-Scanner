// Canale medio: media dei minimi e media dei massimi per ogni candela del grafico, sul timeframe del grafico, dall'inizio
// della sessione o su un altro timeframe. Ogni valore usa solo dati già noti alla fine di quella candela.
// Senza import, così si può provare da solo.
export interface HlCandle { ts: number; h: number; l: number }
export type HlBar = [number, number, number, number?, number?, number?] // inizio, massimo, minimo, chiusura, volume, apertura di una candela chiusa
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

/** ATR a 14 candele (media di Wilder): quanto si muove di solito il prezzo in una candela. */
export function hlAtr(cs: (HlCandle & { c: number })[]): number[] {
  let a = 0
  return cs.map((c, i) => {
    const p = i ? cs[i - 1].c : c.c
    const t = Math.max(c.h, p) - Math.min(c.l, p)
    return (a = i ? a + (t - a) / 14 : t)
  })
}

/** Linea di uscita spostata di `k` ATR dalla parte opposta al trade (più in basso per un long, più in alto per uno short).
 * Conta l'ATR della candela prima, già chiusa. */
export const hlShift = (line: number[], atr: number[], dir: 1 | -1, k: number) => (k ? line.map((v, i) => v - dir * k * (atr[i - 1] ?? NaN)) : line)

/** Un'operazione alla volta: da un segnale fino alla sua uscita gli altri segnali si scartano. Un long si chiude quando una
 * candela chiude di nuovo sotto `up` (la media dei massimi scelta per l'uscita), uno short quando chiude sopra `dn` (dei
 * minimi); sulla candela d'uscita può già partire il segnale contrario. `state` = cosa resta aperto dopo ogni candela.
 * Con `touch` (prezzo del tocco per candela, da hlTouches) basta toccare la linea, anche a candela ancora aperta.
 * `grace` = nelle prime candele del trade il tocco non basta, serve la chiusura oltre la linea.
 * `sl` = stop loss a `sl` ATR dal prezzo di entrata (0 = nessuno): vale dalla prima candela e chiude il trade se arriva prima.
 * `again` = rientro: se dopo un'uscita al tocco il prezzo chiude ancora oltre tutte le linee (`top` la più alta, `bot` la più
 * bassa) e ci resta, la prima candela successiva con volume sopra la media dà un nuovo segnale senza un'altra rottura. */
export function hlTrades(cs: (HlCandle & HlSigCandle & { o: number })[], up: number[], dn: number[], longs: number[], shorts: number[], touch?: { up: number[]; dn: number[] },
  again?: { top: number[]; bot: number[]; volN: number; mult: number; long: boolean; short: boolean }, grace = 0, sl = 0) {
  const state = new Array<number>(cs.length).fill(0)
  const exits: { i: number; dir: number; px?: number; sl?: number }[] = []
  const entries: { i: number; dir: number; sl?: number }[] = []
  const atr = sl ? hlAtr(cs) : []
  let stop = NaN
  const at = new Map<number, number>([...longs.map((i): [number, number] => [i, 1]), ...shorts.map((i): [number, number] => [i, -1])])
  let dir = 0
  let first = 0 // prima candela del trade
  let back = 0 // verso del trade appena chiuso, finché il prezzo resta oltre tutte le linee
  let out = -1 // candela di quell'uscita
  for (let i = 0; i < cs.length; i++) {
    const tch = touch && i - first >= grace
    const px = tch && dir ? (dir > 0 ? touch.up : touch.dn)[i] : NaN
    if (dir && i >= first && (dir > 0 ? cs[i].l <= stop : cs[i].h >= stop) && !((px - stop) * dir >= 0)) {
      // se la candela arriva sia allo stop sia alla linea, viene prima il livello più vicino al prezzo
      exits.push({ i, dir, px: dir > 0 ? Math.min(cs[i].o, stop) : Math.max(cs[i].o, stop), sl: stop })
      back = again && (dir > 0 ? again.long : again.short) ? dir : 0
      out = i
      dir = 0
    } else if (!isNaN(px)) {
      exits.push({ i, dir, px })
      back = again && (dir > 0 ? again.long : again.short) ? dir : 0
      out = i
      dir = 0
    } else if (!tch && cs[i].confirm && (dir > 0 ? cs[i].c < up[i] : dir < 0 && cs[i].c > dn[i])) {
      exits.push({ i, dir })
      dir = 0
    }
    if (back && again && !(cs[i].confirm && (back > 0 ? cs[i].c > again.top[i] : cs[i].c < again.bot[i]))) back = 0
    let s = at.get(i)
    if (!s && back && again && i > out && i >= again.volN) {
      let v = 0
      for (let j = i - again.volN; j < i; j++) v += cs[j].vol
      if (cs[i].vol > (v / again.volN) * again.mult) s = back
    }
    if (!dir && s) {
      dir = s
      first = i + 1
      back = 0
      stop = sl ? (cs[i + 1]?.o ?? cs[i].c) - dir * sl * atr[i] : NaN
      entries.push(sl ? { i, dir, sl: stop } : { i, dir })
    }
    state[i] = dir
  }
  return { state, exits, entries }
}

/** Prezzo a cui ogni candela tocca la linea dall'alto (dir 1, media dei massimi: uscita di un long) o dal basso (dir -1,
 * media dei minimi: uscita di uno short); NaN se non la tocca. È il valore della linea, o l'apertura se è già oltre.
 * Se la linea è di un timeframe T più corto del grafico (`bars`, medie di n candele) il tocco si cerca su quelle candele,
 * ognuna con la linea di quel momento: il valore a fine candela del grafico può non essere mai stato toccato.
 * `off` = quanto spostare la linea a ogni candela del grafico (per `line` già spostata non serve). */
export function hlTouches(cs: (HlCandle & { o: number })[], line: number[], dir: 1 | -1, sub?: { B: number; n: number; bars: HlBar[] }, off?: number[]): number[] {
  const out = new Array<number>(cs.length).fill(NaN)
  if (!sub) {
    for (let i = 0; i < cs.length; i++) {
      const v = line[i]
      if (dir > 0 ? cs[i].l <= v : cs[i].h >= v) out[i] = (cs[i].o - v) * dir <= 0 ? cs[i].o : v
    }
    return out
  }
  const { B, n, bars } = sub
  let sum = 0
  let i = 0
  for (let j = 0; j < bars.length; j++) {
    const [ts, h, l] = bars[j]
    sum += dir > 0 ? h : l
    if (j >= n) sum -= bars[j - n][dir > 0 ? 1 : 2]
    if (j < n - 1) continue
    while (i < cs.length && cs[i].ts + B <= ts) i++
    if (i >= cs.length) break
    if (cs[i].ts > ts || !isNaN(out[i])) continue
    const v = sum / n - (off ? off[i] : 0)
    if (dir > 0 ? l <= v : h >= v) out[i] = dir > 0 ? Math.min(v, h) : Math.max(v, l)
  }
  return out
}

/** Una linea letta mentre la candela i del grafico si forma: `ext` = massimo (o minimo) della candela fin lì, `t` = istante. */
export type HlLine = (i: number, ext: number, t: number) => number

/** Linea delle ultime n candele di T, multiplo del timeframe del grafico (come hlHigher). dir 1 = massimi, -1 = minimi. */
export function lineHigher(cs: HlCandle[], T: number, n: number, older: HlBar[], dir: 1 | -1): HlLine {
  const pick = dir > 0 ? Math.max : Math.min
  const sum = new Array<number>(cs.length).fill(NaN) // somma delle n-1 candele di T già chiuse
  const ext = new Array<number>(cs.length).fill(-Infinity * dir) // estremo della candela di T in corso, prima di questa del grafico
  const f0 = firstFull(cs, T)
  const closed = older.filter((b) => b[0] < f0).map((b) => (dir > 0 ? b[1] : b[2]))
  let tot = closed.slice(Math.max(0, closed.length - (n - 1))).reduce((a, b) => a + b, 0)
  let b0 = NaN
  let cur = -Infinity * dir
  for (let i = 0; i < cs.length; i++) {
    const c = cs[i]
    if (c.ts < f0) continue
    const b = c.ts - (c.ts % T)
    if (b !== b0) {
      if (!isNaN(b0)) {
        closed.push(cur)
        tot += cur
        if (closed.length > n - 1) tot -= closed[closed.length - n]
      }
      b0 = b
      cur = -Infinity * dir
    }
    if (closed.length >= n - 1) sum[i] = tot
    ext[i] = cur
    cur = pick(cur, dir > 0 ? c.h : c.l)
  }
  return (i, e) => (sum[i] + pick(ext[i], e)) / n
}

/** Linea dall'inizio della sessione (come hlSession). */
export function lineSession(cs: HlCandle[], dir: 1 | -1): HlLine {
  const sum: number[] = []
  const cnt: number[] = []
  let sess = -1
  let s = 0
  let n = 0
  for (let i = 0; i < cs.length; i++) {
    const d = cs[i].ts - (cs[i].ts % DAY)
    if (d !== sess) {
      sess = d
      s = 0
      n = i === 0 && cs[0].ts !== d ? NaN : 0
    }
    sum[i] = s
    cnt[i] = ++n
    s += dir > 0 ? cs[i].h : cs[i].l
  }
  return (i, e) => (sum[i] + e) / cnt[i]
}

/** Linea delle ultime n candele chiuse di T, più corto del grafico (come hlClosed). Si legge con istanti crescenti. */
export function lineClosed(bars: HlBar[], T: number, n: number, dir: 1 | -1): HlLine {
  let j = 0
  let sum = 0
  return (_i, _e, t) => {
    for (; j < bars.length && bars[j][0] + T <= t; j++) {
      sum += dir > 0 ? bars[j][1] : bars[j][2]
      if (j >= n) sum -= dir > 0 ? bars[j - n][1] : bars[j - n][2]
    }
    return j < n || t - (bars[j - 1][0] + T) >= T ? NaN : sum / n
  }
}

/** `sl`: per un'entrata il livello del suo stop loss; per un'uscita c'è solo se a chiudere è stato lo stop. */
export interface HlEvent { i: number; dir: number; px: number; sl?: number }

/** Segnali senza aspettare la chiusura della candela del grafico, seguita su candele più corte `subs` (durata S) già chiuse,
 * quindi solo con quello che si sapeva in quel momento e senza segnali che poi spariscono. Entrata: il prezzo passa oltre
 * tutte le linee e il volume della candela, fin lì, supera `mult` volte la media delle `volN` candele prima; vale per la
 * candela di rottura e le `after` successive, finché il prezzo resta oltre. Si entra all'apertura della candela corta dopo.
 * Uscita: `touch` = basta toccare la linea; altrimenti serve la chiusura della candela del grafico.
 * `margin` = l'uscita scatta solo `margin` ATR oltre la linea; `grace` = nelle prime candele del trade, compresa quella di
 * entrata, il tocco non basta e serve la chiusura.
 * `sl` = stop loss a `sl` ATR dall'entrata (ATR della candela prima, già chiusa): chiude il trade se arriva prima dell'uscita.
 * `again` = rientro: se dopo l'uscita il prezzo è ancora oltre tutte le linee, una candela del grafico successiva con il volume
 * dà un nuovo segnale senza un'altra rottura. Se il prezzo rientra fra le linee serve di nuovo una rottura. */
export function hlLive(cs: (HlCandle & HlSigCandle)[], B: number, subs: HlBar[], S: number, lines: { all: [HlLine, 1 | -1][]; up: HlLine; dn: HlLine },
  o: { long: boolean; short: boolean; after: number; volN: number; mult: number; touch: boolean; again?: boolean; margin?: number; grace?: number; sl?: number }) {
  const state = new Array<number>(cs.length).fill(0)
  const entries: HlEvent[] = []
  const exits: HlEvent[] = []
  const vs = [0]
  for (const c of cs) vs.push(vs[vs.length - 1] + c.vol)
  const atr = o.margin || o.sl ? hlAtr(cs) : []
  let stop = NaN
  let i = 0
  let at = -1
  let dir = 0
  let ei = 0 // candela di entrata
  let from = -1 // prima candela corta in cui il trade è aperto
  let hi = -Infinity
  let lo = Infinity
  let vol = 0
  let full = false // la candela del grafico è seguita dal suo inizio
  let side = NaN // dove stava il prezzo: 1 sopra tutte, -1 sotto tutte, 0 in mezzo
  let brk = -1 // candela dell'ultima rottura ancora valida
  let back = 0 // verso del trade appena chiuso, finché il prezzo resta oltre tutte le linee
  let out = -1 // candela di quell'uscita
  let done = 0 // fin dove `state` è scritto
  for (let k = 0; k < subs.length; k++) {
    const [ts, h, l, c, v] = subs[k] as [number, number, number, number, number, number]
    while (i < cs.length && cs[i].ts + B <= ts) i++
    if (i >= cs.length) break
    if (cs[i].ts > ts) continue
    if (i !== at) {
      for (; done < i; done++) state[done] = dir
      at = i
      hi = -Infinity
      lo = Infinity
      vol = 0
      full = ts === cs[i].ts
    }
    hi = Math.max(hi, h)
    lo = Math.min(lo, l)
    vol += v
    const t = ts + S
    const up = lines.up(i, hi, t)
    const dn = lines.dn(i, lo, t)
    let top = -Infinity
    let bot = Infinity
    for (const [f, d] of lines.all) {
      const x = f(i, d > 0 ? hi : lo, t)
      top = Math.max(top, x)
      bot = Math.min(bot, x)
    }
    if (dir && k >= from) {
      const x = (dir > 0 ? up : dn) - (o.margin ? dir * o.margin * (atr[i - 1] ?? NaN) : 0)
      const end = t >= cs[i].ts + B
      const tch = o.touch && i - ei >= (o.grace ?? 0)
      const hit = tch ? (dir > 0 ? l <= x : h >= x) : end && (c - x) * dir < 0
      if ((dir > 0 ? l <= stop : h >= stop) && !(hit && tch && (x - stop) * dir >= 0)) {
        // se la candela arriva sia allo stop sia alla linea, viene prima il livello più vicino al prezzo
        const op = subs[k][5] ?? stop
        exits.push({ i, dir, px: dir > 0 ? Math.min(op, stop) : Math.max(op, stop), sl: stop })
        back = o.again ? dir : 0
        out = i
        dir = 0
      } else if (hit) {
        exits.push({ i, dir, px: tch ? (dir > 0 ? Math.min(x, h) : Math.max(x, l)) : subs[k + 1]?.[5] ?? c })
        back = o.again ? dir : 0
        out = i
        dir = 0
      }
    }
    if (isNaN(top) || isNaN(bot)) {
      side = NaN
      brk = -1
      back = 0
      continue
    }
    const now = c > top ? 1 : c < bot ? -1 : 0
    if (now !== side) brk = now && !isNaN(side) ? i : -1
    side = now
    if (now !== back) back = 0
    else if (back && i > out) brk = i // rientro: vale finché non arriva il volume
    if (!now || brk < 0) continue
    if (i - brk > o.after) brk = -1
    else if (full && i >= o.volN && vol > ((vs[i] - vs[i - o.volN]) / o.volN) * o.mult) {
      brk = -1 // un segnale per rottura
      if (!dir && (now > 0 ? o.long : o.short)) {
        dir = now
        ei = i
        back = 0
        from = k + 1
        const px = subs[k + 1]?.[5] ?? c
        stop = o.sl ? px - dir * o.sl * (atr[i - 1] ?? NaN) : NaN
        entries.push(o.sl ? { i, dir, px, sl: stop } : { i, dir, px })
      }
    }
  }
  if (at >= 0) for (; done < cs.length; done++) state[done] = dir
  return { state, entries, exits }
}
