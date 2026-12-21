# 后端项目结构优化方案（FastAPI 分层 + Agent 能力层规范）

> 状态：**方案阶段（v2），本轮不改代码、不提交**。
> v2 修订：v1 只把 `capabilities/` + `modes/` 平移进 `app/agent/`，属于"搬目录"，**没有真正做 tools/prompts/state 分文件，也没有为工具/中间件增长和扩展 agent 留出装配结构**。v2 补上"抽象契约 / 注册表 / 默认实现"三层分离 + 每能力一文件 + 扩展剧本。
> 参考出处：
> - FastAPI 官方 Bigger Applications —— <https://fastapi.tiangolo.com/tutorial/bigger-applications/>（`app/` 包 + `routers/` 子包 + `dependencies.py` + `internal/`）
> - FastAPI 官方全栈模板 —— <https://github.com/fastapi/full-stack-fastapi-template/tree/master/backend/app>（`api/routes`、`core`、`models`、`schemas`、`services` 分层）
> - LangGraph 官方 —— <https://docs.langchain.com/oss/python/langgraph/overview>（明确"不规定提示词或 agent 架构"，故 agent 侧按社区通用模式 `agent/` + tools/prompts/state 拆分，不照搬某一框架）
> - Python src-layout —— <https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/>（可安装包独占 `src/`，运行数据与素材不进包）
>
> 与前端方案的关系：前端按「按真实职责归类 + 按域就近」重排；后端按同一原则——**HTTP 接口层 / 应用底座 / 应用服务 / Agent 能力层 / 领域资产 / 外部适配**六层分明，并把 `idoc/Agent能力分层设计.md` 的"基础能力=可替换抽象扩展点"从**文件内注释分区**升级为**目录级物理分离**（这是本次可扩展性的核心）。
>
> 实施分支：`dev-back`；文档落 `idoc/`（按 AGENTS.md 属根目录文档，提交时随 master 同步）。

## 1. 结论摘要

- **后端当然有规范**：FastAPI 官方给了 `app/` 包 + `routers/` + `dependencies.py` 的骨架；官方模板给了 `api / core / schemas / services` 的分层；Agent 侧 LangGraph 官方不强制目录，但社区共识是"agent 编排与 HTTP 解耦、tools/prompts/state 分文件"。本方案把这两套规范叠加到本项目已有的能力分层设计上。
- **v1 没回答的三个问题，v2 的答案**：
  1. *tools/prompts/state 分文件做了吗？* —— v2 做到：`tools/`、`prompts/`、`state.py` 各自独立，每个工具/中间件一个文件。
  2. *工具/中间件越来越多怎么办？* —— 每个能力"抽象契约 + 装配注册表 + 默认实现"三层分离；新增 = 加一个文件 + 装配清单加一行，**不改基类、不改合并逻辑**。
  3. *以后扩展 agent 怎么办？* —— 模式保持纯声明式 `replace(BASE_MODE_CONFIG, ...)`；给出新增工具 / 中间件 / 模式 / 换网关四条剧本（§8），模式内部换能力不动共享代码。
- **必须继承的既有隔离成果**（`idoc/Agent能力分层设计.md` 演进记录）：工具结果 artifact 自描述、基类零工具名分支；提示词外置 + 兜底；预算集中 `config` 且非法 env 回退默认；供应商参数映射单点 `map_request_params`；context 形状读取单一事实源 `context_value/context_field`；思考批次/引用编号通用化。v2 不但不推翻，还用目录结构把这些边界**固化**下来。
- **现状最突出的结构问题**（不是代码细节）：
  1. 入口 `server.py` 平铺在 `src/` 根，不在 `app/` 包里；启动命令 `uvicorn server:app` 不符合官方 `app.main:app`。
  2. **路由散落 6 处**：`server.py`（模型列表内联）、`shared/chat_routes.py`、`shared/orchestrator.py`（`build_chat_router`）、`shared/auth.py`（`create_auth_router`）、`shared/identity.py`（`router`）、`domains/chef/images.py`、`domains/genshin/rag_status.py`。官方要求所有 `APIRouter` 集中在 `api/routes/`。
  3. **`shared/` 是杂物抽屉**：配置、日志、DB、会话存储、缓存、文本、schema、server 工厂、路由、编排、模型服务、账号、身份、能力扩展点全塞在一个包里。
  4. **能力层抽象与实现混在一个文件**：`tools.py` = `merge_tools` + `web_search`；`middleware.py` = `merge_middleware` + 4 个中间件；`models.py` = 工厂 + 供应商适配；`state` 散落（`StreamState` 在 `base.py`、`ChatContext` 在 `genshin.py`）。**这是 v2 要根治的点**。
  5. **Pydantic 模型不集中**：`shared/schemas.py` 有 3 个，但 `auth.py` 内联 3 个，`genshin.py` 内联 `ChatContext`。
  6. **运行时数据与包源码混放**：`src/data/`、`src/shared/db/accounts.db` 在源码树内；`shared/db.py`（模块）与 `shared/db/`（目录）**同名共存**；README 写 `src/data/accounts.db`，`auth.py:84` 却指向 `src/shared/db/accounts.db`。
  7. **非代码文件污染源码树**：`src/assets/`、`src/tutorial/`、`backend/test.py`、`src/agent0.egg-info/`。

