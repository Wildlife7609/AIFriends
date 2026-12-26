# AIFriends 未完成 / 实现一半事项清单（按优先级排序）

> [!NOTE]
> 本文汇总了本次对话中讨论过、尚未完成或仅实现一半的所有功能与重构项，按 **P0（立即处理）→ P3（长期加固）** 排序。
>
> **已完成基线**（不在下方清单中）：`ErrorCode(StrEnum)` 精简合并（18 个码，`UNAUTHENTICATED`/`FORBIDDEN` 归一）、`AppError` 可执行 DbC 契约与通用子类默认 `default_code`、`GeminiKeyError` 统一 `(msg, code)` 与 `translate_gemini_errors()`、24 个后端 View 冗余 `try/except` 清理（含修复 `create.py`/`update.py` 事务回滚 Bug）、`asr.py` 宽松降级、`logging.py` dict/JSON 与空格引号脱敏修复、后端 56 组测试 + 前端 `apiError.test.js` 全绿。

---

## P0 — 当前收尾与高风险运行时隐患（已全部完成）

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **1** | **当前工作区 Review 与提交收尾** | ✅ 已完成 | 后端错误处理与前端 `apiError.js` 已提交（`0300989`、`c86f333`、`fc32dce`）。 |
| **2** | **修复 `streamApi.js` 401 无限递归风险** | ✅ 已完成 | [streamApi.js](../../frontend/src/js/http/streamApi.js#L29-L51) 已增加 `hasRetried` 单次重试限制，并补齐单元测试。 |
| **3** | **修复 `ChatField.vue` 关闭弹窗残留生图轮询** | ✅ 已完成 | [ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue) 改为跟踪轮询 `stop()` 回调并在 `closeModal()` 与 `onUnmounted()` 中统一停止（同时屏蔽在途请求回调），已补充 `ChatField.test.js`。 |
| **4** | **修复 `vector_db.py` 线程安全与 `lore_service.py` 先删后建** | ✅ 已完成 | [vector_db.py](../../backend/web/utils/vector_db.py) 使用 `threading.RLock()` 保护 `_db` 懒加载与 `_get_or_create_table(..., exist_ok=True)`；[lore_service.py](../../backend/web/services/lore_service.py) 改为先算完所有新向量并确认内容未变后再删除旧索引并写入新块，已补充单元测试。 |

---

## P1 — 错误治理端到端闭环（已全部完成）

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **5** | **前端在 API 边界统一转换异常，组件直接使用 `err.message` / `err.code`** | ✅ 已完成 | 在 [api.js](../../frontend/src/js/http/api.js) 响应拦截器与 [streamApi.js](../../frontend/src/js/http/streamApi.js) 统一将最终 API 错误转换为标准 `Error`（含 `message` / `code` / `status`），保留取消请求原始异常；删除 `apiError.js` 及 `BackgroundModal.vue` 的 `errorMessage` 转发函数，16 个组件与 `App.vue` 全部直接使用 `err.message` / `err.status`（`showToast` 适配函数去重归入 P2 #9）。 |
| **6** | **后端 View 4xx 返回统一为 `raise AppError` 并对齐 `result` 契约** | ✅ 已完成 | 全仓 21 个 View 的 4xx 校验已统一为 `raise BadRequestError / NotFoundError / ConflictError(...)`（`refresh_token.py` 因需 `delete_cookie` 保留 401 `Response` 并补齐 `code`）；[get_history.py](../../backend/web/views/friend/message/get_history.py)、[check_image.py](../../backend/web/views/friend/message/check_image.py)、[tts.py](../../backend/web/views/friend/message/tts.py) 及前端对应消费处全部收口为布尔 `result: true/false`。 |
| **7** | **补充全局异常处理与错误码契约文档** | ✅ 已完成 | 已编写 [error-handling.md](../error-handling.md)，记录端到端调用链、前后端契约、`ErrorCode` 4 条准入标准及 `API_PROPAGATE_UNHANDLED_EXCEPTIONS` 调试开关。 |

---

## P2 — 结构性减负、DRY 去重与 UX 升级

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **8** | **（按需）拆分 `ChatField.vue`（690L）为独立 composable** | 🔽 降级按需 | 已顺手修复 [ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue) 暴露出的两个真实问题：`closeModal()` 未关闭 `AudioContext` 与 `playMessageAudio()` 关窗/切条后的在途 TTS 竞态（已补单测）。**不再改为全局单例**（当前无卡片外打开聊天的需求，属于 YAGNI）；Web Audio 播放与生图轮询的 composable 拆分留待后续实际迭代聊天功能时按需进行。 |
| **9** | **抽离角色创建/编辑共享表单组件** | ✅ 已完成 | 已将 [CreateCharacter.vue](../../frontend/src/views/create/character/CreateCharacter.vue) 与 [UpdateCharacter.vue](../../frontend/src/views/create/character/UpdateCharacter.vue) 的重复表单 UI 抽离为 [CharacterForm.vue](../../frontend/src/views/create/character/components/CharacterForm.vue)，保留两个页面外壳各自管理拉取、轮询、校验与空字符串提交语义；同时将 [BackgroundImage.vue](../../frontend/src/views/create/character/components/BackgroundImage.vue) 改为 `:image` prop 驱动，消除 `bgRef.value.previewUrl` 命令式修改。（其余 `IntersectionObserver` / Base64 转 `File` / `showToast` / `resolveMediaUrl` 微去重评估后收益极低，不再专门重构。） |
| **10** | **后端分层整理与公共样板去重** | ✅ 已完成 | 已将 [google_auth.py](../../backend/web/services/google_auth.py) 中的 View/FBV 迁回 [views/user/account/google.py](../../backend/web/views/user/account/google.py) 并清理未使用的 `REAUTH_INTENT_MARKER` / `REAUTH_VERIFIED_MARKER`；抽取 `set_refresh_cookie`（4 处）与 `build_user_auth_payload`（3 处）至 [auth_methods.py](../../backend/web/services/auth_methods.py)；`views/utils/photo.py` 并入 [utils/storage.py](../../backend/web/utils/storage.py)，`utils/tts.py` 迁至 [services/tts_service.py](../../backend/web/services/tts_service.py)。（原附带的“Gemini 生图结果提取 3 处去重”暂缓，后续改生图逻辑时顺手处理。） |
| **11** | **表单校验 UX 升级（Toast → 行内红字）** | ✅ 已完成 | 后端 [errors.py](../../backend/web/utils/errors.py) 扩展可选 `details` 并在多字段写接口与 `uploads.py` 附带字段映射；前端 [api.js](../../frontend/src/js/http/api.js)/[streamApi.js](../../frontend/src/js/http/streamApi.js) 透传 `details`、标记 `handledByBanner` 并支持 `suppressGlobalBanner` 消除全局横幅与局部提示重复展示（同时移除 `refreshAccessToken` 429 副作用 Toast）；抽离 [useFormErrors.js](../../frontend/src/composables/useFormErrors.js)，将 `CreateCharacter`/`UpdateCharacter`/`ProfileIndex`/`GeminiKey`/`Password`/`GoogleAuth`/`DeleteAccount`/`LoginIndex`/`RegisterIndex`/`VoiceId`/`BackgroundModal`（上传）的校验与局部错误全部迁为行内提示，并为 `HomepageIndex`/`FriendIndex`/`SpaceIndex`/`ChatHistory`/`UpdateCharacter` 补齐局部加载错误态与 Retry 按钮。 |

---

## P3 — 长期架构加固（消除防御性代码根因）

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **12** | **后端关键写接口引入 DRF `Serializer`（并镜像前端模块边界）** | ✅ 已完成 | 参照 `room-booking` 边界精髓（薄路由 + 声明式请求/响应契约 + 纯业务 Service）完成全仓三大域收口：公共校验原语抽至 [serializers/common.py](../../backend/web/serializers/common.py)；`character`（含首页）收口为 [serializers/character.py](../../backend/web/serializers/character.py) / [services/character_service.py](../../backend/web/services/character_service.py) / [views/character.py](../../backend/web/views/character.py) + [modules/character.js](../../frontend/src/modules/character.js)；`account/profile/key/background` 收口为 [serializers/account.py](../../backend/web/serializers/account.py) / [services/account_service.py](../../backend/web/services/account_service.py) / [views/account.py](../../backend/web/views/account.py)（Google OAuth 迁至 [views/google.py](../../backend/web/views/google.py)）+ [modules/account.js](../../frontend/src/modules/account.js)；`friend/message` 收口为 [serializers/friend.py](../../backend/web/serializers/friend.py) / [services/friend_service.py](../../backend/web/services/friend_service.py) / [views/friend.py](../../backend/web/views/friend.py) + [modules/friend.js](../../frontend/src/modules/friend.js)。前端 `.vue` 组件已彻底消除直接调用 `api` 的样板代码。 |
| **13** | **修复前端交互边界与组件生命周期小缺陷** | ✅ 已完成 | [InputField.vue](../../frontend/src/components/character/chat_field/input_field/InputField.vue) 增加全局空格快捷键焦点/组合键守卫（忽略非语音按钮的交互控件与可编辑元素，切到语音模式自动聚焦语音按钮，窗口失焦自动停录），并用 `recordingSessionId` / `isStartingRecording` / `discardOnStop` 消除 `getUserMedia` 提前松手、并发重入与卸载/关窗竞态；[Modal.vue](../../frontend/src/components/photo/Modal.vue) 用可取消的 `requestAnimationFrame` + 会话令牌替代 `setTimeout(50)`，分离 `closeModal()` 与 `@close="handleDialogClose"` 消除双重关闭并补齐 `onBeforeUnmount` 清理、`aria-labelledby` 与 `overscroll-behavior`；将登出清理（`background.forgetAccountImage()` 与 `geminiKey.reset()`）集中至 [user.js](../../frontend/src/stores/user.js) 的 `logout()`，移除 [AppBackground.vue](../../frontend/src/components/AppBackground.vue) 中的登出 `watch` 并为 [GeminiKeyBanner.vue](../../frontend/src/components/GeminiKeyBanner.vue) 补充在途请求竞态守卫，已补齐 `InputField.test.js`、`PhotoModal.test.js`、`userStore.test.js` 单测。 |
| **14** | **数据模型与模块依赖收口** | ✅ 已完成 | 在 [signals.py](../../backend/web/signals.py) 增加 `Character` `post_save` 信号自动创建 `CharacterDetail` 并通过迁移 [0008_message_image_file_and_backfill.py](../../backend/web/migrations/0008_message_image_file_and_backfill.py) 回填历史缺行，消除 `serializers/character.py`、`character_service.py`、`agent_service.py`、`photo_service.py` 中的 `getattr(..., 'detail', None)` 与回退 `get_or_create`；在 [models/friend.py](../../backend/web/models/friend.py) 为 `Message` 新增独立 `image_file` 字段与 `image_url` 属性并将历史图片 `output` 迁移清洗至相对路径，移除 `storage.py` 中的 `resolve_image_url` 及 `signals.py` 中的 URL 猜测解析；将 `schedule_lore_indexing` 迁至 [tasks.py](../../backend/web/tasks.py)（[lore_service.py](../../backend/web/services/lore_service.py) 提供 `mark_pending`），彻底解除 `tasks.py` ↔ `lore_service.py` 延迟导入循环依赖；将 [account_service.py](../../backend/web/services/account_service.py) 的 `update_background` / `delete_background` 改为 `with transaction.atomic():` 内投递 `delete_storage_files.enqueue`，消除非事务上下文中的 `transaction.on_commit` 调用，并补充 [test_data_model_invariants.py](../../backend/tests/test_data_model_invariants.py) 覆盖全部 4 项契约。 |
| **15** | **（低优先级 / 长期可选）API 错误体进一步极简化：业务 `code` 可选 + 评估移除 `result`** | ✅ 已完成 | 全仓切至纯 REST 响应契约：[errors.py](../../backend/web/utils/errors.py) 移除 6 个与 HTTP 状态码重复的通用码，`AppError.code` 改为可选并移除 `result: False`；[exception_handler.py](../../backend/web/utils/exception_handler.py) 删除 `STATUS_DEFAULT_CODES` / `DRF_CODE_ALIASES`，普通 4xx/5xx 精简为 `{"msg": "..."}`，仅细分/业务语义附带 `code`；同步移除 [views/account.py](../../backend/web/views/account.py)、[views/character.py](../../backend/web/views/character.py)、[views/friend.py](../../backend/web/views/friend.py)、[views/google.py](../../backend/web/views/google.py) 全部 2xx 响应中的冗余 `result: True`（并顺手将 `GoogleConnectInitView` 4 处手写 400 改为 `raise BadRequestError`）；前端 [common.js](../../frontend/src/modules/common.js) `assertOk` 改为校验 JSON 对象形态以防代理 HTML 200 误过，[account.js](../../frontend/src/modules/account.js)、[character.js](../../frontend/src/modules/character.js)、[ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue) 及前后端测试与 [error-handling.md](../error-handling.md) 全部同步更新。 |
