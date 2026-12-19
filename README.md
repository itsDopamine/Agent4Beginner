# AI 应用开发学习仓库

从「调通一次大模型 API」到「搭出可管控、可检索、可编排的 Agent」的学习笔记与代码仓库。

- 课程笔记：[AI 应用开发全程笔记（飞书）](https://my.feishu.cn/wiki/PAb6wSNnziRrlEk1PtNcH38LnJZ) · [本地 Markdown 版](docs/AI应用开发全程笔记.md) · [本地 HTML 版](docs/AI应用开发全程笔记.html)
- 配套视频：[黑马程序员 2026 最新版 LangChain + LangGraph 开发实战](https://www.bilibili.com/video/BV178w1z7EHQ)（共 87 集，约 32 小时）
- 课程内容：基于 Python 的 LangChain / LangGraph / LangSmith 技术栈，覆盖 RAG 与 Agent 开发。

仓库同时包含一个可运行的双 Agent 应用：**AI 私人厨师**（上传食材照片或文字描述，返回可执行的菜谱）与**提瓦特考据助手**（基于本地原神资料库的 RAG 问答）。两个 Agent 各自是一个独立的 FastAPI 服务（8001 / 8002），共用同一份 Next.js 前端构建产物。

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
├── backend/                        # Python 后端（FastAPI + LangChain）
│   ├── README.md                   # 后端说明
│   ├── src/
│   │   ├── app/                    # 私厨服务（8001）：agents / api / common / models
│   │   ├── genshin/                # 原神考据服务（8002）：agents / api / rag / common / models / docs / assets
│   │   ├── bailian/                # 百炼额度查询与模型选择 SDK（两个服务共用）
│   │   ├── 00-init.ipynb ~ 10-mcp.ipynb   # 课程 notebook
│   │   └── 07-fastapi.py
│   ├── pyproject.toml  uv.lock
│   └── test.py
├── frontend/                       # Next.js 前端（静态导出）
│   ├── src/
│   │   ├── app/                    # App Router：布局、首页、错误边界、全局样式入口
│   │   ├── components/             # auth / chat / layout / ui，组件样式使用同目录 *.module.css
│   │   ├── styles/                 # 全局共享样式：tokens.css（设计变量）与 base.css（reset）
│   │   ├── config/                 # agents.ts 双 Agent 配置与接口地址
│   │   ├── hooks/                  # useChat 状态机
│   │   ├── services/               # 接口与流式适配（chat / events / images / models / sse / stream）
│   │   └── utils/  types/
│   ├── .env.local.example          # 两个后端地址示例（复制为 .env.local）
│   ├── out/                        # 生成：npm run build 产物，由 FastAPI 托管
│   └── package.json  next.config.ts
├── docs/                           # 完整课程笔记（Markdown / HTML）
└── idoc/                           # 专题笔记与临时文件
```

密钥与模型名放在 `backend/.env`（已忽略，不会提交）；前端接口地址放在 `frontend/.env.local`（参考 `.env.local.example`）。运行时数据都在各服务自己的 `db/` 目录下（已忽略）：私厨会话在 `backend/src/app/db/personal_chief.db`，原神会话在 `backend/src/genshin/db/genshin_chat.db`，向量库在 `backend/src/genshin/db/milvus.db`；删除对应文件即可重置本地数据。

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

原神服务其余配置（`GENSHIN_HYBRID_ENABLED`、`GENSHIN_RERANK_ENABLED`、`GENSHIN_DEFAULT_MODEL`、`MILVUS_URI` 等）都有默认值，需要调整时再写进 `.env`。

打开 `backend/src/00-init.ipynb`，运行单元格即可看到多轮对话示例：先用 OpenAI SDK 构造 `client`，再维护 `messages` 数组把历史对话带回给模型。模型名从 `backend/.env` 的 `QWEN4_MAX_MODEL` 读取，改一处即可全局切换。

进阶模块还会用到（在 `backend/` 下执行；仓库已声明所需的 `langchain-mcp-adapters`、`fastmcp`、`pymilvus`、`milvus-lite`、`jieba`、`mineru` 等依赖，`uv sync` 即可装齐）：

```bash
uv add langchain langchain-deepseek   # 厂商包不能漏，OpenAI 用 langchain-openai
uv add langgraph-checkpoint-sqlite    # 需要数据库持久化记忆时
uv add langchain-mcp-adapters fastmcp # MCP 示例（10-mcp.ipynb）
```

## 运行应用

仓库有两个相互独立的 FastAPI 服务，共用同一份前端：

| 服务 | 目录 | 端口 | 启动入口 |
| --- | --- | --- | --- |
| AI 私人厨师 | `backend/src/app` | 8001 | `app.main:app` |
| 提瓦特考据助手 | `backend/src/genshin` | 8002 | `genshin.main:app` |

后端命令都在 `backend/` 下执行，前端在 `frontend/`（Next.js 开发端口 3000）。

### 方式一：多进程开发（推荐）

```bash
# 终端 1：私厨后端
cd backend
uv sync
uv run uvicorn app.main:app --port 8001 --reload
```

```bash
# 终端 2：原神考据后端（只调试私厨时可不开）
cd backend
uv run uvicorn genshin.main:app --port 8002 --reload
```

```bash
# 终端 3：前端
cd frontend
npm ci
npm run dev
```

打开 <http://localhost:3000>，在侧栏切换「AI 私人厨师 / 提瓦特考据助手」。修改 `frontend/src` 保存即热更新；修改 `backend/src` 后由 `--reload` 自动重启。接口文档：<http://127.0.0.1:8001/docs>、<http://127.0.0.1:8002/docs>。未启动 8002 时私厨不受影响，切到原神 Agent 才会报错。

### 方式二：单端口演示

```bash
cd frontend && npm run build      # 产物固定输出到 frontend/out
cd ../backend && uv run uvicorn app.main:app --port 8001          # 私厨
uv run uvicorn genshin.main:app --port 8002                      # 原神考据（需要时）
```

打开 <http://127.0.0.1:8001>（私厨）或 <http://127.0.0.1:8002>（原神考据）。两个服务的 `main.py` 都直接托管 `frontend/out`（可用 `STATIC_DIR` 环境变量覆盖），不需要复制；但两个 Agent 各自请求自己的 `NEXT_PUBLIC_*` 地址，要同时使用两个 Agent 时两个后端都要运行。此模式下前端改动需重新 build。

### 接口一览

启动后端后可在 `/docs` 查看交互文档。

**AI 私人厨师（8001）**

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/models` | 可选模型与百炼剩余额度（实时查询，约 4~5 秒） |
| POST | `/api/v1/chat/stream` | 流式对话，返回纯文本分片（请求体：`message`、`image_url?`、`thread_id`、`model?`） |
| GET | `/api/v1/chat/sessions` | 历史会话列表（摘要与毫秒时间戳由后端存储，首次调用会回填旧 checkpoint） |
| PATCH | `/api/v1/chat/sessions/{thread_id}` | 重命名会话 |
| DELETE | `/api/v1/chat/sessions/{thread_id}` | 删除会话及其 checkpoint |
| GET | `/api/v1/chat/messages?thread_id=` | 读取会话历史 |
| POST | `/api/v1/images` | 上传图片（请求体为图片字节，后端中转 OSS） |

**提瓦特考据助手（8002）**

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/models` | 可选模型与百炼剩余额度 |
| POST | `/api/v1/chat/stream` | 旧版流式对话，返回纯文本分片 |
| POST | `/api/v1/chat/stream/events` | 结构化 SSE（`thinking` / `text` / `tool_start` / `tool_end` / `usage` / `done` / `error`），前端默认使用 |
| GET | `/api/v1/chat/sessions` | 历史会话列表 |
| PATCH | `/api/v1/chat/sessions/{thread_id}` | 重命名会话 |
| DELETE | `/api/v1/chat/sessions/{thread_id}` | 删除会话及其 checkpoint |
| GET | `/api/v1/chat/messages?thread_id=` | 读取会话历史 |
| POST | `/api/v1/images` | 上传图片（后端中转 OSS） |
| GET | `/api/v1/rag/status` | 知识库状态：collection、schema 版本、embedding 模型、混合检索/重排开关与各素材入库明细 |

`POST /api/v1/images` 只接受 jpg / png / gif / webp，单张不超过 5MB，每个 IP 每分钟最多 20 次；返回的对象为公共读，模型和浏览器直接按 `url` 取图。两个服务各自独立实现这份校验。

会话已改为多会话：会话摘要表（`chat_sessions`）与消息 checkpoint 都由后端 SQLite 统一保存，前端侧栏可新建、切换、重命名、删除，`localStorage` 只记录当前选中的 `thread_id`。

### 原神世界观 Agent（8002）

- 独立包 `backend/src/genshin`，不依赖 `app` 包，共用 `bailian` SDK 与 `backend/.env`；会话存在 `backend/src/genshin/db/genshin_chat.db`，与私厨互不干扰。
- 知识库：`backend/src/genshin/assets/` 下的原始素材经 MinerU 离线解析 → 结构感知切分 → `text-embedding-v4` 向量化与 BM25 稀疏向量写入 Milvus Lite（`backend/src/genshin/db/milvus.db`，collection `genshin_lore_v2`）。在线问答先调用 `retrieve_lore` 做 dense + BM25 混合检索与 RRF 融合，再经 `qwen3-rerank` 重排（失败自动降级为 RRF）；资料库未覆盖时可调用 `web_search` 补充并区分来源。
- 对话上下文支持裁剪中间件（历史轮数、工具结果长度等上限），只压缩发给模型的请求，checkpoint 仍保留完整历史供前端回放。

离线入库与评估（`ingest` 不随服务启动；Milvus Lite 是单进程文件库，入库时不要同时开着 8002 服务）：

```bash
cd backend
uv run python -m genshin.rag.ingest --dry-run   # 只打印计划，不调用外部服务
uv run python -m genshin.rag.ingest             # 解析并写入向量库，支持 --parts / --images / --force / --rebuild
uv run python -m genshin.rag.evaluate           # 检索评估
```

前端在 `frontend/src/config/agents.ts` 中配置两个 Agent 的接口地址与文案；原神会话会展示考据过程面板（思考、工具调用与来源）和回答的 token 用量。知识库缺素材时仍可启动服务，但检索会为空，先看 `/api/v1/rag/status` 与入库日志。设计说明见 `backend/src/genshin/docs/原神世界观Agent-架构设计.md`（个别旧接口已演进，以本文接口表与代码路由为准）。

### 前端接口地址

默认私厨 `http://localhost:8001`、原神 `http://localhost:8002`。需要修改时复制 `frontend/.env.local.example` 为 `.env.local`：

```dotenv
NEXT_PUBLIC_API_BASE=http://localhost:8001
NEXT_PUBLIC_GENSHIN_API_BASE=http://localhost:8002
```

跨机器访问前把地址改成对端可访问的地址；同源部署（FastAPI 托管前端）可留空，请求会走相对路径。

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
- **原神 Agent 请求报错**：确认 8002 服务已启动；若对话正常但回答缺少资料库依据，检查 `/api/v1/rag/status`，多半是 `assets/` 为空或尚未执行入库脚本。入库成功后无需重启服务。
- **Milvus Lite 报错或数据异常**：它是单进程文件库，入库脚本与 8002 服务不要同时打开 `milvus.db`；Windows 上工程路径尽量保持纯 ASCII（避免中文路径导致 FAISS 读写异常）。
- **重排不生效**：`qwen3-rerank` 接口失败或超时会自动降级为 RRF，日志里有告警；可设置 `GENSHIN_RERANK_ENABLED=false` 关闭重排。
- **根目录的 `.venv`**：是目录迁移前遗留，实际依赖在 `backend/.venv`，不要使用或提交。

## 开发约定

改动前先读 [`AGENTS.md`](AGENTS.md)：里面记录了目录职责、改动顺序、验证命令和已知限制。

分支按目录分工：后端开发在 `dev-back`，前端开发在 `dev-front`，`master` 负责集成与根目录文档；同步、合并与跨端功能的顺序见 `AGENTS.md` 的「分支策略」。提交信息使用 `<type>: <中文描述>`（`feat / fix / refactor / build / docs / chore`）。

## 注意事项

- 课程录制于 2025–2026 年，模型名与版本变化很快（如 DeepSeek 从 `chat/reasoner` 换成 `flash/pro`，LangChain 已到 1.5.x）。API 形状可参考，具体名称以官方文档为准。
- 笔记源自 ASR 字幕自动转写，专有名词已按上下文校正，但不排除仍有听错；涉及具体参数值请以官方文档为准。
- 第三方服务（Tavily、MinerU、百炼、Milvus）的免费额度与计费规则会变，动手前先确认当前政策。
- `base_url` 只填域名，不带 `/chat/completions`；密钥不要硬编码，务必通过 `.env` 加载。
