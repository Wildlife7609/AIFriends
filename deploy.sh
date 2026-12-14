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
# 数据库每日备份的私有存储桶（见 docs/BACKUP.md）；未设置时只提示，不安装定时备份
DB_BACKUP_BUCKET=$(grep -E '^DB_BACKUP_BUCKET=' backend/.env | cut -d= -f2- | tr -d "'\"")
if [ -z "$DB_BACKUP_BUCKET" ]; then
    echo "⚠️  backend/.env 中没有设置 DB_BACKUP_BUCKET，本次不会安装每日数据库备份"
fi
VM_ZONE=${VM_ZONE:-us-west1-a}
SSH_PORT=${SSH_PORT:-22}   # 若未设置则默认 22
REMOTE_PATH="/home/${VM_USER}/aifriends"
COMPOSE="docker compose --project-directory ${REMOTE_PATH} -f ${REMOTE_PATH}/docker-compose.yml"
# 每天 UTC 10:15（太平洋时间凌晨 3 点左右）备份一次，再清理过期的登录 token（每次刷新都会新增记录）和已完成的后台任务记录
# （成功的留 14 天、失败的留 30 天，方便排查），结果追加到 backup.log。
# 在 worker 容器里执行：web 设了内存上限、不能用 swap（见 docker-compose.yml），维护工作不占它的内存
BACKUP_CRON="15 10 * * * { date -u; ${COMPOSE} exec -T worker python manage.py backup_db; ${COMPOSE} exec -T worker python manage.py flushexpiredtokens; ${COMPOSE} exec -T worker python manage.py prune_db_task_results --min-age-days 14 --failed-min-age-days 30; } >> ${REMOTE_PATH}/backup.log 2>&1"
IMAGE_TAG="us-west1-docker.pkg.dev/${GCP_PROJECT}/aifriends-repo/aifriends:latest"

# 动态获取 VM 公网 IP（无需硬编码）
VM_IP=$(gcloud compute instances describe ${VM_NAME} --zone=${VM_ZONE} --format='get(networkInterfaces[0].accessConfigs[0].natIP)')
SSH_KEY="${HOME}/.ssh/google_compute_engine"

# ssh/scp 公共参数（原生命令，完整支持自定义端口）
if [ "${AIFRIENDS_STRICT_SSH:-false}" = "true" ]; then
    SSH_OPTS="-i ${SSH_KEY} -o StrictHostKeyChecking=yes -q"
else
    SSH_OPTS="-i ${SSH_KEY} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -q"
fi
SCP_OPTS="${SSH_OPTS} -P ${SSH_PORT}"   # scp 端口用大写 -P
SSH_OPTS="${SSH_OPTS} -p ${SSH_PORT}"   # ssh 端口用小写 -p

echo "=================================================="
echo "🚀 开始 AIFriends 自动化部署..."
echo "=================================================="

# 1. 本地构建并推送镜像
echo "🔨 [1/4] 本地构建 Vue 前端与 Django 后端镜像，并推送到 GCP..."
# --provenance=false：不附带构建证明。证明里有每次构建的时间，同样的代码构建两次会得到两个不同的镜像 ID，
# 服务器上就会出现两条内容相同的镜像，部署最后的校验也会对不上
docker build --provenance=false -t ${IMAGE_TAG} .

# 用生产配置在新镜像里运行 Django 上线检查，有任何警告即中止部署
echo "🔍 运行 Django 上线安全检查..."
docker run --rm --env-file backend/.env ${IMAGE_TAG} \
    python manage.py check --deploy --fail-level WARNING
# 确认镜像 /app（含所有子目录）中没有打包敏感文件
SENSITIVE_FILES=$(docker run --rm ${IMAGE_TAG} sh -c \
    'find /app \( -name .env -o -name "*credentials*" -o -name "*.sqlite3*" -o \( -name "backup*" ! -name "*.py" \) \) -print')
if [ -n "$SENSITIVE_FILES" ]; then
    echo "❌ 镜像中包含敏感文件，中止部署："
    echo "$SENSITIVE_FILES"
    exit 1
fi

docker push ${IMAGE_TAG}

# 2. 同步配置文件
echo "📦 [2/4] 正在同步 Caddyfile、docker-compose.yml 与 .env 到 VM..."
# 自动通过 gcloud 刷新与同步 SSH 公钥元数据
if [ "${AIFRIENDS_STRICT_SSH:-false}" = "true" ]; then
    gcloud compute ssh ${VM_NAME} --zone=${VM_ZONE} --ssh-flag="-p ${SSH_PORT}" \
        --ssh-flag="-o StrictHostKeyChecking=yes" --command="true" --quiet
