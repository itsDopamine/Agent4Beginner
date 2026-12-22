---
title: Agent 能力分层设计（应用层能力体系大纲）
tags: [架构, Agent, 能力分层, 扩展点, 索引]
---

# Agent 能力分层设计（大纲）

> 本文是后端"单应用 + Agent 能力分层 + 统一会话"架构的**能力体系索引文档**。
> 基础能力是**抽象扩展点**，不是固定清单；具体工具/中间件会随业务演进。
> **每次新增/替换/调整能力，必须先更新本文对应条目，再改代码。** 本文与 `AGENTS.md` 互链。

## 1. 核心理念

- **一个应用**：单 FastAPI 入口 `backend/src/app/main.py`（8001），统一 `/api/v1` 路由；HTTP 层在 `app/api/`，与 Agent 编排解耦。
- **Agent = 应用层能力（ModeConfig）**：不是子应用、不是基建。专用模式 = 基础能力 + 声明差异（覆盖人设、追加工具/中间件、替换模型工厂）。
- **基础能力 = 抽象扩展点**：`backend/src/app/agent/` 按"抽象契约（`contracts.py`）/ 注册表 / 显式装配 + 默认实现"三层组织；`tools/`、`middleware/`、`models/`、`prompts/`、`state.py` 各自独立文件。通用模式只是"采用基础默认配置的众多模式之一"。
- **统一会话**：一个 `thread_id` 一条会话，消息带 `agent` 标签；会话内可切换模式。
- 新增能力 = `app/agent/modes/` 加一个配置 → `app/agent/registry.py` 注册 → 前端 `config/agents.ts` 加一个 key → 本文登记。**不新建 DB、不改编排层、不改启动脚本。**

## 2. 能力分层索引

标记：`抽象`=扩展点契约；`默认`=可替换默认实现；`专用`=某模式覆盖/新增。

| 能力 | 落点 | 层级 | 说明 / 演进规则 |
| --- | --- | --- | --- |
| 能力 | 落点 | 层级 | 说明 / 演进规则 |
| --- | --- | --- | --- |
| 抽象契约 | `app/agent/contracts.py` | 抽象 | `ToolLike` / `MiddlewareFactory` / `ModelFactory` 等 `Protocol` 与类型别名，零实现；注册表只依赖契约，不 import 具体实现。 |
| 集中状态 | `app/agent/state.py` | 抽象 | `StreamState` / `ChatContext` 集中定义，原先散落在 `modes/base.py` 与 `modes/genshin.py`；字段名是与前端事件契约的一部分。 |
| 提示词分层 | `app/agent/prompts/__init__.py` + `app/agent/prompts/*.md` | 抽象+默认 | 文案外置到 `<key>.md`（`base.md` 通用 + 各模式领域段），按 `ModeConfig.key` 加载，代码侧零提示词硬编码。新增/改模式提示词只动对应 `.md`；文件缺失时领域段回退空串、基础条款回退内置兜底。读取结果缓存，`reload_prompts()` 可清缓存。 |
| 工具注册/合并 | `app/agent/tools/registry.py` + `app/agent/tools/__init__.py` | 抽象+默认 | `merge_tools` 按名去重；`BUILTIN_TOOLS` 是显式装配清单，`web_search` 是默认基础工具，可替换。新增基础工具改清单并登记。工具结果通过 artifact 自描述 `status/summary/total/shown`，基类只做通用透传，不写死工具名。 |
| Agent 轨迹留痕与时序 | `app/agent/base.py` + `frontend/src/components/ProcessPanel/` | 通用能力 | 每次工具调用完整保留 `args`（调用参数）、`note`、`result`（工具返回原文）、耗时与状态。思考按批次组织：一次模型输出里的 `reasoning` 与其触发的一批 `tool_calls` 构成思考批次（`thought_groups`/`thoughtGroups`），一段思考只存一次、关联本批全部工具 id，步骤只带 `batch_id` 不内嵌思考；最终回答前的思考留在 `message.thinking`。流式用 `thought_group` 事件独立下发一次、同批工具共享 `batch_id`。前端按批次渲染，多工具时客观标注触发数量，不篡改思考原文也不替模型编造动机。过程面板折叠展示参数与原文。 |
| 来源展示序号与锚点 | `frontend/src/utils/citations.ts` | 通用能力 | 正文 `[n]` 用后端 `ref` 做内部关联，展示序号按正文引用顺序重编为 1..N，正文徽标与来源卡片共用映射表，消除跳号；锚点 id 拼入消息 id（`source-<messageId>-<序号>`），保证同一会话多条消息的来源卡片 id 唯一，引用徽标只跳到本消息的卡片；来源区等正文流式结束后再渲染。 |
| 文本清洗 | `app/core/text.py` | 通用能力 | `clean_snippet()` 统一清洗搜索摘要里的 Markdown 图片/链接语法与裸 URL（前端 `SourceItem` 有等价兜底）；`extract_reasoning`/`extract_query` 等解析集中于此。 |
| 来源引用编号 | `app/agent/citations.py` | 通用能力 | `attach_refs()` 给每条来源分配全局唯一编号；工具正文用 `[n]`、artifact.sources 带 `ref`，模型引用与前端展示共用同一编号。参考来源由模型引用驱动，不再展示工具候选快照。正文解析兼容半角 `[n]` 与全角【n】（中文模型常输出全角），前后端正则须保持一致。 |
| 中间件注册/合并 | `app/agent/middleware/registry.py` + `app/agent/middleware/__init__.py` | 抽象+默认 | `base_middleware()` 是显式装配清单（时间戳 + `ExtraBodyMiddleware` 请求级参数注入 + 调用限流，对所有模式无条件启用）；`merge_middleware` 按 name 去重保序。 |
| 模型工厂 | `app/agent/models/factories.py` | 抽象+默认 | `simple_model_factory` / `reasoning_model_factory`（思考字段兼容）。模式可注入自定义工厂。网关地址/密钥从 `app/core/config.py` 读取，能力层不绑定具体厂商环境变量。 |
| 请求级模型参数 | `app/agent/models/params.py` | 抽象+默认 | `build_extra_body(**params)` 通用组装（None 省略）；`map_request_params()` 是**供应商适配层**，把应用层开关（如深度思考）映射到当前网关扩展字段。换网关只改这一个函数。 |
| 模型清单配置 | `app/core/config.py` | 配置 | 优先展示模型、类型、排除项、结果条数、网关地址/密钥集中在 config，可由环境变量覆盖；`app/services/models.py` 只读配置，不在服务层写死供应商清单。 |
| 上下文组装 | `app/agent/middleware/context.py` | 抽象+默认 | `ContextMiddleware`：共享近期 N 轮 + 只注入当前模式摘要。摘要键 `(user_id,thread_id,agent)`。**所有模式无条件挂载**（非可选装饰），通用/私厨同样获得工具结果裁剪与记忆管理。 |
| 运行预算（循环/上下文） | `app/core/config.py` + `app/agent/middleware/limits.py` | 通用能力 | 工具/模型调用上限、上下文预算集中在 config，默认开启（工具 4 / 模型 6），`AGENT_MAX_*` 可覆盖；限流中间件在 `base_middleware()` 无条件挂载，防 agent 循环失控。模式不重复定义限流。 |
| 会话存储 | `app/core/session_store.py` | 共享底座 | 消息/摘要带 `agent` 维度。**用户维度是存储层的第一约束**：`chat_sessions` 主键 `(thread_id, user_id)`、`thread_summaries` 主键 `(user_id, thread_id, agent)`——`thread_id` 由客户端生成、可被伪造，不能单独当唯一键；旧库在 `_init_schema` 里自动重建迁移。 |
| 用户维度线程键 | `app/core/thread_key.py` | 共享底座 | checkpoint / writes 由 LangGraph 管理、只有 `thread_id` 一个键，没有用户维度。存储键用「用户 + 会话」复合键 `scoped_thread_id(user_id, thread_id)` → `"用户ID::会话ID"`，按**第一个**分隔符还原。**越权在存储层就不可能**：用户 B 即便知道用户 A 的 thread_id，写到的也是自己的命名空间。历史数据用一次性脚本 `scripts/migrate_user_scope.py` 改写，不在读取路径保留兼容分支。 |
| 限流 | `app/core/ratelimit.py` | 共享底座 | 线程安全的滑动窗口限流器，登录/注册、对话流、图片上传共用。计数按「主体 + 动作」分桶；登录的账号维度**只统计失败**（成功清零，不误伤正常用户）。**仅进程内**：多进程部署需在网关层再加一层。 |
| 异常判定 | `app/core/errors.py` | 共享底座 | `httpx.ReadTimeout` / `openai.APITimeoutError` 都不是内置 `TimeoutError` 的子类，只写 `except TimeoutError` 是抓不到任何真实超时的。`is_timeout()` / `is_rate_limited()` 统一判定，避免"捕获了却永不触发"的死分支。 |
| 请求边界 | `app/core/schemas.py` + `app/services/orchestrator.py` | 共享底座 | `ChatRequest` 的 `thread_id`（非空/长度/字符集）、`message`（长度上限）、`model`（字符集/长度/白名单）在入口收口；`resolve_request_model()` 拒绝未授权或不支持工具调用的模型。 |
| 统一编排 | `app/services/orchestrator.py` | 共享底座 | 按 `(model,mode)` 缓存 agent（LRU 淘汰）、按 `stream_kind` 分发流式；模板方法 `stream()`。仅提供编排服务，不构造 HTTP 路由。 |
| RAG 基础能力 | `app/rag/` | 抽象+默认 | 通用离线入库与在线检索基建：`RagProfile` 多实例注册表、`SourceAdapter` 与 manifest、全量/增量策略、Milvus 热切换、检索器与 `build_retrieve_tool()` 工具工厂。领域层只提供 profile 配置、素材资产和领域工具绑定；工具实例由模式显式装配，不进 `BUILTIN_TOOLS`。详见第 8 节。 |
| 统一入口 | `app/main.py` | 应用 | 身份/CORS/账号/静态 + 统一路由挂载（`app/api/routes/`）。 |
| 模式基类 | `app/agent/base.py` | 抽象 | `ModeConfig` dataclass + `BaseMode` 模板方法（`build_messages`/`invoke`/`translate_chunk`/`settle_pending` 钩子）；`get_messages` 统一还原思考/工具步骤/来源/token 用量。工具摘要通用归一：读 artifact 的 `status/summary/total/shown`，缺字段时用正文兜底，不含任何工具名分支。agent 按模型名缓存，**LRU 淘汰**（`AGENT_CACHE_MAX_MODELS`，默认 8）。 |
| 历史消息还原 | `app/agent/base.py` | 通用能力 | 所有模式共用一个 checkpointer，`/api/v1/chat/messages` 固定走基类读取器；按消息 `additional_kwargs.agent` 标记模式，不按线程选模式。读取用用户维度复合键，只能取到本用户自己的会话。 |
| 模式注册表 | `app/agent/registry.py` | 索引 | `register`/`get_spec`/`iter_modes`/`mode_keys`，内置 general/chef/genshin；未知 key 回退 general。 |