## 2. 规范依据（逐条对照）

| 规范点 | 出处 | 本后端现状 | 结论 |
| --- | --- | --- | --- |
| 应用代码放 `app/` 包，入口 `app/main.py`，`app.include_router()` 汇总 | FastAPI 官方 Bigger Applications | `src/server.py` 平铺在 `src/` 根 | 迁移到 `app/main.py` |
| 路由按业务拆到 `routers/`（或模板的 `api/routes/`）子包，每个模块一个 `APIRouter` | 同上 + 官方模板 | 无 `api/` 层，路由散在 6 个文件 | 新建 `app/api/routes/` 集中 |
| 公共依赖集中 `dependencies.py` | FastAPI 官方 | `get_user_id` 埋在 `shared/identity.py` | 抽出 `app/api/deps.py` |
| `core/` 放配置/安全等应用级底座；`schemas.py` 集中 Pydantic 模型 | 官方全栈模板 | `shared/` 混装；schema 散在 3 处 | 拆 `core/`，schema 汇总 |
| 业务服务与路由解耦（`services/`） | 官方全栈模板 | 编排/模型服务/账号存储混在 `shared/` | 拆 `services/` |
| Agent 编排与 HTTP 解耦，tools/prompts/state 分文件 | LangGraph 官方"不规定架构" + 社区 `src/agent/` 模式 | 编排在 `modes/base.py` 但混着 state；工具/中间件抽象与实现同文件 | `app/agent/` 内按契约/注册表/实现三层拆开（§4.4） |
| 能力可注册、可替换，新增不改核心 | 社区 registry + Protocol 惯例 | 已有 `merge_tools`/`merge_middleware` 去重，但装配分散 | 装配清单显式化，每能力一文件（§5） |
| 可安装包独占 `src/`，运行数据/素材不进包 | Python src-layout | `src/` 内含 `data/`、`assets/`、`tutorial/`、`*.egg-info/` | 素材与教程移出，数据按约束保留（§9） |

## 3. 现状目录树（带问题标注）

```text
backend/
├── src/
│   ├── server.py                    【问题1】入口平铺在 src 根；内联 models 路由（问题2）
│   ├── shared/                      【问题3】杂物抽屉：底座+服务+路由+能力混装
│   │   ├── config.py                （含路径基准 parents[2]）
│   │   ├── common_logger.py
│   │   ├── db.py                    【问题6】与 shared/db/ 目录同名
│   │   ├── session_store.py / cache.py / text.py
│   │   ├── schemas.py               【问题5】只装了 3 个模型，另 3 处内联
│   │   ├── server.py                （create_base_app / mount_frontend）
│   │   ├── chat_routes.py           【问题2】会话 CRUD 路由
│   │   ├── orchestrator.py          【问题2】build_chat_router 路由 + 编排
│   │   ├── models_service.py
│   │   ├── auth.py                  【问题2/5】路由 + AccountStore + 内联 schema
│   │   ├── identity.py              【问题2】router + 中间件 + get_user_id
│   │   ├── db/
│   │   │   └── accounts.db          【问题6】运行时库进包；同名；README 写的是 data/
│   │   └── capabilities/            【问题4】抽象与实现同文件，state 散落
│   │       ├── prompts.py / tools.py / middleware.py / models.py
│   │       ├── context.py           （ContextMiddleware + trim，407 行单体）
│   │       └── citations.py
│   ├── modes/                       【问题4】base.py 里混 StreamState + 编排 + 工具摘要 helper
│   │   ├── base.py / registry.py
│   │   ├── general.py / chef.py
│   │   └── genshin.py               【问题4】内联 retrieve_lore 工具 + ChatContext
│   ├── domains/                     （chef/images.py、genshin/{config,rag,rag_status}）
│   │   ├── chef/images.py           【问题2】router 混在领域里
│   │   └── genshin/rag_status.py    【问题2】router 混在领域里
│   ├── bailian/                     【问题7】厂商 SDK 适配裸放顶层
│   ├── prompts/                     （base/general/chef/genshin.md）——资源，保留
│   ├── assets/                      【问题7】素材（demo.jpg + material/*.md）进源码树
│   ├── tutorial/                    【问题7】课程 notebook + 07-fastapi.py 进源码树
│   ├── data/                        【约束】运行时数据，ASCII 路径（FAISS/Milvus 要求），保留
│   └── agent0.egg-info/             【问题7】构建产物
├── scripts/                         （migrate_unify.py / refresh_bailian_token.py）
├── tests/                           【问题8】import 写死 shared.* / modes.*，迁移需同步
├── test.py                          【问题7】伪装成测试的 demo 脚本（天气查询）
├── pyproject.toml                   【问题8】include = ["bailian*","domains*","modes*","shared*"]
└── README.md                        【问题6】accounts.db 路径与实际不符
```

