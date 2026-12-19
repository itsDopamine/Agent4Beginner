# 原神世界观 Agent 架构设计

> 文档定位：描述原神世界观 Agent 的目标架构，包括组件划分、职责边界、关键流程、接口与数据契约、非功能约束和关键架构决策，用于指导实现、联调与后续演进。本文不记录实现进度、缺陷清单与提交历史。

## 1. 背景与目标

现有仓库只有一个「AI 私人厨师」Agent：后端 `backend/src/app`（FastAPI + LangChain/LangGraph），前端 `frontend` 单页聊天。本次新增一个**原神世界观 Agent**，目标如下：

1. 在 `backend/src/genshin/` 下新建一个**独立后端服务**，具备与原 Agent 相当的基本能力：流式聊天、会话历史、模型列表、图片上传。
2. 新增 RAG 能力：以 `backend/src/genshin/assets/` 下的原始资料为知识源，经切分、向量化后写入向量库，问答时检索增强。
3. 前端改造为**可在两个 Agent 间自由切换**的单页应用，切换时各自保留会话状态。
4. 在线问答链路不调用 OCR；素材未变化时不重复解析和向量化。

约束条件：

- 素材为 1 个扫描型 PDF 与 3 张 PNG（密集表格、长任务表、人物关系图）；PDF 文本层不可直接用于切分。
- 仓库已有 LangChain / LangGraph / DashScope 兼容接口调用能力，`backend/.env` 中已有 `MINERU_TOKEN` 等凭证。
- 原服务的流式协议名不副实：`text/event-stream` 但传输裸文本分片，前端按字节拼接；新服务沿用这一约定。
- 前端为 Next.js 静态导出（`output: "export"`），不能依赖服务端特性。

## 2. 总体架构

```mermaid
flowchart LR
    Browser[浏览器 :3000]

    subgraph Chef[私厨服务 backend/src/app · :8001]
        ChefAPI[app.main]
        ChefRoutes[chat / models / images]
        ChefAgent[personal_chief Agent]
        ChefWeb[web_search]
        ChefDB[(SQLite checkpoints)]
        ChefAPI --> ChefRoutes --> ChefAgent
        ChefAgent --> ChefWeb
        ChefAgent --> ChefDB
    end

    subgraph Genshin[原神服务 backend/src/genshin · :8002]
        GAPI[genshin.main]
        GRoutes[chat / models / images / rag]
        GAgent[genshin_lore Agent]
        Tools[retrieve_lore / web_search]
        Retriever[retriever]
        Emb[embeddings]
        Rerank[rerank]
        Milvus[(Milvus 向量库 v2<br/>dense + BM25 sparse)]
        GDB[(独立 SQLite checkpoints)]
        Assets[(assets 原图)]

        GAPI --> GRoutes
        GRoutes --> GAgent
        GRoutes --> Assets
        GAgent --> Tools
        GAgent --> GDB
        Tools --> Retriever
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
        DashScope[DashScope 兼容接口<br/>LLM / Embedding / 多模态]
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
    GRoutes -.图片中转.-> OSS
    GAgent --> DashScope
    Tools --> UAPIS
    Ingest --> MinerU
    Ingest --> DashScope
    Env -.配置.-> Chef
    Env -.配置.-> Genshin
```

设计要点：

- 两个后端服务**独立进程、独立端口**，互不 import 对方服务代码；`genshin` 可复用共享包 `bailian`（百炼额度与模型选择），与私厨共用 `backend/.env` 与 `frontend/out`。
- 原神服务的会话存储与原服务**物理隔离**（独立的 SQLite 文件），避免 `thread_id` 串台。
- 在线链路只依赖向量库；OCR 与多模态转写只出现在离线入库 CLI 中，服务启动与问答请求不触发任何解析任务。
- 向量库、会话库、入库状态与缓存均属于原神服务自有数据，不写入私厨服务的数据文件。

### 2.1 外部依赖与数据边界