## 3. 具体模式与能力覆盖

| 模式 | 人设段 | 工具 | 中间件 | 模型工厂 | stream_kind | 图片 |
| --- | --- | --- | --- | --- | --- | --- |
| `general` | 通用（无额外领域段） | 继承基础（web_search） | 继承基础 | reasoning | `events` | 否 |
| `chef` | 私人厨师流程 | 继承基础 | 继承基础 | reasoning | `events` | 是 |
| `genshin` | 提瓦特考据流程 | 基础 + `retrieve_lore`（RAG） | 基础 + ContextMiddleware + 限流 | reasoning（带超时/重试） | `events` | 否 |

命名约定：模式 key 按游戏命名（当前仅 `genshin`），便于以后新增其他游戏 agent 时并列扩展；工具名 `retrieve_lore`、collection `genshin_lore` 保持不变。通用 RAG 基建参数用 `RAG_*`，考据域专用参数用 `GENSHIN_*`。

思考增量、token 用量、工具调用与来源的**流式翻译**与**历史回放**同属基础能力：`app/agent/base.py` 的 `translate_chunk` 统一把一次 astream 产出翻译为 `thinking / text / tool_start / tool_end / usage` 事件，`get_messages` 统一从 checkpoint 还原这些字段；所有模式默认走 `events` 流并共用这套翻译，模式只声明差异。`stream_kind` 保留 `text` 仅作兼容（裸文本流会过滤掉非 text 事件）。HTTP 侧的 `/chat/stream` 与 `/chat/stream/events` 只是这层能力的两种出口，定义在 `app/api/routes/chat.py`。

**深度思考开关是与"展示思考过程"不同的基础能力**：前者是请求级参数，由前端开关经 `ChatRequest.enable_thinking` 传入，编排层用 `map_request_params()` 映射成网关扩展字段放进 context，`ExtraBodyMiddleware` 在每次模型调用前经 `model_settings` 重新 bind —— 同一 agent 可逐请求开/关，无需按开关重建或缓存多份模型；后者只是把网关返回的 `reasoning_content` 透传展示，取决于模型自身是否默认思考。开关语义（应用层 `enable_thinking`）与网关参数名解耦：**换模型网关只改 `map_request_params()` 一处**，编排、中间件、前端都不动。

