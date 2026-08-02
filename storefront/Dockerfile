FROM node:22-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY store_backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY store_backend/app ./app
COPY store_backend/seed.py ./seed.py
COPY store_backend/data ./catalog_seed
COPY --from=frontend-build /app/store_backend/static ./static
ENV AI_BASE_URL=http://cartflip_ai_microservice:8000
ENV STORE_DB_PATH=/app/data/catalog.db
COPY entrypoint.sh ./entrypoint.sh
RUN chmod +x ./entrypoint.sh
EXPOSE 5000
CMD ["sh", "entrypoint.sh"]
