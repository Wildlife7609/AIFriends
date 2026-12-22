# Phase 1 — 理解现状（Understand the Existing System）

> [!NOTE]
> 本文档为只读架构分析报告，未对项目代码做任何修改。分析范围覆盖后端非测试/非迁移应用代码（约 **5,521 行**，~60 个 Python 文件）与前端源码（约 **6,600 行**，56 个文件）。

---

## 1. 模块职责（Module Responsibilities）

### 1.1 后端分层（`backend/`）

| 模块 / 路径 | 规模 | 核心职责 |
|---|---|---|
| `backend/` | 4 文件（439L）+ `gunicorn.conf.py` | 全局配置（[settings.py](../../backend/backend/settings.py) 346L：SQLite WAL、`django_tasks_db`、GCS 签名 URL 缓存、文件限流缓存、DRF + SimpleJWT + allauth Google）；根路由（[urls.py](../../backend/backend/urls.py)）；1 worker × 8 `gthread`（适配 1GB 内存）。 |
| `web/models/` | 3 文件（249L） | 领域模型：[user.py](../../backend/web/models/user.py)（`UserProfile` 与独立加密存储的 `UserGeminiKey`）、[character.py](../../backend/web/models/character.py)（`Character` / `CharacterDetail` 冷热分表）、[friend.py](../../backend/web/models/friend.py)（`Friend`、`Message` 自关联 `reply_to` 挂图片、`MessageLlmDetail` 审计分表）。 |
| `web/services/` | 8 文件（1,281L） | 业务编排：[google_auth.py](../../backend/web/services/google_auth.py)（407L，最大文件，混杂视图/适配器/OAuth 桥接）、[agent_service.py](../../backend/web/services/agent_service.py)（289L，LangGraph `StateGraph` 与工具调用）、[chat_stream.py](../../backend/web/services/chat_stream.py)（179L，SSE 协议与流式清洗/语音）、`lore_service.py`、`photo_service.py`、`auth_methods.py`、`memory_service.py`、`chat_history_service.py`。 |
| `web/views/` | 25 文件（1,680L） | DRF `APIView` 入口，按功能分目录：`user/account/`、`user/profile/`、`user/gemini_key.py`、`user/background.py`、`create/character/`、`homepage/`、`friend/`、`friend/message/`（含 ASR/TTS/查图/历史）。 |
| `web/utils/` | 12 文件（1,353L） | 基础设施与第三方封装：`tts.py`（272L）、`gemini_key.py`（208L，Fernet 加解密 + 错误分类）、`vector_db.py`（170L，LanceDB + Embedding）、`exception_handler.py`（168L）、`errors.py`（128L）、`storage.py`、`uploads.py`、`backgrounds.py`、`logging.py`、`throttling.py`、`ai_models.py`、`image_models.py`。 |
| `web/` 根模块 | 7 文件（351L） | 路由（`urls.py`）、删除清理信号（[signals.py](../../backend/web/signals.py)）、持久任务队列（[tasks.py](../../backend/web/tasks.py)）、实时线程池（[realtime.py](../../backend/web/realtime.py)，`max_workers=3`）、启动检查（`checks.py`）与数据库备份命令。 |

### 1.2 前端分层（`frontend/src/`）

| 模块 / 路径 | 规模 | 核心职责 |
|---|---|---|
| 入口与路由 | 3 文件（93L） | [App.vue](../../frontend/src/App.vue) 启动拉取用户信息并挂载全局布局（背景、导航、Key 横幅、Toast、Confirm）；[router/index.js](../../frontend/src/router/index.js) 11 个路由与延迟鉴权守卫。 |
| `js/` & `composables/` | 6 文件（408L） | [api.js](../../frontend/src/js/http/api.js)（Axios 单例 + 401 刷新队列 + Gemini Key 拦截）、[streamApi.js](../../frontend/src/js/http/streamApi.js)（SSE 封装）、[apiError.js](../../frontend/src/js/http/apiError.js)（**尚未接入任何调用点**）、[useChatStream.js](../../frontend/src/composables/useChatStream.js)（唯一的 composable，分发 7 种 SSE 事件）、`backgrounds.js`。 |
| `stores/` | 5 文件（292L） | Pinia 状态：`user.js`（账号与 JWT）、`geminiKey.js`（BYOK 状态与功能降级标记）、`background.js`（背景与本地/云端同步）、`toast.js`、`confirm.js`。 |
| `components/` | 16 文件（~2,400L） | 聊天子系统（[ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue) 675L、[ChatHistory.vue](../../frontend/src/components/character/chat_field/chat_history/ChatHistory.vue) 481L、[InputField.vue](../../frontend/src/components/character/chat_field/input_field/InputField.vue) 305L）、角色卡片、导航/背景弹窗、图片裁剪（Croppie）、全局弹层。 |
| `views/` | 26 文件（~3,000L） | 路由页面：首页、好友列表、个人空间、登录/注册/Google 回调、Profile 设置、角色创建/编辑（含 12 个字段子组件）。 |

