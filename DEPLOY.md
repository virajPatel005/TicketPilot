# Deploying TicketPilot (public demo container)

Single-container demo for Hugging Face Spaces (Docker SDK) and Render. The
image runs one internal FastAPI worker on `127.0.0.1:8000` and Streamlit on
`$PORT` (default `7860`) bound to `0.0.0.0`. The API port is never exposed.

## Environment variables (names only)

**Secrets** (never commit values; supply via Space/Render secrets or `--env-file`):

- `APP_API_TOKEN` — required when `DEMO_MODE=true`; sent as `X-API-Token` by the UI.
- `GROQ_API_KEY_1` … `GROQ_API_KEY_11` — Groq pool (round-robin; duplicates auto-deduped).
- `OPENROUTER_API_KEY_1` … `OPENROUTER_API_KEY_4` — only used when `ENABLE_OPENROUTER=true`.
- `OPENAI_API_KEY` — only used when `LLM_PROVIDER=openai` (final run, budget-guarded).
- `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` — optional tracing; app runs without them.

**Non-secret configuration:**

- `DEMO_MODE` — `true` for public demo (hides Key Usage / Eval Report, shows banner).
- `DEMO_DAILY_TICKET_CAP`, `RATE_LIMIT_PER_MIN` — demo throttles.
- `CONTACT_EMAIL`, `CONTACT_LINKEDIN` — optional demo footer contact links.
- `PORT` — Streamlit port (default `7860`; Spaces/Render inject their own).
- `API_BASE_URL` — defaults to `http://127.0.0.1:8000` in the image.
- `AUDIT_DB_PATH`, `CHROMA_PATH` — default to `/app/runtime/audit.db` and `/app/runtime/chroma`.
- `EMBEDDING_MODEL` — defaults to `sentence-transformers/all-MiniLM-L6-v2` (pre-downloaded at build time).
- `LLM_PROVIDER`, `GROQ_MODEL`, `OPENROUTER_MODEL`, `OPENAI_MODEL`, `ENABLE_OPENROUTER`, `CONFIDENCE_THRESHOLD`, `OPENAI_BUDGET_USD`, `GROQ_KEY_COOLDOWN_SEC`, `LANGFUSE_HOST`.

Notes: `DEMO_MODE=true` refuses to start unless `APP_API_TOKEN` is set. With no
LLM keys configured the container starts and serves the UI, but live triage
requests will fail until at least one key is supplied (do not send real
requests for a key-free smoke test).

## Ports

- `7860` (or `$PORT`): Streamlit UI, `0.0.0.0`, published to the host/proxy.
- `8000`: FastAPI/uvicorn, `127.0.0.1` only, **never** publish or expose.

## Build and run locally

Create an env file for the demo (values **unquoted** — `--env-file` does not
strip quotes). Example `demo.env`:

```text
DEMO_MODE=true
APP_API_TOKEN=replace-with-a-dummy-token
DEMO_DAILY_TICKET_CAP=300
RATE_LIMIT_PER_MIN=30
CONTACT_EMAIL=your.address@example.com
CONTACT_LINKEDIN=https://linkedin.com/in/your-handle
```

```bash
docker build -t ticketpilot:demo .
docker run --rm -p 7860:7860 --env-file ./demo.env ticketpilot:demo
```

Open `http://localhost:7860`. On Hugging Face Spaces (Docker SDK) and Render,
set the same variables in the platform's secrets/env UI; the platform sets
`PORT` and routes HTTPS to that port automatically.

## Health checks

Streamlit (from the host):

```bash
curl -s http://localhost:7860/_stcore/health   # ok
```

Internal API (from inside the container, since port 8000 is loopback-only):

```bash
docker exec <container-id> python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
# {"status":"ok","kb_ready":true}
```

The entrypoint itself waits up to 120 seconds for `kb_ready: true` before
starting Streamlit, and exits if either process dies.
