# 原神世界观 Agent 架构设计

> 文档定位：描述原神世界观 Agent 的目标架构，包括组件划分、职责边界、关键流程、接口与数据契约、非功能约束和关键架构决策，用于指导实现、联调与后续演进。本文不记录实现进度、缺陷清单与提交历史。

> [!warning] 历史方案（2026-12-20 起已演进）
> 本文描述的是「原神独立服务（8002）」阶段的设计。**当前代码已是单应用多模式架构**：唯一入口 `backend/src/app/main.py`（8001），Agent 能力层在 `app/agent/`（契约/注册表/实现三层）、模式在 `app/agent/modes/`、领域资产在 `app/domains/`，会话统一到 `src/data/sessions.db`。文中目录/端口/接口以 `README.md`、`backend/README.md` 与 `idoc/Agent能力分层设计.md` 为准，此处保留原文仅作历史参考。

## 1. 背景与目标

现有仓库只有一个「AI 私人厨师」Agent：后端 `backend/src/app`（FastAPI + LangChain/LangGraph），前端 `frontend` 单页聊天。本次新增一个**原神世界观 Agent**，目标如下：

1. 在 `backend/src/genshin/` 下新建一个**独立后端服务**，具备与原 Agent 相当的基本能力：流式对话、会话历史（含重命名、搜索、删除、重新生成）、模型列表；原神服务不提供图片上传。
2. 新增 RAG 能力：以 `backend/src/genshin/assets/` 下的原始资料为知识源，经切分、向量化后写入向量库，问答时检索增强。
3. 前端改造为**可在两个 Agent 间自由切换**的单页应用，切换时各自保留会话状态。
4. 多人试用时按匿名 Cookie 隔离各自历史，旧本地历史在升级后由首位访问者继承一次。
5. 在线问答链路不调用 OCR；素材未变化时不重复解析和向量化；相同检索查询复用进程内缓存。

约束条件：

- 素材为 1 个扫描型 PDF 与 3 张 PNG（密集表格、长任务表、人物关系图）；PDF 文本层不可直接用于切分。
- 仓库已有 LangChain / LangGraph / DashScope 兼容接口调用能力，`backend/.env` 中已有 `MINERU_TOKEN` 等凭证。
- 原服务的旧流式接口存在协议名不副实的历史包袱（`text/event-stream` 但传输裸文本分片）；原神服务新增结构化 SSE 事件接口 `/chat/stream/events` 并保留旧 `/chat/stream` 兼容，私厨服务本轮保持旧协议。
- 前端为 Next.js 静态导出（`output: "export"`），不能依赖服务端特性；跨端口携带 Cookie 依赖同 host（`localhost` 或 `127.0.0.1` 保持一致）。

## 2. 总体架构

```mermaid
flowchart LR
    Browser[浏览器 :3000 / 8001 / 8002]

    subgraph SharedPkg[共享包 backend/src/shared]
        Identity[identity.py<br/>匿名 Cookie / CORS / 旧数据继承]
        Store[session_store.py<br/>会话摘要 / 搜索索引 / 用户隔离 / 滚动摘要]
        Cache[cache.py<br/>TTL + LRU 缓存]
    end

    subgraph Chef[私厨服务 backend/src/app · :8001]
        ChefAPI[app.main]
        ChefRoutes[chat / models / images / identity]
        ChefAgent[personal_chief Agent]
        ChefWeb[web_search]
        ChefDB[(SQLite checkpoints)]
        ChefShared[(会话摘要 SQLite)]
        ChefAPI --> ChefRoutes --> ChefAgent
        ChefAgent --> ChefWeb
        ChefAgent --> ChefDB
        ChefRoutes --> ChefShared
    end

    subgraph Genshin[原神服务 backend/src/genshin · :8002]
        GAPI[genshin.main]
        GRoutes[chat / models / rag / identity]
        GAgent[genshin_lore Agent + 上下文中间件]
        Tools[retrieve_lore / web_search]
        Retriever[retriever + 检索缓存]
        Emb[embeddings]
        Rerank[rerank]
        Milvus[(Milvus 向量库 v2<br/>dense + BM25 sparse)]
        GDB[(独立 SQLite checkpoints + 会话摘要)]
        Assets[(assets 原图)]

        GAPI --> GRoutes
        GRoutes --> GAgent
        GAgent --> Tools
        GAgent --> GDB
        Tools --> Retriever
        Retriever --> Cache
        Retriever --> Emb
        Retriever --> Milvus
        Retriever --> Rerank
        Rerank --> DashScope
    end

    subgraph Shared[共享依赖]
        Bailian[bailian 共享包]
        Env[backend/.env]
        FrontendOut[frontend/out 静态产物]
    end

    subgraph External[外部服务]
        DashScope[DashScope 兼容接口<br/>LLM / Embedding / 多模态 / 重排]
        MinerU[MinerU 云 OCR]
        UAPIS[UAPIS 聚合搜索]
        OSS[阿里云 OSS]
    end

    subgraph Offline[离线入库 CLI · 非运行时]
        Ingest[ingest]
        Hash[文件/分卷 SHA-256 + 解析缓存 + 状态 v2]
        Parse[MinerU OCR（分卷 ≤200 页）/ 多模态转写]
        Split[结构感知切分]
        Emb2[embeddings]
        Ingest --> Hash
        Hash -->|解析缓存未命中| Parse
        Hash -->|缓存命中| Skip[复用解析文本]
        Parse --> Split
        Skip --> Split
        Split --> Emb2 --> Milvus
        Assets -.输入.-> Ingest
    end

    Browser -->|chef| ChefAPI
    Browser -->|genshin| GAPI
    GAPI -.静态托管.-> FrontendOut
    ChefAPI -.静态托管.-> FrontendOut
    GRoutes --> Bailian
    ChefRoutes --> Bailian
    ChefRoutes -.图片中转.-> OSS
    GRoutes --> Identity
    ChefRoutes --> Identity
    GRoutes --> Store
    ChefRoutes --> Store
    GAPI --> Cache
    ChefRoutes --> Cache
    GAgent --> DashScope
    Tools --> UAPIS
    Ingest --> MinerU
    Ingest --> DashScope
    Env -.配置.-> Chef
    Env -.配置.-> Genshin
```

设计要点：

