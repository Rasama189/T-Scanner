import { useSyncExternalStore } from 'react'
import type { FavState, Account, OkxStatus, Instrument, Settings, Signal, Status, Tracked, Ticker, ReplayInfo } from './types'

export interface State {
  link: boolean
  status: Status | null
  settings: Settings | null
  instruments: Record<string, Instrument>
  active: Signal[]
  history: Signal[]
  tracked: Tracked[]
  prices: Record<string, Ticker | null>
  paper: Record<string, Account>
  replay: ReplayInfo
  selected: string | null
  seen: Record<number, boolean>
  toasts: Toast[]
  settingsOpen: boolean
  backtestOpen: boolean
  metricsOpen: boolean
  mlOpen: boolean
  /** "Analizza il trade": richiesta in corso e punto in cui si apre il popup */
  mlAnalisi: RichiestaAnalisi | null
  journalVersion: number
  favorites: FavState[]
  stopped: boolean
  /** conto su cui opera il ticket: si riparte sempre da Paper (non salvato) */
  trading: 'paper' | 'okx_real'
  okxStatus: OkxStatus | null
  okxLinkOpen: boolean
}

export interface RichiestaAnalisi {
  inst: string; lato: 1 | -1; prezzo: number; sl: number; tp: number | null; rischio: number; spread_pct: number | null
  aperta: boolean; x: number; y: number
}

export interface Toast {
  id: number
  kind: 'signal' | 'exit' | 'fill' | 'error' | 'info'
  title: string
  body?: string
  inst?: string
}

let state: State = {
  link: false,
  status: null,
  settings: null,
  instruments: {},
  active: [],
  history: [],
  tracked: [],
  prices: {},
  paper: {},
  replay: { active: false, inst: null, speed: 1, playing: false, cursor_ts: null, end_ts: null, remaining: 0, bar: '3m', session: 0, pause_on_signal: false, journal_from: 0, signal: null, error: null },
  selected: localStorage.getItem('selected'),
  seen: {},
  toasts: [],
  settingsOpen: false,
  backtestOpen: false,
  metricsOpen: false,
  mlOpen: false,
  mlAnalisi: null,
  journalVersion: 0,
  favorites: [],
  stopped: false,
  trading: 'paper',
  okxStatus: null,
  okxLinkOpen: false,
}

const subs = new Set<() => void>()

export function getState() {
  return state
}

export function setState(patch: Partial<State> | ((s: State) => Partial<State>)) {
  const p = typeof patch === 'function' ? patch(state) : patch
  state = { ...state, ...p }
  subs.forEach((f) => f())
}

export function useStore<T>(sel: (s: State) => T): T {
  return useSyncExternalStore(
    (cb) => {
      subs.add(cb)
      return () => subs.delete(cb)
    },
    () => sel(state),
  )
}

let toastSeq = 0
export function toast(t: Omit<Toast, 'id'>, ms = 7000) {
  const id = ++toastSeq
  setState((s) => ({ toasts: [...s.toasts.slice(-4), { ...t, id }] }))
  setTimeout(() => setState((s) => ({ toasts: s.toasts.filter((x) => x.id !== id) })), ms)
}

export function select(inst: string) {
  localStorage.setItem('selected', inst)
  setState({ selected: inst })
}

/** Array stabile: i selettori non devono restituire un [] nuovo a ogni lettura. */
export const NO_FAVS: string[] = []
