import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Check, ChevronRight, CircleDashed, X } from 'lucide-react'
import { ddhhmm } from '../../lib/format'
import { Dir, Popover, Seg } from '../ui'
import { Bilancia, Capitale, Film, Traccia } from './grafici'
import { GLOSSARIO, R, SCARTO, USCITA, fraseAdesso, frasePerche, fraseTrade, perc, mila, durata, segnale, soldi, tappe, usd, verso } from './testi'
import type { Conto, DatiML, MotivoScarto, Trade } from './tipi'
import './ml.css'

/** Termine con spiegazione a comparsa: clic, tastiera o passaggio del mouse. */
export function G({ k, children }: { k: keyof typeof GLOSSARIO; children: ReactNode }) {
  const [r, setR] = useState<DOMRect | null>(null)
  return (
    <>
      <button type="button" className="ml-g" aria-expanded={!!r} onClick={(e) => setR(e.currentTarget.getBoundingClientRect())}>{children}</button>
      {r && <Popover anchor={r} onClose={() => setR(null)} width={290}><p className="ml-gloss">{GLOSSARIO[k]}</p></Popover>}
    </>
  )
}

const VISTE = [
  { v: 'adesso', nome: 'Adesso' }, { v: 'storia', nome: 'Storia del trade' }, { v: 'funziona', nome: 'Sta funzionando?' },
  { v: 'tu', nome: 'Tu e il modello' }, { v: 'imparato', nome: 'Cosa ha imparato' },
] as const
type Vista = (typeof VISTE)[number]['v']

const STATO: Record<DatiML['stato'], string> = {
  'IN TEST': 'Il giudice è ancora alla prova sullo storico.',
  'NON SUPERATO': 'Nella prova storica il giudice non ha superato tutti i criteri. Opera solo in paper, per vedere e misurare: non è una base per usare soldi veri.',
  'IN OSSERVAZIONE': 'Ha superato la prova storica. Ora deve confermarsi dal vivo per almeno 90 giorni e 100 trade.',
  VALIDATO: 'Ha superato la prova storica e quella dal vivo.',
  SOSPESO: 'Non apre nuovi trade finché i dati o le probabilità non tornano affidabili. Quelli aperti restano seguiti.',
}

export function Scheda({ d, onClose, avviso }: { d: DatiML; onClose: () => void; avviso?: ReactNode }) {
  const [vista, setVista] = useState<Vista>('adesso')
  const [id, setId] = useState<string | null>(null)
  const [st, setSt] = useState<DOMRect | null>(null)
  const corpo = useRef<HTMLDivElement>(null)
  const apri = (t: Trade) => { setId(chiave(t)); setVista('storia') }
  useEffect(() => { corpo.current?.scrollTo(0, 0) }, [vista])
  const frecce = (e: React.KeyboardEvent) => {
    const k = VISTE.findIndex((x) => x.v === vista) + (e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0)
    const n = VISTE[(k + VISTE.length) % VISTE.length].v
    if (n !== vista) { setVista(n); document.getElementById(`ml-tab-${n}`)?.focus() }
  }
  return (
    <section className="ml" role="dialog" aria-label="Modulo ML">
      <header className="ml-testa">
        <h1>Modulo ML</h1>
        <button className={`ml-stato ${d.stato === 'SOSPESO' ? 'sosp' : ''}`} onClick={(e) => setSt(e.currentTarget.getBoundingClientRect())} aria-expanded={!!st}>
          {d.stato === 'VALIDATO' ? <Check size={12} /> : <CircleDashed size={12} />}{d.stato}
        </button>
        {st && <Popover anchor={st} onClose={() => setSt(null)} width={320}><p className="ml-gloss">{STATO[d.stato]}</p></Popover>}
        <span className="ml-paper">Soldi finti: nessun ordine arriva a OKX</span>
        <button className="btn ghost icon" onClick={onClose} title="Chiudi" aria-label="Chiudi"><X size={15} /></button>
      </header>
      {avviso}
      <nav className="tabs ml-tabs" role="tablist" aria-label="Viste del modulo" onKeyDown={frecce}>
        {VISTE.map((x) => <button key={x.v} id={`ml-tab-${x.v}`} role="tab" aria-selected={vista === x.v} tabIndex={vista === x.v ? 0 : -1} className={`tab ${vista === x.v ? 'on' : ''}`} onClick={() => setVista(x.v)}>{x.nome}</button>)}
      </nav>
      <div className="ml-corpo scroll" ref={corpo} role="tabpanel" aria-labelledby={`ml-tab-${vista}`}>
        {vista === 'adesso' && <Adesso d={d} apri={apri} />}
        {vista === 'storia' && <Storia d={d} id={id} setId={setId} />}
        {vista === 'funziona' && <Funziona d={d} />}
        {vista === 'tu' && <Tu d={d} />}
        {vista === 'imparato' && <Imparato d={d} />}
      </div>
      <footer className="ml-piede">{d.salute.voci.map((v) => <span key={v.testo} className={v.ok ? '' : 'male'}>{v.testo}</span>)}</footer>
    </section>
  )
}

