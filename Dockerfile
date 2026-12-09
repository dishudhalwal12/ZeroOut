# Stage 1: Build React Frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI Backend + Static Frontend
#
# Production operator contract (set via Docker/Render env, never baked in):
#   ENVIRONMENT=production
#   SECRET_KEY=<random, >= 32 chars>          (required; no default exists)
#   TRUSTED_HOSTS=<exact deployed hostname>   e.g. TRUSTED_HOSTS=zeroout.onrender.com
#                                             (comma-separated, no scheme, no wildcards;
#                                              in the Render hostname format)
#   ADMIN_EMAIL=<bootstrap admin email>       (required with zero users at first boot)
#   ADMIN_PASSWORD=<min 12 chars>
#   ALLOW_DEMO_SEED=false                     (demo seeding stays off in production)
# Requests whose Host header is not in TRUSTED_HOSTS are rejected (400).
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
