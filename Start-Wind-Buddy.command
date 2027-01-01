#!/bin/zsh
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "")"

echo "=============================================="
echo "  Wind & Travel Buddy wird gestartet..."
echo "=============================================="
echo "  Mac:    http://127.0.0.1:8000/"
if [ -n "$LAN_IP" ]; then
  echo "  iPhone: http://${LAN_IP}:8000/"
fi
echo "  Doku:   http://127.0.0.1:8000/docs"
echo "----------------------------------------------"
echo "  Zum Beenden: Ctrl + C drücken"
echo "=============================================="
echo ""

if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then
  if curl -fsS --max-time 1 "http://127.0.0.1:8000/health" >/dev/null 2>&1; then
    echo "Wind & Travel Buddy läuft bereits auf Port 8000 – öffne Browser..."
    open "http://127.0.0.1:8000/"
    exit 0
  else
    echo "FEHLER: Port 8000 ist bereits von einem anderen Prozess belegt:"
    lsof -nP -iTCP:8000 -sTCP:LISTEN
    exit 1
  fi
fi

(sleep 1.5 && open "http://127.0.0.1:8000/") &

exec .venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