领域 heavy 资产（RAG 检索、来源标注的领域逻辑）落在 `app/domains/genshin/`，领域工具 `retrieve_lore` 在 `app/domains/genshin/rag/tool.py`，由 `app/agent/modes/genshin.py` 调用；考据模式仅保留 regen 重置、取消清理、超时等专属编排，事件翻译复用基类。上下文裁剪已泛化进基础层 `app/agent/middleware/context.py`（共享近期 + 只注入当前模式摘要）。`RAG_*` / `GENSHIN_*` 参数在 `app/domains/genshin/config.py`，`MINERU_*` 参数在 `app/domains/genshin/rag/loaders.py`。新增 RAG 域时复用通用配置并新建自己的 `domains/<域>/config.py`。`app/domains/chef/` 收纳图片上传，二者都不是应用入口也不是编排；对应 HTTP 路由收敛在 `app/api/routes/{images,rag}.py`。外部网关 SDK 适配集中在 `app/infrastructure/bailian/`。

## 4. 演进记录

> 每次变更在此追加一行：日期 / 变更 / 理由 / 影响模式。

- 2026-12-20：初版。确立"基础能力=抽象扩展点"；基础工具=web_search；通用/厨师裸文本、考据 SSE；历史=共享近期+只注入当前模式摘要。
- 2026-12-20：目录重组——删除旧 `app/`、`genshin/` 双服务骨架；领域资产迁入 `domains/{chef,lore}`；运行时数据统一到 `src/data/`（sessions.db + lore/ + legacy/）；考据模式改用共享 ContextMiddleware（摘要键含 agent，早期历史按 agent 过滤）。旧运行时测试待按新结构补写。
- 2026-12-20：历史消息还原下沉为通用能力——思考/工具步骤/来源/token 用量统一由 `BaseMode.get_messages` 解析，删除 `LoreMode.get_messages` 覆写；修复中间工具调用后过早清空 `step_map` 导致历史来源丢失的问题。影响模式：全部。
- 2026-12-20：模式 key `lore` 全量改名为 `genshin`（含 `modes/`、`domains/`、前端 `AgentKey` 与历史消息的 agent 标签）；理由：按游戏命名便于并列扩展其他游戏 agent。工具名 `retrieve_lore`、collection、环境变量不变。影响模式：考据模式。
- 2026-12-20：新增用户自主的深度思考开关（应用层 `enable_thinking`）—— 经 context + `ExtraBodyMiddleware` 在每次模型调用前注入 `extra_body`，同一 agent 逐请求切换、不重建；供应商参数映射集中在 `map_request_params()`，换网关只改一处。前端开关持久化到 localStorage。影响模式：全部。
- 2026-12-20：可扩展性与鲁棒性专项——（1）通用组件/底座去除模式硬编码：过程面板标题、状态横幅、图片替代文本、上传占位文案、错误兜底统一由模式配置注入；根主题类 `theme-genshin` 更名 `theme-app`。（2）工具结果改为 artifact 自描述，`modes/base.py` 删除 `retrieve_lore`/`web_search` 分支与来源正则解析，新增工具无需改基类。（3）搜索摘要清洗下沉到 `shared/text.py::clean_snippet` 并在前端兜底，消除畸形 Markdown 图片语法。（4）供应商模型清单/网关地址集中到 `shared/config.py`；`GENSHIN_*` 工具预算变量改为通用键名（保留旧键兼容）。影响模式：全部。
- 2026-12-20：参考来源改为**模型引用驱动**——此前回答下方的来源条是工具候选快照（与正文引用无关、检索几条就展示几条），无语义价值。现由 `shared/capabilities/citations.py` 在一次请求内分配全局唯一 `ref`：工具正文用 `[n]` 目录喂给模型、`artifact.sources` 带同一 `ref`；提示词要求模型在引用句末用 `[n]` 标注，只用真实编号；前端 `utils/citations.ts` 解析正文 `[n]`，只渲染被引用来源、无引用不显示，徽标用 `ref` 对齐正文；顶栏统计同口径。过程面板仍展示工具候选来源（区分"检索到"与"引用了"）。影响模式：全部。
- 2026-12-20：提示词外置为文件——把原先散落在 `prompts.py`/`chef.py`/`genshin.py` 的提示词统一迁到 `prompts/<key>.md`（base + 三个模式，内容适度丰富），`build_system_prompt(..., key=)` 按 mode key 加载，删除 mode 文件里的内联常量。文件缺失时安全兜底、读取结果缓存。理由：专用模式提示词持续扩展，外置便于独立维护与版本对比。影响模式：全部。
- 2026-12-20：运行预算下沉为基础能力（修复查天气触发 16 次工具循环、输入 token 19.6 万的失控）——根因：循环控制/上下文裁剪/记忆摘要被做成模式可选：`enable_context` 仅考据启用、限流靠未设的环境变量默认 0（不限制），且考据另写一套限流。现将三者改为所有模式无条件启用的基础中间件：预算集中 `shared/config.py`（默认工具 4 / 模型 6，`AGENT_MAX_*` 可覆盖），`base_middleware()` 挂载限流，`build_middleware()` 无条件挂 `ContextMiddleware`；删除 `enable_context` 开关与考据重复限流实现。影响模式：全部。
- 2026-12-20：引用标记兼容全角【n】——中文模型按语境输出全角方括号，前后端原先只认半角 `[n]`，导致正文有引用但来源区永远为空。后端 `citation_refs()` 与前端 `parseCitedRefs()` 统一兼容半角/全角；正文引用渲染为可点击徽标并跳到对应来源卡片；来源卡片改按 ref 升序，不再按正文出现顺序。影响模式：全部。
- 2026-12-20：Agent 轨迹完整留痕——此前过程面板只显示工具名、检索词与来源，丢掉了调用参数、模型调用前文字、工具返回原文。现 `tool_start/tool_end` 下发 `args/result`，`get_messages` 从 checkpoint 还原（旧数据同样可恢复）；中间 AIMessage 的正文作为 `note` 挂到对应步骤，不再被误判为最终回答而清空步骤。过程面板折叠展示参数与原文。影响模式：全部。
- 2026-12-20：修正思考时序与来源展示——根因：深度思考模型的思考在 `reasoning_content`、正文 `content` 为空，旧逻辑只取正文导致显示「模型未输出调用说明」，且把所有思考拼成一块固定渲染在步骤下方，顺序错乱。现按真实时序归位：调用工具前的思考作为独立批次、最终回答前的思考留在 `message.thinking`，前端按「思考→工具→返回→思考→正文」渲染。来源展示序号按正文引用顺序重编为 1..N（内部仍用 `ref` 关联）消除跳号，来源区等正文流式结束后再显示避免提前出现。影响模式：全部。
- 2026-12-20：思考改批次模型并修复跨消息锚点冲突——一条 AI 消息里一段 `reasoning` 可与多个 `tool_calls` 同时出现；曾错误地「只把思考挂到第一个步骤」，制造了「思考只对应第一个搜索」的假象，且无法表达同一次输出触发一批工具的事实。现改为思考批次 `thought_groups`（后端）/`thoughtGroups`（前端）：一段思考只存一次，关联本批全部工具 id；各步骤只带 `batch_id`，不内嵌思考。流式用 `thought_group` 事件独立下发一次、同批工具共享 `batch_id`；历史还原按同一结构产出。前端按批次渲染，多工具时客观标注「这段思考之后调用了 N 个工具」，不替模型编造动机、也不篡改思考原文。来源卡片锚点 id 从 `source-<序号>` 改为 `source-<messageId>-<序号>`，正文徽标同步，解决多条消息都有 source-1 导致引用跳到错误消息卡片的问题。影响模式：全部。
- 2026-12-20：agent 基建专项复审（严格审查后分 5 轮修复）——（1）工具正文目录补 `snippet` 摘要片段（模型看不到内容才反复搜，即查天气失控的诱因）；（2）所有预算集中 `shared/config.py` 并用健壮解析（非法环境变量不再让模型调用崩溃），删除 `context.py` 私有 `_env_int`；（3）记忆写入闭环：`_resolve_summary` 生成→落库→命中，启用 `_failures` 失败退避，不再只写不读；（4）`clip_tool_output` 提升为 `shared/text.py` 公共能力，消除跨模块私有引用与三处硬编码上限；（5）裁剪纳入中间 AIMessage 的 thinking 字段、工具限流改 `end` 杜绝空转、流式路径过滤限流提示文案；（6）取消清理/重生成重置下沉基类，所有模式统一；context 形状读取收敛到 `context_value`/`context_field` 单一事实源。新增 `test_context.py` 行为测试。影响模式：全部。
- 2026-12-21：提示词约束思考与工具调用一一对应——联网核对官方 `create_agent`/ToolNode 机制确认：一次模型输出可带多个 `tool_calls` 并并行执行，是官方既定行为、非框架 bug；reasoning 是自由文本、不参与工具路由。真实样本中模型思考只提了一个搜索词却发起两个工具调用，属模型叙述习惯。为让思考可解释，`prompts/base.md` 与兜底文本新增约束：调用工具前须在思考中逐一列出每个工具及目的，使思考与调用一一对应。此为软约束（模型自由文本无法 100% 保证），仅改善呈现、不改官方并行机制。影响模式：全部。
- 2026-12-21：修复流式跨模型顺序错乱——历史路径已按 message 结构正确还原，但流式路径旧逻辑"正文一到就当最终回答、思考当场 flush"无法兼容 deepseek 类模型：它会在工具消息里同时输出"正文导语+思考+工具调用"，导致思考被误发到 `message.thinking`（显示在消息最前）、导语混入正文、工具丢失批次，呈现成"思考→工具→思考→工具→工具→思考→正文"的乱序。改为按 message id 累积正文/思考，依 `finish_reason` 结算：`tool_calls` 的消息把正文存为 `tool_start.note`、思考进 `thought_group`；`stop` 的消息才作为正文+最终思考发出。工具消息结算内容由首个 `tool_start` 取走，同批工具共享 `batch_id`。新增 2 项行为测试。影响模式：全部。

