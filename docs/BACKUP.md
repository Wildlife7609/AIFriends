# 数据库备份与恢复

线上所有数据（账号、角色、聊天记录、加密后的用户 Gemini Key）都在服务器上的一个 SQLite 文件里：
`/home/guoyilin42/aifriends/data/db.sqlite3`。图片、语音在 GCS 存储桶里，不在数据库中。

## 备份是怎么做的

- `python manage.py backup_db`（[backend/web/management/commands/backup_db.py](../backend/web/management/commands/backup_db.py)）
  用 SQLite 的备份接口复制数据库（网站不用停；数据库是 WAL 模式，**不能直接复制文件**），
  检查完整性，压缩后上传到私有存储桶 `gs://<DB_BACKUP_BUCKET>/db/db-<UTC 时间>.sqlite3.gz`。
- 服务器每天 UTC 10:15（太平洋时间凌晨 3 点左右）自动运行一次，结果追加到
  `/home/guoyilin42/aifriends/backup.log`。这个定时任务由 `deploy.sh` 安装。
- 同一个定时任务在备份之后运行 `python manage.py flushexpiredtokens`，删除已过期的登录 token 记录
  （每次刷新登录都会新增一条、作废一条，不清理会一直增长）。
- 每次运行 `deploy.sh` 时，更新之前也会先备份一次。
- 服务器的账号对备份存储桶**只能新建文件**，不能读取、不能删除：服务器被入侵也删不掉备份。
  30 天前的备份由存储桶的生命周期规则自动删除。

## 一次性设置（在 Google Cloud Shell 里运行）

本机的 `gcloud storage` 目前用不了，在浏览器打开 [Cloud Shell](https://shell.cloud.google.com/) 运行：

```bash
PROJECT=<GCP 项目 ID>
BUCKET=${PROJECT}-db-backups
SA=aifriends-storage@${PROJECT}.iam.gserviceaccount.com

# 1. 私有存储桶：统一权限、禁止公开访问，和服务器同一区域
gcloud storage buckets create gs://${BUCKET} --project=${PROJECT} --location=us-west1 \
    --uniform-bucket-level-access --public-access-prevention

# 2. 30 天前的备份自动删除
echo '{"rule":[{"action":{"type":"Delete"},"condition":{"age":30}}]}' > /tmp/lifecycle.json
gcloud storage buckets update gs://${BUCKET} --lifecycle-file=/tmp/lifecycle.json

# 3. 服务器账号只能新建文件
gcloud storage buckets add-iam-policy-binding gs://${BUCKET} \
    --member=serviceAccount:${SA} --role=roles/storage.objectCreator
```

然后在本机 `backend/.env` 里加一行 `DB_BACKUP_BUCKET=<上面的 BUCKET>`，运行 `./deploy.sh`。

## 检查备份是否正常

```bash
# 服务器上：最近几次的结果
tail -n 6 /home/guoyilin42/aifriends/backup.log
# Cloud Shell：存储桶里的备份
gcloud storage ls -l gs://${BUCKET}/db/
```

## 恢复

1. **下载并检查备份**（Cloud Shell 或任何有权限的电脑）：

   ```bash
   gcloud storage cp gs://${BUCKET}/db/db-<时间>.sqlite3.gz .
   gunzip db-<时间>.sqlite3.gz
   python3 -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('pragma integrity_check').fetchone()[0], '| users:', c.execute('select count(*) from auth_user').fetchone()[0])" db-<时间>.sqlite3
   ```

   应该显示 `ok | users: N`。

2. **传到服务器**（`scp` 或 Cloud Shell 的上传），放在 `/home/guoyilin42/restore/`。

3. **在服务器上替换数据库**（会停站约 1 分钟）：

   ```bash
   C="docker compose --project-directory /home/guoyilin42/aifriends -f /home/guoyilin42/aifriends/docker-compose.yml"
   $C stop web
   # 现在的数据库连同 -wal/-shm 一起移走保存（不要删，万一要找回）
   OLD=/home/guoyilin42/replaced-$(date +%Y%m%d-%H%M) && mkdir -p $OLD
   sudo mv /home/guoyilin42/aifriends/data/db.sqlite3* $OLD/
   sudo cp /home/guoyilin42/restore/db-<时间>.sqlite3 /home/guoyilin42/aifriends/data/db.sqlite3
   $C start web
   ```

4. 打开网站确认能登录、能看到角色和聊天记录。

备份时间之后产生的数据（新账号、新聊天）会丢失；图片在 GCS 里不受影响，但备份之后上传的图片在数据库里没有记录。