- 两个后端服务**独立进程、独立端口**，互不 import 对方服务代码；`genshin` 可复用共享包 `bailian`（百炼额度与模型选择），两个服务共用 `backend/src/shared`（匿名身份、会话存储接口、缓存）、`backend/.env` 与 `frontend/out`。
- 原神服务的会话存储与原服务**物理隔离**（各自独立的 SQLite 文件与向量库），避免 `thread_id` 串台；但同一浏览器通过共享 Cookie `agent0_uid` 在两个服务中拥有同一个匿名身份。
- 在线链路只依赖向量库；OCR 与多模态转写只出现在离线入库 CLI 中，服务启动与问答请求不触发任何解析任务。
- 向量库、会话库、入库状态与缓存均属于原神服务自有数据，不写入私厨服务的数据文件。
- 原神问答为异步流式（`agent.astream`），支持客户端断开取消并清理不完整状态，上下文由「LLM 滚动摘要 + 最近原文 + 当前轮」混合组装。

### 2.1 外部依赖与数据边界

| 依赖 / 数据 | 使用方 | 说明 |
| --- | --- | --- |
| `assets/` 原始素材 | 离线入库 CLI、`/assets` 接口 | 知识源，只读；素材变化通过内容哈希感知 |
| Milvus 向量库 | 入库 CLI（写）、retriever（读） | 由素材派生的检索索引，可重建；本地 Milvus Lite 或远程 Standalone |
| `ingest_state.json` / `ingest_cache/` | 离线入库 CLI | 解析缓存与增量状态，可清理后重建 |
| 会话 SQLite（checkpoints + 会话摘要） | Agent / chat 路由 | 用户对话状态与侧栏摘要/搜索索引/滚动摘要；原神与私厨各自独立文件 |
| 匿名身份 Cookie（`agent0_uid`） | 两个服务的 IdentityMiddleware | 不透明随机 UUID，仅用于会话隔离；同 host 不同端口共享 |
| 进程内缓存（TTL + LRU） | 原神检索缓存、模型列表缓存 | 检索 hits 模型列表查询结果；重启自动清空 |
| DashScope 兼容接口 | Agent、摘要模型、embedding、多模态转写、重排 | 对话模型、滚动摘要模型、embedding 模型、关系图转写模型与 `qwen3-rerank` 重排统一走此接口 |
| MinerU | 仅离线入库 CLI | PDF 分卷与表格图的结构化解析 |
| UAPIS 搜索 | `web_search` 工具 | 知识库未覆盖问题的联网补充 |

## 3. 模块划分与职责

```text
backend/src/genshin/
├── main.py                    # FastAPI 实例、身份中间件、CORS 白名单、路由挂载、静态托管
├── common/
│   ├── config.py              # 路径、.env、模型/上下文/缓存/上限配置
│   ├── logger.py              # 与原服务同风格的日志
│   └── session_store.py       # 兼容转发：共享实现位于 shared.session_store
├── models/
│   └── schemas.py             # ChatRequest（含 regenerate）/ ModelOption / SessionRenameRequest
├── agents/
│   ├── chat_model.py          # ChatDashScope：保留思考字段的兼容封装
│   ├── context.py             # 上下文混合组装 + LLM 滚动摘要中间件
│   └── genshin_lore.py        # Agent、工具、异步 checkpointer、stream_events、重新生成
├── api/v1/
│   ├── chat.py                # /chat/stream、/chat/stream/events、会话列表/重命名/删除、消息
│   ├── models.py              # /models（TTL 缓存 + 刷新 + 能力排除 + 旧值回退）
│   └── rag.py                 # /rag/status（含检索缓存统计）
├── rag/
│   ├── loaders.py             # PDF 分卷解析、图片解析/转写、缓存读写与有效性校验
│   ├── splitters.py           # Markdown/表格/关系图切分
│   ├── embeddings.py          # 兼容接口的 embedding 封装
│   ├── vectorstore.py         # collection v2、BM25+混合检索、按主键删除、状态
│   ├── rerank.py              # qwen3-rerank 重排调用与降级
│   ├── retriever.py           # 混合召回 → RRF → 重排 → 带来源上下文/结构化来源/检索缓存
│   ├── ingest.py              # 离线入库 CLI
│   └── evaluate.py            # 离线检索评估（禁用缓存，保证模式对比公平）
├── docs/                      # 架构设计文档
├── assets/                    # 原始素材（知识源）
└── db/                        # 运行时数据：向量库、会话库、入库状态与缓存（不提交）

backend/src/shared/
├── identity.py                # 匿名 Cookie 签发/校验、CORS 辅助、GET /api/v1/identity
├── session_store.py           # 会话摘要、消息搜索索引、用户隔离、旧数据继承、滚动摘要
└── cache.py                   # 线程安全 TTL + LRU 缓存与命中统计
```

分层规则：

- **API 层**（`api/v1/`）只做协议适配、参数校验与响应封装，不承载业务逻辑。
- **Agent 层**（`agents/`）组织系统提示词、工具集合、上下文中间件、会话 checkpointer 与流式事件；通过工具调用 `rag/retriever`。
- **RAG 层**（`rag/`）分为在线检索（`embeddings` + `vectorstore` + `rerank` + `retriever`）与离线入库（`loaders` + `splitters` + `ingest`）两部分，另提供离线评估脚本 `evaluate`；在线代码不得 import `loaders`/`ingest`，保证问答链路不触发 OCR。
- **共享层**（`shared/`）与业务无关，不 import `app` 或 `genshin`，供两个服务复用。原神专用能力（上下文裁剪、RAG、Agent 提示词）仍保留在 `genshin/`。
- **公共层**（`common/`）集中路径推导、环境变量加载、日志初始化。
- **数据层**（`db/`）只存运行时产物，通过 `.gitignore` 排除，不进入版本库。

## 4. 关键流程

### 4.1 在线问答

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as 前端
    participant A as 原神 Agent
    participant C as 上下文中间件
    participant R as retriever + 缓存
    participant M as Milvus
    participant L as 大模型

    U->>F: 提问 / 重新生成 / 停止
    F->>A: POST /api/v1/chat/stream/events（Cookie 身份）
    A->>A: 校验会话归属、记录用户消息（regenerate 时回退尾部）
    A->>C: 每次模型调用前组装上下文
    C->>C: LLM 滚动摘要（仅旧轮次溢出时增量更新）+ 最近 N 轮原文
    A->>R: retrieve_lore(query)
    R->>R: 缓存命中直接返回 hits
    R->>M: 未命中时 hybrid_search(dense + BM25, RRF) → 可选 qwen3-rerank
    M-->>R: 候选块 + 来源元数据
    R-->>A: 带来源编号的上下文 + artifact 结构化来源
    A->>L: 系统提示词 + 摘要 + 近期原文 + 当前轮工具结果
    L-->>A: 流式文本 / 思考 / 工具调用
    A-->>F: SSE 事件 thinking / tool_start / tool_end / text / usage / done / error
    F-->>U: 逐字渲染，展示过程来源；用户可随时停止
