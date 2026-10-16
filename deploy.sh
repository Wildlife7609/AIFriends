#!/bin/bash
set -e

# ==============================================================================
# AIFriends 一键全自动化部署脚本（使用 gcloud CLI，无需硬编码 IP）
# 用法: ./deploy.sh
# 前提: 已通过 `gcloud auth login` 完成授权
# ==============================================================================

# 从 .env 加载敏感配置（VM_*、GCP_PROJECT、SSH_PORT 等）
if [ -f backend/.env ]; then
    export $(grep -E '^(VM_NAME|VM_ZONE|VM_USER|GCP_PROJECT|SSH_PORT)=' backend/.env | xargs)
fi
: "${VM_NAME:?请在 backend/.env 中设置 VM_NAME}"
: "${VM_USER:?请在 backend/.env 中设置 VM_USER}"
: "${GCP_PROJECT:?请在 backend/.env 中设置 GCP_PROJECT}"
if grep -qE '^DEBUG=["'\'']?[Tt]rue' backend/.env; then
    echo "❌ backend/.env 中 DEBUG=True，禁止部署到生产环境，请改为 DEBUG=False"
    exit 1
fi
VM_ZONE=${VM_ZONE:-us-west1-a}
SSH_PORT=${SSH_PORT:-22}   # 若未设置则默认 22
REMOTE_PATH="/home/${VM_USER}/aifriends"
IMAGE_TAG="us-west1-docker.pkg.dev/${GCP_PROJECT}/aifriends-repo/aifriends:latest"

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
echo "🔨 [1/4] 本地构建 Vue 前端与 Django 后端镜像，并推送到 GCP..."
docker build -t ${IMAGE_TAG} .

# 用生产配置在新镜像里运行 Django 上线检查，有任何警告即中止部署
echo "🔍 运行 Django 上线安全检查..."
docker run --rm --env-file backend/.env ${IMAGE_TAG} \
    python manage.py check --deploy --fail-level WARNING
# 确认镜像 /app（含所有子目录）中没有打包敏感文件
SENSITIVE_FILES=$(docker run --rm ${IMAGE_TAG} sh -c \
    'find /app \( -name .env -o -name "*credentials*" -o -name "*.sqlite3*" -o -name "backup*" \) -print')
if [ -n "$SENSITIVE_FILES" ]; then
    echo "❌ 镜像中包含敏感文件，中止部署："
    echo "$SENSITIVE_FILES"
    exit 1
fi

docker push ${IMAGE_TAG}

# 2. 同步配置文件
echo "📦 [2/4] 正在同步 Caddyfile、docker-compose.yml 与 .env 到 VM..."
# 自动通过 gcloud 刷新与同步 SSH 公钥元数据
gcloud compute ssh ${VM_NAME} --zone=${VM_ZONE} --ssh-flag="-p ${SSH_PORT}" --command="true" --quiet

scp ${SCP_OPTS} Caddyfile ${VM_USER}@${VM_IP}:~/Caddyfile
ssh ${SSH_OPTS} ${VM_USER}@${VM_IP} "mkdir -p ${REMOTE_PATH}/data"
scp ${SCP_OPTS} docker-compose.yml backend/.env ${VM_USER}@${VM_IP}:${REMOTE_PATH}/

# 若远端不存在数据库文件，安全同步本地初始数据（防止覆盖线上已有业务数据）
if [ -f backend/data/db.sqlite3 ]; then
    ssh ${SSH_OPTS} ${VM_USER}@${VM_IP} "[ -f ${REMOTE_PATH}/data/db.sqlite3 ]" || scp ${SCP_OPTS} backend/data/db.sqlite3 ${VM_USER}@${VM_IP}:${REMOTE_PATH}/data/db.sqlite3
fi

# 3. 远端执行：更新 Caddy、提取静态资源并平滑重启容器（单次 SSH 会话完成）
echo "🔄 [3/4] 在 VM 上拉取最新镜像、更新静态资源并重启服务..."
ssh ${SSH_OPTS} ${VM_USER}@${VM_IP} bash << EOF
    # 覆盖并加载最新 Caddyfile
    if [ -f ~/Caddyfile ]; then
        sudo mv ~/Caddyfile /etc/caddy/Caddyfile
        sudo caddy validate --config /etc/caddy/Caddyfile
        sudo systemctl reload caddy
    fi

    # 拉取最新镜像
    cd ${REMOTE_PATH}
    docker compose pull

    # 提取最新的静态文件给 Caddy 伺服
    sudo mkdir -p /var/www/aifriends/static
    sudo docker run --rm -v /var/www/aifriends/static:/target ${IMAGE_TAG} cp -r /app/staticfiles/. /target/
    sudo chmod -R 755 /var/www/aifriends

    # 启动/更新容器
    docker compose up -d

    # 4. 服务自动预热（针对 1核2G 机器：在后台内部执行热身请求，预热 2 个 Gunicorn Workers 与 SQLite 内存数据）
    echo "⏳ 正在等待容器就绪并执行服务预热 (Warm-up)..."
    sleep 3
    for i in 1 2; do
        curl -s -f http://127.0.0.1:8000/api/homepage/index/ > /dev/null || true
    done
    echo "🔥 服务预热完成 (All workers hot)！"
EOF

echo "=================================================="
echo "🎉 [4/4] 全自动化部署完成！"
echo "👉 请访问你的站点: https://aifriends.de5.net"
echo "=================================================="
