#!/bin/bash
# 停止本地预发环境。数据（账号、角色、聊天记录）保留在 ~/.aifriends-staging，下次启动继续使用。
set -e
cd "$(dirname "$0")"
export STAGING_DIR="${STAGING_DIR:-$HOME/.aifriends-staging}"
docker compose down -v --remove-orphans
echo "✅ 预发环境已停止"
