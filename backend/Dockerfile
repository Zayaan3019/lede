FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/opt/models HF_HUB_DISABLE_TELEMETRY=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the embedding model into the image so a fresh container never
# downloads it at runtime (and never depends on Hugging Face being up).
RUN python -c "from fastembed import TextEmbedding; list(TextEmbedding('BAAI/bge-small-en-v1.5').embed(['warm']))"

COPY lede ./lede
RUN useradd --create-home --uid 10001 lede && chown -R lede /app /opt/models
USER lede

EXPOSE 8000
# The same image runs both processes:
#   api:    uvicorn lede.api:app
#   worker: python -m lede.worker
CMD ["uvicorn", "lede.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers"]
