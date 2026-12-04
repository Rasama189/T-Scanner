import { useEffect, useMemo, useRef, useState } from 'react'
import { useStore } from '../lib/store'
import { link } from '../lib/ws'
import { hhmm } from '../lib/format'

const SCAN = 180_000 // lo scanner aggiorna le candele ogni 3 minuti
const BAR = 900_000 // i profili attivi chiudono ogni 15 minuti (e ogni ora, ogni giorno)
const SPAN = 90 * 60_000 // finestra mostrata: 90 minuti

/**
 * Il tamburo: una striscia di tacche al minuto come la carta del sismografo.
 * Le chiusure da 15 minuti sono tacche lunghe, le ore più alte; lo stilo (sodio) avanza verso la prossima chiusura.
 * Sotto ogni chiusura passata resta inciso quanti segnali ha prodotto.
 */
export function DrumRail({ nextClose, serverTime }: { nextClose: number | null; serverTime: number | null }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const [events, setEvents] = useState<Record<number, number>>({})
  const offset = useRef(0)
  const [, force] = useState(0)
  const history = useStore((s) => s.history)
  const hist = useMemo(() => {
    const m: Record<number, number> = {}
    for (const x of history) m[x.close_ts] = (m[x.close_ts] ?? 0) + 1
    return m
  }, [history])

  useEffect(() => {
    if (serverTime) offset.current = serverTime - Date.now()
  }, [serverTime])

  useEffect(
    () =>
      link.on('scan', ({ closed_ts, signals }) =>
        setEvents((e) => ({ ...e, [closed_ts + SCAN]: (e[closed_ts + SCAN] ?? 0) + signals.length }))),
    [],
  )

  useEffect(() => {
    let raf = 0
    let lastSec = -1
    const draw = () => {
      raf = requestAnimationFrame(draw)
      const cv = ref.current
      if (!cv) return
      const now = Date.now() + offset.current
      const dpr = window.devicePixelRatio || 1
      const w = cv.clientWidth
      const h = cv.clientHeight
      if (cv.width !== w * dpr || cv.height !== h * dpr) {
        cv.width = w * dpr
        cv.height = h * dpr
      }
      const g = cv.getContext('2d')!
      g.setTransform(dpr, 0, 0, dpr, 0, 0)
      g.clearRect(0, 0, w, h)
      const nxt = Math.ceil(now / BAR) * BAR
      // lo stilo sta al 78% della larghezza; la carta scorre verso sinistra
      const sx = w * 0.78
      const pxPerMs = (w * 0.78) / (SPAN * 0.78)
      const t0 = now - sx / pxPerMs
      const t1 = now + (w - sx) / pxPerMs
      const base = h - 7
      g.lineCap = 'butt'
      for (let t = Math.ceil(t0 / 60_000) * 60_000; t <= t1; t += 60_000) {
        const x = Math.round((t - t0) * pxPerMs) + 0.5
        const isClose = t % BAR === 0
        const isHour = t % 3_600_000 === 0
        const past = t <= now
        g.strokeStyle = isClose ? (past ? 'rgba(237,228,209,0.55)' : 'rgba(237,228,209,0.32)') : 'rgba(237,228,209,0.16)'
        g.lineWidth = isClose ? 1.2 : 1
        if (!past && isClose) g.setLineDash([2, 2])
        g.beginPath()
        g.moveTo(x, base)
        g.lineTo(x, base - (isHour ? 16 : isClose ? 11 : 5))
        g.stroke()
        g.setLineDash([])
        if (isClose && (isHour || t === nxt)) {
          g.fillStyle = t === nxt ? 'rgba(255,213,122,0.95)' : 'rgba(179,169,145,0.75)'
          g.font = '600 9.5px Archivo'
          g.textAlign = 'center'
          g.fillText(hhmm(t), x, 9)
        }
        const n = events[t] ?? hist[t]
        if (past && n != null) {
          // segnali incisi: una tacca doppia per chiusure con segnali
          if (n > 0) {
            g.strokeStyle = 'rgba(240,180,60,0.9)'
            g.lineWidth = 1.4
            g.beginPath()
            g.moveTo(x - 2, base + 1)
            g.lineTo(x - 2, base + 6)
            g.moveTo(x + 2, base + 1)
            g.lineTo(x + 2, base + 6)
            g.stroke()
          }
        }
      }
      // linea di base del tamburo
      g.strokeStyle = 'rgba(237,228,209,0.12)'
      g.lineWidth = 1
      g.beginPath()
      g.moveTo(0, base + 0.5)
      g.lineTo(w, base + 0.5)
      g.stroke()
      // traccia già incisa fino allo stilo
      g.strokeStyle = 'rgba(237,228,209,0.5)'
      g.beginPath()
      g.moveTo(0, base - 0.5)
      g.lineTo(sx, base - 0.5)
      g.stroke()
      // stilo
      g.strokeStyle = '#f0b43c'
      g.lineWidth = 1.6
      g.beginPath()
      g.moveTo(sx, 2)
      g.lineTo(sx, base + 3)
      g.stroke()
      g.fillStyle = '#f0b43c'
      g.beginPath()
      g.arc(sx, base - 0.5, 2.4, 0, Math.PI * 2)
      g.fill()
      const sec = Math.floor(now / 1000)
      if (sec !== lastSec) {
        lastSec = sec
        force((x) => x + 1)
      }
    }
    draw()
    return () => cancelAnimationFrame(raf)
  }, [events, hist])

  const now = Date.now() + offset.current
  void nextClose
  const nxt = Math.ceil((now + 1) / BAR) * BAR
  const left = Math.max(0, nxt - now)
  const mm = Math.floor(left / 60000)
  const ss = Math.floor((left % 60000) / 1000)
  const urgent = left < 15_000

  return (
    <div className="drum" title={`Prossima chiusura da 15 minuti (3 soldati/corvi, ORB NY)${nxt % 3_600_000 === 0 ? ", anche dell’ora (Trend 1h, Ritorno VWAP)" : ""}${nxt % 14_400_000 === 0 ? ", delle 4 ore (AlphaTrend 4h)" : ""}${nxt % 86_400_000 === 0 ? " e del giorno (Triple RSI)" : ""}. Tacca doppia gialla = chiusura con segnali.`}>
      <canvas ref={ref} className="drum-canvas" aria-hidden="true" />
      <div className={`drum-count ${urgent ? 'urgent' : ''}`}>
        <span className="label">Chiusura {nxt % 86_400_000 === 0 ? '1D' : nxt % 14_400_000 === 0 ? '4h' : nxt % 3_600_000 === 0 ? '1h' : '15m'} {hhmm(nxt)}</span>
        <span className="drum-time num">{mm}:{String(ss).padStart(2, '0')}</span>
      </div>
    </div>
  )
}
