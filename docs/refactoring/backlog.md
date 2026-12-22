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

## P1 — 错误治理端到端闭环（最高杠杆，已做一半）

| 序号 | 事项 | 状态 | 说明与位置 |
|---|---|---|---|
| **5** | **前端在 API 边界统一转换异常，组件直接使用 `err.message` / `err.code`** | ✅ 已完成 | 在 [api.js](../../frontend/src/js/http/api.js) 响应拦截器与 [streamApi.js](../../frontend/src/js/http/streamApi.js) 统一将最终 API 错误转换为标准 `Error`（含 `message` / `code` / `status`），保留取消请求原始异常；删除 `apiError.js` 及 `BackgroundModal.vue` 的 `errorMessage` 转发函数，16 个组件与 `App.vue` 全部直接使用 `err.message` / `err.status`（`showToast` 适配函数去重归入 P2 #9）。 |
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
