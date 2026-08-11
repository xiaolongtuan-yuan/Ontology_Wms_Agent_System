# ── 镜像加速（默认使用 docker.1ms.run，可 override）──
ARG REGISTRY_MIRROR=docker.1ms.run
ARG NPM_MIRROR=https://registry.npmmirror.com

# ── Stage 1: Build Frontend ──
FROM ${REGISTRY_MIRROR}/library/node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend_web/package.json frontend_web/package-lock.json ./
RUN npm ci --registry=${NPM_MIRROR} --no-audit --no-fund
COPY frontend_web/ ./
RUN npm run build

# ── Stage 2: Python Runtime ──
FROM ${REGISTRY_MIRROR}/library/python:3.11-slim AS runtime
WORKDIR /app

# 系统依赖 + pip 镜像加速
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    -i https://mirrors.aliyun.com/pypi/simple/ \
    --trusted-host mirrors.aliyun.com

# 后端源码
COPY agent/ ./agent/
COPY api/ ./api/
COPY domain/ ./domain/
COPY graph/ ./graph/
COPY pool/ ./pool/
COPY run.py .

# 前端构建产物
COPY --from=frontend-builder /app/frontend/dist ./frontend_web/dist

# 健康检查
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8501/health || exit 1

EXPOSE 8501

# 运行时环境变量（密钥通过 ECS / docker-compose 注入）
ENV STATIC_DIR=/app/frontend_web/dist
ENV DEEPSEEK_BASE_URL=https://api.deepseek.com/v1

CMD ["python", "-m", "api.server"]