```

设计约束：

- **流式协议**：`POST /api/v1/chat/stream/events` 输出结构化 SSE（`event:` + JSON `data:`），事件包含 `thinking`（思考增量）、`text`（正文增量）、`tool_start` / `tool_end`（工具过程与结构化来源）、`usage`（真实 token 用量）、`done`、`error`；旧 `POST /api/v1/chat/stream` 保留裸文本分片兼容。异常不向浏览器暴露堆栈，映射为可读中文提示（超时、限流/额度不足、鉴权失败、连接失败等）。
- **异步与取消**：`stream_events` 使用 `await agent.astream`，`retrieve_lore` 与 `web_search` 不阻塞事件循环；客户端断开或用户停止时取消上游模型调用，清理 checkpoint 中不完整的尾部消息，保留用户提问，未完成的半截回答不写入消息索引；整体流受 `GENSHIN_STREAM_TIMEOUT` 兜底。
- **重新生成**：`regenerate=true` 时忽略 `message`，使用 checkpoint 中最后一条用户提问；删除该提问之后的全部消息后重新执行模型/工具流，并替换该轮助手回答索引。
- **工具编排与上限**：Agent 提供 `retrieve_lore` 与 `web_search` 两个工具。世界观、人物、历史、剧情类问题先检索本地知识库；检索不足时可调用 `web_search` 补充。单轮工具调用上限默认 4（超限工具被拦截并返回错误说明，让模型基于已有资料收尾），模型调用硬上限默认 6（超限结束本轮并补发中文提示，历史回放不展示英文技术消息）。
- **来源可追溯**：检索结果以编号块注入上下文，`ToolMessage.artifact` 携带结构化来源（`source`、`location`、`doc_type`、`page?`、`snippet`、`chunk_index?`，最多 8 条）；`web_search` 同样返回 `title/url/snippet` 来源（最多 5 条）；历史还原优先读取 artifact，旧数据用正则解析兜底。系统提示要求只引用真实出现的来源，区分「资料库记载」与「网络信息」，无资料时明确说明而不编造。
- **上下文管理**：只改写发给模型的消息，不改动 LangGraph checkpoint；结构为系统提示词 + 较早轮次的滚动摘要（LLM 增量生成，失败回退规则摘要且保留旧摘要，同一轮内失败不重复重试）+ 最近 `GENSHIN_HISTORY_MAX_TURNS`（默认 4）轮原文 + 当前轮提问与工具结果（单条字符上限 + 当前轮工具总预算）。真实 token 用量取模型返回的 `usage_metadata`。
- **无图片问答**：原神服务不提供图片上传与多模态提问，`ChatRequest` 仅含文本、`thread_id`、`model` 与 `regenerate`；旧历史中的图片块读取时保持兼容不报错。
- **会话历史与隔离**：以 `thread_id` 为唯一键，checkpoint 保存完整消息；`chat_sessions.user_id` 是访问边界，读取/写入/重命名/删除/重新生成先校验归属，不存在或属于他人统一返回 404。用户消息与已完成的助手回答写入 `session_messages` 供搜索（停止或失败不写半截回答）。

### 4.2 离线入库

```mermaid
sequenceDiagram
    participant CLI as ingest CLI
    participant FS as assets
    participant ST as ingest_state
    participant P as MinerU / 多模态模型
    participant S as splitters
    participant E as embeddings
    participant M as Milvus

    CLI->>FS: 计算文件 / 分卷 SHA-256
    CLI->>ST: 校验状态版本、解析缓存键与索引版本
    alt 解析缓存命中
        CLI->>ST: 切分索引版本是否一致
        CLI-->>CLI: 一致则跳过；不一致仅重切分/向量化
    else 首次或内容变化
        CLI->>P: MinerU 分卷解析 / 图片解析或转写
        P-->>CLI: Markdown / 人物关系文本
        CLI->>CLI: 解析有效性校验并写缓存
        CLI->>S: 结构感知切分
        S-->>CLI: chunks + metadata
        CLI->>E: embed_documents（单批 10 条）
        E-->>CLI: 向量
        CLI->>M: upsert（按主键，清理差集旧块）
        CLI->>ST: 写入分卷索引状态
    end
```

设计要点：

- **离线执行**：`ingest` 是手动/按需执行的 CLI，不随服务启动；支持 `--dry-run`（只输出计划）、`--parts` / `--images` 选择性处理、断点续跑、`--force` 强制重解析、`--rebuild` 重建 collection。
- **分卷与缓存**：
  - PDF 按 MinerU 精准解析 API 单文件上限（≤200 页 / ≤200MB）拆卷（919 页拆为 200/200/200/200/119 五卷），用 `pypdf` 在工程内临时目录无损拆分后上传，解析后删除临时文件；单卷页数超限在本地直接报错。
  - 解析缓存键 = `sha256(文件/分卷 hash + 分卷标识 + 文档类型 + parser 版本 + tier + ocr_mode + 视觉模型)`；解析成功且通过有效性校验才写缓存与状态，失败不标记完成，下次自动重试。
  - 索引版本 = `sha256(splitter 版本 + embedding 模型 + 维度 + schema 版本)`；解析缓存与索引状态解耦，切分或 embedding 变更只重索引，不重复调用 MinerU。
  - 表格图解析结果无效时自动按纵向 3 片带重叠切片重试；人物关系图由多模态模型按「人物：关系」逐行转写。
- **幂等写入与清理**：切块 id 由「来源 + 文档类型 + 分卷/位置 + 块序号」稳定派生，写入层对其做 SHA-256 作为主键；upsert 后按 chunk_ids 差集删除旧块，素材内容变化时清理该来源旧向量。
- **外部调用约束**：embedding 服务单批最多 10 条，入库按批送 embedding；Milvus Lite 为单进程文件库，入库不得与在线服务并发打开同一 `milvus.db`。

## 5. 接口与数据设计

### 5.1 HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/identity` | 建立匿名身份 Cookie，返回 `{"ok": true}`；两个服务都提供 |
| POST | `/api/v1/chat/stream/events` | 结构化 SSE 流式对话。请求体：`message`（非 regenerate 时必填）、`thread_id`、`model?`、`regenerate?`；事件含 `thinking/text/tool_start/tool_end/usage/done/error` |
| POST | `/api/v1/chat/stream` | 旧版兼容接口：同一请求体，响应为裸文本分片流（仅转发正文与错误提示） |
| GET | `/api/v1/chat/messages?thread_id=` | 读取会话历史（校验归属），返回用户/助手消息、思考、工具步骤（含 artifact 来源）与 token 用量 |
| GET | `/api/v1/chat/sessions?q=&limit=&offset=` | 会话列表；`q` 按标题/预览/消息正文搜索（转义 `%`/`_`），`limit` 上限 200，按更新时间倒序 |
| PATCH | `/api/v1/chat/sessions/{thread_id}` | 重命名会话（标题 1~60 字），校验归属 |
| DELETE | `/api/v1/chat/sessions/{thread_id}` | 删除会话及其 checkpoint、消息索引与滚动摘要，校验归属 |
| GET | `/api/v1/models?refresh=` | 可用模型列表，字段含模型名、类型、剩余/总额度等；TTL 缓存，`refresh=1` 绕过 |
| GET | `/api/v1/rag/status` | 知识库状态：collection、schema 版本、embedding 模型、混合检索/重排开关、是否存在、向量条数、各来源入库明细与检索缓存统计 `cache`；向量库异常时返回 `error` 字段而不报 500 |

