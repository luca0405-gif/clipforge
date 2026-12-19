#!/usr/bin/env bash
# ClipForge unter macOS/Linux einrichten (einmalig) und starten.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for c in uv node ffmpeg; do command -v "$c" >/dev/null || { echo "Fehlt: $c"; exit 1; }; done
command -v deno >/dev/null || echo "Hinweis: Deno fehlt – YouTube-Downloads brauchen es (curl -fsSL https://deno.land/install.sh | sh)."
if [ ! -f "$ROOT/frontend/dist/index.html" ]; then
  (cd "$ROOT/frontend" && (command -v pnpm >/dev/null && pnpm install && pnpm build || (npm install && npm run build)))
fi
cd "$ROOT/backend"
uv sync --extra faces
exec uv run clipforge