const chiave = (t: Trade) => `${t.conto}-${t.id}`
const Titolo = ({ a, b }: { a: ReactNode; b?: ReactNode }) => <div className="ml-frase"><h2>{a}</h2>{b && <p>{b}</p>}</div>
const segno = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : '')

// ------------------------------------------------------------------ Adesso
function Adesso({ d, apri }: { d: DatiML; apri: (t: Trade) => void }) {
  const [a, b] = fraseAdesso(d)
  return (
    <>
      <Titolo a={a} b={b} />
      <div className="ml-conti">
        <ContoVivo d={d} c="principale" apri={apri} nome="Conto principale" nota={<>Apre solo se il <G k="atteso">guadagno atteso</G> copre i costi. Rischia l’1% a trade.</>} />
        <ContoVivo d={d} c="esplorazione" apri={apri} nome="Esplorazione" nota={<>Prende <G k="esplorazione">a caso fra gli scartati</G>, per controllo. Rischia lo 0,25%.</>} />
      </div>
      <Occasioni d={d} apri={apri} />
    </>
  )
}

function ContoVivo({ d, c, nome, nota, apri }: { d: DatiML; c: Conto; nome: string; nota: ReactNode; apri: (t: Trade) => void }) {
  const s = d.conti[c]
  const aperti = d.trade.filter((t) => t.conto === c && !t.uscita)
  const vivo = aperti.reduce((x, t) => x + t.ora_r * t.rischio, 0)
  return (
    <section className="ml-conto">
      <div className="ml-conto-testa">
        <div><h3>{nome}</h3><p className="faint">{nota}</p></div>
        <div className="ml-saldo num">
          <strong>{mila(s.capitale)} $</strong>
          <span className="faint">{usd(s.capitale - s.iniziale)} dai trade chiusi</span>
          <span className="faint">{usd(vivo)} su quelli aperti</span>
        </div>
      </div>
      {aperti.length === 0 ? <p className="empty">Nessun trade aperto. {c === 'principale' ? 'Apre quando un’occasione promette abbastanza da coprire i costi.' : 'Pesca un’occasione scartata appena ne arriva una.'}</p> : (
        <ul className="ml-aperti">
          {aperti.map((t) => (
            <li key={t.id}>
              <button onClick={() => apri(t)} aria-label={`Apri la storia di ${t.asset} ${verso(t.lato)}`}>
                <span className="ml-chi"><span><strong>{t.asset}</strong> <Dir side={verso(t.lato)} /></span><small>{segnale(t.fonte)}</small><small>da {durata(d.ora - t.t0)}</small></span>
                <Traccia t={t} />
                <span className="ml-ora num"><strong className={segno(t.ora_r)}>{usd(t.ora_r * t.rischio)}</strong><small>{R(t.ora_r)}</small></span>
                <ChevronRight size={14} className="faint" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {aperti.length > 0 && <p className="ml-legenda faint"><i className="l-prezzo" /> prezzo dall’ingresso <i className="l-target" /> <G k="target">target</G> <i className="l-stop" /> <G k="stop">stop</G></p>}
    </section>
  )
}

function Occasioni({ d, apri }: { d: DatiML; apri: (t: Trade) => void }) {
  const [f, setF] = useState<MotivoScarto | null>(null)
  const conta = useMemo(() => {
    const m = new Map<MotivoScarto, number>()
    d.occasioni.forEach((o) => m.set(o.motivo, (m.get(o.motivo) ?? 0) + 1))
    return [...m].sort((a, b) => b[1] - a[1])
  }, [d])
  const max = Math.max(1, ...conta.map((c) => c[1]))
  const righe = d.occasioni.filter((o) => !f || o.motivo === f)
  if (!d.occasioni.length) return null
  return (
    <section className="ml-occ">
      <div>
        <h3>Cosa ha deciso nelle ultime 24 ore</h3>
        <p className="faint">Ogni segnale dello scanner passa dal giudice. Scegli un motivo per vedere quali.</p>
        <ul className="ml-motivi">
          {conta.map(([m, n]) => (
            <li key={m}><button aria-pressed={f === m} onClick={() => setF(f === m ? null : m)} title={SCARTO[m].lungo}>
              <span>{SCARTO[m].breve}</span><span className="ml-barra"><i className={m === 'preso' ? 'presa' : ''} style={{ width: `${(n / max) * 100}%` }} /></span><span className="num">{n}</span>
            </button></li>
          ))}
        </ul>
        {f && <p className="ml-spiega">{SCARTO[f].lungo}</p>}
      </div>
      <div className="ml-tab-wrap scroll">
        <table className="ml-tab">
          <thead><tr><th>Ora</th><th>Asset</th><th>Segnale</th><th className="n"><G k="atteso">Atteso</G></th><th>Decisione</th></tr></thead>
          <tbody>
            {righe.map((o, i) => {
              const t = o.id != null ? d.trade.find((x) => x.id === o.id && x.conto === o.conto) : undefined
              return (
                <tr key={i}>
                  <td className="num faint">{ddhhmm(o.t)}</td><td><strong>{o.asset}</strong> <Dir side={verso(o.lato)} short /></td><td>{segnale(o.fonte)}</td>
                  <td className="n num">{R(o.atteso)}</td>
                  <td>{o.conto === 'principale' ? 'Presa' : SCARTO[o.motivo].breve}{o.conto === 'esplorazione' && ' · presa in esplorazione'}{t && <button className="ml-vai" onClick={() => apri(t)}>vedi il trade</button>}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

// ------------------------------------------------------------------ Storia del trade
function Storia({ d, id, setId }: { d: DatiML; id: string | null; setId: (s: string) => void }) {
  const [c, setC] = useState<Conto>(() => (id?.startsWith('esplorazione') ? 'esplorazione' : 'principale'))
  const lista = d.trade.filter((t) => t.conto === c).sort((a, b) => Number(!!a.uscita) - Number(!!b.uscita) || (b.uscita?.t ?? b.t0) - (a.uscita?.t ?? a.t0))
  const t = lista.find((x) => chiave(x) === id) ?? lista[0]
  const [fuoco, setFuoco] = useState<number | null>(null)
  return (
    <div className="ml-storia">
      <aside>
        <Seg full value={c} onChange={setC} options={[{ v: 'principale', label: 'Principale' }, { v: 'esplorazione', label: 'Esplorazione' }]} />
        <ul className="ml-lista scroll">
          {lista.map((x) => (
            <li key={x.id}><button aria-current={x === t} onClick={() => setId(chiave(x))}>
              <span><strong>{x.asset}</strong> <Dir side={verso(x.lato)} short /></span>
              <span className={`num ${segno(x.ora_r)}`}>{R(x.ora_r)}</span>
              <small>{x.uscita ? USCITA[x.uscita.motivo] : 'Aperto'}</small><small className="num">{ddhhmm(x.uscita?.t ?? x.t0)}</small>
            </button></li>
          ))}
        </ul>
      </aside>
      {!t ? <p className="empty">Questo conto non ha ancora fatto trade.</p> : (
        <article>
          <Titolo a={fraseTrade(t)} b={frasePerche(t)} />
          <div className="ml-esito">
            <span className={`ml-esito-n num ${segno(t.ora_r)}`}>{usd(t.ora_r * t.rischio)}</span>
            <span>{t.uscita ? `${USCITA[t.uscita.motivo]} dopo ${durata(t.uscita.t - t.t0)}` : `Aperto da ${durata(d.ora - t.t0)}`} · <span className="num">{R(t.ora_r)}</span>{t.uscita ? ', costi compresi' : ', prima dei costi'}</span>
            {t.ricostruito && <span className="tag" title="Il PC era spento: il percorso è stato ricostruito dalle candele da 1 minuto">ricostruito</span>}
          </div>
          <Film t={t} fuoco={fuoco} onFuoco={setFuoco} />
          {t.usa_modello === false ? <p className="ml-legenda faint"><i className="l-stop" /> <G k="stop">stop</G> Su azioni e materie prime le uscite del modello non hanno dimostrato di aiutare: qui vale l’<G k="controllo">uscita semplice</G>, senza target.</p>
            : <p className="ml-legenda faint"><i className="l-target" /> <G k="target">target</G> deciso dal modello, che lo sposta a ogni candela <i className="l-stop" /> <G k="stop">stop</G> <i className="l-resta" /> quanto si aspetta ancora di guadagnare restando</p>}
          <div className="ml-due">
            <section>
              <h3>Perché {t.conto === 'principale' ? 'è entrato' : 'il giudice lo scartava'}</h3>
              <p className="faint">Il giudice parte da quanto rende un segnale qualunque e aggiunge o toglie, in <G k="R">R</G>.</p>
              <Bilancia motivi={t.motivi} somma={t.atteso} nota={t.atteso >= 0.05 ? 'Sopra la soglia di 0,05 R: il conto principale può aprire.' : 'Sotto la soglia di 0,05 R: il conto principale non apre.'} />
            </section>
            <section>
              <h3>Cosa ha fatto</h3>
              <ol className="ml-tappe">
                {tappe(t).map((x, i) => (
                  <li key={i} className={x.forte ? 'forte' : ''} onMouseEnter={() => setFuoco(x.t)} onMouseLeave={() => setFuoco(null)}>
                    <span className="num faint">{ddhhmm(x.t)}</span><div><strong>{x.titolo}</strong><p>{x.testo}</p></div>
                  </li>
                ))}
              </ol>
              <Numeri t={t} />
            </section>
          </div>
        </article>
      )}
    </div>
  )
}

function Numeri({ t }: { t: Trade }) {
  const dopo = t.uscita && t.controllo
  return (
    <dl className="ml-numeri num">
      <div><dt>Rischio</dt><dd>{mila(t.rischio)} $</dd></div>
      <div><dt>Valore della posizione</dt><dd>{mila(t.valore)} $</dd></div>
      <div><dt>Candela di riferimento</dt><dd>{t.rif === '1d' ? '1 giorno' : t.rif === '4h' ? '4 ore' : '1 ora'}</dd></div>
      {t.uscita && <div><dt>Costi e funding</dt><dd>{usd((t.uscita.costi + t.uscita.funding) * t.rischio, 1)}</dd></div>}
      <div className="largo"><dt><G k="controllo">Con l’uscita semplice</G></dt><dd>{t.controllo ? <>{soldi(t.controllo.r, t.rischio)}{dopo && Math.abs(t.uscita!.r - t.controllo.r) > 0.02 && <span className="faint"> · {t.uscita!.r > t.controllo.r ? 'il modello ha fatto meglio' : 'il modello ha fatto peggio'}</span>}</> : 'ancora aperto'}</dd></div>
    </dl>
  )
}

// ------------------------------------------------------------------ Sta funzionando?
function Funziona({ d }: { d: DatiML }) {
  const [q, setQ] = useState<'vivo' | 'storico'>('vivo')
  const [g, setG] = useState(d.criteri[0]?.gruppo ?? '')
  const cr = d.criteri.find((x) => x.gruppo === g)
  const giorni = Math.floor((d.ora - d.inizio) / 86_400_000)
  const p = d.conti.principale
  const vivo = `Dal vivo è ${p.chiusi >= 100 && giorni >= 90 ? 'ora di tirare le somme' : 'presto per dirlo'}: ${p.chiusi} trade chiusi dei 100 che servono, ${giorni} giorni su 90.`
  const passati = d.criteri.map((x) => `${x.voci.filter((v) => v.passa).length} su ${x.voci.length} ${x.gruppo === 'crypto' ? 'sulle crypto' : 'sugli altri asset'}`).join(', ')
  return (
    <>
      <Titolo a={d.criteri.every((x) => x.voci.every((v) => v.passa)) ? 'Nella prova storica sì.' : 'Nella prova storica no: il risultato non si distingue dalla fortuna.'} b={<>Criteri superati: {passati}. {vivo}</>} />
      <section className="ml-blocco">
        <div className="ml-blocco-testa">
          <h3>{q === 'vivo' ? 'I due conti dal vivo' : 'La prova sullo storico delle crypto'}</h3>
          <Seg value={q} onChange={setQ} options={[{ v: 'vivo', label: 'Dal vivo' }, { v: 'storico', label: 'Prova storica' }]} />
        </div>
        {q === 'vivo'
          ? <Capitale base={p.iniziale} banda={d.casuali_vivo ?? undefined} serie={[{ nome: 'Principale', punti: p.curva, cls: 's1' }, { nome: 'Esplorazione', punti: d.conti.esplorazione.curva, cls: 's2' }]} vuoto="Il grafico parte dal primo trade chiuso." />
          : <Capitale base={10000} serie={[{ nome: 'Il giudice', punti: d.storico.curva.map((r) => [r[0], r[1]]), cls: 's1' }]} banda={d.storico.curva.map((r) => [r[0], r[2], r[4]])} />}
        <p className="ml-legenda faint">
          {q === 'storico' || d.casuali_vivo ? <><i className="l-banda" /> dove finiscono 90 prove su 100 con <G k="casuali">ingressi a caso</G>. Se la linea ci sta dentro, il modulo non ha dimostrato niente.</>
            : <>Il confronto con gli <G k="casuali">ingressi a caso</G> compare dopo 10 trade chiusi.</>}
        </p>
      </section>
      <section className="ml-blocco">
        <div className="ml-blocco-testa">
          <h3>I sette criteri, tutti da superare</h3>
          <Seg value={g} onChange={setG} options={d.criteri.map((x) => ({ v: x.gruppo, label: x.nome }))} />
        </div>
        <table className="ml-tab criteri">
          <thead><tr><th>Domanda</th><th>Serve</th><th>Risultato</th><th>Esito</th></tr></thead>
          <tbody>{cr?.voci.map((v) => (
            <tr key={v.nome}><td><strong>{v.nome}</strong></td><td>{v.serve}</td><td className="num">{v.ottenuto}</td>
              <td className={`ml-esito-c ${v.passa ? 'si' : ''}`}>{v.passa ? <Check size={13} /> : <X size={13} />}{v.passa ? 'Superato' : 'Non superato'}</td></tr>
          ))}</tbody>
        </table>
        <p className="faint">{cr?.prova} Fissati prima di vedere i risultati e mai cambiati. Tentativi fatti finora: {d.tentativi}. <G k="sigillo">Mesi sigillati</G> ancora chiusi.</p>
      </section>
    </>
  )
}

// ------------------------------------------------------------------ Tu e il modello
/** 1 favorevole, 0 circa alla pari, −1 contrario: stesse soglie di "Analizza il trade". */
const opinione = (atteso: number) => (atteso >= 0.05 ? 1 : atteso > -0.05 ? 0 : -1)

function Tu({ d }: { d: DatiML }) {
  const v = d.tuoi.voci
  const finiti = v.filter((x) => x.r != null)
  const media = (s: typeof v) => (s.length ? s.reduce((a, x) => a + x.r!, 0) / s.length : null)
  const si = finiti.filter((x) => opinione(x.atteso) > 0), no = finiti.filter((x) => opinione(x.atteso) < 0)
  const giusto = si.filter((x) => x.r! > 0).length + no.filter((x) => x.r! <= 0).length, detti = si.length + no.length
  return (
    <>
      <Titolo a={v.length === 0 || d.tuoi.esempio ? 'Quando apri un trade, il giudice scrive qui cosa ne pensa.' : detti ? `Il giudice si è sbilanciato su ${detti} dei tuoi trade chiusi e ci ha preso ${giusto} ${giusto === 1 ? 'volta' : 'volte'}.` : `Ho scritto un parere su ${v.length === 1 ? 'un tuo trade' : `${v.length} dei tuoi trade`}. Per i conti serve che si chiudano.`}
        b="Il parere è scritto all’apertura, prima di sapere come va a finire, e non si può cambiare dopo. Non tocca i tuoi trade." />
      {d.tuoi.esempio && <p className="ml-nota">Righe di esempio: sono segnali dello storico al posto dei tuoi trade. Quelle vere cominciano dal primo trade che apri a modulo acceso.</p>}
      {finiti.length > 0 && (
        <div className="ml-accordo">
          {([['Quando era favorevole', si], ['Quando era contrario', no]] as const).map(([n, s]) => (
            <div key={n}><h3>{n}</h3><p><span className={`num ml-esito-n ${segno(media(s) ?? 0)}`}>{media(s) == null ? '–' : R(media(s)!)}</span> in media, {s.length} trade, {s.filter((x) => x.r! > 0).length} in utile</p></div>
          ))}
        </div>
      )}
      {finiti.length > 0 && finiti.length < 50 && <p className="faint ml-largo">Con così pochi trade la differenza può essere solo fortuna. Da 400 trade in su proverò se aggiungerli allo studio rende il giudice migliore.</p>}
      {v.length === 0 ? <p className="empty">Vale per i trade paper e per quelli reali: basta aprirli dallo scanner come sempre.</p> : (
        <table className="ml-tab">
          <thead><tr><th>Apertura</th><th>Asset</th><th>Parere prima</th><th className="n"><G k="atteso">Atteso</G></th><th className="n">In utile</th><th className="n">Com’è finita</th><th>Chi aveva ragione</th></tr></thead>
          <tbody>{v.map((x, i) => (
            <tr key={i}><td className="num faint">{ddhhmm(x.t)}</td><td><strong>{x.asset}</strong> <Dir side={verso(x.lato)} /></td><td>{['Contrario', 'Quasi alla pari', 'Favorevole'][opinione(x.atteso) + 1]}</td>
              <td className="n num">{R(x.atteso)}</td><td className="n num">{perc(x.prob)}</td><td className={`n num ${segno(x.r ?? 0)}`}>{x.r == null ? 'aperto' : R(x.r)}</td>
              <td>{x.r == null || !opinione(x.atteso) ? '–' : opinione(x.atteso) > 0 ? (x.r > 0 ? 'Tutti e due' : 'Nessuno dei due') : x.r > 0 ? 'Tu' : 'Il modello'}</td></tr>
          ))}</tbody>
        </table>
      )}
    </>
  )
}

// ------------------------------------------------------------------ Cosa ha imparato
function Imparato({ d }: { d: DatiML }) {
  const v = d.versioni.find((x) => x.in_uso) ?? d.versioni[0]
  const max = Math.max(...d.importanza.map((i) => i.quota))
  const anno = (t: number) => new Date(t).toLocaleDateString('it-IT', { month: 'long', year: 'numeric' })
  return (
    <>
      <Titolo a={`È in uso la ${v.nome.toLowerCase()}, che ha studiato ${mila(v.esempi)} occasioni.`} b={d.prossimo} />
      <div className="ml-due">
        <section>
          <h3>Diario delle versioni</h3>
          <ol className="ml-versioni">
            {d.versioni.map((x) => (
              <li key={x.nome}><strong>{x.nome}</strong>{x.in_uso && <span className="tag ev">in uso</span>}<span className="faint">nata il {new Date(x.nata).toLocaleDateString('it-IT')} · dati da {anno(x.dal)} a {anno(x.al)}</span>
                <ul>{x.note.map((n) => <li key={n}>{n}</li>)}</ul></li>
            ))}
          </ol>
        </section>
        <section>
          <h3>Cosa conta di più nelle sue decisioni</h3>
          <p className="faint">Quota del ragionamento sulle crypto. Dice cosa guarda, non che abbia ragione a guardarlo.</p>
          <ul className="ml-motivi fermi">
            {d.importanza.map((i) => <li key={i.nome}><div><span>{i.nome}</span><span className="ml-barra"><i style={{ width: `${(i.quota / max) * 100}%` }} /></span><span className="num">{perc(i.quota)}</span></div></li>)}
          </ul>
        </section>
      </div>
      <section className="ml-blocco">
        <h3>Quando dice «30 volte su 100», succede davvero?</h3>
        <Calibrazione d={d} />
      </section>
    </>
  )
}

function Calibrazione({ d }: { d: DatiML }) {
  if (!d.calibrazione.length) return <p className="empty">Servono almeno 150 trade.</p>
  const max = Math.max(...d.calibrazione.flatMap((c) => [c.dichiarata, c.reale]), 0.4) * 1.1
  return (
    <>
      <div className="ml-cal">
        {d.calibrazione.map((c) => {
          const a = (c.dichiarata / max) * 100, b = (c.reale / max) * 100
          return (
            <div key={c.dichiarata} className="ml-cal-riga">
              <span>Diceva <strong className="num">{perc(c.dichiarata)}</strong></span>
              <span className="ml-cal-asse"><i className="tratto" style={{ left: `${Math.min(a, b)}%`, width: `${Math.abs(a - b)}%` }} /><i className="detto" style={{ left: `${a}%` }} /><i className="vero" style={{ left: `${b}%` }} /></span>
              <span>è successo <strong className="num">{perc(c.reale)}</strong> <span className="faint num">su {mila(c.trade)} trade</span></span>
            </div>
          )
        })}
      </div>
      <p className="ml-legenda faint"><i className="l-detto" /> quello che diceva <i className="l-vero" /> quello che è successo. Più sono vicini, più ci si può fidare delle sue percentuali.</p>
    </>
  )
}