| 依赖 / 数据 | 使用方 | 说明 |
| --- | --- | --- |
| `assets/` 原始素材 | 离线入库 CLI、`/assets` 接口 | 知识源，只读；素材变化通过内容哈希感知 |
| Milvus 向量库 | 入库 CLI（写）、retriever（读） | 由素材派生的检索索引，可重建；本地 Milvus Lite 或远程 Standalone |
| `ingest_state.json` / `ingest_cache/` | 离线入库 CLI | 解析缓存与增量状态，可清理后重建 |
| 会话 SQLite | Agent / chat 路由 | 用户对话状态，需持久化；与私厨会话库分离 |
| 上传图片 OSS | `POST /images` | 浏览器不直传 OSS，由后端中转校验后写入 |
| DashScope 兼容接口 | Agent、embedding、多模态转写、重排 | 对话模型、embedding 模型、关系图转写模型与 `qwen3-rerank` 重排统一走此接口 |
| MinerU | 仅离线入库 CLI | PDF 分卷与表格图的结构化解析 |
| UAPIS 搜索 | `web_search` 工具 | 知识库未覆盖问题的联网补充 |

## 3. 模块划分与职责

```text
backend/src/genshin/
├── main.py                    # FastAPI 实例、CORS、路由挂载、静态托管
├── common/
│   ├── config.py              # 路径、.env、Milvus/embedding 配置
│   └── logger.py              # 与原服务同风格的日志
├── models/
│   └── schemas.py             # ChatRequest / ModelOption
├── agents/
│   └── genshin_lore.py        # Agent 定义、工具、checkpointer、流式输出
├── api/v1/
│   ├── chat.py                # /chat/stream、/chat/messages
│   ├── models.py              # /models
│   ├── images.py              # /images
│   └── rag.py                 # /rag/status
├── rag/
│   ├── loaders.py             # PDF 分卷解析、图片解析/转写、缓存读写与有效性校验
│   ├── splitters.py           # Markdown/表格/关系图切分
│   ├── embeddings.py          # 兼容接口的 embedding 封装
│   ├── vectorstore.py         # collection v2、BM25+混合检索、按主键删除、状态
│   ├── rerank.py              # qwen3-rerank 重排调用与降级
│   ├── retriever.py           # 混合召回 → RRF → 重排 → 带来源上下文
│   ├── ingest.py              # 离线入库 CLI
│   └── evaluate.py            # 离线检索评估（dense / hybrid / hybrid+rerank）
├── docs/                      # 架构设计文档
├── assets/                    # 原始素材（知识源）
└── db/                        # 运行时数据：向量库、会话库、入库状态与缓存（不提交）
```

分层规则：

- **API 层**（`api/v1/`）只做协议适配、参数校验与响应封装，不承载业务逻辑。
- **Agent 层**（`agents/`）组织系统提示词、工具集合、会话 checkpointer 与流式输出；通过工具调用 `rag/retriever`。
- **RAG 层**（`rag/`）分为在线检索（`embeddings` + `vectorstore` + `rerank` + `retriever`）与离线入库（`loaders` + `splitters` + `ingest`）两部分，另提供离线评估脚本 `evaluate`；在线代码不得 import `loaders`/`ingest`，保证问答链路不触发 OCR。
- **公共层**（`common/`）集中路径推导、环境变量加载、日志初始化。
- **数据层**（`db/`）只存运行时产物，通过 `.gitignore` 排除，不进入版本库。

## 4. 关键流程

### 4.1 在线问答

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as 前端
    participant A as 原神 Agent
    participant R as retriever
    participant E as embeddings
    participant M as Milvus
    participant L as 大模型

    U->>F: 提问 / 切换 Agent
    F->>A: POST /api/v1/chat/stream
    A->>R: retrieve_lore(query)
    R->>E: embed_query
    E-->>R: 查询向量
    R->>M: hybrid_search(dense + BM25, RRF)
    M-->>R: 候选块 + 来源元数据
    R->>R: （可选）qwen3-rerank 重排，失败降级为 RRF
    R-->>A: 带来源编号的上下文
    A->>L: 系统提示词 + 上下文 + 用户问题
    L-->>A: 流式文本
    A-->>F: 裸文本分片
    F-->>U: 逐字渲染