接口设计约定：

- **身份与归属**：除 `/api/v1/identity` 外的用户数据接口都依赖 `agent0_uid` Cookie；缺失或非法 Cookie 由中间件生成新 UUID 并在响应注入 `Set-Cookie`。会话不存在或属于他人统一返回 404；空消息返回 422。
- **模型列表**：复用共享包 `bailian` 的额度查询与筛选逻辑；结果按 TTL（默认 300 秒）缓存并支持 `refresh=1` 强制刷新；查询失败时返回最近一次成功结果，无历史结果返回空列表；按 `GENSHIN_MODELS_EXCLUDE` 排除不支持工具调用的模型（默认 `qwen-mt-flash,decision-model`，可配置）。
- **原神不提供图片上传**：`POST /api/v1/images` 仅保留在私厨服务；原神 `ChatRequest` 不含 `image_url`，前端对应隐藏上传入口。
- **流式错误语义**：模型/检索/工具异常不中断已发出的流，`error` 事件携带中文兜底文案；模型调用上限触发时补发中文提示；非流式接口使用标准 HTTP 状态码与 JSON 错误信息。
- **重新生成契约**：`regenerate=true` 时忽略 `message`，要求会话已归属且 checkpoint 中存在用户提问；服务端回退尾部消息与旧回答索引后重新生成。

### 5.2 向量集合结构

| 字段 | 类型 | 用途 |
| --- | --- | --- |
| `id` | VARCHAR(64)，主键 | 切块稳定标识的 SHA-256，保证 upsert 幂等 |
| `content` | VARCHAR(4096)，`enable_analyzer=True`，`analyzer_params={"type":"jieba"}` | 切分后的文本块，同时作为 BM25 分词源字段 |
| `dense` | FLOAT_VECTOR(1024) | 文本稠密向量，维度由 embedding 模型配置决定 |
| `sparse` | SPARSE_FLOAT_VECTOR | 由 schema 的 BM25 Function 自动生成，禁止手写；`SPARSE_INVERTED_INDEX` + BM25 |
| `source` | VARCHAR(256) | 来源文件名 |
| `page` | INT32 | 位置标记：PDF 分卷起始页，图片为 0 |
| `doc_type` | VARCHAR(32) | `pdf` / `table` / `graph` |
| `chunk_index` | INT32 | 块在该分卷/来源内的序号 |

索引与检索参数：

- collection 默认名 `genshin_lore`（`SCHEMA_VERSION=2`），包含 `dense`（AUTOINDEX + COSINE）与 `sparse`（BM25 Function 生成 + SPARSE_INVERTED_INDEX + BM25）两路索引；建库时校验必需字段，缺字段提示重建（Milvus Lite 不支持修改 schema）。
- 检索默认走 dense + BM25 混合召回，经 `RRFRanker(k=60)` 融合：两路各取 `CANDIDATE_K=15` 候选，融合后取 `FUSED_K=10`，再经可选 `qwen3-rerank` 重排取 `TOP_K=6` 注入上下文；混合关闭或查询为空时退化为 dense 检索。
- 重排走百炼 OpenAI 兼容端点 `/compatible-api/v1/reranks`（由 `DASHSCOPE_BASE_URL` 推导，可用 `GENSHIN_RERANK_URL` 覆盖）；超时、异常或报错返回空时自动回退 RRF 结果；`relevance_score` 仅用于请求内排序，不设跨请求绝对阈值。
- 建库与查询必须使用同一个 embedding 模型与维度；更换模型应新建 collection 并全量重建，不做跨模型混查。
- 向量库通过 `MILVUS_URI` 配置：默认本地 Milvus Lite（工程内 `db/` 路径），配置为远程地址时按 Standalone 使用并可携带 `MILVUS_TOKEN`。中文分词需显式安装 `jieba`（`milvus-lite[chinese]` 对应实现）。
- 检索结果缓存（进程内 TTL + LRU，`shared/cache.py`）：键 = 规范化 query（合并空白、小写）+ `top_k` + `hybrid` + `use_rerank` + `COLLECTION_NAME` + `EMBEDDING_MODEL` + `RERANK_MODEL` + 索引版本（由 `ingest_state.json` mtime/size、schema 与 splitter 版本派生）；缓存完整 hits 的深拷贝，跨轮次/线程/用户共享（公共知识库内容）；异常不缓存，启用重排但降级为 RRF 的非空结果不缓存，正常空结果缓存；`/rag/status` 暴露 `entries/maxsize/hits/misses/hit_rate/evictions/ttl`；`evaluate.py` 使用 `use_cache=False` 保证对比公平。
- 在线检索返回 `(上下文文本, 结构化来源列表)`：来源字段 `source/location/doc_type/snippet(约 160 字)/page?/chunk_index?`，最多 8 条；`retrieve()` 保留只返回文本的兼容入口。

