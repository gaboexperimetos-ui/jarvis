#!/usr/bin/env bash
# Lanza un MCP de Google con solo las credenciales pedidas, leídas de ~/.hermes/.env.
# Uso: google-mcp.sh <binario> VAR1 VAR2 VAR3 ...
# Evita copiar los secretos a opencode.json y mantiene una sola fuente de verdad.
set -euo pipefail

ENV_FILE="${HERMES_ENV:-/home/gabo/.hermes/.env}"
bin="${1:?falta el binario}"; shift

for var in "$@"; do
  line="$(grep -m1 "^${var}=" "$ENV_FILE" || true)"
  if [ -z "$line" ]; then
    echo "google-mcp: falta ${var} en ${ENV_FILE}" >&2
    exit 1
  fi
  val="${line#*=}"
  val="${val%$'\r'}"
  val="${val%\"}"; val="${val#\"}"
  val="${val%\'}"; val="${val#\'}"
  export "${var}=${val}"
done

exec "$bin"
