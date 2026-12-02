import { useEffect, useState } from 'react'
import { ChevronDown, ChevronUp, ExternalLink, RefreshCw } from 'lucide-react'
import { link } from '../lib/ws'
import { ago } from '../lib/format'
import type { NewsItem } from '../lib/types'
import { useNow } from './ui'

/** News dello strumento selezionato: titolo, fonte, orario, link (nessun riassunto nella v1). */
export function NewsPanel({ inst }: { inst: string | null }) {
  const [items, setItems] = useState<NewsItem[] | null>(null)
  const [provider, setProvider] = useState('google')
  const [err, setErr] = useState<string | null>(null)
  const [open, setOpen] = useState(() => localStorage.getItem('news.open') !== '0')
  const [busy, setBusy] = useState(false)
  const now = useNow(30_000)

  const load = async (force = false) => {
    if (!inst) return
    setBusy(true)
    try {
      const r = await link.call('news', { inst, force })
      setItems(r.items)
      setProvider(r.provider)
      setErr(r.error)
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    setItems(null)
    load()
    const t = setInterval(() => load(), 5 * 60_000)
    return () => clearInterval(t)
  }, [inst])
  useEffect(() => localStorage.setItem('news.open', open ? '1' : '0'), [open])

  const base = inst?.split('-')[0]
  return (
    <section className={`news ${open ? 'open' : ''}`} aria-label="News">
      <div className="section-head">
        <button className="btn ghost sm icon" onClick={() => setOpen((x) => !x)} title={open ? 'Riduci' : 'Espandi'}>
          {open ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
        </button>
        <span className="label">News {base ? `· ${base}` : ''}</span>
        {items && <span className="count">{items.length}</span>}
        <span className="grow" />
        {provider === 'cryptopanic' ? (
          <a className="faint powered" href="https://cryptopanic.com" target="_blank" rel="noreferrer">Powered by CryptoPanic</a>
        ) : (
          <span className="faint powered" title="Google News e i feed di CoinDesk, Cointelegraph, Decrypt, The Block e CryptoSlate. Solo titoli che nominano la moneta.">Fonti gratuite: Google News e testate crypto</span>
        )}
        <button className={`btn ghost sm icon ${busy ? 'loading' : ''}`} onClick={() => load(true)} title="Aggiorna"><RefreshCw size={12} /></button>
      </div>
      {open && (
        <div className="scroll news-list">
          {items == null && [0, 1, 2].map((i) => <div key={i} className="news-row"><div className="skeleton" style={{ width: `${70 - i * 12}%`, height: 10 }} /></div>)}
          {items?.map((n, i) => (
            <a key={i} className="news-row" href={n.url} target="_blank" rel="noreferrer">
              <span className="news-time num faint">{ago(n.ts, now)}</span>
              <span className="news-title">{n.title}</span>
              {n.sentiment && <span className={`tag ${n.sentiment === 'positivo' ? 'long' : n.sentiment === 'negativo' ? 'short' : ''}`}>{n.sentiment}</span>}
              <span className="news-src faint">{n.source}</span>
              <ExternalLink size={11} className="faint" />
            </a>
          ))}
          {items && !items.length && (
            <div className="empty" style={{ padding: '12px 14px' }}>
              <strong>Nessuna news su {base} nelle ultime 24 ore.</strong>
              {err ? `Ultimo errore: ${err}` : 'Riprovo da solo ogni 5 minuti.'}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
