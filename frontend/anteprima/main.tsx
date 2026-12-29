import { createRoot } from 'react-dom/client'
import { Scheda } from '../src/components/ml/Scheda'
import type { DatiML } from '../src/components/ml/tipi'
import '../src/index.css'
import '../src/app.css'
import dati from './dati.json'

createRoot(document.getElementById('root')!).render(
  <Scheda d={dati as unknown as DatiML} onClose={() => {}}
    avviso={<p className="ml-avviso" style={{ margin: 0 }}><strong>Anteprima.</strong> I trade sono veri ma del passato: 32 giorni della prova storica, fino al 23 maggio 2025. Ho scelto un periodo né fortunato né sfortunato, con il conto quasi in pari. Non è un risultato dal vivo.</p>} />,
)
