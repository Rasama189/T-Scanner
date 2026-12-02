// Colori delle candele: predefiniti del tema (token --long / --short) e conversioni per canvas e Lightweight Charts.
import type { CandleColors } from './types'

export const DEFAULT_CANDLES: CandleColors = {
  up_body: '#5cc98a',
  down_body: '#f05d46',
  up_wick: '#5cc98a',
  down_wick: '#f05d46',
  up_border: '#5cc98a',
  down_border: '#f05d46',
}

export function candleColors(c?: Partial<CandleColors> | null): CandleColors {
  return { ...DEFAULT_CANDLES, ...(c ?? {}) }
}

/** '#5cc98a' → 'rgba(92,201,138,' (da completare con l'opacità e ')', come le costanti di draw.ts). */
export function rgbaPrefix(hex: string) {
  const n = parseInt(hex.slice(1, 7), 16)
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},`
}

/** Opzioni della serie candele di Lightweight Charts (le wick restano un filo trasparenti, come prima). */
export function seriesColors(c: CandleColors) {
  return {
    upColor: c.up_body,
    downColor: c.down_body,
    borderUpColor: c.up_border,
    borderDownColor: c.down_border,
    wickUpColor: rgbaPrefix(c.up_wick) + '0.85)',
    wickDownColor: rgbaPrefix(c.down_wick) + '0.85)',
  }
}
