# 后端（FastAPI + LangChain）

单一 FastAPI 应用（默认 8001）+ 课程 notebook。一个进程、一条会话，用户可在对话内切换通用 / 私厨 / 考据三种 Agent 模式。能力分层与扩展规则见 [idoc/Agent能力分层设计.md](../idoc/Agent能力分层设计.md)，仓库总览见根目录 [README](../README.md)。

## 目录职责

采用 `src/` layout：唯一可安装包是 `src/app/`，HTTP 层、底座、业务服务、Agent 能力层与领域资产彼此隔离。

```text
backend/
├── src/
│   ├── app/                      # 唯一 Python 包（src-layout）
│   │   ├── main.py               # 唯一 FastAPI 入口：身份/CORS/路由挂载/静态托管
│   │   ├── api/                  # HTTP 层：只做请求/响应，不承载编排
│   │   │   ├── deps.py           # get_user_id 等共享依赖
│   │   │   └── routes/           # chat / auth / identity / models / images / rag
│   │   ├── core/                 # 共享底座：config / identity / schemas / db / cache / logging / session_store / text
│   │   │                        #   + thread_key（用户维度复合键）/ ratelimit（滑动窗口限流）/ errors（超时等判定）
│   │   ├── services/             # 业务服务：auth（账号）/ models（模型列表）/ orchestrator（模式编排）
│   │   ├── agent/                # Agent 能力层：与 HTTP 解耦，按契约/注册表/实现三层组织
│   │   │   ├── contracts.py      # 抽象契约：ToolLike / MiddlewareFactory / ModelFactory
│   │   │   ├── state.py          # StreamState / ChatContext 集中状态
│   │   │   ├── base.py           # BaseMode 模板方法 + ModeConfig
│   │   │   ├── registry.py       # 模式注册表（显式装配清单）
│   │   │   ├── modes/            # general / chef / genshin：纯声明式差异
│   │   │   ├── tools/            # web_search 实现 + 工具注册表 + BUILTIN_TOOLS 显式清单
│   │   │   ├── middleware/       # context / extra_body / limits + 注册表 + base_middleware() 显式清单
│   │   │   ├── models/           # 模型工厂 + map_request_params() 供应商适配单点
│   │   │   ├── prompts/          # base.md / general.md / chef.md / genshin.md + 加载器
│   │   │   └── citations.py      # 来源引用编号（attach_refs）
│   │   ├── rag/                  # RAG 基础能力：profile 注册 / 素材适配器 / 全量增量策略 / 向量库 / 工具工厂
│   │   ├── domains/              # 领域资产（非入口、非编排）：chef/（图片）、genshin/{config,rag/tool,rag/evaluate}
│   │   └── infrastructure/       # 外部 SDK 适配：bailian（额度查询与模型选择）
│   └── data/                     # 运行时数据（不提交）：sessions.db、accounts.db、genshin_lore/、legacy/
├── tutorials/                    # 课程 notebook（不要批量执行或格式化）
├── assets/                       # 静态素材
├── scripts/
│   ├── refresh_bailian_token.py  # 独立刷新百炼 CLI OAuth/Console Token（与业务解耦）
│   ├── migrate_unify.py          # 一次性迁移：旧双库 → 统一 sessions.db
│   └── migrate_user_scope.py     # 一次性迁移：checkpoint 键 → 「用户 + 会话」复合键（默认 dry-run）
├── tests/                        # 标准库 unittest 测试（181 个用例）
├── pyproject.toml                # 依赖（uv 管理，packages.find.include = ["app*"]；含 ruff/mypy 配置与 dev 分组）
└── .env                          # 密钥与模型名（不提交）
```

## 常用命令

