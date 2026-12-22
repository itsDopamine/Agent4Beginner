I'll analyze the project systematically, focusing on the backend. Let me start by exploring the codebase structure.
Let me read the core backend files in parallel to assess quality.
Now let me examine the middleware, orchestrator, and external service layers.
Now let me examine the RAG layer, tools, and dependency/test setup in parallel.
Let me run the test suite and examine remaining layers in parallel.
Tests pass (116). Now let me verify specific concerns with concrete checks.
Let me verify several specific concerns with targeted checks.
Let me verify several specific concerns empirically.
Let me verify several suspected bugs empirically.
Let me verify the suspected bugs empirically before writing up findings.
Let me verify the most critical suspected issues empirically.
Let me verify the most serious suspected issue — cross-user data leakage in `backfill`.
Let me verify two critical suspected issues: the `thread_id` collision and async blocking.
Let me verify the route ordering issue and SPA fallback behavior.
Let me verify the performance characteristics and remaining concerns.
Let me verify the suspected timeout-handling bug and measure event-loop blocking.
Let me verify the event-loop blocking and timeout bug concretely.
Let me do final verification on docs staleness, frontend contract, and the real DB blocking cost.
Found a potential frontend/backend contract mismatch. Let me verify.
Let me verify the CORS wildcard behavior, dead catch-all route, and live DB orphan state.
Let me verify one more critical potential issue — empty `thread_id` causing shared checkpoint pollution.
Let me verify the empty `thread_id` checkpoint sharing end-to-end with a real graph.
Let me verify the most severe finding — checkpoint ownership is not user-scoped.
Let me verify the remaining backend concerns.
Let me do final verification on remaining items.
Let me check the root gitignore and confirm .env safety.
Let me verify the frontend "新的一餐" flow against the documented behavior.
Let me verify a critical detail — `prepare_request` is `async` but appears to be called without `await`.
Critical finding confirmed. Let me verify the full impact.
Critical bug confirmed. Let me trace when it was introduced and verify the full impact chain.
Let me verify the full impact chain and confirm the regression origin.
Critical regression confirmed (introduced in commit `2b66a07`). Let me verify the full security impact.
Let me verify the read path and clean up my probe data.
Let me verify the complete cross-user read chain via backfill, then clean up.
Full attack chain confirmed end-to-end. Let me clean up all test data.
Let me do final verification on the route shadowing and confirm no leftover artifacts.
Let me verify the remaining details of the P0 finding to ensure the report is precise.
I have completed the analysis with empirical verification. Let me do a final coverage check.
My module matching was flawed. Let me do a proper coverage measurement.
Let me verify the precise data-flow impact to make the report accurate.
分析完成。所有结论均经实测验证，测试数据已清理（DB 恢复至 556 checkpoints / 1043 writes / 97 session_messages / 14 chat_sessions，git status 干净）。

---

# Agent0 后端全维度审查报告

审查范围：`backend/`（64 个 Python 模块 / 10.5k 行），116 个单测全绿（6.1s），前端仅作契约交叉验证。

---

## 一、问题清单

### 🔴 P0 — 严重（数据安全 / 越权）

**P0-1 `prepare_request` 协程从未执行，导致归属校验与消息落库全部失效**

- 位置：`backend/src/app/api/routes/chat.py:27`
- 缺陷：`orchestrator.prepare_request()` 在 `orchestrator.py:37` 声明为 `async def`，但路由中**未加 `await`**，仅创建协程对象后丢弃（Python 发出 `RuntimeWarning: coroutine 'prepare_request' was never awaited`）。
- 实测：`prepare_request` 返回 `<coroutine object>`，内部 SQL 从未执行。

连带失效的四项能力：

| 失效项 | 预期位置 | 实测结果 |
|---|---|---|
| 用户消息落库 | `orchestrator.py:49` `record_message` | 发消息后 `session_messages`=0、`chat_sessions`=0，仅 `checkpoints`=7 |
| 归属校验 | `orchestrator.py:52` 捕获 `SessionOwnershipError`→404 | 异常永不抛出，任何 `thread_id` 可写入 |
| 空消息 422 | `orchestrator.py:47` | 永不触发（`BaseMode.stream:590` 有兜底，影响有限） |
| regenerate 404 + 清理旧回答 | `orchestrator.py:40-44` | 永不触发，`delete_answers_for_latest_turn` 不执行 |

