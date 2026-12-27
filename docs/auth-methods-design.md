# AIFriends 多认证方式架构设计方案（Identity + Authentication Methods）

> 进度摘要：任务 1、任务 2、任务 3、任务 4 均已完成。

## 1. 设计目标与核心原则

将账号体系明确拆分为 **用户本体（Identity）** 与 **认证方式（Authentication Methods）**，使当前账号体系支持「密码」与「Google OAuth」的自由组合，并为未来扩展 GitHub / Apple 等第三方登录预留统一抽象。

```mermaid
flowchart LR
    U["User Account (Identity)"] --> M["Authentication Methods"]
    M --> P["Username + Password"]
    M --> G["Google OAuth"]
    M -.-> GH["GitHub OAuth (未来扩展)"]
    M -.-> AP["Apple Sign In (未来扩展)"]
```

### 核心业务规则（不变量）
1. **至少保留一种可用登录方式**：`An account must always have at least one usable sign-in method.`
   - 后端统一用通用规则校验：移除某认证方式后，`(1 if has_usable_password else 0) + 剩余“当前已启用 provider”的 SocialAccount 数量 >= 1`（例如 `google` 仅在 `settings.GOOGLE_LOGIN_ENABLED=True` 时计为可用，避免未来多 provider 场景下某个 provider 已停用仍被误算为可用登录方式）。
   - **`enabled` 与 `connected` 的关系**：当 `GOOGLE_LOGIN_ENABLED=False` 时，`auth_methods.google.enabled=False`（前端隐藏 Google 区域），但数据库中已绑定的账号其 `connected` 仍为 `True`；`can_disconnect_provider` 严格按上述“已启用”口径计算（例如「开关关闭 + 密码 + Google」允许解绑 Google，因仍剩密码 ≥ 1；「开关关闭 + 仅 Google」剩余 0 不可解绑，且该账号此时已处于不可登录状态）。
   - **运维边界（`GOOGLE_LOGIN_ENABLED=False`）**：在线上存在纯 Google（无密码）用户时，关闭 `GOOGLE_LOGIN_ENABLED` 会导致这部分用户暂时无法登录；这属于运维配置风险，生产环境关闭该开关前需先确认无纯 Google 用户，或提前引导其通过 `Set password` 设置密码。
2. **允许无密码存在，但不提供“删除已有密码”**：
   - 纯 Google 注册的账号可一直无密码使用；
   - 一旦账号拥有可用密码，仅提供 `Change password`，不提供 `Remove password`（保留本地备用通道，降低自我锁死风险）。
3. **禁止按邮箱自动关联**：
   - 保持 `SOCIALACCOUNT_EMAIL_AUTHENTICATION = False` 与 `SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = False`，任何时候都不凭邮箱匹配自动合并或绑定账号。
4. **认证方式与权限解耦（含 `is_superuser` 与 Django Admin 说明）**：
   - `is_superuser` 与普通用户遵循完全相同的绑定、解绑、Google 登录、首次设密与二次验证规则，不做特殊放行或特殊禁止；
   - Django `/admin/` 仍只认用户名+密码：现有超管已有密码且不可删密，不受影响；若未来将纯 Google 无密码账号提权为 `is_superuser`，需自行通过 `Set password`（或 `manage.py changepassword`）设置密码后方可登录 `/admin/`。
5. **不覆盖原有资料，邮箱仅本人可见**：
   - 绑定 Google 只创建 `SocialAccount` 关联，不修改 `User.username`、`User.email`、`UserProfile.photo`；
   - 已绑定的 Google 邮箱仅通过鉴权接口 `get_user_info` 返回给本人展示，不出现在任何公开资料或角色作者信息中。
6. **高敏操作必须二次验证**：
   - 有密码账号执行 `Connect Google` / `Disconnect Google` → 需校验当前密码；
   - 无密码（仅 Google）账号执行 `Set password` → 需先完成一次 Google Re-Auth 重新确认身份。

---

## 2. 数据模型与现状复用

