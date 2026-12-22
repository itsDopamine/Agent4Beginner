# 原神世界观 Agent RAG 完整化实施计划

> 对象：`backend/src/genshin/` 原神世界观 Agent（端口 8002）。  
> 定位：把当前首版 RAG（仅 dense 检索、仅入库 PDF 前 20 页与 3 张图）补齐为「离线全量入库 + 混合检索 + 重排 + 可评估」的完整链路。  
> 约束：在线链路不调用 MinerU/OCR；不向 C 盘写文件；不引入 UI 组件库；后端改动只在 `dev-back`，未经确认不提交。

> [!warning] 历史方案（2026-12-20 起已演进）
> 本文的 RAG 链路仍然有效，但目录/端口/启动命令已变：考据 RAG 现位于 `backend/src/app/domains/genshin/rag/`，数据在 `backend/src/data/genshin_lore/`，随单应用 `app/main.py`（8001）运行；入库/评估命令改为 `uv run python -m app.domains.genshin.rag.ingest` / `evaluate`（加 `PYTHONPATH=src`）。文中 `genshin/` 独立服务路径与 8002 端口为历史记录，以 `README.md` 当前版本为准。

## 0. 官方文档核对结论（2026-12-18）

| 依赖 | 官方要点 | 对计划的影响 |
| --- | --- | --- |
| MinerU 精准解析 API | 单文件 **≤ 200 MB、≤ 200 页**；超限返回 `-60005`/`-60006`，官方要求自行拆分；每日 1000 页高优先级额度，超出部分降低优先级；本地文件批量单批 ≤ 50 个；图片（png/jpg/jpeg/jp2/webp/gif/bmp）无页数概念、仅受大小限制，图片自动走 OCR；`page_ranges` 为逗号分隔的 1 起始页码区间 | 919 页 PDF 按官方上限拆成 **5 个分卷**（200/200/200/200/119 页）处理，共 919 页，在单日 1000 页高优先级额度内；**废弃 20 页/批的 46 次做法**。不要预设 8MB 图片上限（官方为 200MB） |
| MinerU Python SDK 4.4.6 | 走 Tasks 协议，`tier` 支持 `flash` / `basic` / `standard` / `advanced`；当前 `loaders.py` 未显式指定 tier | 离线入库显式选择质量档位并记录到解析版本；先用小样本验证 `3.png` 失败是否与档位/OCR 参数有关 |
| Milvus Lite 3.2.2 | 支持 BM25 Function + `SPARSE_INVERTED_INDEX` + `hybrid_search`（`WeightedRanker` / `RRFRanker`）；analyzer 仅支持 `standard` 与 `jieba`，jieba 是可选依赖 `milvus-lite[chinese]`；BM25 Function 的输出字段只接受源文本、不能手写稀疏向量；内置模型重排只支持 Cohere；**不做 schema 修改**；单进程文件锁、并发写不安全；按 ID/filter 删除、查询均支持 | 混合检索可在 Lite 上实现；中文分词需显式添加 `milvus-lite[chinese]`（或 `jieba`）；schema 变化必须新建 collection 或删后重建；重排走外部 HTTP，不用 Milvus 内置 rerank |
| 百炼 Embedding | `text-embedding-v4` 单次最多 **10 条**、单条最多 8192 token、默认 1024 维；`text_type` 仅 DashScope 原生接口支持 | 现有 `EMBED_BATCH = 10` 与官方一致，保留；`text_type`（query/document）作为可选优化，不纳入本轮 |
| 百炼 Rerank | 官方明确 `gte-rerank` 系列于 **2026-05-30 下线**，推荐 `qwen3-rerank`（或 `qwen3.7-text-rerank`）；`qwen3-rerank` 支持 OpenAI 兼容接口 `POST https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-api/v1/reranks`（扁平请求体），支持 500 文档、单条 4000 token；`relevance_score` 为 0~1 且**仅本次请求内相对分数，不可跨请求比较** | 重排模型改为 `qwen3-rerank`，接口地址由现有 `DASHSCOPE_BASE_URL` 的工作空间域名推导；**不默认设置绝对分数拒答阈值**，是否无命中由重排排序 + 模型判断，阈值如需启用必须先评估且默认关闭 |

