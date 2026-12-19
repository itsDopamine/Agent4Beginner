# 后端（FastAPI + LangChain）

包含两个可同时运行的 Agent 服务与课程 notebook：私厨 Agent（`app`，默认 8001）和原神世界观考据 Agent（`genshin`，默认 8002）。仓库总览与开发方式见根目录的 [README](../README.md)。

## 目录职责

```text
backend/
├── src/
│   ├── app/                  # 私厨服务：agents / api/v1（chat、models、images）
│   ├── genshin/              # 原神考据服务：agents / api/v1（chat、models、rag）/ rag / docs
│   ├── shared/               # 两个服务共用的与业务无关能力
│   │   ├── auth.py           # 本地账号、登录会话 Cookie、游客/旧数据迁移与 /api/v1/auth 路由
│   │   ├── identity.py       # 身份解析中间件（账号优先、游客回退）、CORS 白名单、GET /api/v1/identity
│   │   ├── session_store.py  # 共享会话摘要、消息搜索索引、用户隔离、滚动摘要读写
│   │   └── cache.py          # 线程安全 TTL + LRU 缓存与命中统计
│   ├── bailian/              # 百炼模型目录与免费额度查询 SDK
│   └── *.ipynb               # 课程 notebook（不要批量执行或格式化）
├── tests/                    # 标准库 unittest 测试
├── pyproject.toml
└── .env                      # 密钥与模型名（不提交）
```

## 常用命令

前提：Python 3.12 与 [uv](https://docs.astral.sh/uv/)，命令在 `backend/` 下执行。

| 目的 | 命令 |
| --- | --- |
| 安装依赖 | `uv sync` |
| 启动私厨服务（8001） | `uv run uvicorn app.main:app --port 8001 --reload` |
| 启动原神服务（8002） | `uv run uvicorn genshin.main:app --port 8002 --reload` |
| 运行测试 | `uv run python -m unittest discover -s tests` |
| 运行 notebook | `uv run jupyter notebook` |
| 检索评估 | `uv run python -m genshin.rag.evaluate --top-k 6` |

前端代码在 `../frontend/`，其构建产物 `../frontend/out` 会被两个服务的 `main.py` 直接托管，无需复制。

## 账号与会话隔离

- 本地账号密码登录：`POST /api/v1/auth/register`、`POST /api/v1/auth/login`、`POST /api/v1/auth/logout`、`GET /api/v1/auth/me`，两个服务都暴露同一组接口。用户名 2~32 字符、大小写不敏感唯一；密码 6~128 字符，使用 PBKDF2-HMAC-SHA256 加盐哈希存储。
- 账号与会话 token 存在两个服务共用的 `backend/src/shared/db/accounts.db`（被 `.gitignore` 的 `db` 规则忽略；可用 `ACCOUNT_DB_PATH` 覆盖）。登录 token 为随机不透明串，库里只存 SHA-256 摘要，浏览器侧为 HttpOnly Cookie `agent0_session`（`SameSite=Lax`，默认 30 天，可用 `AUTH_SESSION_TTL_SECONDS` 调整）。登录态在 8001/8002 之间共享，同一账号在任意浏览器/设备登录都读取同一份绑定数据。
- 未登录仍可使用游客身份：中间件在读不到有效账号会话时回退到匿名 Cookie `agent0_uid`（UUID，同 host 不同端口共享），所有对话接口统一用 `user_id = 账号 id 或游客 UUID` 隔离。
- 游客试用再合并：游客可正常对话；注册/登录成功时，当前 `agent0_uid` 游客名下的会话（含消息搜索索引与滚动摘要）合并进账号，两个服务的会话库都会处理。退出登录后回到原游客身份。
- 旧数据继承：首个注册账号创建时一次性继承旧库数据（`app_meta` 记录 `account_legacy_claimed_at`）：`user_id='legacy'` 的行以及旧版匿名 Cookie 名下的全部历史会话/消息索引/摘要都转给该账号；后续账号不会再次继承。
- `chat_sessions`/`session_messages`/`thread_summaries` 均按 `user_id` 隔离；读取、重命名、删除、发消息、重新生成先校验归属，不存在或属于他人统一返回 404。
- CORS 使用白名单 + 凭证：默认允许 localhost/127.0.0.1 的 3000/8001/8002；跨机器访问在 `.env` 配置 `CORS_ORIGINS`（逗号分隔）；HTTPS 部署可设 `COOKIE_SECURE=1`。浏览器页面与 API 需使用同一 host（例如都用 `localhost` 或都用 `127.0.0.1`），否则 HttpOnly Cookie 不会带上；跨 host 登录同一账号仍可通过账号取回数据。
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

- `uv run python -m unittest discover -s tests`：覆盖账号注册/登录/登出与 Cookie、游客会话合并、首个账号继承旧数据（含旧匿名行）、账号库跨服务共享、会话隔离与搜索转义、滚动摘要增量化与失败回退、检索缓存与来源结构、`stream_events` 正常/取消/超时/上限、重新生成、模型列表缓存等。
- 导入与静态目录检查：
  `uv run python -c "import app.main, genshin.main"`
  `uv run python -c "import app.main as m; print(m.static_dir)"`
- 接口冒烟：启动 8001 与 8002 后，用两个 cookie jar 访问 `/api/v1/identity`、`/api/v1/chat/sessions`，确认跨用户读取 `/api/v1/chat/messages` 返回 404，原神服务无 `/api/v1/images`，`/api/v1/rag/status` 含 `cache` 统计。

说明：`GET /api/v1/models` 依赖百炼外部额度接口，耗时约 4~5 秒；后续请求命中 TTL 缓存，手动刷新传 `refresh=1`，查询失败时返回最近一次成功结果。
