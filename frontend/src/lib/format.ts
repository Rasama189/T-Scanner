// Formattazione all'italiana: virgola decimale, orari in ora locale (Italia).
const nfCache = new Map<string, Intl.NumberFormat>()
function nf(min: number, max: number) {
  const k = `${min}-${max}`
  let f = nfCache.get(k)
  if (!f) {
    f = new Intl.NumberFormat('it-IT', { minimumFractionDigits: min, maximumFractionDigits: max })
    nfCache.set(k, f)
  }
  return f
}

export function decimalsFor(tick: number) {
  if (!tick || tick >= 1) return 0
  return Math.min(10, Math.max(0, Math.round(-Math.log10(tick) + 0.3)))
}

export function px(v: number | null | undefined, tick?: number) {
  if (v == null || !isFinite(v)) return '–'
  const d = tick ? decimalsFor(tick) : autoDecimals(v)
  return nf(d, d).format(v)
}

export function autoDecimals(v: number) {
  const a = Math.abs(v)
  if (a >= 1000) return 1
  if (a >= 10) return 2
  if (a >= 1) return 4
  if (a >= 0.01) return 5
  return 8
}

export function num(v: number | null | undefined, d = 2) {
  if (v == null || !isFinite(v)) return '–'
  return nf(d, d).format(v)
}

export function signed(v: number | null | undefined, d = 2) {
  if (v == null || !isFinite(v)) return '–'
  return (v > 0 ? '+' : v < 0 ? '−' : '') + nf(d, d).format(Math.abs(v))
}

export function pct(v: number | null | undefined, d = 2, sign = true) {
  if (v == null || !isFinite(v)) return '–'
  return (sign ? signed(v * 100, d) : nf(d, d).format(v * 100)) + '%'
}

export function compact(v: number | null | undefined) {
  if (v == null || !isFinite(v)) return '–'
  const a = Math.abs(v)
  if (a >= 1e9) return nf(1, 1).format(v / 1e9) + ' Mld'
  if (a >= 1e6) return nf(1, 1).format(v / 1e6) + ' M'
  if (a >= 1e3) return nf(1, 1).format(v / 1e3) + ' k'
  return nf(0, 2).format(v)
}

export function qty(v: number) {
  const a = Math.abs(v)
  if (a >= 1000) return compact(v)
  if (a >= 1) return nf(0, 3).format(v)
  return nf(0, 6).format(v)
}

const tf = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome' })
const tfs = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: 'Europe/Rome' })
const df = new Intl.DateTimeFormat('it-IT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome' })

export const hhmm = (ts: number) => tf.format(ts)
export const hhmmss = (ts: number) => tfs.format(ts)
export const ddhhmm = (ts: number) => df.format(ts)

export function ago(ts: number, now = Date.now()) {
  const s = Math.max(0, Math.round((now - ts) / 1000))
  if (s < 60) return `${s} s fa`
  const m = Math.round(s / 60)
  if (m < 60) return `${m} min fa`
  const h = Math.floor(m / 60)
  return `${h} h ${m % 60} min fa`
}

export function duration(ms: number) {
  const m = Math.round(ms / 60000)
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60)
  if (h < 48) return `${h} h ${m % 60} min`
  return `${Math.floor(h / 24)} g ${h % 24} h`
}

// BTC-USDT-SWAP → BTC-USDT · BTC-USD_UM_XPERP-310404 → BTC-USD XPerp · BTC-USD_UM-261225 → BTC-USD 25.12.26
export function shortInst(inst: string) {
  if (inst.endsWith('-SWAP')) return inst.slice(0, -5)
  const cut = inst.lastIndexOf('-')
  if (cut < 0) return inst
  const fam = inst.slice(0, cut)
  const tail = inst.slice(cut + 1)
  const pair = fam.split('_')[0]
  if (fam.includes('_XPERP')) return `${pair} XPerp`
  if (/^\d{6}$/.test(tail)) return `${pair} ${tail.slice(4, 6)}.${tail.slice(2, 4)}.${tail.slice(0, 2)}`
  return inst
}

// tipo di contratto per gli elenchi
export function instKind(inst: string) {
  if (inst.endsWith('-SWAP')) return 'perpetual'
  if (inst.includes('_XPERP')) return 'X-Perp'
  return 'future'
}

// offset UTC → ora italiana per l'asse del grafico (lightweight-charts lavora in UTC)
export function romeOffsetSec(ts: number) {
  const d = new Date(ts)
  const s = d.toLocaleString('en-US', { timeZone: 'Europe/Rome', hour12: false })
  const local = Date.parse(s + ' UTC')
  return Math.round((local - Math.floor(ts / 1000) * 1000) / 1000)
}