参考来源：`https://mineru.net/apiManage/docs`、`https://milvus.io/docs/zh/milvus_lite.md`、`https://github.com/milvus-io/milvus-lite`、`https://docs.bailian.console.aliyun.com/zh/model-studio/text-rerank-api`、`https://docs.bailian.console.aliyun.com/zh/model-studio/text-embedding-synchronous-api`。

### 0.1 模型白名单核对（2026-12-18）

- **白名单来源**：`BailianClient.list_free_tier_quotas(valid_only=True)`（控制台 `freeTrial.queryFreeTierQuota`，保留 `quotaStatus == "VALID"` 且 `quotaInitTotal > 0`），共 **134 个**有效免费额度模型（Text 28、Multimodal 5、Vision 18、Audio 69、Embedding 10、未知 4），已完整保存为 `idoc/模型列表.json`。
- **不要混淆同名接口**：本地 FastAPI `/api/v1/models`（`genshin/api/v1/models.py`，私厨 `app/api/v1/models.py` 同逻辑）只是从上述来源再筛选 `EXPOSED_TYPES=["Text","Multimodal"]`、`PREFERRED_MODELS` 5 个、`RESULT_LIMIT=5` 后的 5 个展示模型；平台目录 `/api/v1/models` 的 400 个是无额度约束的全量目录。白名单以**有效免费额度来源列表（134 个）**为准。
- **约束**：所有百炼模型必须来自该有效免费额度列表且剩余额度 > 0；不使用额度列表外的模型（如 `gte-rerank-v2` 不在有效额度中且官方已公告下线，不用）。

计划用到的模型对照：

| 环节 | 计划使用的模型 | 来源列表类型 / 剩余额度 | 是否必要 |
| --- | --- | --- | --- |
| 在线问答 / Agent | 请求传入的模型；当前默认 `QWEN4_MAX_MODEL=qwen3.8-max` | Text / 341,103 | 必要 |
| 人物关系图转写 | `qwen3.5-omni-plus` | Multimodal / 695,363 | 离线一次，必要 |
| 建库与查询 embedding | `text-embedding-v4`（备选 `qwen3.7-text-embedding`） | Embedding / 907,767（备选 1,000,000） | dense 与混合检索必要；纯 BM25 可不用 |
| 重排 | `qwen3-rerank`（备选 `qwen3.7-text-rerank`） | Embedding / 各 1,000,000 | 非必要，可关闭仅用 RRF |
| PDF/表格图解析 | MinerU 精准解析 API（外部文档解析服务，`MINERU_TOKEN`） | 不在百炼额度列表（非百炼模型） | 扫描件 OCR 必要；若必须全部使用百炼额度模型，可改用列表内 `qwen3.5-ocr` / `qwen-vl-ocr`（Text / 各 1,000,000），但 919 页成本与耗时更高 |

## 1. 现状与问题证据

已核对当前代码、数据与依赖（`pymilvus 3.0.5`、`milvus-lite 3.2.2`、`langchain 1.5.2`、`mineru 4.4.6`）：

