# 后端（FastAPI + LangChain）

单一 FastAPI 应用（默认 8001）+ 课程 notebook。一个进程、一条会话，用户可在对话内切换通用 / 私厨 / 考据三种 Agent 模式。能力分层与扩展规则见 [idoc/Agent能力分层设计.md](../idoc/Agent能力分层设计.md)，仓库总览见根目录 [README](../README.md)。

## 目录职责

```text
backend/
├── src/
│   ├── server.py             # 唯一 FastAPI 入口：身份/CORS/路由挂载/静态托管
│   ├── shared/               # 共享底座（与业务无关）
│   │   ├── config.py         # 路径与全局配置（.env、统一会话库、静态目录）
│   │   ├── db.py             # create_runtime：checkpointer + SessionStore
│   │   ├── schemas.py        # Pydantic 请求/响应模型
│   │   ├── server.py         # create_base_app / mount_frontend / 通用路由
│   │   ├── chat_routes.py    # 会话 CRUD 路由
│   │   ├── models_service.py # 模型列表与缓存
│   │   ├── orchestrator.py   # 模式编排：按模式缓存 agent、按 stream_kind 分发
│   │   ├── auth.py / identity.py  # 账号、Cookie、游客回退、旧数据迁移
│   │   ├── session_store.py  # 消息/摘要（带 agent 维度）、用户隔离、搜索索引
│   │   ├── cache.py          # 线程安全 TTL + LRU 缓存与命中统计
│   │   └── capabilities/     # 能力扩展点：prompts/tools/middleware/models/context
│   ├── modes/                # 能力模式：general / chef / lore + base.py + registry.py
│   ├── domains/              # 领域资产：chef/images.py、lore/{config,rag,rag_status}
│   ├── bailian/              # 百炼模型目录与免费额度查询 SDK
│   ├── data/                 # 运行时数据（不提交）：sessions.db、lore/、legacy/
│   └── *.ipynb               # 课程 notebook（不要批量执行或格式化）
├── scripts/
│   ├── refresh_bailian_token.py  # 独立刷新百炼 CLI OAuth/Console Token（与业务解耦）
│   └── migrate_unify.py          # 一次性迁移：旧双库 → 统一 sessions.db
├── tests/                    # 标准库 unittest 测试
├── pyproject.toml
└── .env                      # 密钥与模型名（不提交）
```

## 常用命令