## 4. 逐目录/文件判定（按真实职责，不靠名字）

### 4.1 路由类 → 全部上提 `app/api/routes/`

| 现状位置 | 实际职责 | 目标 |
| --- | --- | --- |
| `server.py` 内联 `_models_router` | `GET /models` | `app/api/routes/models.py` |
| `shared/orchestrator.py::build_chat_router` | `POST /chat/stream`、`/stream/events` | `app/api/routes/chat.py` |
| `shared/chat_routes.py::build_session_router` | 会话 list/rename/delete/messages | `app/api/routes/chat.py`（同域合并） |
| `shared/auth.py::create_auth_router` | register/login/logout/me/password | `app/api/routes/auth.py`（`AccountStore` 留 services） |
| `shared/identity.py::router` | `GET /identity` | `app/api/routes/identity.py`（中间件另归 core） |
| `domains/chef/images.py` 的 router | 图片上传 | `app/api/routes/images.py`（上传逻辑留 domains） |
| `domains/genshin/rag_status.py` 的 router | `GET /rag/status` | `app/api/routes/rag.py`（状态查询逻辑留 domains） |

- 公共依赖 `get_user_id` / 身份注入 → `app/api/deps.py`；`_require_account` 等辅助随路由走。
- 按 FastAPI 官方"import 模块本身、不直接 import `router` 变量"的约定：各路由模块暴露 `router = APIRouter(...)`，`app/main.py` 用 `from app.api.routes import chat, auth, ...` + `app.include_router(chat.router, ...)`。

### 4.2 底座类 → `app/core/`

| 现状 | 目标 | 说明 |
| --- | --- | --- |
| `shared/config.py` | `app/core/config.py` | 路径基准 `parents[2]` → `parents[3]`，见 §9 |
| `shared/common_logger.py` | `app/core/logging.py` | 统一 logger |
| `shared/db.py` | `app/core/db.py` | `create_runtime` + checkpointer |
| `shared/session_store.py` | `app/core/session_store.py` | 会话存储 |
| `shared/cache.py` | `app/core/cache.py` | TTL+LRU |
| `shared/text.py` | `app/core/text.py` | 文本工具（`content_to_text` 唯一事实源） |
| `shared/schemas.py` + 内联 schema | `app/core/schemas.py` | 汇总全部 Pydantic 模型 |
| `shared/identity.py` 的 `IdentityMiddleware` + CORS | `app/core/identity.py` | 中间件属底座，路由已上提 |

### 4.3 服务类 → `app/services/`

| 现状 | 目标 | 说明 |
| --- | --- | --- |
| `shared/orchestrator.py` 的 runtime/缓存/编排 | `app/services/orchestrator.py` | 路由已上提，只留编排 |
| `shared/models_service.py` | `app/services/models.py` | 模型列表 + 缓存 |
| `shared/auth.py` 的 `AccountStore` 及密码/token | `app/services/auth.py` | 账号存储服务，路由已上提 |
| `shared/server.py` | 并入 `app/main.py` | 工厂函数成为应用工厂内部函数 |

### 4.4 Agent 能力层 → `app/agent/`（v2 核心：契约 / 注册表 / 实现三层分离）

现状问题：`tools.py` 同文件放 `merge_tools`（抽象）+ `web_search`（实现）；`middleware.py` 同文件放 `merge_middleware`（抽象）+ 4 个中间件（实现）；`StreamState` 在 `base.py`、`ChatContext` 在 `genshin.py`。工具/中间件一多，这些文件必然膨胀成新的杂物抽屉。v2 按"**抽象契约 / 装配注册表 / 默认实现**"三层拆开：

