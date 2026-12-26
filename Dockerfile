# Builds the web page, then puts it next to the backend, so one server and one link do everything.

FROM node:24-slim AS page
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend .
RUN npm run build

FROM python:3.14-slim
WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir --prefer-binary -r requirements.txt
COPY --chown=nobody backend .
COPY --from=page --chown=nobody /app/frontend/dist /app/frontend/dist
USER nobody
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
