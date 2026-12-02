#!/usr/bin/env bash
# Scanner OKX EMA9/VWAP - avvio (Mac / Linux)
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Prima installazione: creo l'ambiente Python..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || { echo "Installazione fallita"; exit 1; }
fi
if [ ! -f frontend/dist/index.html ]; then
  (cd frontend && npm install && npm run build)
fi
echo "Scanner avviato: http://localhost:8000 (Ctrl+C per fermare)"
exec .venv/bin/python -m backend.main