### 5.3 切分与索引策略

- **PDF**：按 Markdown 标题层级（`#` / `##` / `###`）切 section，再对过长段落递归切分（块大小约 1000 字符、重叠约 150）；标题保留在块正文前缀；块元数据保留来源、分卷起始页与所属章节；块 id 带分卷页码范围，避免多卷互相覆盖。
- **表格图**：识别表头与数据行，按最多 12 行分组成块并重复表头，去除 Markdown 图片占位与分隔行，单块不超过 3500 字符。
- **人物关系图**：先由多模态模型转写为「人物：关系说明」文本，再按人物节点聚合、去重并过滤说明性行，单个块上限 1500 字符；块来源标记为「人物关系图」。
- **文本清洗**：去除水印（促销文字、UID、URL）、图片占位符与多余空行，保留正文结构。
- **解析有效性**：入库前校验解析结果是否为有效文本（非空、非纯图片占位、表格含实际数据行）；无效时按素材类型回退到纵向切片重解析，仍无效则报错且不写入状态。

### 5.4 配置项设计

配置统一从 `backend/.env` 读取，敏感值不进入代码与前端包；原神专用配置使用 `GENSHIN_` 前缀，避免与私厨服务冲突。

| 变量 | 默认 / 回退 | 用途 |
| --- | --- | --- |
| `GENSHIN_DEFAULT_MODEL` | 回退 `QWEN4_MAX_MODEL`、`QWEN_OMNI_MODEL` | 对话默认模型 |
| `GENSHIN_VISION_MODEL` | 回退 `QWEN_OMNI_MODEL` | 关系图多模态转写模型 |
| `GENSHIN_EMBEDDING_MODEL` | `text-embedding-v4` | 建库与查询共用的 embedding 模型 |
| `GENSHIN_EMBEDDING_DIM` | `1024` | collection 向量维度，必须与模型一致 |
| `GENSHIN_COLLECTION` | `genshin_lore` | Milvus collection 名（schema v2） |
| `GENSHIN_HYBRID_ENABLED` | `true` | 是否启用 dense + BM25 混合检索 |
| `GENSHIN_RRF_K` | `60` | RRF 融合常数 |
| `GENSHIN_CANDIDATE_K` | `15` | 每路召回的候选数 |
| `GENSHIN_FUSED_K` | `10` | RRF 融合后进入重排的候选数 |
| `GENSHIN_TOP_K` | `6` | 最终注入上下文的块数 |
| `GENSHIN_RERANK_ENABLED` | `true` | 是否启用重排；接口异常自动降级 |
| `GENSHIN_RERANK_MODEL` | `qwen3-rerank` | 重排模型 |
| `GENSHIN_RERANK_URL` | 由 `DASHSCOPE_BASE_URL` 推导 | 覆盖重排端点 |
| `GENSHIN_RERANK_TIMEOUT` | `10` | 重排超时（秒） |
| `GENSHIN_PDF_PART_PAGES` | `200` | PDF 解析分卷页数（不得超过官方 200 页上限） |
| `GENSHIN_PDF_PART_BYTES` | `209715200` | 单文件体积上限保护（200MB） |
| `GENSHIN_PARSE_TIER` | `standard` | MinerU 解析档位（flash/basic/standard/advanced） |
| `GENSHIN_PARSE_OCR_MODE` | `ocr` | MinerU OCR 模式（auto/txt/ocr） |
| `GENSHIN_MODEL_TIMEOUT` | `60` | 模型客户端读超时（秒） |
| `GENSHIN_MODEL_MAX_RETRIES` | `1` | 模型调用失败重试次数（原默认读超时 600 秒、重试 2 次） |
| `GENSHIN_MODEL_TEMPERATURE` / `GENSHIN_MODEL_MAX_TOKENS` | 未设置 | 可选采样参数，未配置时不传，保持模型默认 |
| `GENSHIN_MAX_TOOL_CALLS_PER_TURN` | `4` | 单轮工具调用上限（`ToolCallLimitMiddleware`，`continue`，`0` 关闭） |
| `GENSHIN_MAX_MODEL_CALLS_PER_TURN` | `6` | 单轮模型调用硬上限（`ModelCallLimitMiddleware`，`end`，`0` 关闭） |
| `GENSHIN_STREAM_TIMEOUT` | `180` | 单次回答流总超时（秒） |
| `GENSHIN_MODELS_CACHE_TTL` | `300` | 模型列表缓存秒数（`0` 关闭） |
| `GENSHIN_MODELS_EXCLUDE` | `qwen-mt-flash,decision-model` | 模型选择器排除列表（逗号分隔，小写匹配） |
| `GENSHIN_HISTORY_MAX_TURNS` | `4` | 保留原文的最近对话轮数 |
| `GENSHIN_HISTORY_ANSWER_MAX_CHARS` | `1200` | 历史原文助手回答截断字数 |
| `GENSHIN_HISTORY_DIGEST_MAX_CHARS` | `1000` | 规则摘要兜底总字数 |
| `GENSHIN_RETRIEVE_RESULT_MAX_CHARS` | `5000` | 当前轮检索结果上限字数 |
| `GENSHIN_WEB_SEARCH_MAX_CHARS` | `2000` | 当前轮网络搜索结果上限字数 |
| `GENSHIN_CURRENT_TURN_TOOL_BUDGET_CHARS` | `10000` | 当前轮工具结果总预算，超出时压缩较早结果 |
| `GENSHIN_SUMMARY_ENABLED` | `true` | 是否启用 LLM 滚动摘要（关闭时仅规则摘要） |
| `GENSHIN_SUMMARY_MODEL` | 回退默认模型 | 滚动摘要模型 |
| `GENSHIN_SUMMARY_MAX_CHARS` | `1000` | 滚动摘要字数上限 |
| `GENSHIN_SUMMARY_MAX_TOKENS` | `800` | 摘要输出 token 上限 |
| `GENSHIN_SUMMARY_TIMEOUT` | `30` | 摘要调用超时（秒） |
| `GENSHIN_RETRIEVAL_CACHE_ENABLED` | `true` | 是否启用检索缓存 |
| `GENSHIN_RETRIEVAL_CACHE_TTL` | `1800` | 检索缓存秒数（与 maxsize 任一为 0 即关闭） |
| `GENSHIN_RETRIEVAL_CACHE_MAXSIZE` | `256` | 检索缓存容量 |
| `MILVUS_URI` | 工程内 `db/` 下的本地库路径 | 本地 Milvus Lite 或远程 Standalone 地址 |
| `MILVUS_TOKEN` | 空 | 远程 Milvus 鉴权 |
| `DASHSCOPE_API_KEY` / `DASHSCOPE_BASE_URL` | 无 | 对话、摘要、embedding 与多模态模型兼容接口 |
| `MINERU_TOKEN` | 无 | MinerU 云 OCR 凭证（仅离线入库需要） |
| `UAPIS_API_URL` / `UAPIS_API_KEY` / `SEARCH_TIMEOUT_MS` | 聚合搜索默认地址 / 空 / 10000 | `web_search` 工具 |
| `CORS_ORIGINS` | 本地 3000/8001/8002 的 `localhost` 与 `127.0.0.1` | 凭证模式下允许的前端来源（逗号分隔） |
| `COOKIE_SECURE` | `false` | HTTPS 部署时设为 `1`/`true`，Cookie 增加 `Secure` |
| `STATIC_DIR` | 回退仓库 `frontend/out` | 可选静态资源目录覆盖 |

