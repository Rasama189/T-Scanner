import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// L'anteprima costruita è una pagina sola: si apre con un doppio clic, senza programmi accesi.
const unaPagina: Plugin = {
  name: 'una-pagina', enforce: 'post',
  generateBundle(_, b) {
    const html = b['index.html'] as { source: string }
    for (const [k, f] of Object.entries(b)) {
      if (f.type === 'chunk') html.source = html.source.replace(/<script type="module"[^>]*><\/script>/, '').replace('</body>', () => `<script type="module">${f.code.replaceAll('</script', '<\\/script')}</script></body>`)
      else if (k.endsWith('.css')) html.source = html.source.replace(/<link rel="stylesheet"[^>]*>/, () => `<style>${String(f.source).replaceAll('../fonts/', './fonts/')}</style>`)
      else continue
      delete b[k]
    }
  },
}
export default defineConfig({
  root: __dirname, base: './', publicDir: '../public', plugins: [react(), unaPagina], server: { port: 5199, strictPort: true },
  build: { outDir: '../../data/ml/anteprima', emptyOutDir: true, chunkSizeWarningLimit: 2000 },
})