- 回归来源：commit `2b66a07`（refactor: src-layout）。重构前 `backend/src/shared/orchestrator.py:65` 是正确的 `await prepare_request(...)`。
- 影响：这是 P0-2、P0-3 的根因。

**P0-2 跨用户数据泄漏 —— 已端到端验证**

- 位置：`backend/src/app/core/session_store.py:671` `SessionStore.backfill()`
- 根因链：P0-1 使归属校验失效 → checkpoint 表**没有 user_id 维度**（`agent/base.py:642` 按 `thread_id` 读取）→ `backfill` 遍历 `SELECT DISTINCT thread_id FROM checkpoints`（**全库，不分用户**），把所有「孤儿」thread 归给**当前请求的用户**。
- 实测攻击链（用户 B 读取用户 A 的会话）：
  ```
  GET /chat/sessions        → B 的列表中出现 A 的 thread_id
                             title='A的私密会话 thread-of-A' preview='秘密内容'
  GET /chat/messages?thread_id=...
                             → 200，完整返回 A 的 user + assistant 消息
  ```
- 附带问题：`backfill` 每次列表请求都全量扫 checkpoints，且对每个孤儿 thread 执行一次完整 checkpoint 读取（`describe_session`）。

**P0-3 空 `thread_id` 导致所有用户共享同一 checkpoint**

- 位置：`backend/src/app/core/schemas.py:18` — `thread_id: str` 无 `min_length` 约束。
- 实测（LangGraph 真实图）：用户 A 以 `thread_id=''` 写入后，用户 B 以同样空 `thread_id` 读取，得到 `['用户A的私密消息', '来自某个用户的消息']`。
- 加剧因素：`chat_sessions.thread_id` 是 PRIMARY KEY，`record_message` 因 `not thread_id` 直接返回 `None`，但不阻止 `checkpointer` 按空串建共享 checkpoint。

### 🟠 P1 — 高

**P1-4 CORS 通配符 + 允许凭证 = 任意站点可读已登录响应**
- 位置：`backend/src/app/core/identity.py:45-52`。`allow_credentials=True` 硬编码；`CORS_ORIGINS=*` 时 `get_cors_origins()` 原样返回 `["*"]`，Starlette 在 `allow_credentials=True` 时**回显请求 Origin**。
- 实测：`Origin: https://evil.example.com` → 响应 `access-control-allow-origin: https://evil.example.com` + `access-control-allow-credentials: true`。攻击者站点可携 Cookie 读取 `/api/v1/auth/me` 等全部接口。

**P1-5 登录接口无限流、无锁定**
- 位置：`backend/src/app/api/routes/auth.py:157`（`/auth/login`）、`:132`（`/auth/register`）。全后端仅 `images.py:84` 有内存级 IP 限流。
- PBKDF2 120k 轮提高了单次成本，但无失败计数/退避/锁定，分布式 IP 下仍可爆破。

**P1-6 图片上传零鉴权 + 对象公开读**
- 位置：`backend/src/app/api/routes/images.py:96`（无 `Depends(get_user_id)`）、`:135` `acl="public-read"`。
- 任一匿名用户可上传并公开读取；限流为单进程内存 dict（`:56`），多 worker 部署失效且不可跨实例共享；`_prune_buckets` 仅在 >1000 条时触发。

**P1-7 模型名无白名单 → 无界 agent 缓存**
- 位置：`backend/src/app/core/schemas.py:20` `model: Optional[str]` 无约束 → `agent/base.py:587` `get_agent(request.model)` → `base.py:250` `self._agents` 无淘汰。
- 实测任意模型名（如 `not-a-real-model-xyz`）通过校验。攻击者可构造大量不同模型名使缓存无限增长（内存耗尽），并可尝试调用未在 `MODELS_EXCLUDE` 管控范围内的模型。

**P1-8 聊天流无速率/并发上限**
- 位置：`api/routes/chat.py:50`。单次流式请求会触发最多 6 次模型调用 + 4 次工具调用，无用户级 QPS 限制。每个请求均消耗真实百炼额度。

### 🟡 P2 — 中

**P2-9 考据模式的超时分支是死代码**
- 位置：`backend/src/app/agent/modes/genshin.py:93` `except TimeoutError`。
- 实测 `httpx.ReadTimeout` 与 `openai.APITimeoutError` **均非** builtin `TimeoutError` 子类（已打印 MRO），模型超时实际落入通用 `except Exception`，用户看到「考据失败」而非「模型响应超时」。