---

## 2. 核心数据流（Data Flow）

```mermaid
flowchart LR
    subgraph Frontend["Frontend (Vue + Pinia)"]
        UI["Views & ChatField.vue"]
        HTTP["api.js (Axios + 401 Queue)"]
        SSE["useChatStream.js -> streamApi.js"]
        Store["Pinia Stores (user / geminiKey / toast)"]
    end

    subgraph Backend["Backend (Django + DRF)"]
        Views["DRF APIViews"]
        ExH["api_exception_handler"]
        Services["Services (agent / google_auth / lore / photo)"]
        Utils["Utils (gemini_key / tts / vector_db / uploads)"]
        Tasks["django_tasks_db & realtime ThreadPool"]
    end

    subgraph External["Storage & External APIs"]
        DB["SQLite (WAL) + LanceDB"]
        GCS["GCS / Local Media"]
        Gemini["Google Gemini API & OAuth"]
    end

    UI --> HTTP --> Views
    UI --> SSE --> Views
    UI <--> Store
    HTTP -. "401 / gemini_*" .-> Store
    Views --> Services --> Utils
    Views -. "uncaught / AppError" .-> ExH
    Services --> Tasks
    Utils --> DB
    Utils --> GCS
    Utils --> Gemini
    Tasks --> DB
    Tasks --> Gemini
```

