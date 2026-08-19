# Both halves of AdaptIQ in one image, so a single free instance runs the whole
# platform. The browser only ever talks to the Next server, which proxies /api
# to the backend inside the container.

# ── 1. Build the website ────────────────────────────────────────────────────
FROM node:20-slim AS web
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV NEXT_PUBLIC_API_URL=/api
ENV BACKEND_ORIGIN=http://127.0.0.1:8000
RUN npm run build

# ── 2. Runtime with Python and Node side by side ────────────────────────────
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
 && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-deploy.txt ./
RUN pip install --no-cache-dir -r requirements-deploy.txt

COPY backend/ ./backend/
COPY database/ ./database/
COPY --from=web /build/frontend/.next ./frontend/.next
COPY --from=web /build/frontend/public ./frontend/public
COPY --from=web /build/frontend/node_modules ./frontend/node_modules
COPY --from=web /build/frontend/package.json ./frontend/package.json
COPY --from=web /build/frontend/next.config.ts ./frontend/next.config.ts

ENV PYTHONUNBUFFERED=1
ENV RAG_EMBEDDING_BACKEND=hashing
ENV NEXT_PUBLIC_API_URL=/api
ENV BACKEND_ORIGIN=http://127.0.0.1:8000
ENV ENVIRONMENT=development
ENV PORT=3000

COPY start.sh ./start.sh
RUN chmod +x ./start.sh
EXPOSE 3000
CMD ["./start.sh"]