**P2-10 考据模式缺少流式收尾兜底**
- 位置：`backend/src/app/agent/modes/genshin.py` 的 `stream` 覆写。基类 `base.py:606-612` 有「流结束未收到 `finish_reason` 时结算剩余正文/思考」，`GenshinMode` 未复制该逻辑（已通过 `inspect.getsource` 确认 `'settle_message' not in src`）。
- 影响：考据模式在流被限流/中断时，答案正文会静默丢失，通用模式则正常。

**P2-11 配置项非法值导致进程启动崩溃**
- 位置：`backend/src/app/core/config.py:109` `int(os.getenv("AGENT_MODEL_RESULT_LIMIT","5"))`；`backend/src/app/domains/genshin/config.py:62,63,64,65,66` 的 5 处裸 `int(os.getenv(...))`。
- 实测：`AGENT_MODEL_RESULT_LIMIT=abc` → `ValueError`，`from app.core.config import ...` 直接失败，FastAPI 无法启动。
- 同文件 `_env_nonneg_int`（`:59`）本应统一收口，但未被这两处使用；且该函数自身有语义 bug：解析失败时 `return default` 而非 `continue` 尝试下一个候选键（实测第二个键被跳过）。

**P2-12 异步路由中执行同步阻塞 I/O**
- 位置：`api/routes/chat.py:85` `session_store.backfill(...)`、`:88` `backfill_messages(...)`、`:126` `get_messages(thread_id)`（内部 `checkpointer.get` 为同步 sqlite 读）——全部在 `async def` 内直接调用，未 `to_thread`。
- 实测：`list_sessions` 阻塞事件循环 ~4.6ms/次；`checkpointer.get` ~0.3ms/次。并发下会累积延迟。

**P2-13 `content_to_text` 双实现**
- 位置：`backend/src/app/core/session_store.py:57` 与 `backend/src/app/core/text.py:29`。
- `core/text.py` 的 docstring 明确声明自己是「统一分散实现的单一事实源」，但 `session_store` 仍保留旧副本，且签名不同（后者无 `join_sep`/`image_placeholder`）。语义已出现分叉风险。

### 🔵 P3 — 低（可维护性 / 工程化）

**P3-14 后端无 lint / 类型检查 / CI**
- `backend/pyproject.toml` 无 `[tool.ruff]`、无 mypy；仓库无 `.github/`。前端有 `tsc --noEmit` + `npm run lint`，后端完全没有对等质量闸门。

**P3-15 依赖管理粗糙**
- `pyproject.toml` 核心依赖几乎全部无版本约束（`langchain`/`fastapi`/`httpx`/`pydantic`/`uvicorn`/`openai` 均裸声明）。`uv.lock` 缓解了安装期漂移，但库升级缺乏边界。
- `fastmcp`、`langchain-mcp-adapters`、`notebook`、`ipykernel` 在 `src/app/` 中**零引用**（已 grep 确认）；`notebook`/`ipykernel` 属教程依赖，应入 dev 组；`jieba` 仅被 Milvus 分析器间接使用。

**P3-16 测试覆盖存在结构性盲区**
- 64 个模块中 **33 个无直接测试引用**，其中高风险者包括：`api.routes.chat`、`api.routes.images`、`api.routes.models`、`api.routes.rag`、`services.orchestrator`、`services.models`，以及 `domains/genshin/rag/*` 全部 8 个模块。
- 关联性：`api.routes.chat` 正是 P0-1 的所在文件 —— 该缺陷能溜过 116 个全绿单测，正是因为它落在覆盖盲区。

**P3-17 文档与实现脱节**
- `AGENTS.md:146` 称「新的一餐」调用 `DELETE /chat/messages` —— 实测该路由**不存在**（返回 405）；前端实际调用 `DELETE /chat/sessions/{id}`。
- `AGENTS.md:147` 称「没有会话列表、重命名、删除、搜索」「历史消息没有真实时间戳」—— 四项均已实现。
- `AGENTS.md:149` 称「没有鉴权与多用户隔离」—— 已有账号体系与用户维度。
- `main.py:75-85` 的 `serve_frontend` catch-all 是**死代码**：`app.mount("/", StaticFiles(...))`（`:72`）先注册并吞掉全部请求。实测未知 API 路径返回 `text/html`（StaticFiles 的 404.html），而非代码里写的 `{"error":"Not Found"}` JSON。

**P3-18 HTTP 连接未复用**
- `infrastructure/bailian/client.py:218,262,357` 与 `domains/genshin/rag/rerank.py:37` 均用模块级 `httpx.get/post`，每次调用新建 TCP+TLS 连接。对比 `agent/tools/web_search.py:100` 使用 `async with httpx.AsyncClient(...)` 是正确写法。