**无需新增数据库表，无需新建 Migration**，完全复用现有模型：
- **Identity**：`django.contrib.auth.models.User` + `web.models.user.UserProfile`
- **Password 方式**：`user.has_usable_password()`
- **OAuth 方式**：`allauth.socialaccount.models.SocialAccount`（内置 `(provider, uid)` 联合唯一索引，`extra_data['email']` 存储 Google 返回的邮箱）
- **跨进程共享状态**：Django 默认数据库 Session（`django.contrib.sessions`），在多 Gunicorn Worker 下天然共享，用于承载 OAuth 流程中的短时意图标记与 Re-Auth 凭证。

---

## 3. Account Security 页面状态矩阵

个人中心（[ProfileIndex.vue](../frontend/src/views/user/profile/ProfileIndex.vue)）的 **Account Security** 卡片根据 `auth_methods` 动态渲染：

| 当前账号状态 | Password 区域 | Google 区域 | 补充说明 |
|---|---|---|---|
| **仅密码** | `Change password` | `Connect`（弹窗/展开输入当前密码后跳转 Google） | `GOOGLE_LOGIN_ENABLED=False` 时隐藏 Google 区域 |
| **仅 Google** | `Set password`（先点击 Verify with Google 完成 Re-Auth，回来后填写新密码） | `Connected · xxx@gmail.com` + `Disconnect`（禁用） | 禁用提示：`Set a password before disconnecting Google so you can still sign in to your account.`；设密码表单提示当前登录用户名 |
| **密码 + Google** | `Change password` | `Connected · xxx@gmail.com` + `Disconnect`（输入当前密码确认解绑） | 解绑后立即刷新用户信息 |

---

## 4. 关键流程与安全设计

Google Cloud Console 的回调地址保持唯一的 `/accounts/google/login/callback/`。所有 3 条 OAuth 流程（`login` / `connect` / `reauth_set_password`）通过在 allauth 的 `socialaccount_states[state_id][0]` 中写入**服务端不可篡改的 `aifriends_intent`** 进行严格区分，并天然支持多标签页并行且互不覆盖。

> [!IMPORTANT]
> **回调阶段身份识别的唯一来源**：由于本项目日常认证走 JWT、不维护持久 Django 登录态，`connect` 与 `reauth_set_password` 的 OAuth 回调到达时 **`request.user` 为匿名用户**。Adapter 绝不依赖 `request.user`，识别“操作的是哪个内部用户”的**唯一可信来源**是服务端 `socialaccount_states[state_id][0]` 中由 `*_start` 写入的 `aifriends_user_id`（以及 `reauth` 的 `aifriends_expected_sub`）；若缺失或对应用户不存在/未激活，直接拒绝。

### 4.1 绑定 Google 流程（Connect）

```mermaid
sequenceDiagram
    participant FE as Frontend (/profile)
    participant API as JWT API (init)
    participant OA as OAuth Views & Adapter
    participant G as Google OAuth

    FE->>API: POST /api/user/account/google/connect/init/ {password} (Bearer JWT)
    API-->>API: 校验密码 + 限流 + 检查未绑定 Google
    API-->>FE: 写短时 CONNECT_INTENT 到 Session，返回 {csrf_token, connect_token}
    FE->>OA: 隐藏表单 POST /accounts/google/connect/ (csrf + connect_token)
    OA-->>OA: 校验并 pop CONNECT_INTENT (TTL 120s)，绑定 intent=connect + user_id + nonce 到 state
    OA->>G: 302 重定向 Google 授权页 (带 nonce, prompt=select_account)
    G->>OA: GET /accounts/google/login/callback/?code=...&state=...
    OA-->>OA: 校验 nonce + TTL (300s) + 冲突检查
    OA-->>OA: 原子写入 SocialAccount(user=target_user)，不触发 Django login，不重签 refresh_token
    OA->>FE: 302 重定向 /profile?google_connect=success#security
    FE-->>FE: 刷新 get_user_info + 弹 Toast + router.replace 清理 URL 参数
```

