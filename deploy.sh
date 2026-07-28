#!/bin/bash
set -e

# ==============================================================================
# AIFriends 一键全自动化部署脚本（使用 gcloud CLI，无需硬编码 IP）
# 用法: ./deploy.sh
# 前提: 已通过 `gcloud auth login` 完成授权
# ==============================================================================

VM_NAME="your-vm-name"
VM_ZONE="us-west1-a"
VM_USER="your-vm-user"
REMOTE_PATH="/home/${VM_USER}/aifriends"
IMAGE_TAG="us-west1-docker.pkg.dev/your-gcp-project-id/aifriends-repo/aifriends:latest"

# 从 .env 加载敏感配置（SSH_PORT 等）
if [ -f .env ]; then
    export $(grep -E '^SSH_PORT=' .env | xargs)
fi
SSH_PORT=${SSH_PORT:-22}   # 若未设置则默认 22

# gcloud ssh/scp 公共参数
GCLOUD_FLAGS="--zone=${VM_ZONE} --quiet"

echo "=================================================="
echo "🚀 开始 AIFriends 自动化部署..."
echo "=================================================="

# 1. 本地构建并推送镜像
echo "🔨 [1/5] 本地构建 Vue 前端与 Django 后端镜像，并推送到 GCP..."
docker build -t ${IMAGE_TAG} .
docker push ${IMAGE_TAG}

# 2. 同步配置文件
echo "📦 [2/5] 正在同步 Caddyfile、docker-compose.yml 与 .env 到 VM..."
gcloud compute scp --scp-flag="-P ${SSH_PORT}" Caddyfile ${VM_NAME}:~/Caddyfile ${GCLOUD_FLAGS}
gcloud compute ssh ${VM_NAME} ${GCLOUD_FLAGS} --ssh-flag="-p ${SSH_PORT}" -- "mkdir -p ${REMOTE_PATH}"
gcloud compute scp --scp-flag="-P ${SSH_PORT}" docker-compose.yml ${VM_NAME}:${REMOTE_PATH}/docker-compose.yml ${GCLOUD_FLAGS}
gcloud compute scp --scp-flag="-P ${SSH_PORT}" .env ${VM_NAME}:${REMOTE_PATH}/.env ${GCLOUD_FLAGS}

# 3. 在 VM 上平滑重载 Caddy & 重启 Docker
echo "🔄 [3/5] 在 VM 上拉取最新镜像并重启服务..."
gcloud compute ssh ${VM_NAME} ${GCLOUD_FLAGS} --ssh-flag="-p ${SSH_PORT}" -- bash << EOF
    # 覆盖并加载最新 Caddyfile
    if [ -f ~/Caddyfile ]; then
        sudo mv ~/Caddyfile /etc/caddy/Caddyfile
        sudo caddy validate --config /etc/caddy/Caddyfile
        sudo systemctl reload caddy
    fi

    # 启动/更新容器
    cd ${REMOTE_PATH}
    docker compose pull
    docker compose up -d
EOF

# 4. 自动提取最新的静态文件给 Caddy 伺服
echo "✨ [4/5] 自动从最新镜像中提取静态资源到 /var/www/aifriends/static/ ..."
gcloud compute ssh ${VM_NAME} ${GCLOUD_FLAGS} --ssh-flag="-p ${SSH_PORT}" -- bash << EOF
    sudo mkdir -p /var/www/aifriends/static
    sudo docker run --rm -v /var/www/aifriends/static:/target ${IMAGE_TAG} cp -r /app/staticfiles/. /target/
    sudo chmod -R 755 /var/www/aifriends
EOF

echo "=================================================="
echo "🎉 [5/5] 全自动化部署完成！"
echo "👉 请访问你的站点: https://aifriends.de5.net"
echo "=================================================="
