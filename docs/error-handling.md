# 全局异常处理与错误码契约

本文说明 AIFriends 前后端统一的异常处理链路、API 响应契约、`ErrorCode` 准入标准及开发/测试约定。

---

## 1. 端到端调用链

```mermaid
flowchart LR
    V["Backend View / Service\nraise AppError / DRF Exception"] --> H["api_exception_handler\n事务回滚 + 脱敏日志 + 统一 JSON"]
    H --> HTTP["Frontend API Boundary\napi.js / streamApi.js"]
    HTTP -->|401 首次| R["refreshAccessToken()\n单飞刷新并重试一次"]
    HTTP -->|gemini_*| G["useGeminiKeyStore\n全局提示条 / 禁用开关"]
    HTTP -->|取消请求| C["原样透传\nCanceledError / AbortError"]
    HTTP -->|最终失败| E["标准 Error\nmessage / code / status / isApiError"]
    E --> UI["业务组件\n直接使用 err.message / err.code"]
```

### 各层唯一职责

| 层级 | 文件 | 职责 |
|---|---|---|
| **后端异常定义** | [errors.py](../backend/web/utils/errors.py) | 定义 `ErrorCode(StrEnum)`、`AppError` 基类及通用 HTTP 子类（`BadRequestError` 400、`NotFoundError` 404、`ConflictError` 409） |
| **后端业务翻译** | [gemini_key.py](../backend/web/utils/gemini_key.py) | `GeminiKeyError(AppError)` 与 `translate_gemini_errors()` 将 Google GenAI SDK 异常映射为标准错误码 |
| **后端入口兜底** | [exception_handler.py](../backend/web/utils/exception_handler.py) | DRF `EXCEPTION_HANDLER`：捕获 `AppError`、规范化 DRF 异常（401/403/404/429/校验错误）、脱敏记录并兜底未捕获 500、标记事务回滚（`set_rollback()`） |
| **前端 Axios 边界** | [api.js](../frontend/src/js/http/api.js) | 401 单飞刷新重试、429 刷新限流提示、`gemini_*` 上报、取消请求原样透传、将最终错误转为标准 `Error`（不重复转换、不泄露原始 Axios 或内部 `TypeError` 文案） |
| **前端 SSE 边界** | [streamApi.js](../frontend/src/js/http/streamApi.js) | 复用 `refreshAccessToken()` 的 401 单次重试、`gemini_*` 上报，将非 2xx 响应与断网 `fetch` 异常归一化为与 `api.js` 一致的标准 `Error` |
| **前端业务组件** | `frontend/src/views/**`、`components/**` | 仅依赖原生 `err.message`（展示文案）、`err.code`（业务分支）、`err.status`（如 `App.vue` 判断 401），不接触 Axios 原始 `.response` 结构 |

---

## 2. API 响应契约

### 成功响应（HTTP 2xx）
采用纯 REST 语义：HTTP 2xx 本身即表示成功，响应体直接返回业务数据，**不再包裹冗余的 `result: true`**：

```json
{
  "msg": "...",
  "data": {}
}
```

### 错误响应（HTTP 4xx / 5xx）

普通错误响应只依赖 HTTP 状态码表达通用分类，响应体精简为 `{"msg": "..."}`，**不再输出冗余的 `result: false` 或与状态码重复的通用 `code`**；仅在需要前端联动或区分细分语义时才附带 `code` / `details` / `wait`：

```json
// 普通 4xx / 5xx（如 BadRequestError / NotFoundError / 401 / 403 / 500）
{
  "msg": "Human-readable message for the user."
}

// 带业务/细分语义的错误（如 gemini_* / session_mismatch / validation_error / throttled）
{
  "code": "validation_error",
  "msg": "Human-readable message for the user.",
  "details": { "field": ["..."] }
}
```

- `msg`：面向用户的安全文案，前端直接展示；500 未捕获异常统一返回脱敏文案 `"An internal server error occurred. Please try again later."`。
- `code`（可选）：`ErrorCode` 字符串枚举值，仅在需要前端联动、区分细分语义或 SSE 无状态码事件时附带（详见下文）。
- 可选扩展字段：
  - `wait`（429 `Throttled`）：剩余等待秒数（整数或 `null`，非空时已同时拼入 `msg`）。
  - `details`（400 `ValidationError` 或附带字段明细的 `BadRequestError`）：字段级校验明细。