**关键安全细节**：
- **不受 `ALLOW_REGISTRATION` 限制**：绑定是给已有合法用户增加认证方式，即使关闭新用户注册也允许绑定。
- **不产生持久 Django Session，不重签 `refresh_token`**：在 `pre_social_login` 中完成关联后直接抛出 `ImmediateHttpResponse` 重定向回 `/profile`，不进入 allauth 的登录流程。
- **冲突与异常全部回 `/profile`**：
  - 该 Google 已被**其他账号**绑定 → 严格拒绝，重定向 `/profile?google_connect=already_linked#security`，前端提示 *“This Google account is already linked to another account.”*
  - 该 Google 已绑定到**当前账号** → 重定向 `/profile?google_connect=already_connected#security`
  - 用户取消授权 / state 过期 / 其他错误 → 根据 `aifriends_intent == 'connect'` 重定向 `/profile?google_connect=cancelled|expired|error#security`，不把已登录用户踢回 `/login`。
- **并发竞态与单 Provider 唯一性保护**：由于 `allauth` 的 `SocialAccount` 表仅有 `(provider, uid)` 唯一约束、没有 `(user, provider)` 唯一约束，写入 `SocialAccount` 必须置于 `transaction.atomic()` 中，调用 `User.objects.select_for_update()` 后**再次检查** `SocialAccount.objects.filter(user=target_user, provider='google').exists()` 并捕获 `IntegrityError`（注：SQLite 上 `select_for_update()` 为空操作，当前依赖 [settings.py](../backend/backend/settings.py#L118) 已确认开启的 `transaction_mode='IMMEDIATE'` 写锁保证并发串行化；保留 `select_for_update()` 以便未来迁移 PostgreSQL/MySQL 时行锁自动生效）：
  - 若目标用户已绑定其他 Google 账号（例如双标签页并发授权了两个不同 Google）→ 拒绝写入，重定向 `/profile?google_connect=already_has_google#security`；
  - 读取时使用 `.order_by('id').first()`，确保每个用户每种第三方登录在业务上严格保持最多 1 个绑定。

### 4.2 解绑 Google 流程（Disconnect）

- 接口：`POST /api/user/account/google/disconnect/`（JWT 鉴权 + 按用户限流 `account_security`）。
- 请求体：`{ "password": "..." }`。
- 后端逻辑（在 `transaction.atomic()` 内串行化执行，保留 `User.objects.select_for_update()` 兼容未来 PostgreSQL/MySQL，当前由 SQLite `IMMEDIATE` 写锁保证串行）：
  1. 校验用户当前是否绑定了 Google（未绑定则返回 400）；
  2. 校验当前密码（`user.has_usable_password()` 且 `user.check_password(password)`）；
  3. 校验核心不变量：移除 Google 后剩余可用登录方式数 `>= 1`（防止最后一道锁死）；
  4. 删除 `SocialAccount(user=user, provider='google')`；
  5. 事务内调用 `revoke_all_and_reissue_tokens(user)`（先拉黑所有旧 `OutstandingToken`，再签发新 `RefreshToken`）；
  6. **事务提交后**：调用 `clear_auth_flow_session_markers(request.session)` 清理残留认证标记，写入新 `refresh_token` HttpOnly Cookie，并在响应体返回新 `access_token` 及最新 `auth_methods`（前端同步调用 `user.setAccessToken(data.access_token)`）。

### 4.3 无密码账号首次设置密码流程（Google Re-Auth → Set Password）

```mermaid
sequenceDiagram
    participant FE as Frontend (/profile)
    participant API as JWT API
    participant OA as OAuth Views & Adapter
    participant G as Google OAuth

    FE->>API: POST /api/user/account/google/reauth/init/ (Bearer JWT)
    API-->>API: 校验 not has_usable_password() + 已绑定 Google (记录 expected_sub)
    API-->>FE: 写短时 REAUTH_INTENT 到 Session，返回 {csrf_token, reauth_token}
    FE->>OA: 隐藏表单 POST /accounts/google/reauth/ (csrf + reauth_token)
    OA-->>OA: 校验并 pop REAUTH_INTENT (TTL 120s)，绑定 intent=reauth_set_password + user_id + expected_sub + nonce
    OA->>G: 302 重定向 Google (nonce + prompt=select_account + max_age=0)
    G->>OA: GET /accounts/google/login/callback/?code=...&state=...
    OA-->>OA: 校验 nonce + uid == expected_sub + ID Token auth_time 在近期窗口内
    OA-->>OA: 在 Session 写入 REAUTH_VERIFIED_MARKER (user_id, sub, purpose, verified_at, TTL 300s)
    OA->>FE: 302 重定向 /profile?google_reauth=verified#security
    FE-->>FE: 展示 Set Password 表单（附当前用户名提示与 5 分钟有效提示）
    FE->>API: POST /api/user/account/set_password/ {new_password} (JWT + Session Cookie + 按用户限流)
    API-->>API: 校验密码策略 + 事务串行重检 user_id/sub/TTL/not has_usable_password()
    API-->>API: 成功后拉黑旧 refresh 并重签 + pop 销毁 marker
    API-->>FE: 返回成功，前端刷新 get_user_info 切换为 Change password 状态
```

**Set Password 专项安全防护**：
- **防绕过 `max_age=0`**：不仅在发起重定向时传 `max_age=0`，回调时还必须强校验 Google ID Token 的 `auth_time`：**缺失或非数值直接拒绝**，且必须落在近期窗口 **`-30 <= time.time() - auth_time <= 120`** 内，防止攻击者在地址栏删掉 `max_age=0` 参数复用旧 Google 会话。
- **跨用户复用防护（JWT ↔ Session 强绑定）**：`SetPasswordView` 用 JWT 识别 `request.user`，而 Re-Auth 凭证存在 Django Session 中，必须显式校验 `marker['user_id'] == request.user.id`、`marker['purpose'] == 'set_password'`、TTL ≤ 300s，且 `SocialAccount.objects.filter(user=request.user, provider='google', uid=marker['sub']).exists()`（`sub` 非空），杜绝同浏览器切换账号后跨用户复用凭证。
- **限流 + 事务串行重检**：`SetPasswordView` 挂 `RealIPScopedRateThrottle`（`throttle_scope = 'account_security'`，按用户维度限流）；在 `transaction.atomic()` 中串行化执行（SQLite 靠 `IMMEDIATE` 写锁，同时保留 `User.objects.select_for_update()` 兼容 PostgreSQL/MySQL），二次检查 `not user.has_usable_password()`（绝不允许覆盖已有密码）且上述 `user_id` + `sub` 绑定依然成立。
- **凭证消费与 Session 清理**：密码策略校验不通过时不销毁凭证，避免误输弱密码被迫重跳 Google；封装公共函数 `clear_auth_flow_session_markers(request.session)` 清理所有 `CONNECT_INTENT` / `REAUTH_INTENT` / `REAUTH_VERIFIED` 标记，在 **`Logout`**、**`ChangePassword`**、**`SetPassword`**、**`GoogleDisconnect`** 执行成功后均调用清理，确保凭据变化或登出后同一浏览器中残留的绑定/重认证意图立刻失效。

### 4.4 统一密码策略与按用户维度限流
1. **统一密码策略（Register / ChangePassword / SetPassword）**：
   封装公共密码校验函数（统一用于注册、修改密码和首次设置密码，不影响已注册老用户正常登录）：
   - **启用 Django 内置 4 个校验器**（[settings.py](../backend/backend/settings.py#L149-L154) 的 `AUTH_PASSWORD_VALIDATORS`）：调用 `validate_password(password, user=user)`，涵盖最小长度 **8 位**、禁用常见弱密码黑名单、禁止纯数字、禁止与用户名过于相似；
   - **最大长度上限 128 位**：防止超长密码引发 PBKDF2 哈希计算 DoS；
   - **不再对密码执行 `.strip()`**：明确拒绝首尾空格，保留中间空格以支持短语密码（并校验非空且不全为空白）；
   - 前端注册、改密、首次设密表单同步更新提示文案为 `Min 8 characters` 并透传后端返回的明确校验失败原因。
2. **按用户维度限流（Per-User Rate Limiting）**：
   - 在 [settings.py](../backend/backend/settings.py#L219-L227) 新增独立 scope（如 `account_security: '5/minute'`），挂在 `RealIPScopedRateThrottle`（[throttling.py](../backend/web/utils/throttling.py)）上；
   - DRF 的 `ScopedRateThrottle` 对已认证（JWT）请求**默认按 `request.user.pk` 计数**，且 `RealIPScopedRateThrottle` 已绑定 `CACHES['throttle']`（`FileBasedCache`，多 Gunicorn Worker 共享同一份计数，不走 `LocMemCache`），因此 `connect/init`、`disconnect`、`reauth/init`、`set_password`（以及顺带补齐的 `change_password`）均为**跨 Worker 精确按用户维度限流**，既防换 IP 绕过爆破，又避免同出口 NAT 下用户互相误伤；
   - **429 提示规范**：[exception_handler.py](../backend/web/utils/exception_handler.py#L16-L20) 已将 429 统一返回为 `{"result": false, "code": "throttled", "msg": "Too many attempts. Please wait X seconds and try again.", "wait": X}`，前端各账号安全表单必须优先透传 `err.response?.data?.msg`（不将 429 误报为“密码错误”）；
   - `/accounts/google/connect/` 与 `/accounts/google/reauth/` 必须消耗由 `init` 签发的一次性 token（已被按用户限流），对无效 token 的恶意请求则兜底按真实 IP 限流。
3. **敏感操作后的令牌处理（Refresh Token 吊销与重签）**：
   - 全项目所有签发路径（[login.py](../backend/web/views/user/account/login.py#L25)、[register.py](../backend/web/views/user/account/register.py#L38)、[refresh_token.py](../backend/web/views/user/account/refresh_token.py#L40)、[google_auth.py](../backend/web/services/google_auth.py#L145)）均统一经 `RefreshToken.for_user(...)` 签发，已确认全部写入 `OutstandingToken`，无手写签发路径；
   - 封装公共函数 `revoke_all_and_reissue_tokens(user)`，严格按以下顺序执行：
     1. 在 `transaction.atomic()` 内先完成主写操作（改密 / 首次设密 / 解绑 Google）；
     2. 事务内将 `OutstandingToken.objects.filter(user=user, expires_at__gt=timezone.now())` 全部写入 `BlacklistedToken`（`bulk_create(..., ignore_conflicts=True)`）；
     3. **必须在拉黑完成后**，再于事务内调用 `new_refresh = RefreshToken.for_user(user)` 签发新令牌（保证新令牌不会被同批拉黑）；
     4. **必须等 `transaction.atomic()` 提交成功后**，再构造 `Response` 返回 `access_token` 并写入 `refresh_token` HttpOnly Cookie，避免事务回滚时向客户端写入无效 Cookie；
   - **适用范围**：`ChangePassword`、`SetPassword`、`GoogleDisconnect` 执行成功后触发（其他设备在现有 Access Token 过期后无法再续期，当前设备无缝保持登录且旧 refresh token 同步作废）；三个接口统一在响应体 `data.access_token` 返回新 Access Token，前端统一调用 `user.setAccessToken(data.access_token)` 更新 Pinia store，避免后续请求仍携带旧 Access Token 造成排查困扰；单测必须显式断言**重签后的新 `refresh_token` 的 `jti` 不在 `BlacklistedToken` 中**；
   - **不适用**：`Connect Google`（新增绑定不涉及凭据撤销，不重签、不吊销）。

> [!NOTE]
> 为什么 Re-Auth 凭证放在 Django Session 而不是 URL 参数？
> 因为 `api.js` 请求自带 `withCredentials: true`，Django DB Session 在多 Worker 间共享且完全不经 URL 暴露，消费后立即 `pop` 销毁，既防重放又防泄露。同时因为回调在 `pre_social_login` 中拦截返回，未触发 `django.contrib.auth.login()`，不会留下已登录的 Django Session。

---

## 5. 接口契约汇总

### 5.1 扩展现有接口
- `GET /api/user/account/get_user_info/`（[get_user_info.py](../backend/web/views/user/account/get_user_info.py)）
  ```json
  {
    "result": true,
    "msg": "Success",
    "data": {
      "user_id": 1,
      "username": "alice",
      "photo": "...",
      "profile": "...",
      "has_usable_password": true,
      "auth_methods": {
        "password": true,
        "google": {
          "enabled": true,
          "connected": true,
          "email": "alice@gmail.com"
        }
      },
      "reauth_set_password_valid": false
    }
  }
  ```
  *(说明：`reauth_set_password_valid` 仅在无密码用户刚完成 Google Re-Auth 且在 5 分钟有效期内为 `true`，刷新页面也能保持表单可见。)*

### 5.2 新增接口与路由
| 路由 | 方法 | 鉴权 | 所属任务 | 说明 |
|---|---|---|---|---|
| `/api/user/account/google/connect/init/` | POST | JWT + 按用户限流 (`account_security`) | 任务 2 | 校验当前密码，生成一次性绑定意图与 CSRF token |
| `/accounts/google/connect/` | POST | CSRF + `connect_token` | 任务 2 | 发起 Google OAuth 绑定重定向（受 `google_route` 开关保护） |
| `/api/user/account/google/disconnect/` | POST | JWT + 按用户限流 (`account_security`) | 任务 3 | 校验当前密码 + 核心不变量，解绑 Google |
| `/api/user/account/google/reauth/init/` | POST | JWT + 按用户限流 (`account_security`) | 任务 4 | 无密码用户发起 Google Re-Auth，生成一次性意图 |
| `/accounts/google/reauth/` | POST | CSRF + `reauth_token` | 任务 4 | 发起 Google Re-Auth 重定向（受 `google_route` 开关保护） |
| `/api/user/account/set_password/` | POST | JWT + Re-Auth Session + 按用户限流 (`account_security`) | 任务 4 | 校验 Re-Auth 凭证（含事务串行重检）与统一密码策略并首次设置密码 |

### 5.3 回调状态码 → 前端 Toast 文案映射表（测试逐项覆盖）

所有 OAuth 绑定与 Re-Auth 回调统一跳转 `/profile?...#security`，前端读取 query 弹出对应 Toast 后立即 `router.replace` 清理 URL 参数（未知状态码统一兜底为 `error` 文案）：

| Query 参数 | 状态码 | Toast 类型 | 前端展示文案 |
|---|---|---|---|
| `google_connect` | `success` | success | `Google account connected successfully.` |
| `google_connect` | `already_connected` | success | `This Google account is already connected to your account.` |
| `google_connect` | `already_linked` | error | `This Google account is already linked to another account.` |
| `google_connect` | `already_has_google` | error | `Your account is already connected to a Google account. Disconnect it first to link another.` |
| `google_connect` | `cancelled` | error | `Google connection was cancelled.` |
| `google_connect` | `expired` | error | `The Google connection request expired. Please try again.` |
| `google_connect` | `error` | error | `Could not connect Google account. Please try again.` |
| `google_reauth` | `verified` | success | `Google identity verified. You can set your password now.` |
| `google_reauth` | `mismatch` | error | `Please verify with the Google account linked to this account.` |
| `google_reauth` | `cancelled` | error | `Google verification was cancelled.` |
| `google_reauth` | `expired` | error | `Google verification expired. Please try again.` |
| `google_reauth` | `error` | error | `Could not verify with Google. Please try again.` |

---

## 6. 独立任务拆解（按依赖顺序可分步交付）

每个任务都可以独立开发、独立跑测试、独立上线，不互相阻塞：

### 任务 1：认证方式统一抽象与状态展示（基础层）✅ 已完成
- **后端**：
  - 新增认证方式辅助模块（如 `web/services/auth_methods.py`）：提供 `get_auth_methods(user)`、`count_usable_auth_methods(user)`、`can_disconnect_provider(user, provider)`。
  - 更新 [get_user_info.py](../backend/web/views/user/account/get_user_info.py) 返回 `auth_methods`（含 `google.enabled`、`google.connected`、`google.email`）。
- **前端**：
  - 更新 [user.js](../frontend/src/stores/user.js) 保存 `authMethods`。
  - 重构 [ProfileIndex.vue](../frontend/src/views/user/profile/ProfileIndex.vue) 的 Account Security 卡片结构，拆出 **Password** 与 **Google** 两块状态展示（此时按钮先按当前能力展示状态）。
- **验收标准**：不同账号（仅密码 / 仅 Google / 两者皆有）在 Profile 页能正确展示自己的认证方式和 Google 邮箱（仅本人可见）；单测固定 `can_disconnect_provider` 在 `GOOGLE_LOGIN_ENABLED=False` 下的口径（「开关关闭 + 密码 + Google」允许解绑，「开关关闭 + 仅 Google」禁止解绑），现有测试全部通过。

### 任务 2：已有账号绑定 Google（Connect Google）✅ 已完成
- **后端**：
  - 实现 `GoogleConnectInitView`（密码二次确认 + 限流 + 短时 Session 意图）与 `google_connect_start`。
  - 扩展 [google_auth.py](../backend/web/services/google_auth.py) 的 `GoogleSocialAdapter`：`pre_social_login` 和 `on_authentication_error` 支持 `aifriends_intent == 'connect'`，包含 nonce 校验、冲突拦截（已绑他人/已绑自己）、不受 `ALLOW_REGISTRATION` 限制、原子保存 `SocialAccount`、回调重定向回 `/profile`。
  - 注册路由到 [backend/urls.py](../backend/backend/urls.py) 和 [web/urls.py](../backend/web/urls.py)。
- **前端**：
  - 新增 `GoogleAuth.vue` 组件：提供 `Connect` 按钮及密码确认交互，调用 `init` 后自动提交隐藏表单跳转到 `/accounts/google/connect/`。
  - [ProfileIndex.vue](../frontend/src/views/user/profile/ProfileIndex.vue) 按 5.3 节映射表处理全部 `?google_connect=...` 状态码（含 `already_has_google` / `already_connected` / `already_linked` / `cancelled` / `expired` / `error`）并弹 Toast，清理 URL。
  - 更新 [LoginIndex.vue](../frontend/src/views/user/account/LoginIndex.vue#L113) 提示文案（去掉“Linking an existing account is not currently available”）。
- **验收标准**：普通用户和 `is_superuser` 输入密码后可成功绑定 Google 并用 Google 登录；匿名 `request.user` 回调严格按 `state['aifriends_user_id']` 定位目标用户（缺失/异常 `aifriends_user_id` 时拒绝）；已被他人绑定的 Google 或并发双绑均被拒绝并提示；`ALLOW_REGISTRATION=False` 下仍可绑定；完整单测覆盖。

### 任务 3：解绑 Google（Disconnect Google）✅ 已完成
- **后端**：
  - 实现 `GoogleDisconnectView`（密码二次确认 + 事务串行化 + `can_disconnect_provider` 核心不变量校验 + 删除 `SocialAccount` + 拉黑旧 `refresh_token` 并重签 + 清理 Session 残留认证标记）。
- **前端**：
  - 在 `GoogleAuth.vue` 中为“密码 + Google”状态启用 `Disconnect`（需输当前密码确认）；为“仅 Google”状态禁用 `Disconnect` 并展示提示 `Set a password before disconnecting Google so you can still sign in to your account.`。
- **验收标准**：双认证账号可正常解绑并立即无法再用该 Google 登录原账号；仅 Google 账号即使直接调接口也会被后端 400 拒绝（不变量兜底）；完整单测覆盖。

### 任务 4：统一密码策略 + 无密码账号经 Google Re-Auth 首次设置密码（Set Password）✅ 已完成
- **后端**：
  - 封装统一密码校验函数（基于 `validate_password`：8–128 位、禁常见弱密码/纯数字/与用户名相似、不 `.strip()`），同步升级 [register.py](../backend/web/views/user/account/register.py) 与 [change_password.py](../backend/web/views/user/account/change_password.py)，并用于新的 `SetPasswordView`。
  - 实现 `GoogleReauthInitView`、`google_reauth_start`，以及 `GoogleSocialAdapter` 对 `aifriends_intent == 'reauth_set_password'` 的处理（严格比对 `expected_sub` 与 ID Token `auth_time`，签发 5 分钟一次性 Session 凭证，错误跳回 `/profile`）。
  - 实现 `SetPasswordView`（`account_security` 按用户限流、事务串行重检 `not has_usable_password()` 与 Google `sub` 绑定、校验统一密码策略、成功后拉黑旧 `refresh_token` 并重签、清理 Session 残留认证标记）；在 [logout.py](../backend/web/views/user/account/logout.py) 与 [change_password.py](../backend/web/views/user/account/change_password.py) 成功执行后同样清理 Session 残留认证标记（`ChangePassword` 同步接入拉黑旧 `refresh_token` 并重签）。
  - `get_user_info` 返回 `reauth_set_password_valid`。
- **前端**：
  - 新增 `SetPassword.vue` 组件：未验证时显示「Verify with Google to set a password」按钮；验证通过后显示当前用户名提示 + 新密码/确认密码表单（`Min 8 characters`）。
  - 同步更新注册与改密组件前端最小长度提示（8 位）。
  - [ProfileIndex.vue](../frontend/src/views/user/profile/ProfileIndex.vue) 处理 `?google_reauth=...` 回调提示。
- **验收标准**：弱密码（过短、纯数字、常见密码、与用户名相似、超 128 位）在注册/改密/首次设密均被拒绝；纯 Google 用户在匿名 `request.user` 回调下按 `state['aifriends_user_id']` 完成 Re-Auth 后可设置密码；选错 Google 账号、绕过 `max_age=0`（`auth_time` 校验失败）、**跨用户复用 Re-Auth Session 凭证（用户 A Session + 用户 B JWT）**均被拒绝；凭证超时/重复使用/登出后失效；设完密码后旧 refresh_token 全部拉黑并重签、UI 自动切换为 `Change password` + 可解绑 Google；完整单测覆盖。

---

## 7. 上线说明（Release Notes / 行为变更）

1. **`ChangePassword` 行为变更**：修改密码后，系统会吊销该账号所有其他设备的 `refresh_token` 并为当前设备重签新令牌（此前不会影响其他设备）；其他已登录设备在现有 Access Token 过期（最长 2 小时）后需要用新密码重新登录。
2. **密码策略升级**：新注册、修改密码与首次设置密码的最小长度由 6 位提高到 **8 位**（上限 128 位），并正式启用 Django 4 项弱密码校验器且不再对密码自动 `.strip()`。已注册老用户的正常登录不受影响，仅在下次修改密码时适用新规则。
3. **运维开关注意（`GOOGLE_LOGIN_ENABLED`）**：若线上已存在纯 Google（无密码）用户，关闭 `GOOGLE_LOGIN_ENABLED` 会导致其暂时无法登录，停用前需先确认无纯 Google 用户或提前引导其通过 `Set password` 设置密码。
4. **服务器时钟同步（NTP）**：Google Re-Auth 的 `auth_time` 校验窗口为 `-30 <= now - auth_time <= 120`，部署环境需确认宿主机已开启 NTP 时钟同步，避免服务器与 Google 时钟漂移导致误拒。