前提：Python 3.12 与 [uv](https://docs.astral.sh/uv/)，命令在 `backend/` 下执行。

| 目的 | 命令 |
| --- | --- |
| 安装依赖 | `uv sync` |
| 启动单应用（8001） | `uv run python -m uvicorn server:app --port 8001 --reload` |
| 运行测试 | `PYTHONPATH=src uv run python -m unittest discover -s tests -p 'test_*.py'` |
| 检查并刷新百炼 Console Token | `uv run python scripts/refresh_bailian_token.py` |
| 运行 notebook | `uv run jupyter notebook` |
| 检索评估 | `PYTHONPATH=src uv run python -m domains.lore.rag.evaluate --top-k 6` |
| 数据迁移（一次性） | `PYTHONPATH=src uv run python scripts/migrate_unify.py`（源库在 `src/data/legacy/`，目标 `src/data/sessions.db`） |

前端代码在 `../frontend/`，其构建产物 `../frontend/out` 由 `server.py` 经 `shared.server` 直接托管，无需复制。模式切换走同一会话的 `agent` 标签：通用/私厨走 `/api/v1/chat/stream`（裸文本），考据走 `/api/v1/chat/stream/events`（SSE 结构化事件）。

## 百炼控制台 Token 自动续期（独立脚本）

`GET /api/v1/models` 需要读取控制台免费额度；控制台 Console Token 过期时会出现 `BailianGateway.Login.NotLoggedIn`。`scripts/refresh_bailian_token.py` 独立处理 `~/.bailian` 的 CLI OAuth 会话，**刷新逻辑不与业务代码耦合**；`bailian/client.py` 在接口返回登录失效（或初始 Token 缺失）时会自动调用该脚本（`--skip-probe`）并重试一次。

- 自动刷新（默认生效）：接口层收到登录失效后调用脚本续期并重试，无需常驻进程或重启后端。
- 单次检查：`uv run python scripts/refresh_bailian_token.py`。先探测当前 Console Token 是否仍被网关接受；有效时直接退出，不刷新也不续期。
- 可选常驻巡检：`uv run python scripts/refresh_bailian_token.py --watch --interval 600`。每 10 分钟探测一次，只有网关判定登录失效/Token 缺失时才刷新；有效期间不会重复刷。
- 强制刷新：`uv run python scripts/refresh_bailian_token.py --force`（忽略当前 Token，强制走一次 refreshToken 续期，平时不需要）。
- 脚本只使用标准库，可脱离后端环境直接跑：`python scripts/refresh_bailian_token.py`。Windows 可用任务计划程序定时调用单次检查命令，或直接让 `--watch` 常驻。
- 刷新优先级：优先复用未过期的 STS 重新生成 Console Token；STS 过期时才用长生命周期 `refreshToken` 续期 OAuth 访问令牌并置换 STS；不需要每小时人工登录。只有 `refreshToken` 本身失效/被撤销时，才需要执行一次 `bl auth login --oauth`（需人工浏览器授权，脚本会给出提示）。

## 账号与会话隔离

- 本地账号密码登录：`POST /api/v1/auth/register`、`POST /api/v1/auth/login`、`POST /api/v1/auth/logout`、`GET /api/v1/auth/me`。用户名 2~32 字符、大小写不敏感唯一；密码 6~128 字符，使用 PBKDF2-HMAC-SHA256 加盐哈希存储。
- 账号与会话 token 存在 `backend/src/data/accounts.db`（被 `.gitignore` 的 `db` 规则忽略；可用 `ACCOUNT_DB_PATH` 覆盖）。登录 token 为随机不透明串，库里只存 SHA-256 摘要，浏览器侧为 HttpOnly Cookie `agent0_session`（`SameSite=Lax`，默认 30 天，可用 `AUTH_SESSION_TTL_SECONDS` 调整）。
- 未登录仍可使用游客身份：中间件在读不到有效账号会话时回退到匿名 Cookie `agent0_uid`（UUID），所有对话接口统一用 `user_id = 账号 id 或游客 UUID` 隔离。
- 游客试用再合并：游客可正常对话；注册/登录成功时，当前 `agent0_uid` 游客名下的会话（含消息搜索索引与滚动摘要）合并进账号。退出登录后回到原游客身份。
- 旧数据继承：一次性迁移脚本 `scripts/migrate_unify.py` 已把旧私厨/考据两库合并到统一会话库（thread_id 加 `chef:`/`lore:` 前缀，消息与摘要带 `agent` 维度）；首个注册账号创建时再把 `user_id='legacy'` 的旧行转给该账号（`app_meta` 记录 `account_legacy_claimed_at`），后续账号不会再次继承。
- `chat_sessions`/`session_messages`/`thread_summaries` 按 `user_id` 隔离，消息/摘要另带 `agent` 维度；读取、重命名、删除、发消息、重新生成先校验归属，不存在或属于他人统一返回 404。
- CORS 使用白名单 + 凭证：默认允许 localhost/127.0.0.1 的 3000/8001；跨机器访问在 `.env` 配置 `CORS_ORIGINS`（逗号分隔）；HTTPS 部署可设 `COOKIE_SECURE=1`。浏览器页面与 API 需使用同一 host（例如都用 `localhost` 或都用 `127.0.0.1`），否则 HttpOnly Cookie 不会带上。
- 首个账号继承旧数据的条件：注册前旧库里的匿名会话都视为旧数据；若已有多个账号，请用对应账号登录，游客会话仅在登录/注册时合并到当前账号。

## 原神 Agent 配置项（原神专用项使用 `GENSHIN_` 前缀）

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `GENSHIN_DEFAULT_MODEL` | 回退 `QWEN4_MAX_MODEL`、`QWEN_OMNI_MODEL` | 默认对话模型 |
| `GENSHIN_MODEL_TIMEOUT` | `60` | 模型客户端读超时（秒） |
| `GENSHIN_MODEL_MAX_RETRIES` | `1` | 模型调用失败重试次数 |
| `GENSHIN_MODEL_TEMPERATURE` / `GENSHIN_MODEL_MAX_TOKENS` | 未设置 | 可选采样参数，未配置时不传 |
| `GENSHIN_MAX_TOOL_CALLS_PER_TURN` | `4` | 单轮工具调用上限，超限工具被拦截并返回错误说明，`0` 关闭 |
| `GENSHIN_MAX_MODEL_CALLS_PER_TURN` | `6` | 单轮模型调用硬上限，超限结束本轮并补发中文提示，`0` 关闭 |
| `GENSHIN_STREAM_TIMEOUT` | `180` | 单次流式回答总超时（秒） |
| `GENSHIN_MODELS_CACHE_TTL` | `300` | 模型列表缓存秒数，`0` 关闭；接口支持 `?refresh=1` 绕过 |
| `GENSHIN_MODELS_EXCLUDE` | `qwen-mt-flash,decision-model` | 从模型选择器排除的模型（逗号分隔，小写匹配） |
| `GENSHIN_HISTORY_MAX_TURNS` | `4` | 最近保留原文的对话轮数，更早轮次进入滚动摘要 |
| `GENSHIN_HISTORY_ANSWER_MAX_CHARS` | `1200` | 历史原文助手回答截断字数 |
| `GENSHIN_HISTORY_DIGEST_MAX_CHARS` | `1000` | 规则摘要兜底总字数 |
| `GENSHIN_RETRIEVE_RESULT_MAX_CHARS` | `5000` | 当前轮检索结果发给模型的字数上限 |
| `GENSHIN_WEB_SEARCH_MAX_CHARS` | `2000` | 当前轮网络搜索结果字数上限 |
| `GENSHIN_CURRENT_TURN_TOOL_BUDGET_CHARS` | `10000` | 当前轮工具结果总预算，超出时压缩更早结果 |
| `GENSHIN_SUMMARY_ENABLED` | `true` | 是否启用 LLM 滚动摘要，关闭时只用规则摘要 |
| `GENSHIN_SUMMARY_MODEL` | 回退默认模型 | 滚动摘要模型 |
| `GENSHIN_SUMMARY_MAX_CHARS` | `1000` | 滚动摘要字数上限 |
| `GENSHIN_SUMMARY_MAX_TOKENS` | `800` | 摘要模型输出 token 上限 |
| `GENSHIN_SUMMARY_TIMEOUT` | `30` | 摘要模型超时（秒），失败本次回答回退规则摘要 |
| `GENSHIN_RETRIEVAL_CACHE_ENABLED` | `true` | 是否缓存检索 hits |
| `GENSHIN_RETRIEVAL_CACHE_TTL` | `1800` | 检索缓存秒数，与 maxsize 任一为 0 即关闭 |
| `GENSHIN_RETRIEVAL_CACHE_MAXSIZE` | `256` | 检索缓存最大条目数 |

上下文管理只改写发给模型的消息（摘要 + 近期原文 + 当前轮），LangGraph checkpoint 始终保留完整历史供前端回放与重新生成。

## 测试

- `PYTHONPATH=src uv run python -m unittest discover -s tests -p 'test_*.py'`：覆盖账号注册/登录/登出与 Cookie、游客会话合并、首个账号继承旧数据、会话隔离与搜索转义、会话摘要/消息带 agent 维度、检索缓存与来源结构、模型列表缓存等（底座测试常驻）。
- 导入检查：`PYTHONPATH=src uv run python -c "import server; print(server.app.title)"`
- 接口冒烟：启动 8001 后访问 `/api/v1/identity`、`/api/v1/chat/sessions`，确认跨用户读取 `/api/v1/chat/messages` 返回 404；`/api/v1/rag/status` 含 `cache` 统计，`/api/v1/images` 可用。
- 旧模式运行时测试（原 test_agent/context/routes/models_api）在单应用重构后已删除，待按新 `modes/`/`shared/` 结构补写。

说明：`GET /api/v1/models` 依赖百炼外部额度接口，耗时约 4~5 秒；后续请求命中 TTL 缓存，手动刷新传 `refresh=1`，查询失败时返回最近一次成功结果。
