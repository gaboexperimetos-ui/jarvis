#!/usr/bin/env bash
# wa-watchdog: mantiene vivo el bridge de WhatsApp de Hermes.
# Si el puerto 3000 no escucha o el proceso bridge.js no existe, lo reinicia.
# Si el gateway está caído, hace `systemctl --user restart hermes-gateway` como último recurso.
set -u
LOG="$HOME/.hermes/logs/wa-watchdog.log"
mkdir -p "$(dirname "$LOG")"
BRIDGE_JS="$HOME/.hermes/hermes-agent/scripts/whatsapp-bridge/bridge.js"
NODE_BIN="$(ls "$HOME"/.hermes/tools/node-*/bin/node 2>/dev/null | head -1)"
SESSION="$HOME/.hermes/whatsapp/session"

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

port_ok() { ss -ltn 2>/dev/null | grep -q ':3000 '; }
proc_ok() { pgrep -f 'whatsapp-bridge/bridge.js' >/dev/null 2>&1; }

if port_ok && proc_ok; then
  exit 0
fi

log "bridge caido (port_ok=$(port_ok && echo 1 || echo 0) proc_ok=$(proc_ok && echo 1 || echo 0)); intentando levantar"

# Si el gateway está activo pero el bridge no, el gateway suele relanzarlo; esperamos un poco.
if systemctl --user is-active --quiet hermes-gateway; then
  sleep 5
  if port_ok && proc_ok; then
    log "recuperado por el gateway"
    exit 0
  fi
  # Último recurso: reiniciar el gateway (relanza el bridge).
  log "reiniciando hermes-gateway"
  systemctl --user restart hermes-gateway
  sleep 8
  if port_ok && proc_ok; then
    log "recuperado tras reinicio del gateway"
    exit 0
  fi
  log "FALLO: sigue caido tras reinicio del gateway"
  exit 1
fi

# Gateway caído: levantarlo.
log "gateway caido; arrancando hermes-gateway"
systemctl --user start hermes-gateway
sleep 8
if port_ok && proc_ok; then
  log "recuperado tras arrancar el gateway"
  exit 0
fi
log "FALLO: no se pudo recuperar WhatsApp"
exit 1