### 前端标准 `Error` 契约

经 `api.js` / `streamApi.js` 抛出的最终 API 错误统一为原生 `Error` 实例：

| 属性 | 类型 | 说明 |
|---|---|---|
| `err.message` | `string` | 优先取后端 `msg` → `detail` → 统一兜底（超时 / 断网 / 通用错误），绝不泄露原始 Axios 英文或未脱敏堆栈 |
| `err.isApiError` | `true` | 标识已经过边界归一化，防止重试时被重复包装，也便于区分组件内非 API 异常 |
| `err.code` | `string \| undefined` | 后端返回的业务/细分错误码（普通 4xx/5xx 为 `undefined`） |
| `err.status` | `number \| undefined` | HTTP 状态码（断网/超时时为 `undefined`） |
| `err.cause` | `unknown` | 原始异常对象，便于调试排查 |

> **取消请求例外**：`CanceledError` / `AbortError` / `ERR_CANCELED` 保留原始异常原样抛出，不设 `isApiError`，由调用方按 `err.name` 静默忽略。

---

## 3. `ErrorCode` 准入标准

向 [errors.py](../backend/web/utils/errors.py) 新增错误码前，必须满足以下至少一条：

1. **前端需要做差异化 UI 联动**：例如 `gemini_paid_required`（禁用生图按钮）、`gemini_search_unavailable`（关闭联网开关）、`gemini_key_*`（顶部提示条）。
2. **前端或安全逻辑需要按语义分支**：例如 `session_mismatch`（登出时浏览器 Cookie 属于另一账号，需区分于普通 409）、`validation_error`（400 附带字段 `details`）、`throttled`（429 附带 `wait`）。
3. **无 HTTP 状态码的 SSE 事件区分故障类别**：例如 `service_unavailable`（Google 503 繁忙，与用户 Key 无关）与 `internal_error`（流内意外异常兜底）。

> 如果只是普通 400/401/403/404/405/409/500 报错，直接用 HTTP 状态码 + `{"msg": "..."}`（如 `raise BadRequestError("...")` / `NotFoundError("...")` / `ConflictError("...")`），**不要**为此新增或输出通用 `ErrorCode`。

---

## 4. 开发与测试约定

### 后端编写 View
- **校验失败直接 `raise`**：使用 `BadRequestError`、`NotFoundError`、`ConflictError` 等，不要手写 `return Response({'result': False, 'msg': ...}, status=4xx)`，也不要写外层 `try / except Exception` 兜底 500。
- **需要操作 Cookie 的错误响应例外**：如 [views/account.py](../backend/web/views/account.py) 的 `RefreshTokenView` 在 401 时必须调用 `response.delete_cookie('refresh_token')`，可保留显式 `Response({'msg': ...}, status=401)`。
- **外部服务调用**：调用 Gemini SDK 时使用 `with translate_gemini_errors():` 自动将 Key 失效、限流、免费版限制等翻译为 `GeminiKeyError`。
- **日志脱敏**：`api_exception_handler` 记录 500 堆栈时自动经 [logging.py](../backend/web/utils/logging.py) 的 `redact_secrets()` 脱敏，且仅记录不含 query string 的 `request.path`。

### 前端编写组件
- 保持 `try { await api.*(...) } catch (err) { ... }` 紧贴 API 调用，避免把 `new Audio(...)` 等非 API 代码混入同一 `try` 块。
- `catch` 中直接使用 `err.message`（无需再做 `err.response?.data?.msg` 或手写兜底文案）。

### 调试开关：`API_PROPAGATE_UNHANDLED_EXCEPTIONS`
- 配置位置：`django.conf.settings.API_PROPAGATE_UNHANDLED_EXCEPTIONS`（默认 `False`）。
- 作用：为 `False` 时，`api_exception_handler` 会捕获所有未处理异常并返回脱敏 500 JSON；在本地调试或特定单元测试中临时设为 `True`（如 `@override_settings(API_PROPAGATE_UNHANDLED_EXCEPTIONS=True)`），可让未捕获异常原样向上抛出，方便直接定位堆栈。