- 2026-12-21：消息模型标注与流式卡顿治理——（1）每条消息标注实际处理模型：`_model_name()` 从 `response_metadata.model_name` 采集，随 `done.model` 下发并在历史 `get_messages()` 输出，前端 `Message.model` 归一化后在 meta 区显示徽标。（2）恢复逐 token 流式：此前为修 deepseek 乱序把正文/思考攒到 `finish_reason` 才一次性下发，呈现为"卡一下、突然渲染一大块"。现在流式过程中按 token 实时下发思考与正文，条件是消息尚未出现工具调用且非工具消息收尾；工具消息在 finish 时用 `reset` 事件撤回误下发的导语/思考，转由 `tool_start.note`/`thought_group` 承载，保住既有批次时序。通用模式走裸文本流无法撤回，额外用提示词约束"工具调用轮正文留空"降低误判。（3）前端 `ChatMessage`/`MarkdownBody` 加 `memo`，流式期间正文用纯文本、定稿后再解析 Markdown，消除每 token 重解析整段的 O(n²) 卡顿。影响模式：全部。
- 2026-12-21：流式期间直接渲染带样式 Markdown——上一版"流式纯文本、定稿才排版"会在收尾瞬间跳变样式，与主流产品边输出边成型不一致。改为流式全程走 `MarkdownBody`，用 `useThrottledContent` 把高频 token delta 合并为约 60ms 的渲染快照（约 16fps），定稿立即用真实 content；`displayMap` 改依赖节流的 `renderContent` 并 `useMemo` 稳定，避免每个 token 都让 `remarkPlugins` 失效重解析整段。既保留逐 token 的流畅度，又让样式随输出同步呈现。影响模式：全部。
- 2026-12-21：流式 Markdown 改用成熟库 Streamdown——手搓 `useThrottledContent` 属于重复造轮子，且无法处理流式未闭合语法（半截 `**粗体`、代码块会在中途闪成乱码）。改用 Vercel 官方 `streamdown`（react-markdown 的 drop-in 替代，块级 memo + remend 补齐未闭合语法 + 流式光标）：从 `streamdown/core` 引入以规避 `rehype-raw`；用 `components` 覆盖剥离默认 Tailwind class 与 shadcn token 依赖，样式交回手账风 `.markdown-body`；自定义 `remarkCitations` 引用插件照常注入（已验证 Streamdown 执行自定义 remark 插件）。同时把 `AppSidebar` 手搓搜索 debounce 换成 `use-debounce` 的 `useDebouncedCallback`。新增依赖 `streamdown`、`use-debounce`。影响模式：全部。
- 2026-12-21：修复 Streamdown 接入的两个回归——（1）传自定义 `remarkPlugins` 会覆盖 Streamdown 默认 GFM 插件，导致表格/删除线退化成裸文本；改为先展开 `defaultRemarkPlugins` 再追加 `remarkCitations`。（2）Streamdown 按块渲染，历史加载后内容分几帧撑高，滚动 effect 在高度未定稿时只滚一次，视图停在中间（表现为刷新后跳到开头）。 scrolling 跟随回归正确基础模型：用 `ResizeObserver` 监听消息列表高度，跟随模式下高度变化即贴底（天然覆盖分块渲染/图片撑高，不猜帧数）；消息 effect 回归同步滚动。曾尝试 rAF 轮询 40 帧，反而引入"上滚后新提问不贴底"——根因是发送只设 `forceScrollRef` 未恢复 `isNearBottomRef`，且 effect 消费标志后 rAF 回调再检查它导致双重失效；改为发送/重生成统一走 `resetScrollFollow()` 恢复跟随。浏览器实测四场景：刷新贴底、上滚后发消息贴底、生成期间贴底、上滚停留原位不被拉回。影响模式：全部。
- 2026-12-21：滚动跟随推倒重写为标准模型——上一版散落在 `HomeClient` 内的三套机制（`messages` effect + `ResizeObserver` + `onScroll`，配合 `isNearBottomRef`/`forceScrollRef`/`lastScrollTopRef`）互相覆盖，且 `ResizeObserver` 观察的 `.message-list` 仅在有消息时挂载、effect 依赖只有 `[loadingHistory]`，导致空会话收到首条消息时新 DOM 未被观察；"向上滚动"用相邻事件差值判断，平滑滚动与内容增长混合时误判，只能靠标志位打补丁。联网核对 assistant-ui `ThreadPrimitiveViewport`、react-window pinned-to-bottom、shadcn `MessageScroller`、TanStack Virtual chat 的滚动契约后，收敛为单一 `pinned` 状态模型，抽成 `hooks/useChatAutoScroll`：`onScroll` 只在距底 >48px 且 scrollTop 向上时取消跟随（向下滚动含程序化贴底/smooth 不打断），`ResizeObserver` 观察始终挂载的 `.chat-column`（而非按需挂载的 `.message-list`），跟随模式下用 rAF 合并到一帧贴底，卸载时取消待执行帧；发送/重生成/切换/新建/删除/回到最新统一走 `resetFollow(behavior)` 恢复跟随并贴底。`HomeClient` 从约 5 个 ref + 2 个 effect + 3 个 ref 宿主精简为一次 hook 调用。浏览器实测五场景全通过：流式期间上滚保持原位不被拉回、上滚后发消息无条件贴底、刷新后历史加载贴底、回到最新恢复贴底、会话切换后贴底；`tsc`/改动文件 lint/`build` 全绿。影响模式：全部。
- 2026-12-21：引用改外链 + 引入虚拟滚动（承接上一条）——用户指出「不引入虚拟库」的判断不该拿测试库样本当消息量级依据（单 thread 无上限，量级增长是时间问题），且结构性冲突应正面解决而非回避。方案：①**引用去锚点**：正文 `[n]`/`【n】` 徽标改为直接跳来源原文 URL；本地资料库来源（RAG，无 url）渲染成不可点击徽标、hover 显示来源信息，不生成死链。后端不改——`ProcessSource.url` 本就存在，仅 web_search 有值、RAG 无值是领域事实；前端形态变化不迫使后端改动。`utils/citations.ts` 移除 `sourceAnchorId`/`anchorPrefix`，`remarkCitations` 只收 `CitationLink` 映射，`SourceList`/`SourceItem` 去掉 `anchorId`。Streamdown 不把 mdast `hProperties` 展开到组件顶层 props（className 不透传），故用带私有区前缀的 title 标记徽标、`a` 组件从 `node.properties.title` 识别并剥离前缀，恢复正常手账风样式。②**虚拟滚动**：装 `@tanstack/react-virtual@3.15.4`，按官方 chat 示例用 `useVirtualizer`（`anchorTo:'end'`/`followOnAppend`/`scrollEndThreshold:80`/`overscan:6`/`measureElement`/`containerRef`/`scrollToEnd`/`directDomUpdates`），`HomeClient` 消息列表改为绝对定位虚拟行。历史加载是「替换数组」非 append，`followOnAppend` 不覆盖，且首次 `scrollToEnd` 早于 `measureElement` 测高——用 `stickRef` + `onChange` 在测量撑高期间补贴底，用户主动上滚（movingUp）才解除。React Compiler 的 `react-hooks/refs` 不认识虚拟库 ref 模式，在 `HomeClient` 文件级精确豁免该规则（本文件无 useRef），`useVirtualizer` 处按 TanStack 维护者建议抑制 `incompatible-library`（已启用 `directDomUpdates`）。浏览器实测：引用徽标 href 为真实外链、样式恢复；刷新/会话切换后贴底、上滚后发消息无条件贴底、回到最新恢复贴底、上滚暂停跟随、虚拟行按需渲染（2~4 行）；console 无报错，测试会话数据已清理。影响模式：全部。
- 2026-12-21：阅读区折叠优化——（1）执行过程面板生成期间展开便于观察，生成结束自动折叠、不再挡正文：把展开状态改为派生值 `manualOpen ?? running`（null 跟随生成状态，用户手动点过才固定），避免 effect 里同步 setState（React Compiler 禁止）。（2）尾部参考来源改为可折叠按钮（默认折叠、显示条数），展开才渲染来源卡片，与过程面板风格一致。（3）正文引用徽标 hover 从「标题 · URL」改为「标题 · 简短摘要」：`ProcessSource.snippet` 经清洗后截断 80 字；把 `SourceItem.cleanSnippet` 提取到 `utils/citations.ts` 与徽标 title 共用，消除重复实现（后端 `shared/text.py` 入库时已清洗一次，前端是二次兜底）。浏览器实测三点均通过：过程面板生成中展开/完成后折叠、来源默认折叠可展开、徽标 title 为摘要而非 URL，console 无报错，测试数据已清理。影响模式：全部。
- 2026-12-21：滚动条样式全局统一——此前三套并存：`styles/base.css` 全局（8px、2px 透明边、999px 圆角、content-box、半透明 thumb，即用户认可的思考区域基准）、侧栏单独覆盖（6px 无边框纯色、`scrollbar-color`）、主区与代码块各自 `scrollbar-width: thin`。`scrollbar-width`/`scrollbar-color` 在 Chrome 121+ 会禁用 `::-webkit-scrollbar` 伪元素，正是深浅不一致的根因。方案：以 `base.css` 全局为唯一基准，删除 `HomeClient.module.css`/`ChatMessage.module.css` 的 `scrollbar-width: thin` 与侧栏的 `scrollbar-width`/`scrollbar-color`/自定义宽度；侧栏仅保留 `::-webkit-scrollbar-thumb` 的 `background-color` 覆盖（`color-mix(in oklch, var(--sidebar-faint) 40%, transparent)`），沿用全局宽度/圆角/透明边/透明 track，保证深色背景可见。其余 overflow 容器（AuthDialog/ModelSelector/ProcessPanel）本就继承全局，无需改动。浏览器实测：侧栏与主区滚动条的 width 8px、radius 999px、border 2px、background-clip content-box 完全一致，仅颜色按背景适配；CDP 注入的临时 DOM 刷新后清除，未产生测试数据。`tsc --noEmit`/`build` 全绿。影响模式：全部（纯样式）。
- 2026-12-21：从单路由重构为配置驱动的多路由骨架（**已被下一条取代**）——此前 `app/page.tsx` 直接渲染 `HomeClient`，侧栏/顶栏/账号弹窗/聊天全包在一个组件里，加页面只能往里塞分支。方案：①用 route group `app/(shell)/` 承载共享 layout，`AppShell` 在其中调用一次 `useChat()` 并经 Context 分发，客户端导航时 layout 不重挂载，账号/会话/thread 状态跨路由共享；`HomeClient` 退化为纯聊天内容区，个人中心 `app/(shell)/profile/page.tsx` 只渲染自己的 header + 内容。②新增 `config/routes.ts` 作为导航注册表单一事实源，`NAV_GROUPS` 分组声明「工作台 / 账号」，`AppSidebar` 的导航与高亮从注册表派生，新增页面 = 加 page.tsx + 注册表加一项，组件里不写死路由。③`AppShell.module.css` 抽出外壳样式（app-shell/workspace/scrim），`HomeClient.module.css` 只留工作区样式。④个人中心展示账号资料（用户名/ID/注册时间）、会话统计（会话数/当前会话消息数，均用现有前端状态）、当前偏好（模型/深度思考），并提供改名/改密码表单；未登录降级为登录引导。后端 `AccountStore` 新增 `rename`/`change_password`（格式/占用校验、当前密码等时校验、当前 token 不吊销），`create_auth_router` 新增 `PATCH /auth/me`、`POST /auth/password`（未登录 401，格式/占用 422/409），新增 2 项单测。
- 2026-12-21：多路由与设置页结构性重做——上一版 route group `(shell)` 让设置页与聊天页共用同一外壳，导致设置页挂着会话侧栏与聊天顶栏；且 `useChat()` 把账号与聊天状态揉成一个上帝 hook 经 `AppShell` 广播，设置页被迫吃下整套聊天状态。按 Next.js 官方文件约定重做：①**弃用 route group**，改普通文件系统路由 `app/page.tsx`（对话）与 `app/settings/page.tsx`（设置），文件树直接映射 URL，不再有括号目录。②**状态按域拆分**：`AuthProvider`（账号身份、登录弹窗、改名改密码、退出）与 `ChatProvider`（会话/消息/侧栏开关）挂在 `src/app/layout.tsx`，跨路由常驻且彼此独立；`useChat()` 瘦身为纯聊天域，账号态改从 `useAuth()` 读，`identityGeneration` 在登录/注册/退出时递增，聊天域据此重置会话避免串号。页面只从 `useAuth()`/`useChatApp()` 读状态，不各自持有 `useChat`。③**外壳分离**：`AppShell` 改名 `ChatShell` 并退化为纯聊天 UI 外壳（会话侧栏 + 工作区），`HomeClient` 改名 `ChatWorkspace` 归入 chat 域；设置页 `SettingsPage` 用独立全屏外壳（顶部返回对话 + 分区导航 + 卡片设置行），不渲染会话侧栏，退出登录改为列表里的低调危险行，去掉重复头像与红色大按钮。④`config/routes.ts` 的 `ACCOUNT_MENU_ITEMS` 指向 `/settings`。组件目录按职责重排为 auth / chat / settings / ui。验证：`tsc --noEmit` 全绿、lint 无新增问题（仅既有基线）、`build` 静态导出生成 `/` 与 `/settings` 两路由。影响模式：全部（前端结构 + 账号能力）。
- 2026-12-21：撤销 `components/layout/` 目录——该目录分类维度与其它目录不一致（auth/chat/settings 按业务域、ui 按通用性、layout 却按角色分），且名字与 Next.js 保留概念 `app/layout.tsx` 撞车易误导；其内 `ChatShell`/`AppSidebar`/`WorkspaceHeader`/`EmptyState` 全部是聊天页专属组件，并非通用布局。四个组件（含各自 CSS Module）整体移入 `components/chat/`，删除空的 layout 目录，修正 4 处 import（`app/page.tsx` 与 chat 内部）。最终 `components/` 只剩 auth / chat / settings / ui：三个业务域 + 一个通用组件，维度统一。`tsc --noEmit` 与 `build` 全绿（`/`、`/settings` 两路由），lint 无新增（既有基线 6 项）。影响模式：全部（纯结构）。
- 2026-12-21：按 Next.js 官方 colocation 重排前端目录——上一版 `components/` 按业务域横切，导致一个页面被拆散到 `app/`（空壳 page）、`components/`（实现）、`hooks/`、`providers/` 四处，改一个功能要跨四个目录，不符合逻辑。查 Next.js 官方 `project-structure` 确认：组件目录组织官方不强制（unopinionated），但明确支持把页面专属代码就近放在路由段内，`_folder` 为私有文件夹（不参与路由），因此按「页面就近 + 全局状态独立 + 通用组件最小化」重排：①首页私有组件（`ChatShell`/`ChatWorkspace`/`ChatMessage`/`ProcessPanel`/`SourceList`/`SourceItem`/`AppSidebar` 等 14 组，含 CSS Module）从 `components/chat/` 移入 `app/_components/`；②设置页私有组件 `SettingsPage` 移入 `app/settings/_components/`；③跨路由常驻的状态容器 `AuthProvider`/`AuthDialog`/`ChatProvider` 移入 `providers/`（与 `app/layout.tsx` 挂载点语义一致）；④`components/` 只保留无业务的通用组件 `ui/IconButton`，删除清空的 auth/chat/settings 目录。全量修正受影响 import（含一次批量替换误把 `ChatProvider` 指向 `@/app/_components/` 的回归，已改为 `@/providers/ChatProvider`），并清理 `.next` 旧 `(shell)` 路由缓存。`tsc --noEmit` 全绿、`build` 静态导出 `/` 与 `/settings`、lint 无新增（既有基线 6 项）。README/AGENTS 目录职责同步更新。影响模式：全部（纯结构）。
- 2026-12-21：后端目录结构重构（参考 FastAPI 官方 Bigger Applications + LangGraph 社区模式）——①引入 `src/` layout 的唯一包 `app/`，入口 `src/server.py` → `app/main.py`，启动改 `uvicorn app.main:app`；HTTP 路由集中到 `app/api/routes/`，路由构造从 `shared/orchestrator.py` 剥离到 `app/api/routes/chat.py`。②底座 `shared/` → `app/core/`，业务服务归 `app/services/`（账号/模型/编排），外部 SDK `bailian/` → `app/infrastructure/bailian/`，领域资产 `domains/` → `app/domains/`（图片上传与 RAG 状态路由归 HTTP 层）。③Agent 能力层由"抽象与实现同文件"改为三层：`app/agent/contracts.py`（Protocol 契约）+ 注册表/显式装配（`registry.py`、`base_middleware()`、`BUILTIN_TOOLS`）+ 每能力一文件（`tools/`、`middleware/`、`models/`、`prompts/`）；`StreamState`/`ChatContext` 归 `app/agent/state.py`，`retrieve_lore` 归 `app/domains/genshin/rag/tool.py`。④提示词随包迁到 `app/agent/prompts/`，账号库归位 `src/data/accounts.db`（1 账号 + 5 会话 token 数据保留），notebook/素材移出 `src/` 到 `tutorials/`、`assets/`。⑤路径基准随层级修正（`BACKEND_ROOT=parents[3]`、`GENSHIN_DIR.parents[3]`、刷新脚本改用 `BACKEND_ROOT` 定位）。理由：Agent 编排与 HTTP 解耦、工具/中间件增长可插拔、新增 Agent 有清晰剧本、基建与业务隔离。验证：导入检查、116 项单测、包发现 17 个、8003 冒烟（identity/rag/status/models 200）全通过。影响模式：全部。

