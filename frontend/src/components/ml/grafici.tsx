import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ddhhmm, px, signed } from '../../lib/format'
import { R, mila, soldi, usd } from './testi'
import type { Trade } from './tipi'

export function useLargo<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    if (!ref.current) return
    const o = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)))
    o.observe(ref.current)
    return () => o.disconnect()
  }, [])
  return [ref, w]
}

const giorno = new Intl.DateTimeFormat('it-IT', { day: 'numeric', month: 'short', timeZone: 'Europe/Rome' })
const mese = new Intl.DateTimeFormat('it-IT', { month: 'short', year: '2-digit', timeZone: 'Europe/Rome' })
const ora = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome' })
const D = 86_400_000

function passoTondo(grezzo: number) {
  const p = 10 ** Math.floor(Math.log10(grezzo))
  return [1, 2, 2.5, 5, 10].map((k) => k * p).find((s) => s >= grezzo) ?? 10 * p
}
function tacche(a: number, z: number, n: number) {
  const s = passoTondo((z - a) / n), out: number[] = []
  for (let v = Math.ceil(a / s) * s; v <= z + 1e-12; v += s) out.push(v)
  return out
}

/** Tracciato di un trade fra stop (in basso) e target (in alto), qualunque sia la direzione. */
export function Traccia({ t, h = 42 }: { t: Trade; h?: number }) {
  const [ref, w] = useLargo<HTMLSpanElement>()
  const rischio = Math.abs(t.ingresso - t.stop)
  const r = (p: number) => (t.lato * (p - t.ingresso)) / rischio
  const punti = t.candele.filter((c) => c[0] >= t.t0).map((c) => r(c[4]))
  punti.unshift(0)
  const target = r(t.decisioni.at(-1)?.target ?? t.target0 ?? NaN)
  const max = Math.max(...punti, 0.6)
  const visto = isFinite(target) && target > 0 && target <= Math.max(max * 1.6, 2.6)
  const alto = Math.max(max, visto ? target : 0) * 1.04
  const y = (v: number) => 3 + ((alto - v) / (alto + 1.04)) * (h - 6)
  const x = (i: number) => 1 + (i / Math.max(1, punti.length - 1)) * (w - 8)
  const ultimo = punti[punti.length - 1]
  return (
    <span className="ml-traccia" ref={ref}>{w > 0 && <svg width={w} height={h} role="img" aria-label={`Adesso ${R(ultimo)}: lo stop è a −1 R${isFinite(target) ? `, il target a ${R(target)}` : ''}`}>
      <line x1={0} x2={w} y1={y(-1)} y2={y(-1)} className="ml-l-stop" />
      <line x1={0} x2={w} y1={y(0)} y2={y(0)} className="ml-l-zero" />
      {visto && <line x1={0} x2={w} y1={y(target)} y2={y(target)} className="ml-l-target" />}
      <polyline points={punti.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')} className="ml-l-prezzo" />
      <circle cx={x(punti.length - 1)} cy={y(ultimo)} r={3.4} className="ml-punto" />
    </svg>}</span>
  )
}

/** Il film del trade: candele, ingresso, stop, target che si sposta, e sotto quanto conviene restare. */
export function Film({ t, fuoco, onFuoco }: { t: Trade; fuoco: number | null; onFuoco: (ts: number | null) => void }) {
  const [ref, w] = useLargo<HTMLDivElement>()
  const [i, setI] = useState<number | null>(null)
  const H1 = 262, H2 = 74, ASSE = 18, DX = 74
  const c = t.candele
  const passo = c.length > 1 ? c[1][0] - c[0][0] : 3_600_000
  const a = c[0][0], z = c[c.length - 1][0] + passo * 1.5
  const W = Math.max(60, w - DX)
  const x = (ts: number) => ((ts - a) / (z - a)) * W
  const fine = t.uscita?.t ?? c[c.length - 1][0] + passo
  const gradini = useMemo(() => {
    const g: { t: number; target: number }[] = t.target0 != null ? [{ t: t.t0, target: t.target0 }] : []
    return [...g, ...t.decisioni.map((d) => ({ t: d.t, target: d.target }))]
  }, [t])
  const [lo, hi, fuori] = useMemo(() => {
    let l = Math.min(t.stop, ...c.map((k) => k[3])), h = Math.max(t.stop, ...c.map((k) => k[2]))
    const base = h - l
    const ultimo = gradini.at(-1)?.target
    let f = false
    if (ultimo != null) {
      const su = h + base * 0.8, giu = l - base * 0.8
      f = ultimo > su || ultimo < giu
      for (const g of gradini) { l = Math.min(l, Math.max(giu, g.target)); h = Math.max(h, Math.min(su, g.target)) }
    }
    const m = (h - l) * 0.05
    return [l - m, h + m, f]
  }, [t, c, gradini])
  const y = (p: number) => Math.min(H1 + 40, Math.max(-40, ((hi - p) / (hi - lo)) * H1))
  const corpo = Math.max(1, Math.min(9, (W / c.length) * 0.62))
  let linea = ''
  gradini.forEach((g, k) => { const x1 = x(g.t), x2 = x(gradini[k + 1]?.t ?? fine); linea += `${k ? 'L' : 'M'}${x1.toFixed(1)},${y(g.target).toFixed(1)}L${x2.toFixed(1)},${y(g.target).toFixed(1)}` })
  const zona = linea && `${linea}L${x(fine).toFixed(1)},${y(t.ingresso).toFixed(1)}L${x(t.t0).toFixed(1)},${y(t.ingresso).toFixed(1)}Z`
  const maxRes = Math.max(0.15, ...t.decisioni.map((d) => Math.abs(d.residuo))) * 1.1
  const y2 = (v: number) => H2 / 2 - (v / maxRes) * (H2 / 2 - 3)
  const lungo = z - a
  const tempi = useMemo(() => {
    const s = [3_600_000, 2 * 3_600_000, 4 * 3_600_000, 6 * 3_600_000, 12 * 3_600_000, D, 2 * D].find((k) => lungo / k <= Math.max(3, W / 90)) ?? 3 * D
    const off = new Date(a).getTimezoneOffset() * -60000, out: number[] = []
    for (let v = Math.ceil((a + off) / s) * s - off; v < z; v += s) if (((v - a) / (z - a)) * W > 20) out.push(v)
    return out
  }, [a, z, lungo, W])
  const muovi = (e: React.PointerEvent<SVGSVGElement>) => {
    const b = e.currentTarget.getBoundingClientRect()
    const ts = a + ((e.clientX - b.left) / W) * (z - a)
    const k = Math.max(0, Math.min(c.length - 1, Math.floor((ts - a) / passo)))
    setI(k); onFuoco(null)
  }
  const k = i != null ? c[i] : null
  const kt = k ? k[0] + passo : fuoco
  const dec = kt != null ? t.decisioni.filter((d) => d.t <= kt).at(-1) : undefined
  const xs = k ? x(k[0]) + (W / c.length) / 2 : fuoco != null ? x(fuoco) : null
  const ultimoTarget = gradini.at(-1)?.target
  const etichette = [
    { p: t.ingresso, testo: 'ingresso', cls: 'ing' }, { p: t.stop, testo: 'stop', cls: 'st' },
    ...(ultimoTarget != null && !fuori ? [{ p: ultimoTarget, testo: 'target', cls: 'tg' }] : []),
  ].map((e) => ({ ...e, yy: y(e.p) })).sort((m, n) => m.yy - n.yy)
  for (let j = 1; j < etichette.length; j++) if (etichette[j].yy - etichette[j - 1].yy < 25) etichette[j].yy = etichette[j - 1].yy + 25

  return (
    <div className="ml-film" ref={ref}>
      {w > 0 && (
        <>
          <svg width={w} height={H1 + H2 + ASSE + 26} onPointerMove={muovi} onPointerLeave={() => setI(null)} role="img"
            aria-label={`Prezzo di ${t.asset} durante il trade, con ingresso, stop, target e giudizio del modello`}>
            <defs><clipPath id={`cl${t.id}`}><rect x={0} y={0} width={W} height={H1} /></clipPath></defs>
            {tacche(lo, hi, 4).map((v) => <line key={v} x1={0} x2={W} y1={y(v)} y2={y(v)} className="ml-griglia" />)}
            {tempi.map((v) => (
              <g key={v}>
                <line x1={x(v)} x2={x(v)} y1={0} y2={H1} className="ml-griglia" />
                <text x={x(v)} y={H1 + 13} className="ml-asse" textAnchor="middle">{ora.format(v) === '00:00' || lungo > 6 * D ? giorno.format(v) : ora.format(v)}</text>
              </g>
            ))}
            <g clipPath={`url(#cl${t.id})`}>
              {zona && <path d={zona} className="ml-zona" />}
              {c.map((q) => {
                const cx = x(q[0]) + W / c.length / 2, su = q[4] >= q[1], prima = q[0] < t.t0 - passo / 2 || q[0] >= fine
                return (
                  <g key={q[0]} className={`${su ? 'ml-su' : 'ml-giu'} ${prima ? 'ml-spenta' : ''}`}>
                    <line x1={cx} x2={cx} y1={y(q[2])} y2={y(q[3])} />
                    <rect x={cx - corpo / 2} width={corpo} y={Math.min(y(q[1]), y(q[4]))} height={Math.max(1, Math.abs(y(q[1]) - y(q[4])))} />
                  </g>
                )
              })}
              <line x1={x(t.t0)} x2={x(fine)} y1={y(t.ingresso)} y2={y(t.ingresso)} className="ml-p-ing" />
              <line x1={x(t.t0)} x2={x(fine)} y1={y(t.stop)} y2={y(t.stop)} className="ml-p-stop" />
              {linea && <path d={linea} className="ml-p-target" />}
            </g>
            <line x1={x(t.t0)} x2={x(t.t0)} y1={0} y2={H1} className="ml-evento" />
            <path d={`M${x(t.t0) - 5},0h10l-5,7z`} className="ml-stilo" />
            {t.uscita && <><line x1={x(fine)} x2={x(fine)} y1={0} y2={H1} className="ml-evento" /><path d={`M${x(fine) - 5},0h10l-5,7z`} className="ml-stilo" /></>}
            {etichette.map((e) => (
              <g key={e.testo} transform={`translate(${W + 6},${Math.max(9, Math.min(H1 - 14, e.yy))})`}>
                <text className="ml-et">{e.testo}</text><text y={11.5} className="ml-et-p">{px(e.p)}</text>
              </g>
            ))}
            {fuori && ultimoTarget != null && <text x={W - 6} y={t.lato > 0 ? 14 : H1 - 8} textAnchor="end" className="ml-asse">target {px(ultimoTarget)}, fuori dal grafico {t.lato > 0 ? '↑' : '↓'}</text>}
            <g transform={`translate(0,${H1 + ASSE + 20})`}>
              <line x1={0} x2={W} y1={H2 / 2} y2={H2 / 2} className="ml-l-zero" />
              {t.decisioni.map((d) => {
                const bw = Math.max(1.5, Math.min(8, (W / c.length) * (t.rif === '4h' ? 1.6 : 0.62)))
                return <rect key={d.t} x={x(d.t) - bw / 2} width={bw} y={Math.min(H2 / 2, y2(d.residuo))} height={Math.max(1, Math.abs(y2(d.residuo) - H2 / 2))} className={d.residuo < 0 ? 'ml-esci' : 'ml-resta'} />
              })}
              <text x={W + 6} y={11} className="ml-et">conviene</text><text x={W + 6} y={22} className="ml-et">restare</text>
              <text x={W + 6} y={H2 - 4} className="ml-et">uscire</text>
            </g>
            {xs != null && <line x1={xs} x2={xs} y1={0} y2={H1 + ASSE + 20 + H2} className="ml-croce" />}
          </svg>
          {k && xs != null && (
            <div className="ml-tip" style={xs > W * 0.6 ? { right: w - xs + 10 } : { left: xs + 10 }}>
              <span className="faint">{ddhhmm(k[0])}</span>
              <strong className="num">{px(k[4])}</strong>
              {k[0] >= t.t0 - passo / 2 && k[0] < fine && <span className="num">{soldi((t.lato * (k[4] - t.ingresso)) / Math.abs(t.ingresso - t.stop), t.rischio)}</span>}
              {dec && k[0] < fine && <span>restare vale <span className="num">{R(dec.residuo)}</span></span>}
            </div>
          )}
        </>
      )}
    </div>
  )
}

/** I motivi pro e contro: partono dalla media dei segnali e arrivano al guadagno atteso. */
export function Bilancia({ t }: { t: Trade }) {
  const max = Math.max(0.03, ...t.motivi.voci.map((v) => Math.abs(v.r)))
  const base = t.motivi.base
  return (
    <div className="ml-bil">
      <div className="ml-bil-testa"><span>contro</span><span>a favore</span></div>
      <div className="ml-bil-riga fissa">
        <span>Un segnale qualunque</span><span className="ml-bil-asta" /><span className="num">{R(base)}</span>
      </div>
      {t.motivi.voci.map((v) => (
        <div key={v.gruppo} className="ml-bil-riga" title={`Ha contato soprattutto: ${v.soprattutto}`}>
          <span>{v.nome}<small>{v.soprattutto}</small></span>
          <span className="ml-bil-asta"><i className={v.r < 0 ? 'contro' : 'favore'} style={{ width: `${Math.max(0.6, (Math.abs(v.r) / max) * 50)}%` }} /></span>
          <span className="num">{Math.abs(v.r) < 0.005 ? '0,00' : signed(v.r, 2)}</span>
        </div>
      ))}
      <div className="ml-bil-riga fissa somma">
        <span>Guadagno atteso</span><span className="ml-bil-asta" /><span className="num strong">{R(t.atteso)}</span>
      </div>
      <p className="faint">{t.atteso >= 0.05 ? `Sopra la soglia di 0,05 R: il conto principale può aprire.` : `Sotto la soglia di 0,05 R: il conto principale non apre.`}</p>
    </div>
  )
}

export interface Serie { nome: string; punti: [number, number][]; cls: string }

/** Capitale nel tempo, a gradini: cambia solo quando un trade si chiude. */
export function Capitale({ serie, banda, base, alto = 250, vuoto }: { serie: Serie[]; banda?: [number, number, number][]; base: number; alto?: number; vuoto?: ReactNode }) {
  const [ref, w] = useLargo<HTMLDivElement>()
  const [t, setT] = useState<number | null>(null)
  const DX = 104, SX = 48, ASSE = 18
  const W = Math.max(80, w - DX - SX)
  const ts = [...serie.flatMap((s) => s.punti.map((p) => p[0])), ...(banda ?? []).map((p) => p[0])]
  const vs = [...serie.flatMap((s) => s.punti.map((p) => p[1])), ...(banda ?? []).flatMap((p) => [p[1], p[2]]), base]
  const a = Math.min(...ts), z = Math.max(...ts, a + 1)
  let lo = Math.min(...vs), hi = Math.max(...vs)
  const m = Math.max((hi - lo) * 0.06, base * 0.004); lo = Math.max(0, lo - m); hi += m
  const x = (v: number) => SX + ((v - a) / (z - a)) * W
  const y = (v: number) => ((hi - v) / (hi - lo)) * alto
  const scala = (p: [number, number][]) => p.map((q, i) => (i ? `H${x(q[0]).toFixed(1)}V${y(q[1]).toFixed(1)}` : `M${x(q[0]).toFixed(1)},${y(q[1]).toFixed(1)}`)).join('') + `H${x(z).toFixed(1)}`
  const nTempi = Math.max(2, Math.min(7, Math.floor(W / 110)))
  const tempi = Array.from({ length: nTempi }, (_, i) => a + ((i + 0.5) / nTempi) * (z - a))
  const fini = serie.map((s) => ({ s, v: s.punti[s.punti.length - 1]?.[1] ?? base })).map((e) => ({ ...e, yy: y(e.v) })).sort((p, q) => p.yy - q.yy)
  for (let i = 1; i < fini.length; i++) if (fini[i].yy - fini[i - 1].yy < 26) fini[i].yy = fini[i - 1].yy + 26
  const val = (p: [number, number][], q: number) => p.filter((r) => r[0] <= q).at(-1)?.[1] ?? base
  const b = t != null && banda ? banda.filter((r) => r[0] <= t).at(-1) : undefined
  return (
    <div className="ml-film" ref={ref}>
      {w > 0 && (serie.every((s) => s.punti.length < 2) ? <div className="empty">{vuoto}</div> : (
        <>
          <svg width={w} height={alto + ASSE} onPointerLeave={() => setT(null)} role="img" aria-label="Capitale nel tempo"
            onPointerMove={(e) => { const q = e.currentTarget.getBoundingClientRect(); setT(Math.max(a, Math.min(z, a + ((e.clientX - q.left - SX) / W) * (z - a)))) }}>
            {tacche(lo, hi, 4).map((v) => <g key={v}><line x1={SX} x2={SX + W} y1={y(v)} y2={y(v)} className="ml-griglia" /><text x={SX - 7} y={y(v) + 3.5} textAnchor="end" className="ml-asse">{mila(v)}</text></g>)}
            {tempi.map((v) => <text key={v} x={x(v)} y={alto + 13} className="ml-asse" textAnchor="middle">{z - a > 200 * D ? mese.format(v) : giorno.format(v)}</text>)}
            {banda && <path className="ml-banda" d={banda.map((p, i) => `${i ? 'L' : 'M'}${x(p[0]).toFixed(1)},${y(p[2]).toFixed(1)}`).join('') + [...banda].reverse().map((p) => `L${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join('') + 'Z'} />}
            <line x1={SX} x2={SX + W} y1={y(base)} y2={y(base)} className="ml-l-stop" />
            {serie.map((s) => <path key={s.nome} d={scala(s.punti)} className={`ml-serie ${s.cls}`} />)}
            {fini.map((e) => (
              <g key={e.s.nome}><circle cx={x(z)} cy={y(e.v)} r={4} className={`ml-cap ${e.s.cls}`} />
                <text x={SX + W + 10} y={e.yy + 1} className="ml-et">{e.s.nome}</text><text x={SX + W + 10} y={e.yy + 13} className="ml-et-p">{mila(e.v)} $</text></g>
            ))}
            {t != null && <line x1={x(t)} x2={x(t)} y1={0} y2={alto} className="ml-croce" />}
          </svg>
          {t != null && (
            <div className="ml-tip" style={x(t) > w * 0.55 ? { right: w - x(t) + 10 } : { left: x(t) + 10 }}>
              <span className="faint">{ddhhmm(t)}</span>
              {serie.map((s) => <span key={s.nome}>{s.nome} <strong className="num">{mila(val(s.punti, t))} $</strong> <span className="num faint">{usd(val(s.punti, t) - base)}</span></span>)}
              {b && <span className="faint num">a caso: da {mila(b[1])} a {mila(b[2])} $</span>}
            </div>
          )}
        </>
      ))}
    </div>
  )
}
