#!/bin/bash
# 启动本地预发环境：用当前代码构建与线上相同的镜像，在 http://localhost:8080 运行。
# 用法: ./staging/start.sh           # 保留上次的数据（账号、角色等）
#       ./staging/start.sh --reset   # 清空数据，从一个全新的数据库开始
set -e
cd "$(dirname "$0")"

export STAGING_DIR="${STAGING_DIR:-$HOME/.aifriends-staging}"
mkdir -p "$STAGING_DIR/data" "$STAGING_DIR/lancedb" "$STAGING_DIR/media"

if [ "$1" = "--reset" ]; then
    echo "🧹 清空预发环境数据: $STAGING_DIR"
    rm -rf "$STAGING_DIR/data"/* "$STAGING_DIR/lancedb"/* "$STAGING_DIR/media"/*
fi

# 首次启动时生成独立的配置：随机密钥、本地存储，与线上和本地开发的 .env 都无关
ENV_FILE="$STAGING_DIR/staging.env"
if [ ! -f "$ENV_FILE" ]; then
    echo "🔑 生成预发环境配置: $ENV_FILE"
    SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(50))")
    FERNET=$(python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
    cat > "$ENV_FILE" <<EOF
SECRET_KEY=$SECRET
GEMINI_KEY_ENCRYPTION_KEY=$FERNET
DEBUG=False
USE_GCS=False
ALLOWED_HOSTS=localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=http://localhost:8080,http://127.0.0.1:8080
ALLOW_REGISTRATION=True
EOF
    chmod 600 "$ENV_FILE"
fi
# 旧版本生成的配置里没有这一项时补上（预发环境需要能注册测试账号）
grep -q '^ALLOW_REGISTRATION=' "$ENV_FILE" || echo 'ALLOW_REGISTRATION=True' >> "$ENV_FILE"

echo "🔨 构建镜像 aifriends:staging（与线上相同的 Dockerfile）..."
docker build -q -t aifriends:staging .. >/dev/null

echo "🚀 启动容器..."
docker compose down -v --remove-orphans >/dev/null 2>&1 || true
docker compose up -d

echo "⏳ 等待网站就绪..."
for i in $(seq 1 60); do
    if curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/api/homepage/index/ | grep -q 200; then
        echo "✅ 预发环境已就绪: http://localhost:8080"
        echo "   查看日志: docker compose -f staging/docker-compose.yml logs -f web"
        echo "   停止:     ./staging/stop.sh"
        exit 0
    fi
    sleep 2
done
echo "❌ 网站在 2 分钟内没有就绪，查看日志："
docker compose logs --tail 30 web
exit 1