```text
app/agent/
├── __init__.py
├── contracts.py            # 【新·抽象契约】Protocol/类型别名，零实现零配置读取
│                           #   ToolLike / MiddlewareFactory / ModelFactory / ContextValue
├── state.py                # 【新·state 分文件】所有运行时状态集中
│                           #   StreamState（流式翻译状态）、ChatContext（模式上下文）
├── base.py                 # BaseMode 编排模板：只做编排，import state/contracts，不 import 具体工具
├── registry.py             # 模式注册表（单一事实源，未知 key 回退 general）
├── citations.py            # 引用编号分配（工具正文与前端共用）
├── prompts/                # 提示词：loader + 兜底 + *.md 内容，按 mode key 加载
│   ├── __init__.py         #   build_system_prompt / base_prompt / domain_prompt / reload
│   └── base.md / general.md / chef.md / genshin.md
├── tools/                  # 工具：每工具一文件
│   ├── __init__.py         #   装配清单 BUILTIN_TOOLS（唯一知道有哪些内置工具处）+ 导出
│   ├── registry.py         #   merge_tools：按 name 去重，纯函数，不 import 任何具体工具
│   └── web_search.py       #   默认工具实现（从 capabilities/tools.py 拆出）
├── middleware/             # 中间件：每中间件一文件
│   ├── __init__.py         #   装配清单 base_middleware() + 导出
│   ├── registry.py         #   merge_middleware：按 name 去重，纯函数
│   ├── extra_body.py       #   ExtraBodyMiddleware（请求级参数注入）
│   ├── limits.py           #   工具/模型调用上限装配
│   └── context.py          #   ContextMiddleware + trim_messages_for_model
├── models/                 # 模型：工厂与供应商适配分离
│   ├── __init__.py         #   导出工厂 + map_request_params
│   ├── factories.py        #   ReasoningChatModel + reasoning/simple factory
│   └── params.py           #   map_request_params（供应商适配单点，换网关只改这里）
└── modes/                  # 模式：纯声明式差异，不含工具/状态定义
    ├── __init__.py
    ├── general.py
    ├── chef.py
    └── genshin.py          #   仅 replace(...) 声明；retrieve_lore 工具在 domains/genshin
```

三层职责边界（**这是可扩展性的落点**）：

| 层 | 文件 | 职责 | 依赖 |
| --- | --- | --- | --- |
| 抽象契约 | `contracts.py` | 定义"工具/中间件/模型工厂/上下文"长什么样（Protocol/类型别名） | 只依赖标准库，零实现 |
| 装配注册表 | `tools/registry.py`、`middleware/registry.py`、各 `__init__.py` 的 `BUILTIN_*` | 合并去重 + 声明"当前有哪些默认能力" | 合并函数不 import 具体能力；装配清单才 import |
| 默认实现 | `tools/web_search.py`、`middleware/*.py`、`models/factories.py` | 具体能力实现 | 依赖契约 + `core/config` + `core/text` |

- `state.py` 把 `StreamState` 从 `base.py`、`ChatContext` 从 `genshin.py` 提出来集中——`get_messages`（历史回放）与 `translate_chunk`（流式）共用同一结构，避免两处 state 漂移。
- `base.py` 只保留编排模板与通用 helper；工具摘要 `_summarize_tool_result` 等依赖 artifact 自描述，不含任何工具名分支（继承既有隔离成果）。
- 领域工具（如 `retrieve_lore`）放 `app/domains/genshin/rag/tool.py`，由 `genshin` 模式的 `tools=(...)` 引用——**基建（`agent/tools/`）只放通用工具，业务工具归领域**，这正是"基建与业务隔离"的目录级固化。

### 4.5 领域与外部适配

| 现状 | 目标 | 说明 |
| --- | --- | --- |
| `domains/chef/images.py` | `app/domains/chef/images.py` | 删 router，只留上传逻辑 |
| `domains/genshin/{config,rag}/` | `app/domains/genshin/` | RAG/retriever/embeddings 迁入；`retrieve_lore` 独立成 `rag/tool.py` |
| `bailian/` | `app/infrastructure/bailian/` | 厂商 SDK 适配属外部系统适配层 |

### 4.6 资源与非代码 → 移出包

| 现状 | 目标 | 说明 |
| --- | --- | --- |
| `src/prompts/` | `app/agent/prompts/`（随包） | 提示词是运行期依赖，与 loader 同目录 |
| `src/assets/` | `backend/assets/` | 演示/素材，非源码，移出 `src/` |
| `src/tutorial/` | `backend/tutorials/` | 课程 notebook，移出 `src/` |
| `src/agent0.egg-info/` | 删除（gitignore，构建产物） | `uv sync` 会重建 |
| `backend/test.py` | 删除 | demo 脚本，非测试；内容已在 `tutorials/` |
| `src/shared/db/accounts.db` | `src/data/accounts.db` | 消除 `db.py`/`db/` 冲突，对齐 README；见 §9 |