**P3-19 其它**
- `infrastructure/bailian/client.py:27` 的 `from app.core.config import BACKEND_ROOT` 位于文件中部，违反 import 顺序惯例。
- `agent/base.py:250` `_agents` 缓存无上限（与 P1-7 同源）。
- `api/routes/images.py:56` `_rate_buckets` 为单进程 dict，仅 >1000 条时清理，且多 worker 不共享。
- `backend/src/data/writes` 存在 5 行孤儿（`thread_id` 不在 `chat_sessions`），属历史残留。

---

## 二、优先级排序

| 级别 | 编号 | 问题 | 维度 | 修复成本 |
|---|---|---|---|---|
| **P0** | P0-1 | `prepare_request` 未 await（根因） | 正确性 / 安全 | 极低（1 行） |
| **P0** | P0-2 | 跨用户会话泄漏（已验证） | 安全 | 中 |
| **P0** | P0-3 | 空 thread_id 共享 checkpoint | 安全 | 极低 |
| **P1** | P1-4 | CORS 通配符 + 凭证 | 安全 | 极低 |
| **P1** | P1-5 | 登录无限流 | 安全 | 中 |
| **P1** | P1-6 | 图片上传零鉴权 + 公开读 | 安全 | 中 |
| **P1** | P1-7 | 模型名无白名单 + 无界缓存 | 安全 / 性能 | 低 |
| **P1** | P1-8 | 聊天流无限流 | 成本 / 可用性 | 中 |
| **P2** | P2-9 | 超时分支死代码 | 正确性 | 极低 |
| **P2** | P2-10 | 考据模式缺收尾兜底 | 正确性 | 低 |
| **P2** | P2-11 | 配置非法值致启动崩溃 | 可用性 | 低 |
| **P2** | P2-12 | 异步路由同步阻塞 | 性能 | 低 |
| **P2** | P2-13 | `content_to_text` 双实现 | 可维护性 | 低 |
| **P3** | P3-14 | 无 lint / 类型检查 / CI | 工程化 | 中 |
| **P3** | P3-15 | 依赖管理粗糙 | 依赖管理 | 低 |
| **P3** | P3-16 | 覆盖盲区（33/64 模块） | 测试 | 中 |
| **P3** | P3-17 | 文档脱节 + 死代码路由 | 文档 | 低 |
| **P3** | P3-18~19 | HTTP 连接未复用等 | 性能 / 规范 | 低 |

---

## 三、影响评估

**若不修复 P0-1 + P0-2（现状即公网可利用）**

- **数据越权**：任意用户可通过猜测/获取他人 `thread_id`（UUID4 不可猜，但 `thread_id` 会经 URL、前端 localStorage、日志、Referer 泄露）写入他人会话 → **污染他人对话上下文**，令模型基于注入内容作答；`backfill` 更会把孤儿会话**主动分配**给请求者，构成**主动读取**而非仅写入。
- **功能性崩塌**：用户消息不进 `session_messages` → **会话搜索恒为空**；会话列表依赖 `backfill` 事后补建 → 新会话**标题/预览延迟**且归属随机（本次审查中实测新 thread 的 `chat_sessions` 在发消息后为 0，需另行触发 `backfill` 才出现）。这解释了为何 116 个单测全绿却无人察觉 —— 功能退化不在断言覆盖范围内。
- **合规风险**：属典型的越权访问（IDOR），若接入公网需按安全事件处理。

**P1 组的影响面**

- P1-4 使 HttpOnly Cookie 体系形同虚设：攻击者站点可直接 `fetch('/api/v1/auth/me', {credentials:'include'})` 读取登录用户信息。
- P1-6 使 OSS 桶成为公开匿名图床（带宽与存储成本由账号承担）。
- P1-7/P1-8 直接对应**成本失控**：单次流式请求最高 10 次外呼，无任何用户级节流。

**P2 组**

- P2-9/P2-10 集中在考据模式：超时提示误导 + 中断时答案丢失，用户感知为「答非所问/答一半」。
- P2-11 属**部署脆弱性**：运维手滑写错一个环境变量即导致容器 CrashLoop，且 `.env.example` 中该值有注释引导（`AGENT_MODEL_RESULT_LIMIT=5`），改错不易察觉。
- P2-12 在当前 15 个 thread 的规模下影响有限（毫秒级），但会随会话数线性放大。