### 四条主链路
1. **认证与 Google OAuth**：密码登录/注册下发 JSON `access_token` + `HttpOnly` `refresh_token` Cookie；刷新接口返回顶层 `access` 并轮换拉黑旧 token。Google 登录通过 **allauth 临时 Django Session → `google_bridge` 签发 JWT Cookie → `finally` 销毁 Django Session** 完成桥接；前端在 [App.vue](../../frontend/src/App.vue#L18-L39) 初始化拉取登录态，登出/切号后的清理副作用分散在多个组件的 `watch` 中。
2. **聊天 SSE 流式链路**：[InputField.vue](../../frontend/src/components/character/chat_field/input_field/InputField.vue)（文本或 ASR 语音转写）→ [ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue#L518-L534) 乐观插入消息并初始化 Web Audio PCM 播放器 → [streamApi.js](../../frontend/src/js/http/streamApi.js) → [chat.py](../../backend/web/views/friend/chat.py#L48-L208) 创建 `GENERATING` 消息并驱动 [agent_service.py](../../backend/web/services/agent_service.py) 的 LangGraph（支持 Lore RAG、Google Search 降级、自拍工具）；工具触发自拍后写入 `pending_photo_scenes`，由 `chat.py` 丢进 `realtime` 线程池并发生成、前端轮询 `check_image`；文本结束后同步落库、每 10 轮入队 `update_friend_memory`，开启语音时继续流式推送 Gemini TTS PCM 块并保存 WAV。
3. **角色管理与媒体上传**：表单提交 → [uploads.py](../../backend/web/utils/uploads.py) 校验体积/像素并重编码去 EXIF → 保存 `Character` + `CharacterDetail` → 异步清理旧文件并触发 `lore_service.schedule_indexing`；删除模型时由 [signals.py](../../backend/web/signals.py) 入队清理对象存储与 LanceDB 向量索引。
4. **双轨异步任务**：持久任务（Lore 向量化、长期记忆提炼、文件/索引清理）走 `django_tasks_db`（独立 `db_worker` 进程，任务参数仅传 ID/路径）；用户正在等待的聊天自拍生成走进程内 `ThreadPoolExecutor(max_workers=3)`（2 分钟超时兜底）。

---

## 3. 知识重复（DRY Violations）

### 3.1 后端重复
1. **20+ 个 View 仍在手写已被全局接管的 `try/except`**
   - [exception_handler.py](../../backend/web/utils/exception_handler.py) 已能统一处理 `AppError`（含 `InvalidUpload`、`GeminiKeyError`）与未捕获 500，但 20+ 个 View 仍重复写 `except InvalidUpload`、`except GeminiKeyError`、`except Exception: return Response(..., status=500)`。
2. **认证与响应拼装重复**
   - `refresh_token` 7 行 `set_cookie` 配置在 `login.py`、`register.py`、`refresh_token.py`、[google_auth.py](../../backend/web/services/google_auth.py#L396-L403) 复制了 4 份。
   - 用户信息 + `auth_methods` 返回字典在 `login.py`、`register.py`、`get_user_info.py` 复制了 3 份。
   - 响应契约分裂：多数接口返回布尔 `result: True/False`，但 `get_history.py`、`check_image.py`、`tts.py` 返回字符串 `result: 'success'/'error'`；`login/register` 返回 `data.access_token`，`refresh_token` 返回顶层 `access`。
3. **查询、校验与 SDK 提取重复**
   - 归属校验（`Friend/Character.objects.filter(id=..., ...=request.user).first()`）与 `items_count` 分页解析在多个 View 重复；角色字段截断与 `['style', 'pace', 'accent']` 解析在 [create.py](../../backend/web/views/create/character/create.py#L19-L66) 与 [update.py](../../backend/web/views/create/character/update.py#L56-L85) 重复。
   - Gemini 生图结果遍历提取在 `photo_service.py`、`preview_image.py`、`background.py` 重复 3 次；密码 `< 6` 校验手写了 2 处，而 `settings.AUTH_PASSWORD_VALIDATORS` 从未被调用。

### 3.2 前端重复
1. **错误提取重复 18 次，而 `parseApiError` 尚未接入**
   - [apiError.js](../../frontend/src/js/http/apiError.js) 在 `src/` 中 **0 引用**；15 个组件各自手写 `err.response?.data?.msg || err.message || fallback`。
2. **表单与列表样板大面积复制**
   - [CreateCharacter.vue](../../frontend/src/views/create/character/CreateCharacter.vue)（196L）与 [UpdateCharacter.vue](../../frontend/src/views/create/character/UpdateCharacter.vue)（303L）模板、校验、`FormData` 组装约 95% 重复。
   - `IntersectionObserver` 无限滚动样板在 `HomepageIndex.vue`、`FriendIndex.vue`、`SpaceIndex.vue`、`ChatHistory.vue` 重复 4 次。
   - 图片裁剪 + Base64 转 `File` 在 `Photo.vue`、`BackgroundImage.vue`、`ImagePrompt.vue`、`BackgroundModal.vue` 重复；`resolveMediaUrl` 在 `ChatField.vue` 与 `ChatHistory.vue` 完全重复；`showToast` 适配函数在 3 个页面重复；`isGeminiKeyError` 在 4 个层级重复判断。

---

## 4. 高耦合点（High Coupling）

### 4.1 后端越层与强绑定
- **View 直接承载业务与 SDK 调用**：`create.py` / `update.py` 直接做完整角色 CRUD 与任务编排；`background.py`、`preview_image.py`、`asr.py`、`tts.py` 直接构造 `gemini_client`、拼 Prompt、调 `google-genai` 并写对象存储。
- **分层职责倒置**：
  - [google_auth.py](../../backend/web/services/google_auth.py) 放在 `services/` 却定义了 2 个 DRF `APIView` + 4 个 Django FBV + allauth 适配器，直接操作 Cookie、Session、限流，并深度耦合 allauth 私有 session 结构 `request.session['socialaccount_states']` 与 monkey-patch `request._aifriends_oauth_intent`。
  - [gemini_key.py](../../backend/web/utils/gemini_key.py#L56-L57) 放在 `utils/` 却反向依赖 DRF `Response`（`to_response()`）与 ORM 模型 `UserGeminiKey`。
- **循环依赖**：[tasks.py](../../backend/web/tasks.py#L16) 导入 `lore_service`，而 [lore_service.py](../../backend/web/services/lore_service.py#L32) 在函数内延迟导入 `web.tasks` 打破循环。

### 4.2 前端“上帝组件”与隐式耦合
- **[ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue)（675L）**：把弹窗生命周期、SSE 流、消息数组变更、去重、生图轮询、Web Audio 16-bit PCM 流式解码调度、HTML5 `<audio>` 播放、按需 TTS、本地设置、Gemini Key 报错与 Toast 全部塞在一个组件里。
- **跨组件命令式耦合**：
  - [Character.vue](../../frontend/src/components/character/Character.vue#L63) 在网格中**每张角色卡片内部都挂载了一个 `<ChatField>` 实例**，靠 `ref.showModal()` 打开。
  - [UpdateCharacter.vue](../../frontend/src/views/create/character/UpdateCharacter.vue#L125) 直接修改子组件内部状态 `bgRef.value.previewUrl = ...`，表单混用 `v-model` 和 `ref.getUploadFile()` 命令式取值。
  - `BackgroundModal.vue`、`NavBar.vue` 直接修改 Pinia store 属性而非走 action；登出后的 store 清理靠多个组件里的 `watch(user.id)` 隐式联动。
- **跨端硬编码常量镜像**：`PRESETS`/`STYLES`/`QUALITIES`、`DARK_THEMES`、`LORE_MAX_CHARS = 200000`、`AUDIO_TAG_RE`、7 种 SSE 事件名在前后端靠注释人工同步。

---

## 5. 最难理解与修改的代码（Complexity & Hazard Hotspots）

> [!WARNING]
> 只读排查中同时发现了几个**潜在运行时缺陷**，已标注在对应热点下，后续阶段可优先修复。

1. **[google_auth.py](../../backend/web/services/google_auth.py)（407L）**
   - 6 个端点共享多个可变 Session 字典（`socialaccount_states`、`OAUTH_INTENT_MAP_KEY`、`CONNECT_INTENT_MARKER`、`BRIDGE_MARKER`），用 allauth 的 `ImmediateHttpResponse` 异常做控制流；存在未使用的死标记 `REAUTH_INTENT_MARKER` / `REAUTH_VERIFIED_MARKER`（L32-33）。
2. **聊天流编排（[chat.py](../../backend/web/views/friend/chat.py#L110-L208) + [agent_service.py](../../backend/web/services/agent_service.py#L213-L289) + [chat_stream.py](../../backend/web/services/chat_stream.py)）**
   - 侧通道状态传递：`generate_selfie` 工具向 `agent.pending_photo_scenes` 追加场景，`chat.py` 在收到 `ToolMessage` 时消费它（且 `agent_service.py:227-228` 的注释已过时）。
   - `call_model` 在 3 个 LLM 绑定实例间动态切换并中途改写 `messages[0]`；`TextChunkCleaner` 只要遇到未闭合 `{` 就会吞掉后续全部回复文本。
3. **事务回滚与并发隐患**
   - **事务回滚失效**：[create.py](../../backend/web/views/create/character/create.py#L15) 和 [update.py](../../backend/web/views/create/character/update.py#L16) 在 `@transaction.atomic` 内用 `try ... except Exception: return Response(..., 500)` 吞掉异常，导致 Django 认为函数正常返回，**部分写库与入队任务不会回滚**。
   - **隐式顺序依赖**：`update.py:131-141` 必须在 `character.save()` 之后再调 `lore_service.schedule_indexing()`，否则内存中的旧 `lore_status` 会覆盖新状态。
   - **无锁懒加载与先删后建**：[vector_db.py](../../backend/web/utils/vector_db.py#L29-L36) 全局单例在 8 线程下无锁初始化 `_db`；[lore_service.py](../../backend/web/services/lore_service.py#L64-L78) 在计算新向量前先删旧索引，中途失败会丢失原有可用索引。
4. **前端双音频引擎与异步生命周期（[ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue#L220-L505)、[InputField.vue](../../frontend/src/components/character/chat_field/input_field/InputField.vue#L54-L199)、[streamApi.js](../../frontend/src/js/http/streamApi.js#L35-L84)）**
   - `ChatField.vue` 同时协调 Web Audio 流式 PCM 队列和 HTML5 `<audio>` 播放器，靠 5+ 个布尔/引用状态位防冲突；`closeModal()`（L48-56）未清理 `activePollIntervals`，关闭再打开弹窗可能遗留孤儿轮询。
   - `InputField.vue` 的全局 `window` 空格监听在语音模式下无视焦点；`startRecordingManual` 异步 `getUserMedia` 期间若用户提前松手，会导致录音启动后无法停止。
   - `streamApi.js` 用抛 `Error("TOKEN_REFRESHED")` 递归重调 `startFetch()`，**缺少最大重试次数限制**，持续 401 时存在无限递归风险。

---

## 6. 导致大量防御性判断的设计根因（Root Causes）

| 表现出来的防御性代码 | 背后的架构根因 |
|---|---|
| 后端每个 View 手写 `request.data.get(...).strip()`、`try: int(...)`、`raw_msg_id not in ('None', 'undefined')`（[tts.py](../../backend/web/views/friend/message/tts.py#L21-L22)） | **全后端未引入 DRF `Serializer` / Schema 校验层**，所有类型转换与必填校验散落在各个 View 中。 |
| 前端 10+ 页面既写 `if (res.data.result)` 的 `else` 分支，又写 `catch` 里的 `err.response?.data?.msg \|\| err.message \|\| fallback` | **后端响应契约不统一**（200 返回 `result: true/false`、200 返回 `result: 'success'/'error'`、4xx 抛异常三套并存），且 `api.js` 与 `apiError.js` 未在网络层统一归一化。 |
| `google_auth.py` 充斥大量 `isinstance(..., dict)` 与字段判空 | OAuth 跨请求状态直接以**无类型裸字典**存放在 Django Session 与 allauth 私有结构中，缺少强类型对象或显式状态机。 |
| 多处 `getattr(character, 'detail', None)` / `hasattr` / `get_or_create` | `CharacterDetail` 一对一附表**未保证与主表强一致存在**，调用方不得不处处防 `RelatedObjectDoesNotExist`。 |
| [signals.py](../../backend/web/signals.py#L32-L41) 与 [storage.py](../../backend/web/utils/storage.py#L48-L75) 反复做字符串前缀/URL 嗅探 | **历史 Schema 漂移**：`Message.output` 一个 `TextField` 混存了纯文本、相对路径 `selfies/...`、本地 `/media/` URL 和旧版 GCS 签名 URL。 |
| `ChatField.vue` 大量 `props.friend?.character?.name` 和 `[...history].reverse().find(...)` | 卡片预挂载时 `friend` 允许为 `null`；且 `history` 一个无类型数组混装了用户消息、AI 文本、AI 图片、生成中占位符、系统提示 5 种实体。 |
| 20+ 个 View 的兜底 `except Exception` 和局部 `except Exception: pass` | 历史代码早于 `api_exception_handler` / `AppError` 编写，尚未清理旧的局部捕获逻辑。 |

---

## 7. 衔接 Phase 2 的观察结论

如果要进入下一阶段（制定重构原则 / 架构目标），这套现状给出了非常清晰的优先级信号：
1. **最高杠杆（投入小、收益大）**：统一响应契约 + 删除 View 里吞异常的 `try/except`（同时顺手修复 `create.py`/`update.py` 的 `@transaction.atomic` 回滚失效）+ 在前端全面接入 `parseApiError`。
2. **结构性减负**：拆分 `ChatField.vue`（把 Web Audio、生图轮询、历史消息拆成独立 composable/模块）与 `google_auth.py`（视图与 OAuth 状态管理分离）；抽离前端重复的 `useInfiniteScroll` 和角色表单组件。
3. **边界加固**：后端在关键写接口引入 DRF `Serializer` 消除手写输入清洗；修复 `streamApi.js` 401 重试上限、`ChatField.vue` 关闭清理轮询、`vector_db.py` 线程安全与 `lore_service.py` 先建后删。