## 5. 可扩展性设计（回答"越来越多怎么办"）

### 5.1 新增工具：加文件 + 装配一行，基类零改动

1. 新文件 `app/agent/tools/<name>.py`（通用）或 `app/domains/<x>/<name>.py`（业务专属）。
2. 实现返回 `(content, artifact)`，artifact **自描述** `status/summary/total/shown/sources`（沿用既有约定）——基类 `BaseMode` 只做通用透传，不认工具名。
3. 全局默认 → `agent/tools/__init__.py` 的 `BUILTIN_TOOLS` 列表加一行；某模式专属 → 该模式 `ModeConfig.tools` 加一行。
4. `merge_tools` 按 name 去重（后者覆盖前者），重复注册不报错。

→ 工具从 2 个涨到 20 个，只是多 18 个文件 + 清单行，`tools.py` 不会膨胀。

### 5.2 新增中间件：加文件 + 装配一行，合并逻辑零改动

1. 新文件 `app/agent/middleware/<name>.py`，实现 `AgentMiddleware` 子类或返回列表的工厂。
2. 全局基础（所有模式无条件）→ `base_middleware()` 装配清单加一行；模式专属 → 模式 `extra_middleware` 加一行。
3. `merge_middleware` 按 name 去重保序（基础在前、专用在后，同名后者覆盖）——规避 `create_agent` 同名中间件 `AssertionError`。

→ 顺序 onion 语义由装配清单单点控制，不会散落到各模式。

### 5.3 抽象契约防"各写各的"

`contracts.py` 用 `typing.Protocol` 固化能力签名（如 `ToolLike` 要有 `name`/`ainvoke`，`MiddlewareFactory` 返回中间件列表）。新增能力实现时 IDE/类型检查即可发现签名不符，避免运行时才炸。为避免过度工程，`contracts.py` 只放类型声明，无运行时逻辑；若团队认为 3 个模式用不上 Protocol，可降级为类型别名（见 §12 待确认）。

### 5.4 装配显式化，不用隐式自动发现

选择**显式清单**（`BUILTIN_TOOLS` / `base_middleware()`）而非装饰器自动注册。理由：装饰器自动注册依赖 import 顺序、全局状态隐藏、难以 grep "到底装了哪些"，鲁棒性差；显式清单确定、可审查、可测试，且与现有 `BASE_MODE_CONFIG + replace()` 的声明式风格一致。

## 6. 鲁棒性不变量（必须保留，迁移后逐条验证）

这些是既有隔离优化的成果，v2 用目录边界固化，任何实施步骤不得破坏：

1. **工具结果 artifact 自描述**：`BaseMode` 零工具名分支（现在已做到，保持）。
2. **注册表去重**：`merge_tools` / `merge_middleware` 按 name 去重保序（保持，加测试）。
3. **未知 agent 回退**：`registry.get_spec` 未知 key 回退 `general`，防恶意字段 500（保持，加测试）。
4. **提示词缺失兜底**：`.md` 缺失回退内置文本，服务不崩（保持）。
5. **预算集中 + 非法 env 回退**：`core/config.py` 的 `_env_nonneg_int` 健壮解析，非法值回默认（保持；领域 config 的裸 `int(os.getenv(...))` 是隐患，纳入 §9 统一）。
6. **供应商适配单点**：`map_request_params` 只在 `agent/models/params.py`，换网关不改编排/中间件/前端（保持并强化）。
7. **context 形状单一事实源**：`context_value`/`context_field` 唯一读取口径（保持）。
8. **import 无副作用**：现状 `config.py` 在 import 时 `DATA_DIR.mkdir()`、领域 config 设全局 `TMP/TEMP`；迁移时保持行为，但 P1 阶段应把资源初始化收拢到 FastAPI `lifespan`（见 §11 风险）。
9. **state 单一结构**：`StreamState`/`ChatContext` 集中在 `state.py`，流式与历史回放共用，防漂移。

## 7. 依赖方向（分层不反向）

