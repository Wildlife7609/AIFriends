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
if [ -f backend/.env ]; then
    export $(grep -E '^SSH_PORT=' backend/.env | xargs)
fi
SSH_PORT=${SSH_PORT:-22}   # 若未设置则默认 22

# 动态获取 VM 公网 IP（无需硬编码）
VM_IP=$(gcloud compute instances describe ${VM_NAME} --zone=${VM_ZONE} --format='get(networkInterfaces[0].accessConfigs[0].natIP)')
SSH_KEY="${HOME}/.ssh/google_compute_engine"

# ssh/scp 公共参数（原生命令，完整支持自定义端口）
SSH_OPTS="-i ${SSH_KEY} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -q"
SCP_OPTS="${SSH_OPTS} -P ${SSH_PORT}"   # scp 端口用大写 -P
SSH_OPTS="${SSH_OPTS} -p ${SSH_PORT}"   # ssh 端口用小写 -p

echo "=================================================="
echo "🚀 开始 AIFriends 自动化部署..."
echo "=================================================="

# 1. 本地构建并推送镜像
echo "🔨 [1/5] 本地构建 Vue 前端与 Django 后端镜像，并推送到 GCP..."
docker build -t ${IMAGE_TAG} .
docker push ${IMAGE_TAG}

# 2. 同步配置文件
echo "📦 [2/5] 正在同步 Caddyfile、docker-compose.yml 与 .env 到 VM..."
# 自动通过 gcloud 刷新与同步 SSH 公钥元数据
gcloud compute ssh ${VM_NAME} --zone=${VM_ZONE} --ssh-flag="-p ${SSH_PORT}" --command="true" --quiet

scp ${SCP_OPTS} Caddyfile ${VM_USER}@${VM_IP}:~/Caddyfile
ssh ${SSH_OPTS} ${VM_USER}@${VM_IP} "mkdir -p ${REMOTE_PATH}"
scp ${SCP_OPTS} docker-compose.yml ${VM_USER}@${VM_IP}:${REMOTE_PATH}/docker-compose.yml
scp ${SCP_OPTS} backend/.env ${VM_USER}@${VM_IP}:${REMOTE_PATH}/.env

# 3. 在 VM 上平滑重载 Caddy & 重启 Docker
echo "🔄 [3/5] 在 VM 上拉取最新镜像并重启服务..."
ssh ${SSH_OPTS} ${VM_USER}@${VM_IP} bash << EOF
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
ssh ${SSH_OPTS} ${VM_USER}@${VM_IP} bash << EOF
    sudo mkdir -p /var/www/aifriends/static
    sudo docker run --rm -v /var/www/aifriends/static:/target ${IMAGE_TAG} cp -r /app/staticfiles/. /target/
    sudo chmod -R 755 /var/www/aifriends
EOF

echo "=================================================="
echo "🎉 [5/5] 全自动化部署完成！"
echo "👉 请访问你的站点: https://aifriends.de5.net"
echo "=================================================="
