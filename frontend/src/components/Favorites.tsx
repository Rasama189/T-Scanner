import { useMemo } from 'react'
import { Star } from 'lucide-react'
import { NO_FAVS, select, useStore } from '../lib/store'
import { hhmm, ddhhmm, pct, px, shortInst } from '../lib/format'
import { toggleFavorite } from '../lib/favorites'
import type { FavState } from '../lib/types'
import { FavStar, Tick } from './ui'

/** Scheda Preferiti: le coppie da tenere d'occhio, con prezzo, posizione rispetto a EMA9/VWAP e ultimo segnale. */
export function FavoritesList({ q }: { q: string }) {
  const favs = useStore((s) => s.settings?.favorites ?? NO_FAVS)
  const states = useStore((s) => s.favorites)
  const instruments = useStore((s) => s.instruments)
  const qq = q.trim().toUpperCase()

  const rows = useMemo(() => {
    const byInst = new Map(states.map((x) => [x.inst, x]))
    return favs.filter((f) => !qq || f.includes(qq)).map((f) => byInst.get(f) ?? ({ inst: f } as FavState))
  }, [favs, states, qq])

  const suggestions = useMemo(() => {
    if (!qq) return []
    return Object.keys(instruments).filter((i) => instruments[i].scan !== false && (i.includes(qq) || shortInst(i).toUpperCase().includes(qq)) && !favs.includes(i))
      .sort((a, b) => (a.startsWith(qq) ? -1 : 0) - (b.startsWith(qq) ? -1 : 0)).slice(0, 8)
  }, [qq, instruments, favs])

  return (
    <div className="scroll grow-1" role="list">
      {rows.map((f) => <FavRow key={f.inst} f={f} />)}
      {!favs.length && !qq && (
        <div className="empty">
          <strong>Nessun preferito.</strong>
          Tocca la stella accanto a una coppia (nei segnali, nel grafico o nella ricerca) oppure scrivi qui sopra il nome di una moneta per aggiungerla. I preferiti restano salvati nel programma.
        </div>
      )}
      {suggestions.length > 0 && (
        <div className="fav-suggest">
          <div className="label" style={{ padding: '10px 12px 4px' }}>Aggiungi ai preferiti</div>
          {suggestions.map((i) => (
            <button key={i} className="fav-add" onClick={() => toggleFavorite(i)}>
              <Star size={13} strokeWidth={1.8} />
              <span className="strong">{shortInst(i).split('-')[0]}</span><span className="faint">-{shortInst(i).split('-').slice(1).join('-')}</span>
              <span className="grow" />
              <span className="faint">aggiungi</span>
            </button>
          ))}
        </div>
      )}
      {qq && !rows.length && !suggestions.length && <div className="empty">Nessun perpetual corrisponde a “{q}”.</div>}
    </div>
  )
}

function FavRow({ f }: { f: FavState }) {
  const selected = useStore((s) => s.selected === f.inst)
  const tick = useStore((s) => s.instruments[f.inst]?.tickSz)
  const [base, quote] = shortInst(f.inst).split('-')
  const ch = f.last && f.open24h ? f.last / f.open24h - 1 : null
  const above = f.close != null && f.vwap != null ? f.close > f.vwap : null
  const emaAbove = f.ema != null && f.vwap != null ? f.ema > f.vwap : null
  const dist = f.ema != null && f.vwap ? (f.ema - f.vwap) / f.vwap : null
  // linea piena colorata se prezzo ed EMA stanno dalla stessa parte del VWAP, tratteggiata se discordi
  const aligned = above != null && emaAbove != null && above === emaAbove
  const color = above == null ? 'var(--bone-3)' : above ? 'var(--long)' : 'var(--short)'
  const sig = f.last_signal

  return (
    <div role="listitem" tabIndex={0} className={`sig-row ${selected ? 'sel' : ''}`}
      onClick={() => select(f.inst)} onKeyDown={(e) => e.key === 'Enter' && select(f.inst)}>
      <Tick state={aligned ? 'active' : 'past'} color={color} />
      <div className="sig-main">
        <div className="sig-line">
          <FavStar inst={f.inst} />
          <span className="sig-name"><span className="strong">{base}</span><span className="faint">-{quote}</span></span>
          {f.listed === false && <span className="tag" title="Non più tra i perpetual attivi di OKX">non quotato</span>}
          <span className="grow" />
          <span className="num">{px(f.last, tick)}</span>
          <span className={`num fav-ch ${ch == null ? 'faint' : ch >= 0 ? 'up' : 'down'}`}>{pct(ch)}</span>
        </div>
        <div className="sig-line sub">
          {above == null ? (
            <span className="faint">indicatori in preparazione…</span>
          ) : (
            <span title="Ultima candela 3m chiusa: posizione della chiusura e dell'EMA9 rispetto al VWAP">
              <span className={above ? 'up' : 'down'}>{above ? 'sopra' : 'sotto'} VWAP</span>
              <span className="faint"> · EMA9 {pct(dist, 2)}</span>
            </span>
          )}
          <span className="grow" />
          {sig ? (
            <span className="faint num" title={`Ultimo segnale confermato a ${px(sig.price, tick)}`}>
              <span className={sig.side === 'long' ? 'up' : 'down'}>{sig.side === 'long' ? 'L' : 'S'}</span>{' '}
              {Date.now() - sig.ts > 20 * 3600_000 ? ddhhmm(sig.ts + 180_000) : hhmm(sig.ts + 180_000)}
            </span>
          ) : <span className="faint">nessun segnale</span>}
        </div>
      </div>
    </div>
  )
}
