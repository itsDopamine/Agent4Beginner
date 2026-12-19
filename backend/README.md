# 后端（FastAPI + LangChain）

包含两个可同时运行的 Agent 服务与课程 notebook：私厨 Agent（`app`，默认 8001）和原神世界观考据 Agent（`genshin`，默认 8002）。仓库总览与开发方式见根目录的 [README](../README.md)。

## 目录职责

```text
backend/
├── src/
│   ├── app/                  # 私厨服务：agents / api/v1（chat、models、images）
│   ├── genshin/              # 原神考据服务：agents / api/v1（chat、models、rag）/ rag / docs
│   ├── shared/               # 两个服务共用的与业务无关能力
│   │   ├── identity.py       # 匿名 HttpOnly Cookie 身份、CORS 白名单、GET /api/v1/identity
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

## 身份与会话隔离

- 两个服务共用 Cookie 名 `agent0_uid`：服务端签发/校验 UUID v4，属性 `Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000`；同 host 不同端口共享身份。
- 前端启动时先调用 `GET /api/v1/identity` 建立 Cookie，之后所有请求带 `credentials: "include"`。
- `chat_sessions`/`session_messages`/`thread_summaries` 均按 `user_id` 隔离；读取、重命名、删除、发消息、重新生成先校验归属，不存在或属于他人统一返回 404。
- 旧库迁移：`chat_sessions` 旧行标记 `user_id='legacy'`，每个服务首个有效访问者自动继承一次（`app_meta` 记录 `legacy_claimed_at`）。
- CORS 使用白名单 + 凭证：默认允许 localhost/127.0.0.1 的 3000/8001/8002；跨机器访问在 `.env` 配置 `CORS_ORIGINS`（逗号分隔）；HTTPS 部署可设 `COOKIE_SECURE=1`。
- 匿名 Cookie 只是隔离凭证而非登录，清 Cookie 即新身份，不能跨设备恢复。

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

- `uv run python -m unittest discover -s tests`：覆盖匿名 Cookie/CORS、旧数据继承、会话隔离与搜索转义、滚动摘要增量化与失败回退、检索缓存与来源结构、`stream_events` 正常/取消/超时/上限、重新生成、模型列表缓存等。
- 导入与静态目录检查：
  `uv run python -c "import app.main, genshin.main"`
  `uv run python -c "import app.main as m; print(m.static_dir)"`
- 接口冒烟：启动 8001 与 8002 后，用两个 cookie jar 访问 `/api/v1/identity`、`/api/v1/chat/sessions`，确认跨用户读取 `/api/v1/chat/messages` 返回 404，原神服务无 `/api/v1/images`，`/api/v1/rag/status` 含 `cache` 统计。

说明：`GET /api/v1/models` 依赖百炼外部额度接口，耗时约 4~5 秒；后续请求命中 TTL 缓存，手动刷新传 `refresh=1`，查询失败时返回最近一次成功结果。