### 5.5 会话与知识库数据存储

- **会话**：原神与私厨各用独立 SQLite 文件（`genshin/db/genshin_chat.db` 与 `app/db/personal_chief.db`），同一文件内保存 LangGraph checkpoint 与共享 SessionStore 表；采用 WAL 与 `busy_timeout`，业务写入使用短连接，避免与向量库共用文件。
- **身份与会话表**（`shared/session_store.py`，幂等迁移）：`chat_sessions(thread_id, user_id, title, preview, created_at, updated_at)`；`session_messages(id, user_id, thread_id, role, content, created_at)` 用于标题/预览/正文搜索（单条截断 4000 字，带 `q` 搜索时按需从 checkpoint 回填旧会话）；`thread_summaries(thread_id, user_id, summary, covered_count, model, updated_at)` 存会话内滚动摘要；`app_meta(key, value)` 记录 `legacy_claimed_at`。旧表无 `user_id` 时通过 `ALTER TABLE` 补列并默认 `legacy`；每个服务首个有效访问者在一个事务内把 `legacy` 会话继承给自己并写入 claim 标记，仅发生一次。删除会话同时清 checkpoint、消息索引与滚动摘要。
- **上下文摘要**：`LoreContextMiddleware` 在每次模型调用前按最近 `GENSHIN_HISTORY_MAX_TURNS` 轮原文切分；更早轮次进入摘要。读写 `thread_summaries` 的 `covered_count` 只把新溢出轮次与旧摘要交给摘要小模型做增量更新；无新溢出直接复用；同一轮失败在 600 秒内不重复重试；失败时保留旧摘要并回退规则摘要（只含用户提问与助手最终回答，不含工具原文与来源列表）。摘要只改写发给模型的消息，checkpoint 完整历史不变。
- **向量库**：Milvus collection 存放切块与向量；本地形态为嵌入式文件，API 服务与离线入库不应并发打开同一路径，入库需在服务停止或维护窗口执行。
- **入库状态与缓存**：`db/ingest_state.json` 采用 v2 结构，记录 `schema_version`、`embedding_model` 与按来源/分卷的解析缓存键、索引版本、块数与 `chunk_ids`；`db/ingest_cache/` 按解析缓存键保存解析文本；`db/tmp/` 保存 PDF 分卷、图片切片与 jieba 分词缓存等临时文件（进程启动时把系统临时目录重定向到工程内，避免写 C 盘）。三者均为可重建的派生产物，随运行时数据一并忽略提交。
- **进程内缓存**：检索 hits 与模型列表结果存放在进程内 `TTLCache`（线程安全、惰性过期、LRU 淘汰），服务重启自动清空；检索缓存键包含索引版本，入库后旧键自动失效。

## 6. 前端设计：双 Agent 切换

- **配置驱动**：定义 `AgentKey = "chef" | "genshin"` 与按 Agent 的配置表（标题、视觉主题、默认提问、空状态文案、API 基址、localStorage key、是否支持上传）。
- **API 基址与身份**：API 层按 Agent 选择基址（私厨默认 8001，原神默认 8002）；启动时先调用一次 `GET /api/v1/identity` 建立匿名 Cookie，之后所有请求带 `credentials: "include"`。原神流式解析使用结构化 SSE（`/chat/stream/events`，支持 `AbortSignal` 停止、事件 `thinking/text/tool_start/tool_end/usage/done/error`），私厨保持裸文本拼接；图片上传仅私厨可用，发送原始二进制 body。
- **状态管理**：从 `page.tsx` 抽出共享状态机，维护 `Record<AgentKey, ChatState>`；切换 Agent 时各自消息列表与 `thread_id` 不丢失；模型选择按 Agent 独立保存；生成中可停止、可复制回答、原神最后一条助手消息可重新生成。
- **会话隔离**：`thread_id` 按 Agent 分别存储；旧版本的单 key 迁移归属私厨 Agent，避免与原神会话串台；侧栏支持后端搜索（`q` 参数）、重命名、删除。
- **滚动与来源**：流式输出仅在用户位于底部附近时自动跟随，向上滚动出现「回到最新」；来源展示保持克制，过程面板可展开检索片段与网页链接，历史回放依赖 checkpoint 中的 `ToolMessage.artifact`。
- **界面风格**：沿用现有手账风组件与设计变量，通过 CSS 变量覆盖区分两个 Agent 主题，不引入 UI 组件库。
- **静态导出约束**：所有交互均为客户端组件（`"use client"`），不新增 server actions、服务端 route handler 与 rewrites。

## 7. 非功能设计

