// Verifica dei calcoli di order flow: node --experimental-strip-types scripts/check-orderflow.ts
import assert from 'node:assert/strict'
import { aggregateTrades, deltaSeries, effort, profile, sessionStats, tpo, type Levels } from '../src/lib/orderflow.ts'

const DAY = 86_400_000
const BAR = 180_000
const T0 = 20 * DAY
const c = (i: number, o: number, h: number, l: number, cl: number, vol = 10) => ({ ts: T0 + i * BAR, o, h, l, c: cl, vol, volCcy: vol, confirm: true })

// --- profilo: POC = livello con più volume, Value Area >= 70% del totale, contigua al POC
const fp = new Map<number, Levels>()
fp.set(T0, new Map([[100, [5, 5]], [101, [30, 10]], [102, [8, 2]], [103, [1, 1]], [99, [3, 2]]]))
const pr = profile([c(0, 100, 103, 99, 101)], fp, T0, T0 + DAY, 1, BAR)
assert.equal(pr.poc, 101)
const tot = pr.levels.reduce((a, l) => a + l.v, 0)
const inVA = pr.levels.filter((l) => l.p >= pr.val! && l.p < pr.vah!).reduce((a, l) => a + l.v, 0)
assert.ok(inVA / tot >= 0.7, `VA ${inVA / tot}`)
assert.equal(pr.estimated, false)
console.log('profilo: POC', pr.poc, 'VA', pr.val, '-', pr.vah, `(${Math.round((inVA / tot) * 100)}%)`, 'ok')

// --- stima dove mancano i trade
const pr2 = profile([c(1, 100, 102, 100, 101, 30)], new Map(), T0, T0 + DAY, 1, BAR)
assert.equal(pr2.estimated, true)
assert.equal(Math.round(pr2.levels.reduce((a, l) => a + l.v, 0)), 30)
console.log('profilo stimato: volume distribuito tra minimo e massimo ok')

// --- delta e CVD: CVD azzerato a inizio sessione (00:00 UTC)
const fp2 = new Map<number, Levels>()
fp2.set(T0 - BAR, new Map([[100, [10, 4]]]))
fp2.set(T0, new Map([[100, [2, 7]]]))
const ds = deltaSeries([{ ...c(-1, 1, 1, 1, 1) }, c(0, 1, 1, 1, 1)], fp2, BAR)
assert.equal(ds[0].cvd, 6)
assert.equal(ds[1].delta, -5)
assert.equal(ds[1].cvd, -5, 'il CVD deve ripartire alle 00:00 UTC')
console.log('delta/CVD con azzeramento di sessione ok')

// --- TPO: lettera per mezz'ora, single print
const cs = [c(0, 100, 101, 100, 101), c(10, 101, 104, 101, 103), c(11, 103, 103, 102, 102)] // A: 100-101, B (dopo 30 min): 101-104
const t = tpo(cs, T0, 1)
assert.deepEqual(t.rows.get(101), ['A', 'B'])
assert.deepEqual(t.rows.get(104), ['B'])
assert.ok(t.single.includes(104) && !t.single.includes(101))
console.log('TPO: lettere per periodo e single print ok')

// --- statistiche di sessione: IB = prima ora
const st = sessionStats([c(0, 100, 102, 99, 101), c(19, 101, 103, 100, 102), c(20, 102, 110, 102, 109)], T0)!
assert.equal(st.ibHigh, 103)
assert.equal(st.ibLow, 99)
assert.equal(st.extUp, (110 - 103) / 4)
console.log('statistiche di sessione: IB', st.ibLow, '-', st.ibHigh, 'estensione', st.extUp, 'ok')

// --- sforzo: volume > 1,8x media e range < 0,6x media
const base = Array.from({ length: 20 }, (_, i) => c(i, 100, 102, 98, 101, 10))
const e = effort([...base, c(20, 100, 100.8, 100, 100.5, 25), c(21, 100, 102, 98, 101, 25)])
assert.deepEqual(e, [T0 + 20 * BAR])
console.log('sforzo sul volume ok')

// --- esecuzioni aggregate: stesso ms e lato = un ordine
const agg = aggregateTrades([[1, 100, 1, 1], [1, 101, 1, 1], [1, 101, 2, -1], [2, 100, 1, 1]])
assert.equal(agg.length, 3)
assert.equal(agg[0].usd, 201)
console.log('esecuzioni aggregate ok')
console.log('TUTTI I CONTROLLI SUPERATI')