```

设计约束：

- **流式协议**：`text/event-stream` 响应，服务端仅输出模型文本分片（裸文本），前端按字节拼接，不解析 `data:` 帧；流式异常时输出可读兜底文案，不向浏览器暴露堆栈。
- **工具编排**：Agent 提供 `retrieve_lore` 与 `web_search` 两个工具。世界观、人物、历史、剧情类问题先检索本地知识库；检索不足时可调用 `web_search` 补充。
- **来源可追溯**：检索结果以编号块注入上下文，包含来源文件名与位置（PDF 页码 / 表格图 / 人物关系图）；系统提示要求关键结论标注来源，区分「资料库记载」与「网络信息」，无资料时明确说明而不编造。
- **图片问答**：请求可携带 `image_url`，以多模态消息形式交给模型；图片先经后端上传接口中转获取 URL。
- **会话历史**：以 `thread_id` 为唯一键，在独立 SQLite checkpoint 中保存用户与助手消息；读取按顺序返回 `{role, content}`，清空会话删除对应 thread 的全部 checkpoint。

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
| POST | `/api/v1/chat/stream` | 流式对话。请求体：`message`、`image_url?`、`thread_id`、`model?`；响应为裸文本分片流 |
| GET | `/api/v1/chat/messages?thread_id=` | 读取会话历史，返回 `{"messages": [{"role", "content"}]}` |
| DELETE | `/api/v1/chat/messages?thread_id=` | 清空指定会话历史，返回 `{"success": true}` |
| GET | `/api/v1/models` | 可用模型列表，字段含模型名、类型、剩余/总额度等；外部额度接口异常时返回空列表 |
| POST | `/api/v1/images` | 图片上传中转。请求体为原始二进制图片；校验类型与体积后上传 OSS，返回 `{url, key, contentType, size}` |
| GET | `/api/v1/rag/status` | 知识库状态：collection、schema 版本、embedding 模型、混合检索/重排开关、是否存在、向量条数、各来源入库明细；向量库异常时返回 `error` 字段而不报 500 |
| GET | `/api/v1/assets/{filename}` | 返回 `assets/` 下的原始素材文件，仅允许该目录内真实文件 |

接口设计约定：

- **模型列表**：复用共享包 `bailian` 的额度查询与筛选逻辑；固定候选模型与暴露类型，限制返回数量；外部接口慢或异常时降级为空列表，前端展示加载/空状态。
- **图片上传**：限制 5MB、按文件魔数校验 jpg/png/gif/webp、按客户端 IP 限频（20 次/分钟）；上传失败返回明确 HTTP 错误码（400/413/415/429/502）。
- **素材访问**：解析后的真实路径必须仍位于 `assets/` 目录内，防止路径穿越；中文文件名需 URL 编码。
- **流式错误语义**：模型/检索/工具异常不中断已发出的流，转为兜底文本；非流式接口使用标准 HTTP 状态码与 JSON 错误信息。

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

- collection 默认名 `genshin_lore_v2`（`SCHEMA_VERSION=2`），包含 `dense`（AUTOINDEX + COSINE）与 `sparse`（BM25 Function 生成 + SPARSE_INVERTED_INDEX + BM25）两路索引；建库时校验必需字段，缺字段提示重建（Milvus Lite 不支持修改 schema）。
- 检索默认走 dense + BM25 混合召回，经 `RRFRanker(k=60)` 融合：两路各取 `CANDIDATE_K=15` 候选，融合后取 `FUSED_K=10`，再经可选 `qwen3-rerank` 重排取 `TOP_K=6` 注入上下文；混合关闭或查询为空时退化为 dense 检索。
- 重排走百炼 OpenAI 兼容端点 `/compatible-api/v1/reranks`（由 `DASHSCOPE_BASE_URL` 推导，可用 `GENSHIN_RERANK_URL` 覆盖）；超时、异常或报错返回空时自动回退 RRF 结果；`relevance_score` 仅用于请求内排序，不设跨请求绝对阈值。
- 建库与查询必须使用同一个 embedding 模型与维度；更换模型应新建 collection 并全量重建，不做跨模型混查。
- 向量库通过 `MILVUS_URI` 配置：默认本地 Milvus Lite（工程内 `db/` 路径），配置为远程地址时按 Standalone 使用并可携带 `MILVUS_TOKEN`。中文分词需显式安装 `jieba`（`milvus-lite[chinese]` 对应实现）。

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
| `GENSHIN_COLLECTION` | `genshin_lore_v2` | Milvus collection 名（schema v2） |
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
| `MILVUS_URI` | 工程内 `db/` 下的本地库路径 | 本地 Milvus Lite 或远程 Standalone 地址 |
| `MILVUS_TOKEN` | 空 | 远程 Milvus 鉴权 |
| `DASHSCOPE_API_KEY` / `DASHSCOPE_BASE_URL` | 无 | 对话、embedding 与多模态模型兼容接口 |
| `MINERU_TOKEN` | 无 | MinerU 云 OCR 凭证（仅离线入库需要） |
| `UAPIS_API_URL` / `UAPIS_API_KEY` / `SEARCH_TIMEOUT_MS` | 聚合搜索默认地址 / 空 / 10000 | `web_search` 工具 |
| `OSS_*` | 同私厨服务 | 图片上传凭证、Bucket 与区域 |
| `STATIC_DIR` | 回退仓库 `frontend/out` | 可选静态资源目录覆盖 |

### 5.5 会话与知识库数据存储

- **会话**：独立 SQLite 文件，仅存 LangGraph checkpoint；采用 WAL 与 `busy_timeout`，与私厨服务数据库分离；写入使用短连接/单连接控制，避免与向量库共用文件。
- **向量库**：Milvus collection 存放切块与向量；本地形态为嵌入式文件，API 服务与离线入库不应并发打开同一路径，入库需在服务停止或维护窗口执行。
- **入库状态与缓存**：`db/ingest_state.json` 采用 v2 结构，记录 `schema_version`、`embedding_model` 与按来源/分卷的解析缓存键、索引版本、块数与 `chunk_ids`；`db/ingest_cache/` 按解析缓存键保存解析文本；`db/tmp/` 保存 PDF 分卷、图片切片与 jieba 分词缓存等临时文件（进程启动时把系统临时目录重定向到工程内，避免写 C 盘）。三者均为可重建的派生产物，随运行时数据一并忽略提交。

## 6. 前端设计：双 Agent 切换

- **配置驱动**：定义 `AgentKey = "chef" | "genshin"` 与按 Agent 的配置表（标题、视觉主题、默认提问、空状态文案、API 基址、localStorage key）。
- **API 基址**：API 层按 Agent 选择基址（私厨默认 8001，原神默认 8002）；流式解析保持裸文本拼接；图片上传发送原始二进制 body；引用原神原图时拼接对应服务基址。
- **状态管理**：从 `page.tsx` 抽出共享状态机，维护 `Record<AgentKey, ChatState>`；切换 Agent 时各自消息列表与 `thread_id` 不丢失；模型选择按 Agent 独立保存。
- **会话隔离**：`thread_id` 按 Agent 分别存储；旧版本的单 key 迁移归属私厨 Agent，避免与原神会话串台。
- **界面风格**：沿用现有手账风组件与设计变量，通过 CSS 变量覆盖区分两个 Agent 主题，不引入 UI 组件库。
- **静态导出约束**：所有交互均为客户端组件（`"use client"`），不新增 server actions、服务端 route handler 与 rewrites。

## 7. 非功能设计

- **安全边界**：两个服务均面向本机/内网演示，无内建鉴权；公网部署前须由网关提供鉴权与全局限流。CORS 当前放开以支持本地开发与单端口演示，生产环境按域名收紧。图片上传依靠体积、魔数与 IP 限频兜底；素材接口只暴露白名单目录；密钥只存于 `backend/.env`，前端不使用敏感环境变量。
- **降级与容错**：模型列表查询失败返回空列表；检索、搜索、模型调用失败返回可读提示或兜底文本，不向前端抛出堆栈；向量库不可用时 `/rag/status` 返回带 `error` 的状态对象；会话库设置 WAL 与忙等待。
- **性能**：Agent 按模型名缓存实例并共用 checkpointer；embedding 客户端为单例；入库按批次调用 embedding 接口；在线检索固定 top-k，不触发任何外部解析任务；模型列表依赖外部额度接口，前端需提供加载与空状态。
- **可观测性**：统一使用 `common/logger.py`（与原服务同风格）记录会话请求、工具错误、入库进度与外部调用异常；首版不引入指标与链路追踪，日志需能定位到 thread、来源文件与批次。
- **可扩展性**：向量库地址可切换本地/远程；collection、检索参数与 embedding 配置解耦；通过 `GENSHIN_HYBRID_ENABLED` / `GENSHIN_RERANK_ENABLED` 可分别关闭混合检索与重排；离线评估脚本 `rag/evaluate.py` 可复现 dense / hybrid / hybrid+rerank 对比结果。

## 8. 部署与分支策略

- **运行形态**：两个服务可同时运行，`app.main:app` 监听 8001，`genshin.main:app` 监听 8002；前端静态产物 `frontend/out` 由两个服务按需托管（支持 `STATIC_DIR` 覆盖），3000 端口仅用于前端开发热更新。
- **分支分工**：后端功能改动在 `dev-back`；前端改动在 `dev-front`；根文档、配置与发版动作在 `master`。跨端功能按「后端完成并验证 → 合并 `master` → `dev-front` 合并 `master` → 前端对接」推进。
- **合并纪律**：合并到 `master`、打 tag 与 push 必须经用户明确确认；功能分支不单独升版本号。
- **文档同步**：启动方式、目录职责、接口或部署方式变化时，同步更新 `README.md` 与 `AGENTS.md`。

## 9. 验证与验收

1. **导入与启动**：两个服务均可正常 import；原神服务在 8002 启动后接口文档可访问；`/api/v1/rag/status`、`/api/v1/chat/messages`、`/api/v1/models` 可响应。
2. **接口冒烟**：`POST /chat/stream` 返回裸文本分片且会话历史可读取/清空；`POST /images` 对合法图片返回 OSS URL，对超限、非法类型与超频请求返回对应错误码；`/assets` 阻止目录穿越。
3. **入库验收**：先执行 `--dry-run` 核对分卷计划；再单卷真实解析并检查向量条数、来源分布与切块结构；原样复跑应全部跳过且 0 次外部解析、0 条写入；`--force` 可强制重解析；变更素材哈希可触发重新解析且不残留旧块；全量完成后各来源 `indexed=true`，可用 `uv run python -m genshin.rag.evaluate` 对比检索模式。
4. **问答验收**：世界观问题能触发检索并返回带来源标注的回答；知识库无结果时明确说明；`web_search` 结果标明网络来源；问答链路不产生 OCR 调用。
5. **前端验收**：`tsc --noEmit` 与 `npm run build` 通过；浏览器中两个 Agent 可切换、各自历史与模型选择不丢、流式输出正常、无 console 报错。
6. **回归要求**：每次后端改动至少重跑导入检查与接口冒烟；涉及入库逻辑时补跑幂等与变更清理验证。

## 10. 风险与权衡

- **OCR 成本与配额**：扫描 PDF 页数多，OCR 耗时且受第三方额度限制；通过小批量试跑、批次缓存与断点续跑控制成本，大批量补齐在维护窗口执行。
- **表格与关系图信息丢失**：表格图易丢失行列对应，关系图易丢失关系边；依靠结构感知切分、解析结果有效性校验（表格无效时纵向切片重试）与多模态转写回退，并在检索上下文中以来源文件名与类型（表格图/人物关系图）标注以便追溯。
- **PDF 页码精度与批次粒度**：为控制 OCR 调用次数按批次解析，块级页码定位精度受批次粒度限制；若需逐页/逐条精确引用，需在切分阶段引入更细粒度页边界。
- **向量库形态约束**：本地 Milvus Lite 为嵌入式单进程文件库，入库与在线服务不能并发写入，schema 不可修改；混合检索与重排已在其上实现，需要并发或更大规模时切换远程 Standalone。
- **重排与阈值**：`qwen3-rerank` 的 `relevance_score` 仅在单次请求内相对有效，不作为跨请求拒答阈值；重排接口不可用时自动降级为 RRF 结果。
- **嵌入模型变更**：建库与查询强耦合同一模型与维度，切换模型需要新建 collection 并全量重建；在升级流程中把“换模型”视为索引迁移而非配置热改。
- **素材治理**：原始素材体积较大（约 78MB）且涉及版权与版本管理，需明确是否进入代码仓库（或使用 LFS/外部存储/忽略）；素材替换应走版本化流程并触发对应来源重建。
- **多 Agent 共享资源**：两服务共用依赖环境、`.env` 与前端产物，需通过 `GENSHIN_` 前缀与独立数据文件避免配置与状态冲突；共享包升级需同时回归两个服务。
- **无鉴权风险**：当前接口无身份校验，公网暴露前须补齐网关鉴权、限流与素材访问控制。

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