- 2026-12-21：通用 RAG 参数原地改名——embedding、混合检索、重排、检索缓存、PDF 分卷上限在 `app/domains/genshin/config.py` 中改用 `RAG_*`；当前只有一个 RAG 域，未另建基建 config。`GENSHIN_*` 只保留考据域 collection、视觉模型与模型调用参数。向量库地址仍是通用环境变量 `MILVUS_URI`，默认路径由各 RAG 域配置决定，避免迁移现有数据。影响模式：考据 RAG 域。
- 2026-12-21：MinerU 解析配置按真实引用收敛——API 参数（token、解析档位、OCR 模式）用 `MINERU_*`，留在唯一消费点 `app/domains/genshin/rag/loaders.py`；PDF 分卷上限是入库本地预处理参数，用 `RAG_*`，与考据域配置同放在 `app/domains/genshin/config.py`。影响模式：考据 RAG 离线入库。
- 2026-12-22：后端全面审查与修复（19 项，P0×3/P1×5/P2×5/P3×6）——详见 `idoc/后端代码审查报告与修复记录.md`。架构层面的三处结构性变更：①**用户维度下沉到存储层**：新增 `app/core/thread_key.py`，checkpoint / writes 的键从裸 `thread_id` 改为「用户 + 会话」复合键；业务表主键补用户维度（`chat_sessions`→`(thread_id,user_id)`、`thread_summaries`→`(user_id,thread_id,agent)`）；`backfill` 改为只检索当前用户前缀；游客登录/旧数据继承时同步改写 checkpoint 键，历史数据用一次性脚本 `scripts/migrate_user_scope.py` 改写。②**底座新增三块共用能力**：`app/core/ratelimit.py`（登录/注册/对话流/图片上传共用的滑动窗口限流）、`app/core/errors.py`（`httpx`/`openai` 超时的统一判定）、`app/core/schemas.py` 的请求边界收口。③**HTTP 层不再阻塞事件循环**：会话 CRUD 与 `prepare_request` 的同步 sqlite 调用统一 `asyncio.to_thread`。另外：`prepare_request` 补 `await`（此前用户消息从不落库）、CORS 通配符禁凭证、模型名白名单 + agent 缓存 LRU、`GenshinMode` 复用基类 `settle_pending` 收尾兜底、考据配置改用安全解析器、`content_to_text` 合并为单一实现、httpx 连接复用、引入 ruff + mypy + GitHub Actions、依赖加版本约束并拆分 dev 分组。测试从 116 增至 147。影响模式：全部。
- 2026-12-22：RAG 引擎升格为基础能力——把第 7 节落地的「声明→适配→策略→存储」通用引擎从 `app/domains/genshin/rag/` 迁至 `app/rag/`，引入 `rag_id -> RagProfile` 多实例注册表；旧 `GENSHIN_*` 环境变量映射为 `genshin` profile，数据路径与 collection 不变。新增 `build_retrieve_tool()` 工具工厂，`retrieve_lore` 改为领域绑定实例且工具名不变；HTTP 与前端维护入口按 `rag_id` 参数化并保留旧路径别名。影响模式：全部（后续新增 RAG Agent 只需 profile + 工具绑定）。

