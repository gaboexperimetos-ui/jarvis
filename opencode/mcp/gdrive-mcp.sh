#!/usr/bin/env bash
# Lanza mcp-google-drive con un parche idempotente de versión de protocolo.
#
# mcp-google-drive 1.6.2 usa @modelcontextprotocol/sdk 0.4.0, que solo anuncia
# 2024-11-05. El router Rust (tower-mcp) exige >= 2025-03-26 y descarta el
# backend. El protocolo de tools es compatible; ampliamos la lista de versiones
# del SDK local. Si una actualización de npm lo revierte, se vuelve a aplicar.
set -euo pipefail

SDK="/home/gabo/.npm-global/lib/node_modules/mcp-google-drive/node_modules/@modelcontextprotocol/sdk/dist/types.js"

if [ -f "$SDK" ] && ! grep -q '2025-06-18' "$SDK"; then
  python3 - "$SDK" <<'PY'
import sys

path = sys.argv[1]
src = open(path, encoding="utf-8").read()
old = (
    'export const LATEST_PROTOCOL_VERSION = "2024-11-05";\n'
    'export const SUPPORTED_PROTOCOL_VERSIONS = [LATEST_PROTOCOL_VERSION, "2024-10-07"];'
)
new = (
    'export const LATEST_PROTOCOL_VERSION = "2025-11-25";\n'
    'export const SUPPORTED_PROTOCOL_VERSIONS = [LATEST_PROTOCOL_VERSION, "2025-06-18", '
    '"2025-03-26", "2024-11-05", "2024-10-07"];'
)
if old in src:
    open(path, "w", encoding="utf-8").write(src.replace(old, new))
PY
fi

exec /home/gabo/.npm-global/bin/mcp-google-drive "$@"
