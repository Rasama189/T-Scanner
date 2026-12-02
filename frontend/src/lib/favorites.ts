// Preferiti: salvati nel programma (data/config.json), quindi restano anche cambiando browser.
import { getState, setState, toast } from './store'
import { link } from './ws'
import { shortInst } from './format'

export function isFavorite(inst: string) {
  return getState().settings?.favorites?.includes(inst) ?? false
}

export async function toggleFavorite(inst: string) {
  const s = getState().settings
  if (!s) return
  const on = !s.favorites.includes(inst)
  // aggiornamento immediato, poi conferma dal programma
  setState({ settings: { ...s, favorites: on ? [...s.favorites, inst] : s.favorites.filter((f) => f !== inst) } })
  try {
    await link.call('favorite', { inst, on })
    toast({ kind: 'info', title: on ? `${shortInst(inst)} aggiunto ai preferiti` : `${shortInst(inst)} tolto dai preferiti` }, 2200)
  } catch (e: any) {
    setState({ settings: s })
    toast({ kind: 'error', title: 'Preferiti non aggiornati', body: e.message })
  }
}
