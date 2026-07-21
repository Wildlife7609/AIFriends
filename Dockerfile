# ── Stage 1: 构建 Vue 3 前端 ──────────────────────────────────────────────────
FROM node:22-alpine AS node-builder

WORKDIR /frontend

# 先复制 package 文件，利用 Docker 缓存层（依赖不变时跳过 npm ci）
COPY frontend/package*.json ./
RUN npm ci

# 复制前端源码并构建
COPY frontend/ ./
# vite.config.js 将产物输出到 ../backend/static/frontend
# 但在此 Stage WORKDIR 是 /frontend，所以输出在 /backend/static/frontend
RUN npm run build


# ── Stage 2: Python 生产运行环境 ──────────────────────────────────────────────
FROM python:3.14-slim AS python-runner

# 设置环境变量，防止 Python 产生 .pyc 文件及输出缓冲
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 安装 Python 依赖（先复制 requirements 利用缓存层）
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制后端源码（.dockerignore 会排除 .env、media、lancedb 等）
COPY backend/ .

# 从 Stage 1 复制 Vue 构建产物到 Django static 目录
# node-builder 中 vite 输出路径相对于 /frontend/../backend/static/frontend
# 实际产物在 /backend/static/frontend（注意：Stage 1 的 WORKDIR 是 /frontend）
COPY --from=node-builder /backend/static/frontend ./static/frontend

# 收集所有静态文件到 /app/staticfiles（含 admin、drf、vue）
# 注意：collectstatic 需要 SECRET_KEY，使用临时占位值
RUN SECRET_KEY=placeholder-for-build \
    DEBUG=False \
    python manage.py collectstatic --noinput

EXPOSE 8000

# 启动：先跑迁移（对已迁移的库是无操作），再启动 Gunicorn
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn backend.wsgi:application --bind 0.0.0.0:8000 --workers 2 --timeout 120"]
