FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/index.html frontend/vite.config.ts frontend/tsconfig.json ./
COPY frontend/src/ src/
RUN npm run build

FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MM_APP_ENV=production MM_STORAGE=/data MM_MODEL_DIR=/data/models \
    MM_FRONTEND_DIR=/app/frontend/dist HF_HOME=/data/huggingface PORT=8000
WORKDIR /app
RUN apt-get update \
    && apt-get install --no-install-recommends -y ffmpeg fonts-dejavu-core ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home meetingmind \
    && install -d -o meetingmind -g meetingmind -m 0700 /data /data/models /data/huggingface
COPY backend/requirements*.txt backend/
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.16.0 \
    && pip install --no-cache-dir -r backend/requirements-ai.txt \
    && pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
COPY backend/app/ backend/app/
COPY scripts/download_models.py scripts/download_models.py
COPY --from=frontend /build/dist frontend/dist/
USER meetingmind
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import os, urllib.request as r; from urllib.parse import urlsplit; host=urlsplit(os.environ['MM_PUBLIC_ORIGIN']).hostname; r.urlopen(r.Request('http://127.0.0.1:'+os.environ['PORT']+'/api/v1/ready', headers={'Host':host}), timeout=3).close()"
CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --timeout-graceful-shutdown 20"]