| 项 | 现状 | 问题 |
| --- | --- | --- |
| 向量库 | collection `genshin_lore` 共 169 条：graph 155、table 13、pdf 1 | 与切分逻辑不一致，见下 |
| PDF 入库 | 只入库 1-20 页；缓存文件切分实际可得 35 块 | 索引里仅 1 条。`ingest_state.json` 只按「文件 hash + 页区间」判断完成，切分逻辑修复后不会重入库，状态与索引脱节 |
| PDF 覆盖度 | 素材 919 页、58.1 MB，只处理了 20 页（约 2%） | 知识库覆盖严重不足；按官方限制应为 5 个 ≤200 页分卷，而不是 46 个 20 页批次 |
| 历史时间线图（3.png） | 解析缓存仅 30 字节 `![](images/page_0_image_0.jpg)`，被记为已完成 | 解析结果无效但无校验，实际 0 条向量且以后都被跳过；当前调用未显式指定 SDK `tier` |
| 剧情观看顺序图（4.png） | 13 块 table | 可用，但表头与分组规则可再收紧 |
| 人物关系图（5.png） | 155 块 graph | 块粒度过碎，需按人物聚合并限制块长 |
| 检索 | 仅 dense，`top_k=6` | 没有稀疏/混合检索、没有重排、没有低相关处理 |
| Milvus Lite 能力 | 官方 3.x 已支持 BM25 FTS + 混合检索；实测 `analyzer_params={"type":"chinese"}` 不支持（仅 `standard`/`jieba`），用 `jieba` + `SPARSE_INVERTED_INDEX` + `hybrid_search` + `RRFRanker` 已跑通 | 可原地实现 BM25 稀疏 + dense 混合检索；`jieba` 是 `milvus-lite[chinese]` 可选依赖，需显式声明 |
| 临时文件 | Milvus Lite 的 jieba 分词会把词典缓存写到系统临时目录（默认 C 盘） | 需在初始化前把临时目录重定向到工程内 |
| schema | 仍保留已废弃的 `asset_url` 字段 | Milvus Lite 不支持 schema 修改，新 collection 重建并移除 |
| 删除 | `delete_by_source` 使用 `filter` 表达式删除且未被调用 | 改用按主键 ID 删除；Milvus Lite 3.x 支持按 ID 删除，LSM 删除标记在 compaction 时物理清理 |
| 重排 | 无 | 需接入百炼 `qwen3-rerank`（OpenAI 兼容接口），不可用时降级为 RRF |

## 2. 目标与非目标

### 目标

1. **离线入库完整化**：4 个素材全部结构化入库（PDF 全 919 页按 5 个分卷 + 3 张图），解析结果有效性校验、可断点续跑、幂等、变更后无旧块残留。
2. **索引结构完整化**：collection v2 同时包含 dense 与 BM25 sparse，支持混合检索与 RRF 融合；旧 collection 可安全重建。
3. **在线检索完整化**：dense + BM25 混合召回 → RRF 融合 → 可选 `qwen3-rerank` 重排 → 带来源上下文的 top-k；任一环节异常可降级，不中断问答。
4. **可观测与可评估**：`/api/v1/rag/status` 返回完整状态；提供检索评估脚本与小型评估集，量化 dense / hybrid / hybrid+rerank 的差异。

### 非目标

- 不改前端页面（`/rag/status` 展示属于 `dev-front`，单独排期）。
- 不切换远程 Milvus Standalone（`MILVUS_URI` 配置能力保留）。
- 不引入 2-Step / Hybrid 图工作流；保持现有 Agentic RAG（`retrieve_lore` 工具 + `web_search` 兜底）。
- 不做鉴权、多用户隔离、会话列表等既有已知限制。

## 3. 目标架构与数据契约

### 3.1 模块与职责

```text
backend/src/genshin/
├── common/config.py          # 新增采集/检索/重排/schema 版本配置与工程内临时目录
├── rag/
│   ├── loaders.py            # 解析（按官方 200 页/200MB 上限分卷）+ 结果有效性校验 + 图片回退；parser 版本号
│   ├── splitters.py          # splitter 版本号；PDF/表格/关系图切分修正
│   ├── embeddings.py         # 不变（text-embedding-v4，1024 维，单批 10 条）
│   ├── vectorstore.py        # collection v2、BM25+混合检索、按主键安全删除、状态
│   ├── rerank.py             # 新增：qwen3-rerank OpenAI 兼容接口调用 + 超时/失败降级
│   ├── retriever.py          # 混合召回 → 融合 → 重排 → 格式化
│   ├── ingest.py             # 离线 CLI：解析缓存与索引版本解耦、增量清理、重建
│   └── evaluate.py           # 新增：离线检索评估（dense / hybrid / +rerank）
├── api/v1/rag.py             # /rag/status 扩展字段
└── db/                       # 运行时产物：milvus.db、ingest_state.json、ingest_cache/、tmp/
```

