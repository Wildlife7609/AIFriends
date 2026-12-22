# AIFriends 未完成 / 实现一半事项清单（按优先级排序）

> [!NOTE]
> 本文汇总了本次对话中讨论过、尚未完成或仅实现一半的所有功能与重构项，按 **P0（立即处理）→ P3（长期加固）** 排序。
>
> **已完成基线**（不在下方清单中）：`ErrorCode(StrEnum)` 精简合并（18 个码，`UNAUTHENTICATED`/`FORBIDDEN` 归一）、`AppError` 可执行 DbC 契约与通用子类默认 `default_code`、`GeminiKeyError` 统一 `(msg, code)` 与 `translate_gemini_errors()`、24 个后端 View 冗余 `try/except` 清理（含修复 `create.py`/`update.py` 事务回滚 Bug）、`asr.py` 宽松降级、`logging.py` dict/JSON 与空格引号脱敏修复、后端 56 组测试 + 前端 `apiError.test.js` 全绿。

---

## P0 — 当前收尾与高风险运行时隐患

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **1** | **当前工作区 Review 与提交收尾** | 实现一半 | 所有后端改动及前端 `apiError.js` 均在未提交状态；需确认未跟踪的 [auth-methods-design.md](../auth-methods-design.md) 是否属于本次提交，保持工作区干净后再开启下一阶段。 |
| **2** | **修复 `streamApi.js` 401 无限递归风险** | 尚未开始 | [streamApi.js](../../frontend/src/js/http/streamApi.js#L35-L84) 刷新 Token 后抛 `TOKEN_REFRESHED` 递归调用 `startFetch()`，缺少最大重试次数限制，服务端持续 401 时会无限递归。 |
| **3** | **修复 `ChatField.vue` 关闭弹窗残留生图轮询** | 尚未开始 | [ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue#L48-L56) 的 `closeModal()` 未清理 `activePollIntervals`（仅在 `onUnmounted` 清理），生图期间关闭再打开可能留下孤儿轮询修改 `history`。 |
| **4** | **修复 `vector_db.py` 线程安全与 `lore_service.py` 先删后建** | 尚未开始 | [vector_db.py](../../backend/web/utils/vector_db.py#L29-L36) 全局单例 `_db` 在 8 线程下无锁初始化；[lore_service.py](../../backend/web/services/lore_service.py#L64-L78) 在计算新向量前先删除旧索引，中途失败会丢失原有可用索引。 |

---

## P1 — 错误治理端到端闭环（最高杠杆，已做一半）

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **5** | **前端接入 `parseApiError` 并集中管理 15+ 处零散 `try/catch`** | 实现一半 | [apiError.js](../../frontend/src/js/http/apiError.js) 与单元测试已就绪，但在 `frontend/src/` 中 **0 引用**；15 个组件（18 处）仍在手写 `err.response?.data?.msg \|\| err.message \|\| ...`（缺 `msg` 时会直接把 Axios 原始英文暴露给用户），且存在直调 `toast` / `emit('toast')` / 局部 `errorMessage` 三套风格并存。 |
| **6** | **后端 View 4xx 返回统一为 `raise AppError` 并对齐 `result` 契约** | 实现一半 | 24 个 View 已去掉外层 `try/except`，但内部业务校验仍手写 `return Response({'result': False, 'msg': ...}, status=4xx)`（缺少 `code`）；且 [get_history.py](../../backend/web/views/friend/message/get_history.py)、[check_image.py](../../backend/web/views/friend/message/check_image.py)、[tts.py](../../backend/web/views/friend/message/tts.py) 仍使用字符串 `result: 'success'/'error'`。目标：统一为 `raise BadRequestError / NotFoundError / ConflictError(...)` 并收口布尔 `result` 契约。 |
| **7** | **补充全局异常处理与错误码契约文档** | 尚未开始 | 将 `AppError → api_exception_handler → parseApiError` 链路、`ErrorCode` 准入 4 条标准及 `API_PROPAGATE_UNHANDLED_EXCEPTIONS` 调试开关写入项目文档，降低新人理解成本。 |

---

## P2 — 结构性减负、DRY 去重与 UX 升级

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **8** | **拆分 `ChatField.vue`（675L）并消除卡片预挂载耦合** | 尚未开始 | 将 [ChatField.vue](../../frontend/src/components/character/chat_field/ChatField.vue) 里的 Web Audio 16-bit PCM 流式播放、HTML5 `<audio>` 播放与生图轮询抽成独立 composable；把 [Character.vue](../../frontend/src/components/character/Character.vue#L63) 每张卡片内预挂载 `<ChatField>` 改为全局单实例（同时消除大量 `props.friend?.` 防御性判断）。 |
| **9** | **前端表单与列表去重（DRY）** | 尚未开始 | 合并 [CreateCharacter.vue](../../frontend/src/views/create/character/CreateCharacter.vue) 与 [UpdateCharacter.vue](../../frontend/src/views/create/character/UpdateCharacter.vue)（~95% 重复），消除 `bgRef.value.previewUrl = ...` 等命令式 ref 修改；抽离 4 处重复的 `IntersectionObserver` 无限滚动为 `useInfiniteScroll`；合并重复的 `resolveMediaUrl`、图片裁剪/Base64 转 `File`、`showToast` 适配函数。 |
| **10** | **后端 `google_auth.py`（407L）分层拆解与公共样板去重** | 尚未开始 | 将 [google_auth.py](../../backend/web/services/google_auth.py) 中的 View/FBV 从 `services/` 迁回 `views/`，删掉未使用的 `REAUTH_INTENT_MARKER` / `REAUTH_VERIFIED_MARKER`；抽取重复的 `refresh_token` Cookie 写入（4 处）、用户认证信息组装（3 处）与 Gemini 生图结果提取（3 处）。 |
| **11** | **表单校验 UX 升级（Toast → 行内红字）** | 尚未开始 | 将 `CreateCharacter.vue`、`ProfileIndex.vue` 等字段级校验错误从 3 秒消失的 Toast 改为输入框下方行内提示（配合后端 `details`），Toast 仅保留给成功反馈、开关提示与偶发错误。 |

---

## P3 — 长期架构加固（消除防御性代码根因）

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **12** | **后端关键写接口引入 DRF `Serializer`** | 尚未开始 | 替代各 View 手写的 `.strip()`、`int(...)`、`raw_msg_id not in ('None', 'undefined')` 等分散输入清洗，并自动通过 `ValidationError` 输出结构化 `details`。 |
| **13** | **修复前端交互边界与组件生命周期小缺陷** | 尚未开始 | [InputField.vue](../../frontend/src/components/character/chat_field/input_field/InputField.vue#L54-L199) 全局 `window` 空格监听无视焦点 + 异步 `getUserMedia` 提前松手竞态；[Modal.vue](../../frontend/src/components/photo/Modal.vue#L33-L57) 的 `setTimeout(50)` 与双重 `closeModal`；集中登出清理逻辑到 `user.logout()` 而非散落在组件 `watch` 里。 |
| **14** | **数据模型与模块依赖收口** | 尚未开始 | 保证 `CharacterDetail` 与 `Character` 强一致（消除处处 `getattr(..., 'detail', None)`）；治理 `Message.output` 混存文本/相对路径/旧版签名 URL 的历史 Schema 漂移；解除 `tasks.py` ↔ `lore_service.py` 延迟导入循环依赖；修正 `BackgroundView` 在非 `atomic` 块中调用 `transaction.on_commit`。 |
| **15** | **（低优先级 / 长期可选）API 错误体进一步极简化：业务 `code` 可选 + 评估移除 `result`** | 尚未开始 | **设计思路**：HTTP Status 已表达的通用分类（如 400/403/404/500）无需重复输出通用 `code`，仅在需要前端联动或区分细分语义时（如 `gemini_*`、`throttled`、`validation_error`、`session_mismatch`）才附带 `code`；在全仓彻底不再用 HTTP 200 返回失败且前端全部不再读取 `res.data.result` 后，可进一步评估移除冗余的 `result: false`，将普通错误精简为 `HTTP 4xx + {"msg": "..."}`。**原则**：不为了洁癖强行破坏兼容，仅在未来大改相关契约时顺手演进。 |
