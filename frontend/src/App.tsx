import { useEffect, useState } from 'react'
import { TopBar } from './components/TopBar'
import { SignalsPanel } from './components/Signals'
import { ChartPanel } from './components/ChartPanel'
import { AccountPanel } from './components/AccountPanel'
import { SettingsDrawer } from './components/SettingsDrawer'
import { Backtest } from './components/Backtest'
import { Metrics } from './components/Metrics'
import { Toasts } from './components/Toasts'
import { askPermission } from './lib/alerts'
import { useStore } from './lib/store'

export default function App() {
  const [left, setLeft] = useState(() => localStorage.getItem('col.left') !== '0')
  const [right, setRight] = useState(() => localStorage.getItem('col.right') !== '0')
  const linkOk = useStore((s) => s.link)
  const stopped = useStore((s) => s.stopped)
  useEffect(() => localStorage.setItem('col.left', left ? '1' : '0'), [left])
  useEffect(() => localStorage.setItem('col.right', right ? '1' : '0'), [right])
  useEffect(() => {
    const once = () => askPermission()
    window.addEventListener('pointerdown', once, { once: true })
  }, [])

  return (
    <div className={`app ${left ? '' : 'no-left'} ${right ? '' : 'no-right'}`}>
      <TopBar left={left} right={right} onLeft={() => setLeft((x) => !x)} onRight={() => setRight((x) => !x)} />
      {left && <SignalsPanel />}
      <ChartPanel />
      {right && <AccountPanel />}
      <SettingsDrawer />
      <Backtest />
      <Metrics />
      <Toasts />
      {!linkOk && (
        <div className="offline" role="alert">
          {stopped ? (
            <><strong>Programma spento.</strong> Per riaccenderlo usa avvio.bat (con finestra) o avvio-silenzioso.vbs (in background): questa pagina si ricollega da sola.</>
          ) : (
            <><strong>Il programma non risponde.</strong> Se si è chiuso per un errore il lanciatore lo riavvia in pochi secondi; altrimenti avvialo con avvio.bat. Mi ricollego da solo appena torna disponibile.</>
          )}
        </div>
      )}
    </div>
  )
}