分层约束保持不变：在线代码（`retriever`、`rerank`、`agents`、`api`）不得 import `loaders`/`ingest`；OCR 只出现在离线 CLI。

### 3.2 collection v2 结构

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | VARCHAR(64)，主键 | 切块稳定标识的 SHA-256 |
| `content` | VARCHAR(4096)，`enable_analyzer=True`，`analyzer_params={"type":"jieba"}` | 供 BM25 自动生成稀疏向量；写入与查询都传原始文本 |
| `dense` | FLOAT_VECTOR(1024) | 稠密向量，AUTOINDEX + COSINE |
| `sparse` | SPARSE_FLOAT_VECTOR | 由 schema 的 BM25 Function 自动生成（禁止手写），SPARSE_INVERTED_INDEX + BM25 |
| `source` | VARCHAR(256) | 来源文件名 |
| `page` | INT32 | PDF 分卷起始页；图片为 0 |
| `doc_type` | VARCHAR(32) | `pdf` / `table` / `graph` |
| `chunk_index` | INT32 | 块序号 |

- 默认 collection 名升级为 `genshin_lore`（可通过 `GENSHIN_COLLECTION` 覆盖）；Milvus Lite 不支持修改 schema，写入时检测 schema 版本/字段，不匹配则拒绝并提示重建；旧 collection 在校验通过并确认后删除。
- 索引与查询共用同一 embedding 模型；换模型仍要求新建 collection 全量重建。
- `pyproject.toml` 显式添加中文分词依赖（官方 `milvus-lite[chinese]` 对应 `jieba>=0.42`）；客户端初始化前设置 `tempfile.tempdir` 到 `genshin/db/tmp`，避免写系统临时目录。
- 写入统一串行化（Milvus Lite 并发写不安全），入库 CLI 与在线服务不要同时打开同一 `milvus.db`（单进程文件锁）。

### 3.3 检索链路

```text
用户问题 / 工具 query
  └─ embedding(query) → dense 向量
  └─ 原始 query 文本 → BM25 sparse
       ↓
  hybrid_search(AnnSearchRequest[dense, sparse], RRFRanker(k=60), limit=候选数)
       ↓
  （可选）rerank(qwen3-rerank, query, 候选块) → 取 relevance_score 排序后的 top_k
       ↓ 未启用/超时/报错 → 自动回退 RRF 结果
  去重 → 带【编号】来源（文件名 + 页码/类型）的上下文
  无命中 → 返回「知识库中没有相关内容」，由 Agent 决定 web_search 或说明无记载
```

- 默认参数：dense/sparse 各召回 `top_k_candidate=15`，RRF 融合后取 `10`，重排后取 `6`；均可通过配置调整。
- 重排走百炼 `qwen3-rerank` 的 OpenAI 兼容接口（由 `DASHSCOPE_BASE_URL` 推导 `https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-api/v1/reranks`，允许 `GENSHIN_RERANK_URL` 覆盖），请求体扁平：`model`、`query`、`documents`、`top_n`、`return_documents: false`；用返回的 `index` 映射回候选块，不重新发送文档正文。
- **不设默认绝对分数阈值**：官方明确 `relevance_score` 仅在本次请求内相对有效，不可跨请求比较；是否“无命中”由 Top-k 内容与 Agent 系统提示判断。如后续确需阈值，必须在评估阶段校准且不作为固定默认值。
- 仍使用 Agentic RAG：`retrieve_lore` 工具不变，更新工具描述与系统提示词中的来源标注要求；检索日志记录 query、召回条数、是否重排、耗时与降级原因。

