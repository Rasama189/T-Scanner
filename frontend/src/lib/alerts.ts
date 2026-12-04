// Notifiche del browser e suoni sintetizzati (nessun file audio esterno).
import { getState } from './store'

type Kind = 'new_signal' | 'exit_signal' | 'paper_fill' | 'disconnect' | 'line_alert'

let ctx: AudioContext | null = null
function audio() {
  if (!ctx) ctx = new AudioContext()
  if (ctx.state === 'suspended') ctx.resume()
  return ctx
}
// sblocca l'audio al primo gesto dell'utente (regola dei browser)
window.addEventListener('pointerdown', () => audio(), { once: true })

const TONES: Record<Kind, number[][]> = {
  new_signal: [[880, 0, 0.09], [1320, 0.11, 0.14]], // due rintocchi in salita
  exit_signal: [[660, 0, 0.12], [440, 0.14, 0.12], [660, 0.28, 0.16]],
  paper_fill: [[1046, 0, 0.07]],
  disconnect: [[220, 0, 0.3]],
  line_alert: [[988, 0, 0.1], [988, 0.16, 0.1], [1318, 0.32, 0.18]], // tre rintocchi: prezzo sulla linea
}

export function beep(kind: Kind) {
  const s = getState().settings
  if (s && !s.notifications.sound) return
  try {
    const a = audio()
    for (const [f, at, dur] of TONES[kind]) {
      const o = a.createOscillator()
      const g = a.createGain()
      o.type = 'sine'
      o.frequency.value = f
      g.gain.setValueAtTime(0.0001, a.currentTime + at)
      g.gain.exponentialRampToValueAtTime(0.18, a.currentTime + at + 0.01)
      g.gain.exponentialRampToValueAtTime(0.0001, a.currentTime + at + dur)
      o.connect(g).connect(a.destination)
      o.start(a.currentTime + at)
      o.stop(a.currentTime + at + dur + 0.02)
    }
  } catch {
    /* audio non disponibile */
  }
}

export function enabled(kind: Kind) {
  const s = getState().settings
  return !s || (s.notifications[kind] ?? true)
}

export function notify(kind: Kind, title: string, body: string) {
  if (!enabled(kind)) return
  beep(kind)
  if ('Notification' in window && Notification.permission === 'granted' && document.hidden) {
    try {
      new Notification(title, { body, icon: '/favicon.svg', tag: kind + title })
    } catch {
      /* ignorato */
    }
  }
}

export function askPermission() {
  if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission()
}