```text
app/main.py ──▶ app/api/routes/* ──▶ app/api/deps.py ──▶ app/core/（identity/config/schemas）
                       │                  │
                       ├──▶ app/services/* ──▶ app/core/*、app/agent/*、app/domains/*
                       │                          │
                       └──▶ app/agent/* ──▶ app/core/*、app/domains/*（仅领域工具）
                                  │
        agent/base.py ──▶ agent/contracts.py、agent/state.py（编排只依赖契约与状态）
        agent/tools/registry.py、middleware/registry.py（纯函数，不 import 具体实现）
        agent/tools/__init__.py、middleware/__init__.py（装配清单，import 具体实现）
        agent/models/params.py（供应商适配单点）
                                  │
                  app/domains/* ──▶ app/infrastructure/bailian、app/core/text
```

铁律：
1. **http 层（api）只向下依赖 services/core，不反向**；`core` 不依赖 `api`/`services`/`agent`。
2. **领域不依赖路由**：`domains/*` 不 import `app.api.*`。
3. **Agent 编排不绑 HTTP、不绑具体工具**：`base.py` 只认契约与 state；领域工具通过模式 config 注入。
4. **注册/合并逻辑不 import 具体实现**（纯函数）；只有装配清单知道具体有哪些能力。
5. **外部适配隔离**：只有 `infrastructure/bailian` 与 `services/models.py` 碰厂商 SDK。
6. `main.py` 是唯一汇总点：所有 `include_router` 在此，子模块不自行挂到 app。

## 8. 扩展剧本（回答"以后要扩展 agent"）

### 剧本 A：新增一个工具
见 §5.1。4 步：加文件 → artifact 自描述 → 装配清单/模式 config 加一行 → 跑工具相关单测。**基类零改动**。

### 剧本 B：新增一个中间件
见 §5.2。3 步：加文件 → 基础/专属装配加一行 → 跑上下文/预算单测。**合并逻辑零改动**。

### 剧本 C：新增一个模式（第 4 个 agent）
1. `app/agent/modes/<new>.py`：`replace(BASE_MODE_CONFIG, key=..., title=..., tools=(...), model_factory=...)`。
2. `app/agent/registry.py`：`register(NEW_CONFIG)`（如需专属编排再传 `NewMode(BaseMode)` 子类）。
3. `app/agent/prompts/<key>.md`：领域提示词段（可选，无则只用 base）。
4. 领域资产放 `app/domains/<x>/`；专属工具放该领域，模式 `tools` 引用。
5. 前端 `config/agents.ts`：`AGENTS` + `AGENT_ORDER` 加 key。
6. `idoc/Agent能力分层设计.md` 第 3/4/6 节登记。
7. **不改编排层、不改 DB、不改启动脚本**——这是能力分层设计的原始承诺，v2 继续保持。

### 剧本 D：换模型网关 / 供应商
只改 `app/agent/models/params.py::map_request_params`；编排、中间件、前端不动（既有成果，v2 固化）。

### 剧本 E：改提示词
只改 `app/agent/prompts/<key>.md`；无 `.md` 时用 base 或兜底，不需重启逻辑改动。

## 9. 关键改动与路径/import 影响（迁移必读）

| 项 | 现状 | 迁移后 | 风险 |
| --- | --- | --- | --- |
| 入口 | `uvicorn server:app` | `uvicorn app.main:app` | 改启动命令；三份文档的启动命令同步 |
| 路径基准 | `shared/config.py` `parents[2]` | `app/core/config.py` `parents[3]` | 必须同步改，否则 `.env`/`data`/静态目录全错；加启动自检 |
| 提示词路径 | `prompts.py` `SRC_ROOT/"prompts"` | `agent/prompts` 同目录 | 保持 `build_system_prompt` 接口不变，`test_prompts.py` 验证 |
| 账号库 | `src/shared/db/accounts.db` | `src/data/accounts.db`（`ACCOUNT_DB_PATH` 可覆盖） | 已有数据需随库迁移，勿丢弃 |
| import 全量改写 | `from shared.x`、`from modes.x`、`from domains.x`、`from bailian` | `from app.core.x`、`from app.agent.x`、`from app.domains.x`、`from app.infrastructure.bailian` | 逐文件对照，不用全局 sed；字符串引用（如 `modes.registry`）一并查 |
| pyproject | `include = ["bailian*","domains*","modes*","shared*"]` | `include = ["app*"]` | 不改会打包装不进 `app` |
| tests | `from shared.session_store import ...` | `from app.core.session_store import ...` | 先改测试 import 再改源码，单测是回归网 |
| scripts | `migrate_unify.py` `sys.path.insert(0, SRC_ROOT)` | 路径仍指 `src/`；import 同步 | 一次性脚本，低风险 |
| 静态目录兜底 | `STATIC_CANDIDATES` 含 `SRC_ROOT/"app"/"static"` | 新 `app/` 包与旧兜底同名但用途不同 | 确认无实际 `app/static` 后删该兜底项 |
| 领域 config 裸解析 | `int(os.getenv("GENSHIN_*"))` 非法值崩溃 | 统一走 `core/config` 的健壮解析（通用键 `AGENT_*`，保留 `GENSHIN_*` 兼容） | 提升鲁棒性，需加非法 env 单测 |