### 3.4 配置项（新增，沿用 `GENSHIN_` 前缀）

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| `GENSHIN_COLLECTION` | `genshin_lore` | 新 schema 的 collection 名 |
| `GENSHIN_HYBRID_ENABLED` | `true` | 是否启用 dense+sparse 混合检索；关闭则退化为 dense |
| `GENSHIN_RRF_K` | `60` | RRF 常数 |
| `GENSHIN_TOP_K` | `6` | 最终注入上下文块数 |
| `GENSHIN_CANDIDATE_K` | `15` | 每路召回候选数 |
| `GENSHIN_RERANK_ENABLED` | `false` 起步，探测验收后设 `true` | 是否启用重排 |
| `GENSHIN_RERANK_MODEL` | `qwen3-rerank` | 重排模型（官方推荐替代已下线的 gte-rerank） |
| `GENSHIN_RERANK_URL` | 由 `DASHSCOPE_BASE_URL` 推导 | 允许显式覆盖接口地址 |
| `GENSHIN_RERANK_TIMEOUT` | `10` | 重排超时（秒） |
| `GENSHIN_PDF_PART_PAGES` | `200` | PDF 解析分卷页数，不得超过官方 200 页上限 |
| `GENSHIN_PDF_PART_BYTES` | `200 * 1024 * 1024` | 单卷大小保护值，与官方 200MB 一致 |
| `GENSHIN_PARSE_TIER` | `standard` | MinerU 解析质量档位（flash/basic/standard/advanced，按账号可用性校验） |

### 3.5 入库状态结构（v2）

`ingest_state.json` 分两层，解耦「解析」与「索引」：

```json
{
  "schema_version": 2,
  "embedding_model": "text-embedding-v4",
  "sources": {
    "<文件名>": {
      "sha256": "文件哈希",
      "parser_version": 2,
      "parse_parts": { "1-200": "解析缓存键" },
      "index_version": "切分+embedding+schema 版本哈希",
      "chunk_ids": ["块 id 列表"],
      "indexed_at": "..."
    }
  }
}
```

- 解析缓存键 = `sha256(文件/分卷 hash + parser_version + parse_tier + ocr_mode)`；索引版本 = `sha256(splitter 版本 + embedding 模型 + schema 版本 + 切块内容 hash)`。
- 仅解析成功且通过有效性校验才写入缓存与状态；失败不标记完成，下次自动重试。
- 重新切分/换 embedding/换 schema 时只失效索引，不重复调 MinerU。
- 写入前按 `chunk_ids` 差集用主键 `delete(ids=[...])` 清理旧块；`--rebuild` 直接重建 collection。避免使用 `filter` 表达式删除。

### 3.6 HTTP 接口变化

`GET /api/v1/rag/status` 在现有字段基础上增加：

- `schema_version`、`hybrid_enabled`、`sparse_enabled`、`rerank_enabled`、`rerank_model`
- `sources` 从「已登记文件名列表」扩展为按来源的记录：`{source, doc_type, chunks, sha256 前 12 位, indexed}`；向量库异常时仍返回 `error` 字段而非 500。
- 接口路径与既有字段保持兼容；不新增对外写入接口。

## 4. 分阶段实施

### Phase 0：基础设施与 schema v2（先行）

1. `common/config.py`：新增 3.4 节配置、schema 版本、工程内临时目录；`pyproject.toml` 显式声明 `jieba`（官方 `milvus-lite[chinese]` 可选依赖）并 `uv lock`。
2. `rag/vectorstore.py`：实现 v2 schema 创建/校验、BM25 Function + 稀疏索引、`hybrid_search` 封装、按主键删除、扩展 `get_status`。
3. 用 `idoc/tmp` 下的临时库验证建库、写入、混合检索、按主键删除，确认不污染现有 `milvus.db`，验证后清理临时文件。

验收：临时 collection 上 dense/sparse 混合检索返回符合预期；`/rag/status` 能返回 schema 与能力字段；服务仍可正常 import。

