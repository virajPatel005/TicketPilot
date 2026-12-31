#!/usr/bin/env bash
# Start the internal API and the public Streamlit UI in a single container.
set -euo pipefail

PORT="${PORT:-7860}"
export PORT

# Exactly one API worker, bound to loopback only (never published).
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 &
API_PID=$!
export API_PID

cleanup() {
    kill "$API_PID" "${UI_PID:-}" 2>/dev/null || true
    wait "$API_PID" "${UI_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT

# Wait until the API has finished KB startup (kb_ready true), max 120s.
python - <<'PY'
import json
import os
import sys
import time
import urllib.request

pid = int(os.environ["API_PID"])
deadline = time.monotonic() + 120
while time.monotonic() < deadline:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        print("ERROR: API process exited before /health was ready",
              file=sys.stderr)
        sys.exit(1)
    try:
        with urllib.request.urlopen(
                "http://127.0.0.1:8000/health", timeout=2) as resp:
            if json.load(resp).get("kb_ready") is True:
                sys.exit(0)
    except Exception:
        pass
    time.sleep(1)
print("ERROR: API /health did not report kb_ready=true within 120s",
      file=sys.stderr)
sys.exit(1)
PY

python -m streamlit run ui/main.py \
    --server.address=0.0.0.0 \
    --server.port="${PORT}" \
    --server.headless=true \
    --server.enableCORS=false \
    --server.enableXsrfProtection=false \
    --browser.gatherUsageStats=false &
UI_PID=$!

# If either process exits, stop the other and exit with its status.
set +e
wait -n "$API_PID" "$UI_PID"
STATUS=$?
set -e
kill "$API_PID" "$UI_PID" 2>/dev/null || true
wait "$API_PID" "$UI_PID" 2>/dev/null || true
exit "$STATUS"