- **安全边界**：两个服务面向本机/内网演示，使用匿名 HttpOnly Cookie（`agent0_uid`）做用户隔离而非登录鉴权：它是不可猜测的命名空间凭证，清除 Cookie 等同新身份，不能跨设备恢复；公网部署前仍须由网关提供鉴权与全局限流。CORS 改为白名单 + 凭证，默认仅本地 3000/8001/8002，跨机器访问需配置 `CORS_ORIGINS`；`HttpOnly` + `SameSite=Lax` 降低泄露面，HTTPS 下可开启 `COOKIE_SECURE`。原神服务已移除图片上传与 OSS 依赖；私厨图片上传仍依靠体积、魔数与 IP 限频兜底；密钥只存于 `backend/.env`，前端不使用敏感环境变量。
- **降级与容错**：模型列表查询失败优先返回最近一次成功结果，无历史结果返回空列表；检索、搜索、模型调用失败返回可读提示或兜底文本，不向前端抛出堆栈；模型超时/限流/鉴权错误映射为中文提示；单轮流式受总超时保护，取消生成清理不完整尾部状态；滚动摘要失败回退规则摘要且不阻塞问答；向量库不可用时 `/rag/status` 返回带 `error` 的状态对象；会话库设置 WAL 与忙等待。
- **性能**：Agent 按模型名加锁懒加载并缓存实例、共用 checkpointer；模型客户端显式设置超时与重试；检索结果与模型列表使用 TTL+LRU 缓存；相同查询重复调用直接返回缓存 hits，重生成可复用；embedding 客户端为单例；入库按批次调用 embedding 接口；在线检索固定 top-k，不触发任何外部解析任务。
- **上下文成本控制**：每次模型调用只发送「系统提示 + 滚动摘要 + 最近 4 轮原文 + 当前轮工具结果」，旧轮次工具原文不重复进入模型窗口；单轮工具/模型调用次数有上限；真实 token 用量从 `usage_metadata` 读取并写入结构化日志（模型名、调用次数、工具次数、首 token 延迟、各次耗时与 tokens；摘要用量单独记录）。
- **可观测性**：统一使用 `common/logger.py`（与原服务同风格）记录会话请求、工具错误、检索缓存命中/耗时、摘要更新、模型调用耗时与用量、入库进度与外部调用异常；首版不引入指标与链路追踪，日志需能定位到 thread、来源文件与批次。
- **可扩展性**：向量库地址可切换本地/远程；collection、检索参数与 embedding 配置解耦；通过 `GENSHIN_HYBRID_ENABLED` / `GENSHIN_RERANK_ENABLED` 可分别关闭混合检索与重排；离线评估脚本 `rag/evaluate.py` 可复现 dense / hybrid / hybrid+rerank 对比结果。

## 8. 部署与分支策略

- **运行形态**：两个服务可同时运行，`app.main:app` 监听 8001，`genshin.main:app` 监听 8002；前端静态产物 `frontend/out` 由两个服务按需托管（支持 `STATIC_DIR` 覆盖），3000 端口仅用于前端开发热更新。
- **分支分工**：后端功能改动在 `dev-back`；前端改动在 `dev-front`；根文档、配置与发版动作在 `master`。跨端功能按「后端完成并验证 → 合并 `master` → `dev-front` 合并 `master` → 前端对接」推进。
- **合并纪律**：合并到 `master`、打 tag 与 push 必须经用户明确确认；功能分支不单独升版本号。
- **文档同步**：启动方式、目录职责、接口或部署方式变化时，同步更新 `README.md` 与 `AGENTS.md`。

## 9. 验证与验收

1. **导入与启动**：两个服务均可正常 import；原神服务在 8002 启动后接口文档可访问；`/api/v1/rag/status`（含 `cache` 统计）、`/api/v1/chat/messages`、`/api/v1/chat/sessions`、`/api/v1/models` 可响应；原神路由表中不存在 `/api/v1/images`，私厨仍保留。
2. **接口冒烟**：带 Cookie 访问 `/api/v1/identity` 后，同浏览器刷新复用同一 `agent0_uid`；两个独立 cookie jar 互看不到对方会话，跨用户读取/重命名/删除/发消息/重新生成返回 404；旧 `legacy` 会话仅被首个访问者继承一次；`POST /chat/stream/events` 输出 SSE 事件（含 `usage`/`done`），`regenerate=true` 不重复追加用户消息，断开连接后停止生成且不留下不完整半个回合；`POST /chat/stream` 仍可返回裸文本分片；`/api/v1/models?refresh=1` 绕过缓存。
3. **自动化测试**：`cd backend && uv run python -m unittest discover -s tests` 覆盖 Cookie/CORS、旧数据继承、会话隔离与搜索转义、滚动摘要增量/复用/失败回退/同轮不重试、检索缓存键/过期/降级不缓存/`evaluate` 禁用缓存、来源结构化输出、`stream_events` 正常/取消/超时/调用上限、重新生成与模型列表缓存。
4. **入库验收**：先执行 `--dry-run` 核对分卷计划；再单卷真实解析并检查向量条数、来源分布与切块结构；原样复跑应全部跳过且 0 次外部解析、0 条写入；`--force` 可强制重解析；变更素材哈希可触发重新解析且不残留旧块；全量完成后各来源 `indexed=true`，可用 `uv run python -m genshin.rag.evaluate --top-k 6` 对比检索模式（评估固定 `use_cache=False`，不受在线缓存影响）。
5. **问答验收**：世界观问题能触发检索并返回带来源标注的回答；过程面板与历史回放能从 artifact 还原来源片段/网页链接；寒暄类问题不触发检索；长对话只发送摘要+近期原文且 checkpoint 保持完整；相同检索重复提问命中缓存；模型超时/限流/鉴权失败有中文提示，触发单轮工具/模型上限有明确提示而非静默结束；问答链路不产生 OCR 调用。
6. **前端验收**：`npx tsc --noEmit`、`npm run lint` 与 `npm run build` 通过；浏览器中两个 Agent 可切换、各自历史与模型选择不丢、流式输出正常、无 console 报错；原神无上传入口、支持停止/复制/重新生成/来源展示/会话重命名与正文搜索，私厨上传与对话回归正常。
7. **回归要求**：每次后端改动至少重跑导入检查、`unittest` 与接口冒烟；涉及入库逻辑时补跑幂等与变更清理验证。

## 10. 风险与权衡