### Phase 1：入库正确性与增量机制修复

1. `rag/loaders.py`：
   - 按官方精准 API 上限（200 页 / 200MB）对 PDF 自动分卷：当前 919 页拆为 5 卷（200/200/200/200/119），每卷 ≤200 页；用 `pypdf` 在原缓存/临时目录生成分卷，不改动原文件；图片直接送解析（官方图片限制为 200MB，移除“超过 8MB 必须转码”的臆测逻辑，仅保留必要的格式/大小保护）。
   - 显式设置 `tier`（默认 `standard`，来自配置）与 `ocr_mode`，并写入 parser 版本；调用前检查官方限制（页数、体积），超限在本地报错而不是等服务端返回 `-60006`。
   - 新增 `is_valid_parse`（非空、非纯图片占位、表格有数据行）；对 `3.png` 这类密集长图若仍返回占位结果，按纵向切片/裁切分别解析或回退多模态转写，合并文本并清洗水印；仍无效则报错且不写状态。
2. `rag/splitters.py`：表格识别表头行与数据行，保持表头重复与行分组，剔除占位行；关系图按人物节点聚合关系行，限制单块最大长度；PDF 保留章节/标题与页码元数据；统一重排 `id`/`chunk_index`，校验内容不超过字段上限。
3. `rag/ingest.py`：落地 3.5 节状态结构与索引版本；先清理旧块再写新块；`--dry-run` 输出逐来源/逐分卷计划；支持 `--rebuild`、`--force`、`--parts`；图片解析失败不标记完成；按分卷保存进度。
4. 清理旧 `delete_by_source` 或改为安全的按主键实现；避免并发写同一 collection。

验收：
- 对现有缓存重跑 PDF 1-20 页，索引应为 35 块而不是 1 块，`ingest_state` 与 `chunk_ids` 一致。
- 原样复跑 0 次 MinerU 调用、0 次 embedding 写入；`--force` 或修改切分配置只重索引，不重复解析。
- 人为改小切块或改文本后重跑，旧块被清理，无残留。
- 3.png 能产出有效表格块（或明确失败且状态未完成）。

### Phase 2：全量入库（耗时主要在此）

1. Phase 1 验收后执行全量：PDF 按官方上限拆成 5 卷（919 页，总量在每日 1000 页高优先级额度内），逐卷断点续跑；3 张图片全量。按官方限制，本地文件批量单批最多 50 个，5 卷可在单批内提交，是否用 SDK 顺序解析或直接调用批量接口在实现时按可用性选择。
2. 每卷/图片失败可重试；完成后抽查各来源块数、内容与来源元数据；校验 5 卷页码连续覆盖 1-919 且无漏卷。
3. 全量期间不要同时启动 8002 服务访问同一 `milvus.db`（Milvus Lite 单进程文件锁）；或临时用 `MILVUS_URI` 指向远程库。

验收：全部来源 `indexed=true`；抽查覆盖早期/中期/末期页码；重复执行全部跳过。

### Phase 3：在线混合检索与重排

1. 新增 `rag/rerank.py`：按官方 OpenAI 兼容重排接口（`/compatible-api/v1/reranks`）调用 `qwen3-rerank`；支持 `top_n`、超时与异常降级、关闭开关；先用探测脚本确认工作空间端点与模型可用性。
2. `rag/retriever.py`：改为「dense + sparse 混合召回 → RRF → 可选重排 → 带来源编号上下文」；保留错误兜底文案；记录耗时和降级原因；不设绝对分数拒答阈值。
3. `agents/genshin_lore.py`：同步工具描述与系统提示词（来源标注、检索不足时明确说明并允许 web_search 补充）；不改流式协议。
4. `api/v1/rag.py`：扩展状态字段。

验收：
- 语义类问题与精确人名/地名类问题都能命中；重排开启后排序符合预期；关闭重排、重排超时、重排 4xx/5xx 三种情况均能回退且问答不报错。
- `/chat/stream` 仍为裸文本分片，携带来源标注。

