#!/bin/sh
set -eu

# Keep the token provider private to this container; do not expose port 4416 publicly.
node /opt/bgutil-ytdlp-pot-provider/server/build/main.js --host 127.0.0.1 --port "${BGUTIL_PORT:-4416}" &
POT_PID=$!

# Stop the helper cleanly when Railway stops the service.
cleanup() {
  kill "$POT_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# Wait for the local provider to become healthy before the bot accepts downloads.
# If it is temporarily unavailable, keep the bot online and log a clear warning.
READY=0
ATTEMPT=0
while [ "$ATTEMPT" -lt 30 ]; do
  if curl -fsS "http://127.0.0.1:${BGUTIL_PORT:-4416}/ping" >/dev/null 2>&1; then
    READY=1
    break
  fi
  ATTEMPT=$((ATTEMPT + 1))
  sleep 1
done

if [ "$READY" -eq 1 ]; then
  echo "PO Token provider is healthy on 127.0.0.1:${BGUTIL_PORT:-4416}"
else
  echo "WARNING: PO Token provider did not become healthy; YouTube downloads may be blocked." >&2
fi

exec python bot.py
