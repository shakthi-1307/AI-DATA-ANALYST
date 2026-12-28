# Step 1: build the website
FROM node:22-slim AS website
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Step 2: the app itself
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY agent/ agent/
COPY backend/ backend/
COPY scripts/ scripts/
COPY sample_data/ sample_data/
COPY --from=website /build/dist frontend/dist
RUN useradd --create-home app && mkdir -p data/uploads && chown -R app data
USER app
EXPOSE 8000
# One worker only: the limits are counted in memory.
# The proxy headers give the visitor's real address behind a hosting service.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
