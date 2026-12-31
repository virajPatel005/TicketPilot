# TicketPilot public demo image: local API + Streamlit UI in one container.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/cache/huggingface \
    HUGGINGFACE_HUB_CACHE=/app/cache/huggingface/hub \
    TRANSFORMERS_CACHE=/app/cache/huggingface/transformers \
    SENTENCE_TRANSFORMERS_HOME=/app/cache/sentence-transformers \
    TORCH_HOME=/app/cache/torch \
    HF_HUB_DISABLE_PROGRESS_BARS=1 \
    API_BASE_URL=http://127.0.0.1:8000 \
    AUDIT_DB_PATH=/app/runtime/audit.db \
    CHROMA_PATH=/app/runtime/chroma \
    PORT=7860

WORKDIR /app

# Fixed non-root UID for writable runtime directories on the host.
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --create-home --home-dir /home/appuser appuser \
    && mkdir -p /app/runtime /app/cache/huggingface /app/cache/sentence-transformers /app/cache/torch \
    && chown -R 1000:1000 /app/runtime /app/cache /home/appuser

COPY requirements.docker.txt /app/requirements.docker.txt
RUN pip install --no-cache-dir -r /app/requirements.docker.txt

# Pre-download the embedding model at BUILD time so startup needs no HF network.
ARG EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
ENV EMBEDDING_MODEL=${EMBEDDING_MODEL}
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('${EMBEDDING_MODEL}')" \
    && chown -R 1000:1000 /app/cache

COPY --chown=1000:1000 app/ /app/app/
COPY --chown=1000:1000 ui/ /app/ui/
COPY --chown=1000:1000 kb/ /app/kb/
COPY --chown=1000:1000 eval/results_v1.json eval/results_v2.json eval/results_openai.json \
    eval/report_v1.md eval/report_v2.md /app/eval/
COPY --chown=1000:1000 scripts/docker_entrypoint.sh /app/scripts/docker_entrypoint.sh
RUN chmod +x /app/scripts/docker_entrypoint.sh

USER 1000:1000
# Only the Streamlit UI port is exposed; the API stays on 127.0.0.1:8000.
EXPOSE 7860
ENTRYPOINT ["/app/scripts/docker_entrypoint.sh"]
