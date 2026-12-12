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

# Give the local provider a moment to bind before the bot starts handling requests.
sleep 2
exec python bot.py