## 5. 已知限制

> 明确留待未来处理的事项统一记在根目录 `TODO.md`，不在此处堆积；当前设计下有意接受的边界才列在下方。

- 滚动摘要当前用规则摘要（纯字符串压缩）落库并注入，未接入 LLM 生成摘要；`_resolve_summary` 已留替换点，未来可升级为 LLM 摘要而不改调用方。
- 上下文预算按字符数（非 token）控制，中文/英文 token 密度不同，属保守上界而非精确 token 上限。
- 流式协议保留 `text`/events` 两种，按模式分发，未强行统一为 SSE。
- **限流只在进程内生效**：多 worker / 多实例部署时每个进程各算一份，实际阈值会被放大；公网部署应在网关层再加一层限流。
- **OSS 上传对象为 `public-read`**：模型与浏览器都需要匿名读取图片，当前依赖「URL 不可猜测（uuid4）+ 5MB 体积上限 + 文件头校验 + IP/用户双维度限流」作为保护；要改私有读需换预签名 URL 方案。

## 6. 新增 Agent 步骤（清单）

1. `app/agent/modes/<new>.py`：用 `dataclasses.replace(BASE_MODE_CONFIG, ...)` 声明差异（人设段/工具/中间件/模型工厂/stream_kind/图片）。
2. `app/agent/registry.py`：注册一行。
3. `frontend/src/config/agents.ts`：`AGENTS` 加一个 key、`AGENT_ORDER` 加值。
4. 本文：第 3 节表格加一行、第 4 节记录变更理由。
5. 若新增基础工具/中间件：实现放 `app/agent/tools/` 或 `app/agent/middleware/`，在 `app/agent/tools/__init__.py` 的 `BUILTIN_TOOLS` 或 `app/agent/middleware/__init__.py` 的 `base_middleware()` **显式装配**，并更新第 2 节索引，再在模式里启用。**不要改 `app/agent/base.py` 加工具名分支**（基类只做 artifact 通用透传）。

## 7. RAG 解耦与扩展架构（2026-12-22）

> 本节记录 Phase 5 首次解耦；目录随后升格为 `app/rag/` 基础能力，见第 8 节。

为避免离线素材变更牵动代码、并为未来在线更新与多格式接入留出口，考据 RAG 域按「声明 → 适配 → 策略 → 存储」四层拆开：

| 层 | 文件 | 职责 |
| --- | --- | --- |
| 声明层 | `manifest.py` + `GENSHIN_RAG_MANIFEST` | 素材清单（id/kind/path/url/doc_type/enabled）；无清单时扫描 `GENSHIN_ASSETS_DIR` 自动发现；`id` 默认取文件名，与既有 `ingest_state.json` v2 兼容 |
| 适配层 | `contracts.py` + `sources/` | `SourceAdapter` 协议与注册表；内置 pdf/image/text/docx/pptx/xlsx/url，统一产出 `ParsedDocument`（分卷文本 + 指纹 + 元数据）；新增格式只需新增一个适配器并注册，不改入库主流程；支持 `GENSHIN_RAG_ADAPTER_MODULES` 加载外部模块 |
| 策略层 | `updater.py` | `IncrementalStrategy` 与 `FullStrategy` 两条**相互独立**的更新路径：增量按指纹比对、只处理新增/变更/删除；全量不读旧状态、清空 collection 重建；两者由 `RagUpdateService` 统一调度，CLI 与 HTTP 共用 |
| 存储层 | `vectorstore.py` / `retriever.py` | 去全局 MilvusClient 单例，按 `(MILVUS_URI, MILVUS_TOKEN)` 签名连接并支持 `reload_client()`；检索缓存键含索引状态签名，入库后失效 |

路径与版本全部外置：`GENSHIN_ASSETS_DIR`、`GENSHIN_DB_DIR`、`GENSHIN_RAG_MANIFEST`、`GENSHIN_RAG_STATE`、`GENSHIN_RAG_SCHEMA_VERSION`、`GENSHIN_RAG_SPLITTER_VERSION`；默认值保持与现有真实库一致，不迁移历史数据。

在线更新预留：`POST /api/v1/rag/update`（`mode=incremental|full`）与 `POST /api/v1/rag/reload` 默认由 `GENSHIN_RAG_ONLINE_UPDATE=false` 关闭，开启后需登录且命中 `GENSHIN_RAG_UPDATE_USERS` 白名单；前端 `src/services/rag.ts` 与设置页知识库维护区块受 `NEXT_PUBLIC_RAG_ONLINE_UPDATE` 控制，默认隐藏。当前仍以离线 CLI 为主。

影响模式：考据 RAG 域（离线入库与在线检索），不改 Agent 能力层契约与流式协议。

补充（热切换）：`vectorstore` 保留按 `(MILVUS_URI, MILVUS_TOKEN)` 签名的连接缓存与 `reload_client()`，并提供运行时 `active_collection` 切换；全量更新支持写入新 collection 后再切换指针（蓝绿切换），避免原地替换 `milvus.db` 造成在线服务读旧库。`ingest_state.json` 中 schema/embedding/切分版本不符时明确提示使用 `--mode full` 重建。

## 8. RAG 基础能力与多实例注册（2026-12-22）

第 7 节把 RAG 引擎与考据素材解耦，但代码仍挂在 `app/domains/genshin/rag/`。为支持未来新 Agent 接入自己的知识库，引擎升格为 `app/rag/` 基础能力；领域层只保留「实例声明 + 资产 + 工具绑定」。

| 层 | 落点 | 职责 |
| --- | --- | --- |
| 配置与注册 | `app/rag/config.py` | `RagProfile` 与 `rag_id -> RagProfile` 注册表。`RAG_PROFILES` 声明实例；通用参数走 `RAG_*`，实例专属参数走 `RAG_<ID>_*`；`genshin` 兼容旧 `GENSHIN_*`，数据路径、collection、schema 版本与 `ingest_state.json` 保持不变 |
| 契约与适配 | `app/rag/contracts.py`、`sources/` | 所有 profile 共用的 `SourceAdapter` 协议与内置格式适配器，新增格式只注册适配器，不改入库主流程 |
| 离线入库 | `app/rag/manifest.py`、`updater.py`、`ingest.py`、`splitters.py`、`loaders.py` | profile 级 `manifest_path` / `assets_dir` / `state_path` / `cache_dir` / `tmp_dir`；全量与增量策略独立，CLI 用 `--rag-id` 选择实例 |
| 在线检索 | `app/rag/vectorstore.py`、`embeddings.py`、`rerank.py`、`retriever.py` | 连接按 profile 的 `MILVUS_URI` / `MILVUS_TOKEN` 缓存；`active_collection.json` 按 profile 的 `db_dir` 隔离；检索缓存 key 含 `rag_id`、活跃 collection 与状态签名；embedding 按模型名缓存 |
| 工具工厂 | `app/rag/tool_factory.py` | `build_retrieve_tool(rag_id, name, description)` 生成绑定 profile 的检索工具；工具实例由 ModeConfig 显式装配，**不进 `BUILTIN_TOOLS`** |
| 领域实例 | `app/domains/genshin/rag/tool.py`、`domains/<x>/` | `retrieve_lore` 是 `rag_id="genshin"` 的工具绑定，工具名与 artifact 结构不变；新领域只放素材、manifest 和自己的工具绑定 |

HTTP 层：`GET/POST /api/v1/rag/{rag_id}/status|update|reload` 按 profile 执行，旧 `/api/v1/rag/status|update|reload` 保留为 `genshin` 别名；在线更新开关与白名单按 profile 独立。前端维护组件接收 `ragId`，默认 `genshin`。

新增一个带 RAG 的 Agent 只需：①在 `RAG_PROFILES` 增加 `rag_id` 并配置资产/DB/collection；②如需新格式，注册一个 `SourceAdapter`；③用工具工厂生成领域工具并写入 `ModeConfig.tools`；④前端维护入口传 `ragId`。无需复制入库引擎或改 vectorstore/检索缓存。