前提：Python 3.12 与 [uv](https://docs.astral.sh/uv/)，命令在 `backend/` 下执行。

| 目的 | 命令 |
| --- | --- |
| 安装依赖 | `uv sync` |
| 启动单应用（8001） | `uv run python -m uvicorn app.main:app --port 8001 --reload` |
| 运行测试 | `PYTHONPATH=src uv run python -m unittest discover -s tests -p 'test_*.py'` |
| lint | `uv run ruff check .` |
| 类型检查 | `uv run mypy` |
| 检查并刷新百炼 Console Token | `uv run python scripts/refresh_bailian_token.py` |
| 运行 notebook | `uv run jupyter notebook` |
| 检索评估 | `PYTHONPATH=src uv run python -m app.domains.genshin.rag.evaluate --top-k 6` |
| 数据迁移（一次性） | `PYTHONPATH=src uv run python scripts/migrate_unify.py`（源库在 `src/data/legacy/`，目标 `src/data/sessions.db`） |
| checkpoint 用户维度迁移（一次性） | `PYTHONPATH=src uv run python scripts/migrate_user_scope.py`（dry-run）/ `--apply`（实际写入） |

用 `python -m uvicorn` 而非 `uvicorn` 脚本，避开 `.venv/Scripts/uvicorn.exe` 内嵌旧工作区绝对路径的坑。

前端代码在 `../frontend/`，其构建产物 `../frontend/out` 由 `app/main.py` 经 `resolve_static_dir()` 直接托管（`STATIC_DIR` 环境变量可覆盖），无需复制。模式切换走同一会话的 `agent` 标签：通用/私厨走 `/api/v1/chat/stream`（裸文本别名），考据走 `/api/v1/chat/stream/events`（SSE 结构化事件）；三种模式共用同一套事件翻译。

## 百炼控制台 Token 自动续期（独立脚本）

`GET /api/v1/models` 需要读取控制台免费额度；控制台 Console Token 过期时会出现 `BailianGateway.Login.NotLoggedIn`。`scripts/refresh_bailian_token.py` 独立处理 `~/.bailian` 的 CLI OAuth 会话，**刷新逻辑不与业务代码耦合**；`app/infrastructure/bailian/client.py` 在接口返回登录失效（或初始 Token 缺失）时会自动调用该脚本（`--skip-probe`）并重试一次。

- 自动刷新（默认生效）：接口层收到登录失效后调用脚本续期并重试，无需常驻进程或重启后端。
- 单次检查：`uv run python scripts/refresh_bailian_token.py`。先探测当前 Console Token 是否仍被网关接受；有效时直接退出，不刷新也不续期。
- 可选常驻巡检：`uv run python scripts/refresh_bailian_token.py --watch --interval 600`。每 10 分钟探测一次，只有网关判定登录失效/Token 缺失时才刷新；有效期间不会重复刷。
- 强制刷新：`uv run python scripts/refresh_bailian_token.py --force`（忽略当前 Token，强制走一次 refreshToken 续期，平时不需要）。
- 脚本只使用标准库，可脱离后端环境直接跑：`python scripts/refresh_bailian_token.py`。Windows 可用任务计划程序定时调用单次检查命令，或直接让 `--watch` 常驻。
- 刷新优先级：优先复用未过期的 STS 重新生成 Console Token；STS 过期时才用长生命周期 `refreshToken` 续期 OAuth 访问令牌并置换 STS；不需要每小时人工登录。只有 `refreshToken` 本身失效/被撤销时，才需要执行一次 `bl auth login --oauth`（需人工浏览器授权，脚本会给出提示）。

## 账号与会话隔离

- 本地账号密码登录：`POST /api/v1/auth/register`、`POST /api/v1/auth/login`、`POST /api/v1/auth/logout`、`GET /api/v1/auth/me`。用户名 2~32 字符、大小写不敏感唯一；密码 6~128 字符，使用 PBKDF2-HMAC-SHA256 加盐哈希存储。
- 账号与会话 token 存在 `backend/src/data/accounts.db`（被 `.gitignore` 的 `db` 规则忽略；可用 `ACCOUNT_DB_PATH` 覆盖）。登录 token 为随机不透明串，库里只存 SHA-256 摘要，浏览器侧为 HttpOnly Cookie `agent0_session`（`SameSite=Lax`，默认 30 天，可用 `AUTH_SESSION_TTL_SECONDS` 调整）。HTTP 路由在 `app/api/routes/auth.py`，账号逻辑在 `app/services/auth.py`。
- 未登录仍可使用游客身份：中间件在读不到有效账号会话时回退到匿名 Cookie `agent0_uid`（UUID），所有对话接口统一用 `user_id = 账号 id 或游客 UUID` 隔离。
- 游客试用再合并：游客可正常对话；注册/登录成功时，当前 `agent0_uid` 游客名下的会话（含消息搜索索引与滚动摘要）合并进账号。退出登录后回到原游客身份。
- 旧数据继承：一次性迁移脚本 `scripts/migrate_unify.py` 已把旧私厨/考据两库合并到统一会话库（thread_id 加 `chef:`/`lore:` 前缀，消息与摘要带 `agent` 维度）；首个注册账号创建时再把 `user_id='legacy'` 的旧行转给该账号（`app_meta` 记录 `account_legacy_claimed_at`），后续账号不会再次继承。
- `chat_sessions`/`session_messages`/`thread_summaries` 按 `user_id` 隔离，消息/摘要另带 `agent` 维度；读取、重命名、删除、发消息、重新生成先校验归属，不存在或属于他人统一返回 404。
- **用户维度是存储层的第一约束**：`chat_sessions` 主键 `(thread_id, user_id)`、`thread_summaries` 主键 `(user_id, thread_id, agent)`（`thread_id` 由客户端生成、可被伪造，不能单独当唯一键）；checkpoint / writes 的键是「用户 + 会话」复合键 `scoped_thread_id(user_id, thread_id)`（`app/core/thread_key.py`）。历史数据用 `scripts/migrate_user_scope.py` 迁移。
- CORS 使用白名单 + 凭证：默认允许 localhost/127.0.0.1 的 3000/8001；跨机器访问在 `.env` 配置 `CORS_ORIGINS`（逗号分隔）；HTTPS 部署可设 `COOKIE_SECURE=1`。浏览器页面与 API 需使用同一 host（例如都用 `localhost` 或都用 `127.0.0.1`），否则 HttpOnly Cookie 不会带上。
- 首个账号继承旧数据的条件：注册前旧库里的匿名会话都视为旧数据；若已有多个账号，请用对应账号登录，游客会话仅在登录/注册时合并到当前账号。

## 配置项（共同 `AGENT_*` / 专用 `GENSHIN_*`）

配置按"基建 vs 领域"分层：**所有 agent 共享**的通用项用 `AGENT_*` 前缀，集中在 `app/core/config.py`（摘要开关在 `app/agent/middleware/context.py`）；**只有考据 RAG 用**的领域项用 `GENSHIN_*` 前缀，在 `app/domains/genshin/config.py`。新增 agent 直接用通用项，不要照着 `GENSHIN_*` 再建一套。

**完整变量清单与默认值见 [`.env.example`](.env.example)**：复制为 `.env` 后填写即可。绝大多数变量有默认值、注释掉就走默认，只有"一、必填"段的模型网关凭证和模型名需要填。下面的表格说明含义，example 说明怎么配。

### 共同配置（`AGENT_*`，所有模式生效）

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `AGENT_DEFAULT_MODEL` | 回退 `QWEN_OMNI_MODEL`、`QWEN4_MAX_MODEL` | 默认对话模型 |
| `AGENT_MAX_TOOL_CALLS_PER_TURN` | `4` | 单轮工具调用上限，超限拦截并返回错误说明，`0` 关闭 |
| `AGENT_MAX_MODEL_CALLS_PER_TURN` | `6` | 单轮模型调用硬上限，超限结束本轮，`0` 关闭 |
| `AGENT_HISTORY_MAX_TURNS` | `4` | 最近保留原文的对话轮数，更早轮次进入滚动摘要 |
| `AGENT_HISTORY_ANSWER_MAX_CHARS` | `1200` | 历史原文助手回答截断字数 |
| `AGENT_HISTORY_DIGEST_MAX_CHARS` | `1000` | 规则摘要兜底总字数 |
| `AGENT_TOOL_RESULT_MAX_CHARS` | `5000` | 当前轮工具结果发给模型的字数上限 |
| `AGENT_WEB_SEARCH_MAX_CHARS` | `2000` | 当前轮网络搜索结果字数上限 |
| `AGENT_CURRENT_TURN_TOOL_BUDGET_CHARS` | `10000` | 当前轮工具结果总预算，超出时压缩更早结果 |
| `AGENT_CATALOG_SNIPPET_CHARS` | `160` | 来源目录每条附带的摘要片段字数 |
| `AGENT_REASONING_MAX_CHARS` | `600` | 中间工具轮思考字段保留长度 |
| `AGENT_SUMMARY_ENABLED` | `true` | 是否启用滚动摘要，关闭时只用规则摘要 |
| `AGENT_MODELS_CACHE_TTL` | `300` | 模型列表缓存秒数，`0` 关闭；接口支持 `?refresh=1` 绕过 |
| `AGENT_MODELS_EXCLUDE` | `qwen-mt-flash,decision-model` | 从模型选择器排除的模型（逗号分隔，小写匹配） |
| `AGENT_PREFERRED_MODELS` / `AGENT_MODEL_TYPES` / `AGENT_MODEL_RESULT_LIMIT` | 见 `config.py` | 模型选择器优先展示、类型与条数 |

### 文档解析配置（`MINERU_*`）

当前由 `app/domains/genshin/rag/loaders.py` 读取。只有一个消费者，不单独设 config 模块；以后出现第二个 PDF/OCR 解析消费者时再上提。

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `MINERU_TOKEN` | 空 | MinerU API Token；离线解析时必填 |
| `MINERU_PARSE_TIER` / `MINERU_PARSE_OCR_MODE` | `standard` / `ocr` | MinerU 解析档位与 OCR 模式 |

### 通用 RAG 配置（`RAG_*`，所有 RAG 域共享）

配置在 `app/domains/genshin/config.py`；各 RAG 域自己的 collection、数据路径与域专属模型用 `GENSHIN_*`。

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `MILVUS_URI` / `MILVUS_TOKEN` | 各域默认路径 / 空 | 向量库地址与令牌；默认路径由各 RAG 域决定 |
| `RAG_EMBEDDING_MODEL` / `RAG_EMBEDDING_DIM` | `text-embedding-v4` / `1024` | 建库与查询共用的 embedding 模型 |
| `RAG_HYBRID_ENABLED` / `RAG_RRF_K` / `RAG_CANDIDATE_K` / `RAG_FUSED_K` / `RAG_TOP_K` | 见 `config.py` | 混合检索与融合参数 |
| `RAG_RERANK_*` | 见 `config.py` | 重排模型、端点、开关与超时 |
| `RAG_RETRIEVAL_CACHE_ENABLED` / `RAG_RETRIEVAL_CACHE_TTL` / `RAG_RETRIEVAL_CACHE_MAXSIZE` | `true` / `1800` / `256` | 检索 hit 进程内缓存 |
| `RAG_PDF_PART_PAGES` / `RAG_PDF_PART_BYTES` | `200` / `209715200` | PDF 离线入库分卷上限（本地预处理，非 MinerU API 参数） |
| `RAG_PROFILES` | `genshin` | 逗号分隔的知识库实例；每个实例由一份 `RagProfile` 声明 |
| `RAG_<ID>_ASSETS_DIR` / `RAG_<ID>_DB_DIR` | 按 id 推导 | 实例专属素材目录与数据目录（`active_collection.json` 按实例隔离） |
| `RAG_<ID>_COLLECTION` / `RAG_<ID>_MILVUS_URI` / `RAG_<ID>_MILVUS_TOKEN` | 按 id 推导 | 实例专属 collection 与向量库连接 |
| `RAG_<ID>_RAG_SCHEMA_VERSION` / `RAG_<ID>_RAG_SPLITTER_VERSION` | `2` / `2` | 实例专属索引版本；变更需 `--mode full` |
| `RAG_<ID>_ONLINE_UPDATE` / `RAG_<ID>_UPDATE_USERS` | `false` / 空 | 实例专属在线维护开关与账号白名单 |
| `RAG_<ID>_ADAPTER_MODULES` / `RAG_<ID>_VISION_MODEL` | 空 | 实例专属外部适配器模块与视觉模型 |

### 考据专用配置（`GENSHIN_*`，映射到 `genshin` profile）

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `GENSHIN_MODEL_TIMEOUT` | `60` | 考据模型客户端读超时（秒） |
| `GENSHIN_MODEL_MAX_RETRIES` | `1` | 考据模型调用失败重试次数 |
| `GENSHIN_MODEL_TEMPERATURE` / `GENSHIN_MODEL_MAX_TOKENS` | 未设置 | 可选采样参数，未配置时不传 |
| `GENSHIN_VISION_MODEL` | 回退 `QWEN_OMNI_MODEL` | 考据域离线图片解析模型 |
| `GENSHIN_COLLECTION` | `genshin_lore` | 配置 collection 名；运行时活跃指针由 `active_collection.json` 决定 |
| `GENSHIN_ASSETS_DIR` / `GENSHIN_DB_DIR` | 内置默认 | 素材目录与 RAG 数据目录，相对路径以 `backend/` 为基准 |
| `GENSHIN_RAG_MANIFEST` / `GENSHIN_RAG_STATE` | `DB_DIR` 下默认文件 | 素材清单与入库状态路径 |
| `GENSHIN_RAG_CACHE_DIR` / `GENSHIN_RAG_TMP_DIR` | `DB_DIR` 下默认目录 | 解析缓存与临时目录 |
| `GENSHIN_RAG_SCHEMA_VERSION` / `GENSHIN_RAG_SPLITTER_VERSION` | `2` / `2` | 索引版本；变更时增量更新会提示使用 `--mode full` |
| `GENSHIN_RAG_ONLINE_UPDATE` / `GENSHIN_RAG_UPDATE_USERS` | `false` / 空 | 在线维护接口开关与账号白名单；空白名单拒绝所有账号 |
| `GENSHIN_RAG_ADAPTER_MODULES` | 空 | 外部素材适配器模块路径，逗号分隔 |

上下文管理只改写发给模型的消息（摘要 + 近期原文 + 当前轮），LangGraph checkpoint 始终保留完整历史供前端回放与重新生成。

## 测试

- `PYTHONPATH=src uv run python -m unittest discover -s tests -p 'test_*.py'`：共 **181** 个用例，覆盖账号注册/登录/登出与 Cookie、游客会话合并、首个账号继承旧数据、会话隔离与搜索转义、会话摘要/消息带 agent 维度、检索缓存与来源结构、模型列表缓存、RAG manifest/适配器/全量增量策略/在线维护接口等（底座测试常驻）。
- `tests/test_user_scope.py`：用户维度隔离与安全边界——复合键编解码、限流器语义、请求参数校验、CORS 通配符禁凭证、SDK 超时判定、**checkpoint 跨用户不可见**、`backfill` 只看自己前缀、checkpoint 键改写。
- `tests/test_chat_routes.py`：对话路由与编排层——**用户消息确实落库**（P0-1 回归）、空消息 422、非法 thread_id/模型名 422、会话跨用户隔离、删除会话。
- 导入检查：`PYTHONPATH=src uv run python -c "from app.main import app; print(app.title)"`
- 能力装配检查：`PYTHONPATH=src uv run python -c "from app.agent.tools import BUILTIN_TOOLS; from app.agent.middleware import base_middleware; print([t.name for t in BUILTIN_TOOLS], len(base_middleware()))"`
- 静态检查：`uv run ruff check .` 与 `uv run mypy`（均已纳入 `.github/workflows/ci.yml`）。
- 接口冒烟：启动 8001 后访问 `/api/v1/identity`、`/api/v1/chat/sessions`，确认跨用户读取 `/api/v1/chat/messages` 返回 404；`/api/v1/rag/status` 含 `cache` 统计，`/api/v1/images` 可用。
- `tests/test_rag_decoupled.py` 覆盖 manifest、适配器注册表、增量/全量策略、热切换与在线接口闸门；`tests/test_rag_profiles.py` 覆盖多实例 profile 环境变量映射、活跃 collection/检索缓存隔离、工具工厂与按 `rag_id` 路由；真实 MinerU/OCR 与 Milvus 读写仍属离线链路，靠人工验证。

说明：`GET /api/v1/models` 依赖百炼外部额度接口，耗时约 4~5 秒；后续请求命中 TTL 缓存，手动刷新传 `refresh=1`，查询失败时返回最近一次成功结果。

2026-12-21 的后端全面审查（19 项问题，含 3 项 P0）已全部修复，问题清单、影响评估与修复状态见 [idoc/后端代码审查报告与修复记录.md](../idoc/后端代码审查报告与修复记录.md)。