**P3 组**

- P3-14 + P3-16 共同解释了 P0-1 逃逸的机制原因：**没有 lint（无法捕获 `async` 未 await）、没有 CI、没有路由层测试**。
- P3-17 使后续维护者按 `AGENTS.md` 的过期描述做决策，会重复实现已存在的能力。

---

## 四、改进建议与预期收益

### P0-1 修复根因（1 行，最高 ROI）

```python
# backend/src/app/api/routes/chat.py:27
-    orchestrator.prepare_request(request, user_id, mode)
+    await orchestrator.prepare_request(request, user_id, mode)
```

配套：`prepare_request` 内是纯同步 sqlite 操作，在 async 路由中会阻塞事件循环 —— 建议同时改为同步函数（去掉 `async`）并在路由内 `await asyncio.to_thread(...)`，或保留 async 但内部 `to_thread`。

**预期收益**：一次性恢复用户消息落库、会话搜索、归属校验（404）、空消息 422、regenerate 清理共 5 项能力；并直接堵上 P0-2 的写入口。

### P0-2 修复跨用户泄漏

1. **让 checkpoint 具备用户维度**：`agent/base.py:642` 的 `get`/`delete_thread` 与 `build_config`（`:318`）改为按 `f"{user_id}::{thread_id}"` 复合键存取，或在 `configurable` 中带 `user_id` 并在 checkpointer 层过滤。
2. **`backfill` 不得跨用户认领**：`session_store.py:671` 应只处理**当前用户自己的**孤儿 thread（`chat_sessions` 中该 user_id 的历史），而非全库扫描 checkpoints 后无条件归属。推荐：把「checkpoint → 会话元数据」的映射显式存入 `chat_sessions`（写入时即记录），`backfill` 仅做**同用户内**补齐。
3. **加固 `get_messages` 归属**：`api/routes/chat.py:126` 在读 checkpoint 前校验 `thread_id` 归属当前 user。

**预期收益**：消除 IDOR；`backfill` 的每请求全库扫描也随之消除（附带解决 P2-12 的一部分开销）。

### P0-3 约束 thread_id

```python
# backend/src/app/core/schemas.py
class ChatRequest(BaseModel):
    message: str = ""
    thread_id: str = Field(min_length=1, max_length=128)
```

**预期收益**：杜绝空串共享 checkpoint；顺带挡掉超长 thread_id（当前实测接受 10000 字符）。

### P1-4 CORS 收紧

`core/identity.py:45` — 显式禁止 `*` 与 `allow_credentials=True` 并存：`get_cors_origins()` 解析后若含 `*`，则强制 `allow_credentials=False` 并记 warning；生产环境应在启动时校验白名单非空。

**预期收益**：关闭跨站凭据读取通道；这是典型的渗透测试首查项。

### P1-5 / P1-8 统一限流

引入进程级（或 Redis 级）令牌桶中间件，覆盖 `/auth/login`、`/auth/register`、`/chat/stream*`：
- 登录：按用户名 + IP 双维度限流，连续失败 N 次后指数退避；
- 聊天流：按 user_id 限制并发与 QPS。

**预期收益**：压制爆破与额度盗刷；结合 `MAX_TOOL_CALLS_PER_TURN=4` / `MAX_MODEL_CALLS_PER_TURN=6`（已有）形成第二道闸门。

### P1-6 图片上传加固

- 路由加 `Depends(get_user_id)`；
- 桶策略由 `public-read` 改为**私有读 + 限时预签名 URL**（前端已有 URL 消费链路，改造成本可控）；
- 限流改为跨进程共享存储。

**预期收益**：关闭匿名公开图床；成本与滥用风险归零。

### P1-7 模型白名单

在 `ChatRequest` 或 `orchestrator.prepare_request` 中校验 `model` ∈ `PREFERRED_MODELS ∪ MODELS_EXCLUDE 的补集`，非法值返回 422；`base.py:250` 的 `_agents` 缓存加上 LRU 上限（如 8）。

**预期收益**：杜绝无界内存增长与未授权模型调用。

### P2-9 / P2-10 考据模式修正

- 超时捕获改为 `except (httpx.TimeoutException, openai.APITimeoutError, TimeoutError)`，或统一在各模式包一层 `to_timeout` 适配；
- 抽 `BaseMode._settle_pending(state)` 方法，将 `base.py:604-612` 的收尾逻辑提取出来，由 `GenshinMode.stream` 复用（而非复制）。

