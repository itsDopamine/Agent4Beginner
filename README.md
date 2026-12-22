# AI 应用开发学习仓库

从「调通一次大模型 API」到「搭出可管控、可检索、可编排的 Agent」的学习笔记与代码仓库。

- 课程笔记：[AI 应用开发全程笔记（飞书）](https://my.feishu.cn/wiki/PAb6wSNnziRrlEk1PtNcH38LnJZ) · [本地 Markdown 版](docs/AI应用开发全程笔记.md) · [本地 HTML 版](docs/AI应用开发全程笔记.html)
- 配套视频：[黑马程序员 2026 最新版 LangChain + LangGraph 开发实战](https://www.bilibili.com/video/BV178w1z7EHQ)（共 87 集，约 32 小时）
- 课程内容：基于 Python 的 LangChain / LangGraph / LangSmith 技术栈，覆盖 RAG 与 Agent 开发。

仓库同时包含一个可运行的单应用多能力 Agent 服务（8001）：**通用助手**、**AI 私人厨师**（上传食材照片或文字描述返回菜谱）与**提瓦特考据助手**（基于本地原神资料库的 RAG 问答）。三者共用一个 FastAPI 进程与一条会话，用户可在对话内切换模式（早期历史按模式隔离摘要，近期原文共享）。能力分层与扩展规则见 [idoc/Agent能力分层设计.md](idoc/Agent能力分层设计.md)。

## 技术栈

| 层 | 技术 |
| --- | --- |
| 后端 | Python 3.12 · uv · FastAPI · LangChain / LangGraph · SQLite（SqliteSaver + 会话摘要表） |
| 检索 | Milvus Lite（dense + BM25 混合检索、RRF 融合）· qwen3-rerank 重排 · MinerU 离线解析 |
| 前端 | Next.js 16（静态导出）· React 19 · TypeScript · Tailwind CSS 4 + CSS Modules（共享 tokens/base 在 `src/styles`，组件样式与组件同目录） |
| 外部服务 | 阿里百炼（OpenAI 兼容）· 阿里云 OSS · UAPI 聚合搜索 · MinerU 文档解析 |

## 仓库结构

```text
.
├── README.md                       # 本文件：总览与启动方式
├── AGENTS.md                       # 编码 Agent 的迭代指南（人类也可读）
├── 版本记录.md                     # 里程碑 tag、提交号与归档链接
├── backend/                        # Python 后端（单 FastAPI 应用 + LangChain）
│   ├── README.md                   # 后端说明
│   ├── src/
│   │   ├── app/                    # 唯一 Python 包（src-layout）
│   │   │   ├── main.py             # 唯一 FastAPI 入口（8001）
│   │   │   ├── api/                # HTTP 层：routes/（chat/auth/identity/models/images/rag）+ deps.py
│   │   │   ├── core/               # 共享底座：config/identity/schemas/db/cache/logging/session_store/text
│   │   │   │                        #   + thread_key（用户维度复合键）/ ratelimit（限流）/ errors（超时判定）
│   │   │   ├── services/           # 业务服务：auth/models/orchestrator
│   │   │   ├── agent/              # Agent 能力层：契约/注册表/实现三层 + modes/
│   │   │   ├── rag/                # RAG 基础能力：profile 注册/素材适配器/全量增量策略/向量库/工具工厂
│   │   │   ├── domains/            # 领域资产：chef（图片上传）、genshin（考据声明与 retrieve_lore 绑定）
│   │   │   └── infrastructure/     # 外部 SDK：bailian（额度查询与模型选择）
│   │   └── data/                   # 运行时数据（不提交）：sessions.db / accounts.db / genshin_lore/ / legacy/
│   ├── tutorials/                  # 课程 notebook（00-init ~ 10-mcp）
│   ├── assets/                     # 静态素材
│   ├── scripts/                    # migrate_unify.py / migrate_user_scope.py 等一次性脚本
│   ├── tests/                      # 标准库 unittest 测试（181 个用例）
│   ├── pyproject.toml  uv.lock     # 依赖（含 ruff / mypy 配置与 dev 分组）
│   └── .env                        # 密钥与模型名（不提交）
├── frontend/                       # Next.js 前端（静态导出）
│   ├── src/
│   │   ├── app/                    # 路由 + 特殊文件；业务组件按域就近放在路由段下
│   │   │   ├── layout.tsx          # 根布局：挂载 AuthProvider + ChatProvider（跨路由常驻）
│   │   │   ├── page.tsx            # 默认入口 / → 重定向到 /chat
│   │   │   ├── chat/               # 路由 /chat：page + ChatProvider + components/hooks/services/utils
│   │   │   ├── settings/           # 独立设置页 /settings：page + components/SettingsPage
│   │   │   ├── components/         # 账号域全局组件：AuthProvider.tsx + AuthDialog/
│   │   │   ├── loading.tsx         # 全局加载态
│   │   │   └── error / global-error / not-found / globals.css / status.module.css
│   │   ├── components/             # 跨路由通用组件（有 tsx+css 才建文件夹 + index.ts）
│   │   │   └── IconButton/ ModelSelector/ ProcessPanel/ SourceItem/ RecipeCard/
│   │   ├── styles/                 # 全局共享样式：tokens.css（设计变量）与 base.css（reset）
│   │   ├── config/                 # api.ts（后端地址）+ agents.ts（模式）+ routes.ts（账户路由）
│   │   ├── hooks/                  # 通用 hook：useAutoScroll（泛型虚拟滚动）
│   │   ├── services/               # 全局请求：http/auth/identity/models/images（chat 专属在 app/chat/services）
│   │   ├── utils/                  # 全局纯工具：sse/cleanSnippet/classes/format/uuid/storage
│   │   └── types/                  # auth/chat + 通用类型 model/process/recipe
│   ├── .env.local.example          # 后端地址示例（复制为 .env.local）
│   ├── out/                        # 生成：npm run build 产物，由 FastAPI 托管
│   └── package.json  next.config.ts
├── docs/                           # 完整课程笔记（Markdown / HTML）
└── idoc/                           # 专题笔记与临时文件
```

密钥与模型名放在 `backend/.env`（已忽略，不会提交）；前端接口地址放在 `frontend/.env.local`（参考 `.env.local.example`）。运行时数据都在 `backend/src/data/`（已忽略）：统一会话库 `sessions.db`、账号库 `accounts.db`、RAG 向量库与缓存 `genshin_lore/`、迁移源旧库归档 `legacy/`；删除对应文件即可重置本地数据。

## 版本与归档

发版时三处代码版本号保持一致：`backend/pyproject.toml`、`backend/src/app/main.py`、`frontend/package.json`（锁文件随之更新）。

- 当前版本、每个里程碑的 tag、提交号与下载链接：[版本记录.md](版本记录.md)（以该表为准）

## 学习路线

笔记按「能力栈」组织，每节保留课程集号和时间戳，点击集号即可跳到对应视频。

| 模块 | 集号 | 核心内容 | 学完能做到 |
| --- | --- | --- | --- |
| [00 课程地图](docs/AI应用开发全程笔记.md) | [00–12](https://www.bilibili.com/video/BV178w1z7EHQ?p=1) | 课程版本陷阱、整体能力栈 | 判断一门 LangChain 课是不是旧的 |
| [01 AI 通识地基](docs/AI应用开发全程笔记.md) | [00–12](https://www.bilibili.com/video/BV178w1z7EHQ?p=1) | 神经网络、Token/向量/注意力、模型能力边界、API 规范、SDK、环境搭建 | 调通任意一家模型 API |
| [02 LangChain 入门](docs/AI应用开发全程笔记.md) | [13–27](https://www.bilibili.com/video/BV178w1z7EHQ?p=14) | 模型、消息、提示词、工具、记忆五大件；AI 私厨案例 | 交付带工具和记忆的 Agent |
| [03 Agent 进阶](docs/AI应用开发全程笔记.md) | [28–42](https://www.bilibili.com/video/BV178w1z7EHQ?p=29) | context / state / store、中间件、人机交互、MCP、多智能体 | 做可管控、可审计的业务 Agent |
| [04 RAG 全链路](docs/AI应用开发全程笔记.md) | [43–69](https://www.bilibili.com/video/BV178w1z7EHQ?p=44) | 文档加载与切分、向量化、Milvus、混合检索、Rerank、2-Step/Agentic RAG | 做企业知识库问答 |
| [05 LangGraph](docs/AI应用开发全程笔记.md) | [70–86](https://www.bilibili.com/video/BV178w1z7EHQ?p=71) | StateGraph、条件分支、记忆、ToolNode、workflow 模式 | 做流程确定、可回滚的复杂系统 |
| [06–08 速查与复盘](docs/AI应用开发全程笔记.md) | — | API 速查表、高频踩坑清单、十道自测题与后续练习 | 复习与排错 |

> 课程的分水岭在**第 28 集**：之前是「用」LangChain，之后开始拆它的运行时（context / state / middleware / graph）。只学前半段能写 demo，学完后半段才知道 demo 在线上为什么崩。

## 快速开始

前提：安装 Python 3.12、[uv](https://docs.astral.sh/uv/)；运行前端还需要 Node.js 20.9+ 与 npm。

```bash
cd backend
uv sync
uv run jupyter notebook
```

在 `backend/` 下创建 `.env`（已忽略，不会提交），按你使用的模型服务商填写：

```dotenv
# 百炼兼容模式
DASHSCOPE_API_KEY=你的API密钥
DASHSCOPE_BASE_URL=模型服务商的OpenAI兼容模式地址

# 模型名（仅使用控制台可用模型，代码中统一用 os.getenv 读取）
QWEN4_MAX_MODEL=qwen4-max
DEEPSEEK_MODEL=deepseek-v4.1-flash
QWEN_MT_FLASH_MODEL=qwen-mt-flash
QWEN_OMNI_MODEL=qwen3.5-omni-plus
DECISION_MODEL=decision-model

# Ollama 本地模型（本地例外，不在百炼列表中）
OLLAMA_MODEL=mimo-v2.6

# 图片上传（阿里云 OSS，后端中转）
OSS_ACCESS_KEY_ID=你的AccessKeyId
OSS_ACCESS_KEY_SECRET=你的AccessKeySecret
OSS_BUCKET=你的Bucket
OSS_REGION=cn-shanghai

# 原神 Agent 联网搜索（可选，web_search 工具）
UAPIS_API_URL=https://uapis.cn/api/v1/search/aggregate
UAPIS_API_KEY=可留空

# 原神知识库离线入库（仅 ingest 脚本需要 MinerU 解析时使用）
MINERU_TOKEN=你的MinerUToken
```

通用 RAG 配置（`RAG_HYBRID_ENABLED`、`RAG_RERANK_ENABLED`、`MILVUS_URI` 等）都有默认值，需要调整时再写进 `.env`；考据域专用配置见 `GENSHIN_*`。

打开 `backend/src/00-init.ipynb`，运行单元格即可看到多轮对话示例：先用 OpenAI SDK 构造 `client`，再维护 `messages` 数组把历史对话带回给模型。模型名从 `backend/.env` 的 `QWEN4_MAX_MODEL` 读取，改一处即可全局切换。

进阶模块还会用到（在 `backend/` 下执行）。课程 notebook（`10-mcp.ipynb` 等）与本地工具链所需的 `langchain-mcp-adapters`、`fastmcp`、`notebook`、`ipykernel` 已放在 **`dev` 依赖组**，`uv sync` 会一并装好；运行时的 `pymilvus`、`milvus-lite`、`jieba`、`mineru` 仍是主依赖：

```bash
uv add langchain langchain-deepseek   # 厂商包不能漏，OpenAI 用 langchain-openai
uv add langgraph-checkpoint-sqlite    # 需要数据库持久化记忆时
uv add --dev langchain-mcp-adapters fastmcp   # MCP 示例（10-mcp.ipynb）
```

## 运行应用

仓库只有一个 FastAPI 服务（8001），承载通用 / 私厨 / 考据三种模式；前端共用同一份构建产物。后端命令都在 `backend/` 下执行，前端在 `frontend/`（Next.js 开发端口 3000）。

| 服务 | 目录 | 端口 | 启动入口 |
| --- | --- | --- | --- |
| Agent0 单应用 | `backend/src/app/main.py` | 8001 | `app.main:app` |

### 方式一：开发模式（推荐）

```bash
# 终端 1：后端（单应用）
cd backend
uv sync
uv run python -m uvicorn app.main:app --port 8001 --reload
```

```bash
# 终端 2：前端
cd frontend
npm ci
npm run dev
```

打开 <http://localhost:3000>，在对话内切换「通用 / AI 私人厨师 / 提瓦特考据助手」（同一会话续接历史）。侧栏左下角点击头像进入 **个人中心 `/settings`**：独立全屏设置页，查看账号资料、会话统计与当前偏好，登录后可以改名、改密码，顶部可返回对话。设置页与对话页共用同一份会话状态，切换不丢历史。账户路由常量见 `frontend/src/config/routes.ts`。修改 `frontend/src` 保存即热更新；修改 `backend/src` 后由 `--reload` 自动重启。接口文档：<http://127.0.0.1:8001/docs>。

### 方式二：单端口演示

```bash
cd frontend && npm run build      # 产物固定输出到 frontend/out
cd ../backend && uv run python -m uvicorn app.main:app --port 8001
```

打开 <http://127.0.0.1:8001>。`app/main.py` 直接托管 `frontend/out`（可用 `STATIC_DIR` 环境变量覆盖），不需要复制；三种模式共用同一后端地址。此模式下前端改动需重新 build。

### 接口一览

启动后端后可在 `/docs` 查看交互文档。所有模式共用以下路由：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/models` | 可选模型与百炼剩余额度（实时查询，约 4~5 秒） |
| POST | `/api/v1/chat/stream` | 对话流式接口（兼容旧客户端，模式按 `stream_kind` 决定返回形态） |
| POST | `/api/v1/chat/stream/events` | 结构化 SSE（`thinking` / `text` / `tool_start` / `tool_end` / `usage` / `done` / `error`），三种模式统一使用。请求体：`message`、`thread_id`、`agent?`、`model?`、`image_url?`、`regenerate?`、`enable_thinking?` |
| GET | `/api/v1/chat/sessions` | 历史会话列表（跨模式，按 agent 标签区分消息） |
| PATCH | `/api/v1/chat/sessions/{thread_id}` | 重命名会话 |
| DELETE | `/api/v1/chat/sessions/{thread_id}` | 删除会话及其 checkpoint |
| GET | `/api/v1/chat/messages?thread_id=` | 读取会话历史（含全部模式消息） |
| PATCH | `/api/v1/auth/me` | 修改用户名（需登录；请求体 `username`，返回新账号信息） |
| POST | `/api/v1/auth/password` | 修改密码（需登录；请求体 `current_password` / `new_password`，当前登录态保持有效） |
| POST | `/api/v1/images` | 上传图片（请求体为图片字节，后端中转 OSS） |
| GET | `/api/v1/rag/status` | 默认 `genshin` 知识库状态（`/api/v1/rag/{rag_id}/status` 可查任意实例）：collection、schema 版本、embedding 模型、混合检索/重排开关与各素材入库明细 |

`POST /api/v1/images` 只接受 jpg / png / gif / webp，单张不超过 5MB；上传需要身份（游客身份也可），按 **IP + 用户**双维度限流（默认每 IP 20 次/分钟、每用户 30 次/分钟），返回的对象为公共读，模型和浏览器直接按 `url` 取图。

会话模型：一个 `thread_id` 一条会话，可在对话内切换模式；消息与摘要带 `agent` 标签（`general`/`chef`/`genshin`），早期历史只注入当前模式摘要，近期原文跨模式共享。**用户维度是存储层的第一约束**：checkpoint / writes 的键是「用户 + 会话」复合键，业务表主键也带 `user_id`，因此别的用户即便知道你的 `thread_id` 也读不到你的会话。能力分层与新增模式步骤见 [idoc/Agent能力分层设计.md](idoc/Agent能力分层设计.md)。

### 提瓦特考据模式

- RAG 引擎是基础能力（`backend/src/app/rag/`），考据域只保留 profile 兼容与 `retrieve_lore` 工具绑定（`backend/src/app/domains/genshin/`），HTTP 路由收敛在 `backend/src/app/api/routes/rag.py`。RAG 数据默认为 `backend/src/data/genshin_lore/`（Milvus Lite 本地库；素材目录、索引与清单路径可由 `GENSHIN_ASSETS_DIR` / `GENSHIN_DB_DIR` / `GENSHIN_RAG_MANIFEST` 覆盖），与统一会话库同进程不同文件。
- 知识库：原始素材经 MinerU 离线解析 → 结构感知切分 → `text-embedding-v4` 向量化与 BM25 稀疏向量写入 Milvus Lite（`backend/src/data/genshin_lore/milvus.db`，collection `genshin_lore`）。在线问答先调用 `retrieve_lore` 做 dense + BM25 混合检索与 RRF 融合，再经 `qwen3-rerank` 重排（失败自动降级为 RRF）；资料库未覆盖时可调用 `web_search` 补充并区分来源。
- 对话上下文支持裁剪中间件（历史轮数、工具结果长度等上限），只压缩发给模型的请求，checkpoint 仍保留完整历史供前端回放。

离线入库与评估（`ingest` 不随服务启动；Milvus Lite 是单进程文件库，入库时不要同时开着 8001 服务）：

```bash
cd backend
PYTHONPATH=src uv run python -m app.rag.ingest --rag-id genshin --dry-run                   # 只打印计划，不调用外部服务
PYTHONPATH=src uv run python -m app.rag.ingest --mode incremental                          # 增量：按指纹处理新增/变更/删除
PYTHONPATH=src uv run python -m app.rag.ingest --mode full                                 # 全量：原地重建当前 collection
PYTHONPATH=src uv run python -m app.rag.ingest --mode full --collection genshin_lore_v2    # 蓝绿：写新库后切换活跃指针
PYTHONPATH=src uv run python -m app.rag.ingest --assets-dir F:/lore/assets                 # 素材目录可配置
PYTHONPATH=src uv run python -m app.domains.genshin.rag.evaluate                           # 考据检索评估
```

一个知识库实例 = 一份 `RagProfile`（`RAG_PROFILES` 声明实例，`RAG_<ID>_*` 覆盖路径与维护权限，`GENSHIN_*` 映射为 `genshin` 实例保持零迁移）。素材来源由 `manifest.json` 声明（无清单时自动扫描素材目录），支持 pdf / 图片 / txt / md / docx / pptx / xlsx / 网页 URL；新增格式只需注册 `SourceAdapter`，新增 Agent 接入 RAG 只需增加 profile 并用 `build_retrieve_tool(rag_id, name, description)` 绑定工具，不改入库主流程。旧参数 `--parts` / `--images` / `--force` / `--rebuild` 仍兼容，`--rebuild` 等价于 `--mode full`。

在线维护接口默认关闭：旧路径 `POST /api/v1/rag/update|reload` 等价于 `genshin`，新路径按实例参数化为 `/api/v1/rag/{rag_id}/status|update|reload`。开启需 `GENSHIN_RAG_ONLINE_UPDATE=1`（或其它实例的 `RAG_<ID>_ONLINE_UPDATE=1`）且账号命中对应白名单，前端设置页入口另需 `NEXT_PUBLIC_RAG_ONLINE_UPDATE=true`；多实例可通过 `NEXT_PUBLIC_RAG_PROFILES=genshin,recipe` 在维护卡片中切换。

前端在 `frontend/src/config/agents.ts` 中配置各模式文案；会话会展示考据过程面板（思考、工具调用与来源）和回答的 token 用量。输入区提供「深度思考」开关（默认开启，选择持久化到本地），关闭后模型直接作答、不再先推理；这是请求级参数，与"是否展示思考过程"是两件事。供应商参数映射集中在后端 `backend/src/app/agent/models/params.py` 的 `map_request_params()`，更换模型网关只需改这一处。知识库缺素材时仍可启动服务，但检索会为空，先看 `/api/v1/rag/status` 与入库日志。设计说明见 `idoc/原神世界观Agent-架构设计.md`（历史方案，个别旧接口已演进，以本文接口表与代码路由为准）。

### 前端接口地址

三种模式共用一个后端地址 `http://localhost:8001`。需要修改时复制 `frontend/.env.local.example` 为 `.env.local`：

```dotenv
NEXT_PUBLIC_API_BASE=http://localhost:8001
```

未设置时前端按当前页面主机 + 8001 自动拼接；跨机器访问前把地址改成对端可访问的地址；同源部署（FastAPI 托管前端）可显式留空，请求会走相对路径。

## 笔记怎么用

1. **第一遍**：只看每节的「一句话结论」和对比表，建立地图。
2. **第二遍**：跟着代码块敲；报错先查笔记第 7 节「高频踩坑清单」。
3. **复习**：只看时间戳和加粗的 API 名，能回忆起上下文就算过。
4. **回看视频**：每节标题的集号就是该集链接；带 ▶ 的时间码是需要看画面才懂的地方（界面操作、报错现场、实测对比）。

几个贯穿全课的结论：

- **大模型应用 = 模型推理/生成能力 + 传统编程的精确计算与控制能力**。模型服务端无状态，历史由客户端的 `messages` 维护。
- **context / state / store 三者作用域不同**：分别是单次调用的身份、会话内的状态、跨会话的偏好。
- **建库和查询必须用同一个向量模型**，不同模型的向量空间不可比。
- **LangGraph 的 state 默认更新语义是覆盖**；列表累加、字典合并、并行写同一字段时必须自定义 reducer，路由函数要标 `Literal`。
- **1.x 之后 LangChain 已放弃「链」的设计**：判断课程新旧，看它还在不在讲 chain。

## 常见问题

- **curl 访问本地返回 502 / upstream connect failed**：终端设置了 `HTTP_PROXY`，请求被代理拦截。用 `curl --noproxy '*' ...`，或把 `127.0.0.1,localhost` 加入 `NO_PROXY`。
- **模型列表一直「加载中」**：`/api/v1/models` 会实时查百炼额度，通常 4~5 秒；网络受限时模型选择器会为空，但不影响其他页面渲染。
- **8001 打不开页面**：先执行 `cd frontend && npm run build`，确认 `frontend/out` 存在；单端口模式下改前端必须重新构建。
- **不要用 `npm start`**：`output: "export"` 下 Next.js 会直接报错，请用 FastAPI 托管，或任意静态文件服务器。
- **npm ci 失败**：多为网络或镜像问题，配置 npm 镜像后重试；不要把 `node_modules` 提交进仓库。
- **上传图片返回 502**：看后端日志里的 OSS 报错。`OSS_REGION` 与桶所在地域不一致会报 403（must be addressed using the specified endpoint）；桶禁止公共访问时，对象级 `public-read` 也会失败。
- **考据模式回答缺少资料库依据**：检查 `/api/v1/rag/status`，多半是素材为空或尚未执行入库脚本。入库成功后无需重启服务。
- **Milvus Lite 报错或数据异常**：它是单进程文件库，入库脚本与 8001 服务不要同时打开 `milvus.db`；建议错峰入库，或在全量更新时写入新 collection 再切换，并通过 `POST /api/v1/rag/reload` 让在线服务重连（需开启 `GENSHIN_RAG_ONLINE_UPDATE`）。
- **重排不生效**：`qwen3-rerank` 接口失败或超时会自动降级为 RRF，日志里有告警；可设置 `RAG_RERANK_ENABLED=false` 关闭重排。
- **根目录的 `.venv`**：是目录迁移前遗留，实际依赖在 `backend/.venv`，不要使用或提交。

## 开发约定

改动前先读 [`AGENTS.md`](AGENTS.md)：里面记录了目录职责、改动顺序、验证命令和已知限制。

后端质量闸门（与 `.github/workflows/ci.yml` 一致）：

```bash
cd backend
uv run ruff check .                                                   # lint
uv run mypy                                                          # 类型检查
PYTHONPATH=src uv run python -m unittest discover -s tests -p 'test_*.py'   # 单测
```

分支按目录分工：后端开发在 `dev-back`，前端开发在 `dev-front`，`master` 负责集成与根目录文档；同步、合并与跨端功能的顺序见 `AGENTS.md` 的「分支策略」。提交信息使用 `<type>: <中文描述>`（`feat / fix / refactor / build / docs / chore`）。

后端在 2026-12-21 做过一次全面审查（19 项问题，含 3 项 P0），已全部修复：问题清单、影响评估与修复状态见 [idoc/后端代码审查报告与修复记录.md](idoc/后端代码审查报告与修复记录.md)。

## 注意事项

- 课程录制于 2025–2026 年，模型名与版本变化很快（如 DeepSeek 从 `chat/reasoner` 换成 `flash/pro`，LangChain 已到 1.5.x）。API 形状可参考，具体名称以官方文档为准。
- 笔记源自 ASR 字幕自动转写，专有名词已按上下文校正，但不排除仍有听错；涉及具体参数值请以官方文档为准。
- 第三方服务（Tavily、MinerU、百炼、Milvus）的免费额度与计费规则会变，动手前先确认当前政策。
- `base_url` 只填域名，不带 `/chat/completions`；密钥不要硬编码，务必通过 `.env` 加载。