### Phase 4：评估与验收工具

1. 新增 `rag/evaluate.py`（离线脚本）与小型评估集（20~30 条问题 + 期望来源/关键词），对比 dense / hybrid / hybrid+rerank 的 Recall@k 与 MRR。
2. 根据结果确定默认 `candidate_k`、`top_k` 与是否默认开启重排。
3. 更新 `backend/src/genshin/docs/原神世界观Agent-架构设计.md` 中向量结构、检索策略、状态字段与验证项；启动方式/接口变化同步到根文档（在 `master` 同步，另按分支规则处理）。

验收：评估脚本可重复运行并输出对比表；文档与实现一致。

## 5. 验证清单

```bash
# 在 backend/ 下执行
uv run python -c "import genshin.main"

# 离线入库（按官方 200 页上限分 5 卷）
uv run python -m genshin.rag.ingest --dry-run
uv run python -m genshin.rag.ingest --parts 1
uv run python -m genshin.rag.ingest --parts 1      # 原样复跑应全部跳过、0 外部调用
uv run python -m genshin.rag.ingest --parts all    # 全量：5 卷 + 3 张图

# 检索评估
uv run python -m genshin.rag.evaluate

# 服务冒烟（注意：不要用 uv run uvicorn，避免 .venv 内嵌旧路径）
uv run python -m uvicorn genshin.main:app --host 127.0.0.1 --port 8002
curl --noproxy '*' http://127.0.0.1:8002/api/v1/rag/status
curl --noproxy '*' http://127.0.0.1:8002/api/v1/chat/messages?thread_id=smoke
```

- 检查 `ingest_state.json` 与索引条数、各来源块数一致。
- 检查本次运行未在 C 盘生成 jieba 缓存或 Milvus 临时文件。
- 验证过程临时文件放 `idoc/tmp/`，结束后清理。

## 6. 风险与取舍

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| MinerU 解析耗时/每日额度 | 919 页在 1000 页/日高优先级额度内，但重试会消耗额度并可能降级到普通队列；5 卷解析仍需等待 | 按官方上限 5 卷而非 46 批；解析/索引分离缓存；断点续跑；失败分卷独立重试；尽量一次提交批量任务 |
| 分卷边界切断内容 | 200 页边界可能切断章节或跨页表格 | 分卷页范围固定记录到元数据；对跨卷边界抽查；必要时调整分卷边界或对边界页做重叠 |
| 长表格图解析失败（3.png 已验证） | 历史时间线缺失 | 显式 tier/OCR 参数 + 解析有效性校验 + 纵向切片重试 / 多模态回退；失败不标记完成 |
| Milvus Lite 限制 | 单进程文件锁、并发写不安全、无内置百炼重排、tokenizer 仅 `standard`/`jieba`、不支持 schema 修改、LSM 删除在 compaction 才物理清理 | 入库与在线服务错峰；重排放独立 HTTP 模块并支持降级；按主键删除；schema 变更走新 collection 重建 |
| jieba 依赖与缓存 | jieba 是 `milvus-lite[chinese]` 可选依赖；分词缓存默认写系统临时目录 | 显式声明依赖；初始化前重定向临时目录到工程内，并在验证中检查 |
| 重排接口不可用/无额度 | 无法启用精排 | 先探测；不可用时默认关闭重排，RRF 混合检索仍可用；重排分数仅作请求内排序，不做跨请求绝对阈值 |
| 现有索引与状态脱节 | 首版 169 条中大量无效/过期数据 | 用 collection v2 重建；旧 collection 在校验完成并经确认后删除，不做原地迁移 |
| 切块与解析版本升级导致全量重建 | 重新调用 embedding 产生费用与时间 | 解析缓存保留在本地，重建时只重新切分/向量化，不重复 OCR |
| 未提交改动与分支纪律 | 误提交或跨分支改动 | 全部改动只留在 `dev-back` 工作区；按 Phase 分批，用户明确确认后再提交 |