**预期收益**：消除两处模式行为漂移；新增模式时不易再漏抄兜底逻辑。

### P2-11 配置健壮化

把 `config.py:109` 与 `genshin/config.py:62-66` 全部改为复用 `_env_nonneg_int` / 新增 `_env_int`；同时修正 `_env_nonneg_int` 的 `return default` → `continue` 语义。

**预期收益**：消除因单个环境变量笔误导致的服务不可启动；错误值退回默认而非崩溃。

### P2-12 消除事件循环阻塞

`api/routes/chat.py` 内所有 `session_store.*` 与 `checkpointer.*` 同步调用改为 `await asyncio.to_thread(...)`（`agent/base.py:615` 的 `record_answer` 已是正确写法，可作范式）。

**预期收益**：并发流式请求下 P99 延迟显著下降。

### P2-13 消除重复实现

删除 `core/session_store.py:57` 的 `content_to_text`，改为 `from app.core.text import content_to_text`（需评估 `session_store` 内 `join_sep` 默认值差异 —— 原实现用空格拼接，与 `core/text.py` 默认 `join_sep=" "` 一致，可直接替换）。

**预期收益**：消除语义分叉风险；符合项目「共享底座单一事实源」的既定约定。

### P3-14 / P3-16 建立质量闸门

- `backend/pyproject.toml` 增加 `[tool.ruff]`（含 `E/F/I/B/UP` 规则集）与 `[dependency-groups] dev = ["pytest", "pytest-cov", "ruff", "mypy"]`；
- 加 `.github/workflows/backend.yml`：`uv sync` → `ruff check` → `mypy` → `pytest --cov=app --cov-fail-under=70`；
- 补齐 P3-16 列出的 33 个模块，**优先 `api/routes/chat.py` 与 `services/orchestrator.py`**（P0-1 所在处）。

**预期收益**：P0-1 这类「async 未 await」缺陷可被 ruff（如 `RUF029`）或类型检查直接拦截；覆盖率纳入 CI 后盲区不再扩大。

### P3-15 依赖治理

拆分 `dependency-groups`：`notebook`/`ipykernel` 移入 dev；移除零引用的 `fastmcp`、`langchain-mcp-adapters`；核心库补 `>=,<` 版本区间。

**预期收益**：缩短安装时间（`mineru` + `fastmcp` 均为重包）、减少无谓 CVE 告警面。

### P3-17 文档同步

- 更新 `AGENTS.md:146-149`「已知限制」四条过期描述；
- 删除或修正 `main.py:75-85` 死代码 catch-all（若要保留 JSON 404 语义，需将其注册在 `app.mount("/")` **之前**，或改用 `Mount` 的 `routes` 参数）；
- 修正 `AGENTS.md` 中 `DELETE /chat/messages` 的表述为 `DELETE /chat/sessions/{thread_id}`。

**预期收益**：消除误导下一代维护者与部署者的信息。

### P3-18 HTTP 连接复用

`bailian/client.py` 与 `rerank.py` 改用模块级 `httpx.Client`（带连接池，`timeout` 显式传入）；`client.py` 的 import 归位到文件头。

**预期收益**：百炼额度查询（当前 4~5s）显著加速，减少 TLS 握手开销。

---

### 建议落地顺序

**第一步（当天，1 行改动 + 1 行校验）**
1. P0-1 补 `await` → 立即恢复 5 项功能并堵住写入口；
2. P0-3 给 `thread_id` 加 `min_length`；
3. P1-4 CORS 禁 `*` + 凭证。

**第二步（本周）**
4. P0-2 的 checkpoint 用户维度 + `backfill` 同用户化 + 读路径归属校验；
5. P2-9 / P2-10 / P2-11 三处低成本正确性修复；
6. 补 `api/routes/chat.py` 与 `services/orchestrator.py` 的测试（含「非 await 会失败」的回归断言）。

**第三步（迭代内）**
7. P1-5~P1-8 限流与鉴权、P3-14 CI 闸门、P3-16 覆盖率提升、P3-17 文档同步。

---

**说明**：本次审查全程只读，未修改任何源文件；所有探针数据（`probe-thread-aaa`、`crossuser-victim-thread`、`probe-flow-xyz`、`test-thread-xyz` 等）已从 `sessions.db` 的 `checkpoints`/`writes`/`session_messages`/`chat_sessions` 清理，库已恢复至审查前的 556/1043/97/14 行，`git status` 干净。修复方案尚未实施 —— 需要我按上述顺序动手改代码时，请告知从哪一步开始。