- **OCR 成本与配额**：扫描 PDF 页数多，OCR 耗时且受第三方额度限制；通过小批量试跑、批次缓存与断点续跑控制成本，大批量补齐在维护窗口执行。
- **表格与关系图信息丢失**：表格图易丢失行列对应，关系图易丢失关系边；依靠结构感知切分、解析结果有效性校验（表格无效时纵向切片重试）与多模态转写回退，并在检索上下文中以来源文件名与类型（表格图/人物关系图）标注以便追溯。
- **PDF 页码精度与批次粒度**：为控制 OCR 调用次数按批次解析，块级页码定位精度受批次粒度限制；若需逐页/逐条精确引用，需在切分阶段引入更细粒度页边界。
- **向量库形态约束**：本地 Milvus Lite 为嵌入式单进程文件库，入库与在线服务不能并发写入，schema 不可修改；混合检索与重排已在其上实现，需要并发或更大规模时切换远程 Standalone。
- **重排与阈值**：`qwen3-rerank` 的 `relevance_score` 仅在单次请求内相对有效，不作为跨请求拒答阈值；重排接口不可用时自动降级为 RRF 结果。
- **嵌入模型变更**：建库与查询强耦合同一模型与维度，切换模型需要新建 collection 并全量重建；在升级流程中把“换模型”视为索引迁移而非配置热改。
- **素材治理**：原始素材体积较大（约 78MB）且涉及版权与版本管理，需明确是否进入代码仓库（或使用 LFS/外部存储/忽略）；素材替换应走版本化流程并触发对应来源重建。
- **匿名身份边界**：Cookie 是能力凭证而非完整登录，清除 Cookie 等同新身份；前端与后端跨端口开发依赖同 host，局域网/跨域名访问必须配置 `CORS_ORIGINS` 并使用一致的访问地址。旧数据首次继承只执行一次，若在已有数据的共享部署上被他人先打开会继承旧历史（已由产品选择接受，可在 `app_meta` 预留开关或上线前手动清理）。
- **流式取消与 checkpoint 一致性**：`astream` 取消后只保留用户提问，`_cleanup_after_cancel` 清理不完整尾部；若未来更换 LangGraph 版本或 checkpointer 行为变化，需重新验证取消后不出现重复用户消息或悬空工具调用。
- **滚动摘要成本与一致性**：摘要小模型只在旧轮次溢出时增加一次非流式请求，有字数上限与缓存；摘要可能遗漏细节或与原文偏差，因此保留最近 4 轮原文且不改 checkpoint；失败回退规则摘要、不阻塞问答、同轮不重复重试；跨会话长期记忆不在本轮范围。
- **检索缓存一致性与收益**：进程内 TTL 缓存，键包含检索模式/模型/索引版本；入库后版本变化自动失效；重排降级与异常结果不缓存；缓存不改变单次请求的 LLM token 消耗，收益通过 `/rag/status` 统计与检索日志中的命中率/耗时验证；评估脚本关闭缓存避免影响对比。
- **模型调用链路兼容性**：`GENSHIN_MODEL_TIMEOUT` 默认 60 秒可能截断思考模型的长首包，需按实测首 token 延迟调整；提示词与工具描述收紧可能改变模型检索行为，需用典型考据问题回归；模型调用上限的中文提示与英文结束消息过滤依赖 LangChain 当前文案前缀，升级 LangChain 后需回归；`GENSHIN_MODELS_EXCLUDE` 默认排除纯翻译/决策类模型基于模型用途判断，确认百炼能力字段后可调整默认值。
- **私厨范围控制**：本轮私厨仅接入 Cookie 身份、共享会话存储与搜索隔离，不迁移异步流、上下文裁剪、检索缓存与重新生成；后续合并时复用 `shared/` 与原神上下文/缓存模块。
- **无登录风险**：匿名 Cookie 只防止误看历史，不是完整账号体系；公网暴露前须补齐网关鉴权、限流与素材访问控制。

## 11. 架构决策记录

| 编号 | 决策 | 理由 |
| --- | --- | --- |
| ADR-1 | 原神 Agent 采用独立服务与端口，不 import 私厨服务 | 与私厨解耦，依赖、部署和会话数据互不干扰 |
| ADR-2 | 素材解析离线化，在线问答不调用 OCR | 降低问答延迟与外部服务消耗，素材变化才处理一次 |
| ADR-3 | 检索采用 dense + BM25 混合召回 + RRF + 可选 `qwen3-rerank` 重排，collection 升级为 v2 | 提升精确人名/地名与语义类问题的召回，重排异常可降级不阻塞问答 |
| ADR-4 | 前端单页内切换 Agent，状态按 Agent 隔离 | 复用现有组件与构建流程，避免新建独立前端工程 |
| ADR-5 | 向量库默认 Milvus Lite，可通过配置切到 Standalone | 本地零运维起步，保留升级到并发/混合检索形态的路径 |
| ADR-6 | 切分按文档结构区分，关系图使用多模态转写 | 表格需要保留行列结构，关系图需要理解节点与关系语义 |
| ADR-7 | 入库采用内容哈希缓存 + 稳定主键 upsert | 未变化不重复解析/向量化，重复执行幂等 |
| ADR-8 | 复用共享包 `bailian` 与共用 `.env`、`frontend/out` | 减少重复实现，同时保持两个服务代码互不 import |
| ADR-9 | 合并到 `master` 及 push 必须经用户确认 | 避免未检验的代码进入集成分支 |
| ADR-10 | 解析缓存与索引版本解耦，schema/切分升级只重索引不重复 OCR | 控制 MinerU 额度消耗，支持增量重建 |
| ADR-11 | 多人隔离采用匿名 HttpOnly Cookie（同 host 跨端口共享），旧数据由首位访问者继承一次 | 不做登录即可防止互看历史，兼容现有单会话前端 |
| ADR-12 | 新建 `shared/` 共享包承载身份、会话存储与 TTL 缓存，不放进 `app` 或 `genshin` | 两个服务复用同一套隔离/存储语义，避免继续复制粘贴，边界清晰 |
| ADR-13 | 原神流式改为 async + 结构化 SSE，增加取消清理、重新生成与单轮调用上限 | 支持停止生成、协议扩展与成本控制；保留旧裸文本接口兼容 |
| ADR-14 | 上线上下文混合组装：LLM 滚动摘要（仅溢出轮次增量更新，失败回退规则摘要）+ 最近 N 轮原文，不改 checkpoint | 长对话保留要点又控制 token，历史回放与重新生成依赖完整 checkpoint |
| ADR-15 | 检索 hits 与模型列表使用进程内 TTL+LRU 缓存（键含索引版本，降级/异常不缓存，评估禁用） | 复用重复检索与模型目录查询，符合 Milvus Lite 单进程生命周期且无 LLM 成本 |
| ADR-16 | 工具来源采用 `content_and_artifact` 结构化产出并随 checkpoint 持久化 | 前端可展示片段/链接，旧会话仍可用正则解析兜底且不增加模型 token |
| ADR-17 | 原神服务移除图片上传与 OSS 依赖 | 原神场景不需要图片问答，减少无用入口与外部依赖；私厨保持原能力 |