> **路径硬约束**（项目记忆）：RAG 数据必须纯 ASCII 路径（FAISS 要求），严禁写 C 盘；启动用 `python -m uvicorn` 避开 `.venv/Scripts/uvicorn.exe` 内嵌旧绝对路径的坑。`data/` 迁移只在 ASCII 工程路径内移动。

## 10. 需同步更新的文档与配置

- `idoc/Agent能力分层设计.md`：第 1/2 节路径（`shared/capabilities/` → `app/agent/`、`modes/` → `app/agent/modes/`）、第 4 节演进记录追加一行（目录级三层分离）、第 6 节新增 Agent 步骤路径同步。
- `AGENTS.md`：目录职责整段替换为 §11 目标树；启动命令、路径基准、`accounts.db` 位置、环境变量表（`GENSHIN_*` → `AGENT_*` 通用键 + 保留领域键）同步。
- `backend/README.md`：目录树、`accounts.db` 路径、启动命令、评估命令、环境变量表同步。
- `pyproject.toml`：`packages.find.include` 改 `["app*"]`。

## 11. 目标目录树（v2 完整）

```text
backend/
├── src/
│   └── app/                           # 唯一可安装 Python 包（FastAPI app 包约定）
│       ├── __init__.py
│       ├── main.py                    # 入口：create_app + include_router + mount_frontend
│       ├── api/                       # HTTP 接口层
│       │   ├── __init__.py
│       │   ├── deps.py                # get_user_id / 身份注入
│       │   └── routes/
│       │       ├── __init__.py
│       │       ├── chat.py            #   对话流 + 会话 CRUD
│       │       ├── models.py / auth.py / identity.py / images.py / rag.py
│       ├── core/                      # 应用级底座
│       │   ├── __init__.py
│       │   ├── config.py / logging.py / db.py / session_store.py
│       │   ├── cache.py / text.py / schemas.py / identity.py
│       ├── services/                  # 应用服务
│       │   ├── __init__.py
│       │   └── orchestrator.py / models.py / auth.py
│       ├── agent/                     # Agent 能力层（契约 / 注册表 / 实现三层）
│       │   ├── __init__.py
│       │   ├── contracts.py           #   抽象契约（Protocol/类型别名）
│       │   ├── state.py               #   state 集中：StreamState / ChatContext
│       │   ├── base.py                #   BaseMode 编排模板
│       │   ├── registry.py            #   模式注册表
│       │   ├── citations.py           #   引用编号
│       │   ├── prompts/               #   __init__.py + base/general/chef/genshin.md
│       │   ├── tools/                 #   __init__.py(装配) + registry.py + web_search.py
│       │   ├── middleware/            #   __init__.py(装配) + registry.py + extra_body.py
│       │   │                          #     + limits.py + context.py
│       │   ├── models/                #   __init__.py + factories.py + params.py
│       │   └── modes/                 #   general.py / chef.py / genshin.py
│       ├── domains/                   # 领域资产（不放路由）
│       │   ├── __init__.py
│       │   ├── chef/images.py
│       │   └── genshin/{config.py, rag/, tool.py}
│       └── infrastructure/            # 外部系统适配
│           ├── __init__.py
│           └── bailian/               # client.py / selection.py
├── data/                              # 运行时数据：sessions.db / accounts.db / genshin_lore/（纯 ASCII）
├── assets/                            # 演示/素材（移出 src）
├── tutorials/                         # 课程 notebook（移出 src）
├── scripts/                           # 一次性脚本
├── tests/                             # 单测（import 随迁移更新）
├── pyproject.toml
└── README.md
```

> `data/` 位置：本轮**保持在 `src/data/`**（路径常量改动最小、满足 ASCII 约束），仅把 `accounts.db` 从 `src/shared/db/` 归位到 `src/data/`。是否把整个 `data/` 上移到 `backend/data/` 列为可选决策（§12）。

## 12. 实施步骤（确认后，分阶段）