## 7. 待确认事项

1. **模型白名单**：已以有效免费额度来源列表（134 个，保存在 `idoc/模型列表.json`）为准，计划内 `qwen3.8-max`、`qwen3.5-omni-plus`、`text-embedding-v4`、`qwen3-rerank` 均在其中。仅需确认 MinerU 外部解析服务是否允许作为例外保留；若不允许，改用额度列表内的 `qwen3.5-ocr` / `qwen-vl-ocr` 逐页 OCR。
2. **范围确认**：本计划默认针对原神 Agent 的 RAG 完整化；如需同时为「AI 私人厨师」建菜谱知识库，请另行说明。
3. **全量入库**：是否本轮直接跑完 919 页（按官方上限拆 5 卷 + 3 张图，在每日 1000 页高优先级额度内），还是先完成代码与第 1 卷验证，再安排全量窗口。
4. **评估脚本**：是否纳入本轮（Phase 4），以及评估集问题数量与覆盖主题。
5. **提交节奏**：是否按 Phase 逐个确认提交（提交信息形如 `feat: ...` / `fix: ...`），旧 collection 与旧派生数据是否可在验证通过后清理。

## 8. Phase 5：解耦与前瞻扩展（2026-12-22）

针对「离线素材随时更改」及后续扩展需求，在不迁移既有 `genshin_lore` 数据与 `ingest_state.json` v2 的前提下完成解耦：

1. **声明与路径解耦**：`manifest.json` 声明素材来源（支持本地文件与网页 URL），`GENSHIN_ASSETS_DIR` / `GENSHIN_DB_DIR` / `GENSHIN_RAG_MANIFEST` 覆盖默认路径；无 manifest 时递归扫描素材目录并按后缀自动路由。`SCHEMA_VERSION` / `SPLITTER_VERSION` 支持环境变量覆盖，不再必须改代码常量。
2. **多格式可插拔**：`SourceAdapter` 协议 + 注册表统一产出 `ParsedDocument`。内置 PDF（MinerU 分卷）、图片（表格图/关系图）、txt/md、Word（.docx）、PPT（.pptx）、Excel（.xlsx）、网页 URL；Office 与网页解析用标准库 `zipfile`/`xml.etree`/`html.parser`，零新增运行时依赖。新格式 = 新增适配器文件 + 注册一行（或外部模块经 `GENSHIN_RAG_ADAPTER_MODULES` 注入），切分器对未知 `doc_type` 自动走通用 Markdown/递归切分。
3. **全量/增量独立可切换**：`--mode incremental|full`（HTTP `mode` 同名字段）。增量依赖指纹与 `ingest_state.json` 逐源比对，缓存命中即跳过外部解析，删除消失源的旧向量；全量不读旧状态、清空 collection 后重建，可 `--force` 忽略解析缓存。两条策略代码路径独立，互不影响。
4. **在线更新预留**：`/api/v1/rag/update`、`/api/v1/rag/reload` 默认关闭，开启后复用同一 `RagUpdateService`；前端设置页提供受 `NEXT_PUBLIC_RAG_ONLINE_UPDATE` 控制的维护入口。在线服务支持连接重载与缓存失效，离线重建后无需重启即可切换到新库。
5. **兼容与验证**：旧 CLI 参数（`--parts`、`--images`、`--force`、`--rebuild`、`--dry-run`）保留映射；`ingest_state.json` v2 结构不变；新增单测覆盖 manifest、适配器扩展、全量/增量策略、reload 与接口开关。

补充（热切换与版本提示）：全量更新支持 `--collection <name>` 写入新 collection 并在成功后切换 `active_collection`（蓝绿切换），在线服务通过 `POST /api/v1/rag/reload` 或连接签名变化自动重连并清空检索缓存；版本不符时 `_load_state()` 明确提示 `--mode full` 重建，不再静默清空状态。