else
    gcloud compute ssh ${VM_NAME} --zone=${VM_ZONE} --ssh-flag="-p ${SSH_PORT}" --command="true" --quiet
fi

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
    set -e  # 任何一步失败就停止，并让本机的部署脚本也报错退出
    # 内存充足时尽量不把进程内存换到 swap（swap 在普通硬盘上，换回来很慢）。
    # 默认 60 时，空闲的 web 会被换出去，下一个请求要等约 9 秒。写进 sysctl.d，重启后仍然有效
    echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-aifriends-swap.conf > /dev/null
    sudo sysctl -q -p /etc/sysctl.d/99-aifriends-swap.conf
    # Caddy 在每个请求的必经路径上，和 web 容器一样禁止它进 swap（只有约 25 MB）。立即生效、不需要重启 Caddy
    sudo systemctl set-property caddy MemorySwapMax=0
    # 覆盖并加载最新 Caddyfile
    if [ -f ~/Caddyfile ]; then
        sudo mv ~/Caddyfile /etc/caddy/Caddyfile
        sudo caddy validate --config /etc/caddy/Caddyfile
        sudo systemctl reload caddy
    fi

    # 部署前先备份数据库：新版本的数据库迁移出问题时可以恢复。
    # 在 web 里执行（不是 worker）：第一次部署带 worker 的版本时，worker 容器还不存在
    if [ -n "${DB_BACKUP_BUCKET}" ]; then
        # < /dev/null：这段脚本是通过标准输入交给远端 bash 的，exec 会读取标准输入，
        # 不加的话会把后面所有命令"吃掉"，导致后面的步骤悄悄不执行
        if ${COMPOSE} exec -T -e DB_BACKUP_BUCKET=${DB_BACKUP_BUCKET} web python manage.py backup_db < /dev/null; then
            echo "✅ 部署前数据库备份完成"
        else
            echo "⚠️  部署前数据库备份失败（见上方信息），继续部署"
        fi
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

    # 每次部署都会留下一个约 1 GB 的旧镜像，删掉所有没在运行的
    docker image prune -af > /dev/null

    # 4. 服务自动预热：先发一个请求，让 Gunicorn 进程加载好 Django 应用，第一个真实用户不用等冷启动
    echo "⏳ 正在等待容器就绪并执行服务预热 (Warm-up)..."
    sleep 3
    curl -s -f http://127.0.0.1:8000/api/homepage/index/ > /dev/null || true
    echo "🔥 服务预热完成！"

    # 安装（或更新）每日数据库备份的定时任务；同一条任务只保留一份
    if [ -n "${DB_BACKUP_BUCKET}" ]; then
        ( crontab -l 2>/dev/null | grep -v 'manage.py backup_db'; echo '${BACKUP_CRON}' ) | crontab -
        echo "🗄️  每日数据库备份已安装（gs://${DB_BACKUP_BUCKET}/db/，日志: ${REMOTE_PATH}/backup.log）"
    fi
EOF

# 确认服务器上运行的就是刚推送的镜像（避免远端步骤没执行却显示部署完成）
LOCAL_DIGEST=$(docker image inspect -f '{{index .RepoDigests 0}}' ${IMAGE_TAG} | cut -d@ -f2)
REMOTE_DIGEST=$(ssh ${SSH_OPTS} ${VM_USER}@${VM_IP} \
    "docker image inspect -f '{{index .RepoDigests 0}}' \$(docker inspect -f '{{.Image}}' \$(${COMPOSE} ps -q web))" | cut -d@ -f2)
if [ -z "$LOCAL_DIGEST" ] || [ "$LOCAL_DIGEST" != "$REMOTE_DIGEST" ]; then
    echo "❌ 服务器上运行的不是刚推送的镜像（本机 ${LOCAL_DIGEST:-未知}，服务器 ${REMOTE_DIGEST:-未知}），请检查上面的输出"
    exit 1
fi
echo "✅ 服务器正在运行刚推送的镜像 (${LOCAL_DIGEST:0:19}...)"

echo "=================================================="
echo "🎉 [4/4] 全自动化部署完成！"
echo "👉 请访问你的站点: https://aifriends.de5.net"
echo "=================================================="