1. **阶段 1 · 骨架**：建 `src/app/` 及各子包 `__init__.py`；`server.py` → `app/main.py`；`core/config.py` 路径基准 `parents[3]`；`pyproject.toml` include 改 `["app*"]`。跑一次导入检查确认路径基准正确。
2. **阶段 2 · 路由集中**：建 `app/api/deps.py` + `routes/`；把 §4.1 的 6 处路由迁入，暴露 `router`；`main.py` 统一 `include_router`。
3. **阶段 3 · 底座与服务**：`shared/*` 按 §4.2/§4.3 迁入 `core/` 与 `services/`；schema 汇总 `core/schemas.py`；`server.py` 工厂并入 `main.py`。
4. **阶段 4 · Agent 三层分离**（v2 核心）：`contracts.py`/`state.py` 落地；`capabilities/` 按 §4.4 拆成 `tools/`、`middleware/`、`models/`、`prompts/`、`citations.py`；`modes/` 迁入 `agent/modes/`；`StreamState`/`ChatContext` 归 `state.py`；`retrieve_lore` 归 `domains/genshin/rag/tool.py`。
5. **阶段 5 · 资源清理**：`prompts/` 随包；`assets/`、`tutorial/` 移出 `src/`；删 `test.py`、`agent0.egg-info/`；`accounts.db` 归位 `data/`。
6. **阶段 6 · 全量改 import**：按 §9 逐文件替换（含 tests、scripts、字符串引用），不用全局 sed。
7. **阶段 7 · 文档同步**：§10 四处；更新启动命令与路径说明。
8. 验证（§13）通过后**停止，不提交**，等用户确认。

## 13. 验证清单

- 导入：`cd backend && PYTHONPATH=src uv run python -c "from app.main import app; print(app.title)"`。
- 单测：`cd backend && PYTHONPATH=src uv run python -m unittest discover -s tests -p 'test_*.py'` 全绿（import 改写后尤其重要）。
- 能力层不变量单测（新增）：`merge_tools`/`merge_middleware` 同名去重保序；未知 agent 回退 general；提示词缺失兜底；非法 env 回退默认。
- 静态目录：`cd backend && PYTHONPATH=src uv run python -c "from app.main import mount_frontend; print(mount_frontend)"`（工厂并入 main 后）。
- 启动：`cd backend && uv run python -m uvicorn app.main:app --port 8001 --reload`（`python -m` 避开旧路径坑）。
- 接口冒烟（加 `--noproxy '*'`）：`GET /api/v1/models`、`/api/v1/chat/messages?thread_id=smoke`、`/api/v1/rag/status`、`/api/v1/identity`。
- 结构自检：无 `shared/db.py` 与 `shared/db/` 同名；`src/` 下只剩 `app/` + `data/`；`agent/` 内无"抽象与实现同文件"。
- 端到端：起 8001，浏览器 `/` 渲染、无 console 报错、发消息全链路正常；测试会话/账号数据测完即删。

## 14. 风险与回滚

- 纯结构调整、逻辑不变；改动全部留工作区未提交，按 git 即可回滚。
- 高风险点：① `core/config.py` 路径基准漏改 → 启动即报缺 `.env`/库，阶段 1 先验证；② import 面广、字符串引用易漏 → 全量单测 + 启动自检兜底；③ `accounts.db` 已有数据需随库迁移；④ `state.py` 集中后须确认 `translate_chunk`（流式）与 `get_messages`（历史）产出结构一致，加回归测试；⑤ 提示词路径与新 `app/` 包同名易混 → `test_prompts.py` 确认读真实 `.md` 非兜底。
- import 副作用（§6.8）在 P1 用 lifespan 收敛，本轮结构调整先保持行为不变，避免一次引入两类变更。

## 15. 决策记录（已实施）

用户已批准按标准方案改造，并授权对下列开放项采用安全默认值。实际选择如下（均已落地）：

1. **幅度**：标准方案——引入 `app/` + 全量 import 改写 + Agent 三层分离；未采用保守版。
2. **agent 三层分离**：`contracts.py` 用 `typing.Protocol` 固化契约（`ToolLike` / `MiddlewareFactory` / `ModelFactory`）。
3. **state 集中**：`StreamState` + `ChatContext` 都进 `app/agent/state.py`，未留在领域包。
4. **装配方式**：显式清单（`BUILTIN_TOOLS` / `base_middleware()`），不用装饰器自动注册。
5. **账号库迁移**：`accounts.db` 迁到 `src/data/`，**保留已有数据**（迁移后核对 1 账号 + 5 会话 token 未丢）。
6. **`data/` 位置**：保持 `src/data/`，不上移（路径改动最小，满足纯 ASCII 约束）。
7. **提示词位置**：随包进 `app/agent/prompts/`。
8. **验证结果**：导入检查、116 项单测、包发现 17 个、8003 冒烟（identity / rag/status / models 均 200）全部通过；详见 §13 验证清单。改动全部留在工作区，未提交。
