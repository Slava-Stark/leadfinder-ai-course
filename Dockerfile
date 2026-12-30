FROM node:24-bookworm-slim AS ui
WORKDIR /app
RUN npm install -g pnpm@11.25.0
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY src ./src
COPY index.html tsconfig.json vite.config.ts ./
RUN pnpm run build
FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core ca-certificates chromium && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --only-binary=:all: --no-binary=pyaes -r requirements.txt && pip check && useradd --create-home lead
COPY --from=ui /app/dist ./dist
COPY parsers/ ./parsers/
COPY storage.py calls.py app.py assistant_ai.py sources.py triage.py report.py webcheck.py ./
USER lead
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=2 LEADFINDER_CLOUD=1
EXPOSE 10000
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --limit-concurrency 12 --timeout-keep-alive 5 --timeout-graceful-shutdown 15 --no-access-log"]
