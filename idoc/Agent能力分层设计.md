---
title: Agent 能力分层设计（应用层能力体系大纲）
tags: [架构, Agent, 能力分层, 扩展点, 索引]
---

# Agent 能力分层设计（大纲）

> 本文是后端"单应用 + Agent 能力分层 + 统一会话"架构的**能力体系索引文档**。
> 基础能力是**抽象扩展点**，不是固定清单；具体工具/中间件会随业务演进。
> **每次新增/替换/调整能力，必须先更新本文对应条目，再改代码。** 本文与 `AGENTS.md` 互链。

## 1. 核心理念

- **一个应用**：单 FastAPI 入口 `backend/src/server.py`（8001），统一 `/api/v1` 路由。
- **Agent = 应用层能力（ModeConfig）**：不是子应用、不是基建。专用模式 = 基础能力 + 声明差异（覆盖人设、追加工具/中间件、替换模型工厂）。
- **基础能力 = 抽象扩展点**：`backend/src/shared/capabilities/` 定义接口与可替换默认实现。通用模式只是"采用基础默认配置的众多模式之一"。
- **统一会话**：一个 `thread_id` 一条会话，消息带 `agent` 标签；会话内可切换模式。
- 新增能力 = `modes/` 加一个配置 → `registry.py` 注册 → 前端 `config/agents.ts` 加一个 key → 本文登记。**不新建 DB、不改编排层、不改启动脚本。**

## 2. 能力分层索引

标记：`抽象`=扩展点契约；`默认`=可替换默认实现；`专用`=某模式覆盖/新增。

| 能力 | 落点 | 层级 | 说明 / 演进规则 |
| --- | --- | --- | --- |
| 提示词分层 | `shared/capabilities/prompts.py` + `prompts/*.md` | 抽象+默认 | 文案外置到 `prompts/<key>.md`（`base.md` 通用 + 各模式领域段），按 `ModeConfig.key` 加载，代码侧零提示词硬编码。新增/改模式提示词只动对应 `.md`；文件缺失时领域段回退空串、基础条款回退内置兜底。读取结果缓存，`reload_prompts()` 可清缓存。 |
| 工具注册/合并 | `shared/capabilities/tools.py` | 抽象+默认 | `merge_tools` 按名去重；`web_search` 是默认基础工具，可替换。新增基础工具改这里并登记。工具结果通过 artifact 自描述 `status/summary/total/shown`，基类只做通用透传，不写死工具名。 |
| 文本清洗 | `shared/text.py` | 通用能力 | `clean_snippet()` 统一清洗搜索摘要里的 Markdown 图片/链接语法与裸 URL（前端 `SourceItem` 有等价兜底）；`extract_reasoning`/`extract_query` 等解析集中于此。 |
| 来源引用编号 | `shared/capabilities/citations.py` | 通用能力 | `attach_refs()` 给每条来源分配全局唯一编号；工具正文用 `[n]`、artifact.sources 带 `ref`，模型引用与前端展示共用同一编号。参考来源由模型引用驱动，不再展示工具候选快照。正文解析兼容半角 `[n]` 与全角【n】（中文模型常输出全角），前后端正则须保持一致。 |
| 中间件注册/合并 | `shared/capabilities/middleware.py` | 抽象+默认 | `base_middleware`（时间戳 + `ExtraBodyMiddleware` 请求级参数注入 + 调用限流，对所有模式无条件启用）；`merge_middleware` 按 name 去重保序。 |
| 模型工厂 | `shared/capabilities/models.py` | 抽象+默认 | `simple_model_factory` / `reasoning_model_factory`（思考字段兼容）。模式可注入自定义工厂。网关地址/密钥从 `shared/config.py` 读取，能力层不绑定具体厂商环境变量。 |
| 请求级模型参数 | `shared/capabilities/models.py` | 抽象+默认 | `build_extra_body(**params)` 通用组装（None 省略）；`map_request_params()` 是**供应商适配层**，把应用层开关（如深度思考）映射到当前网关扩展字段。换网关只改这一个函数。 |
| 模型清单配置 | `shared/config.py` | 配置 | 优先展示模型、类型、排除项、结果条数、网关地址/密钥集中在 config，可由环境变量覆盖；`models_service.py` 只读配置，不在服务层写死供应商清单。 |
| 上下文组装 | `shared/capabilities/context.py` | 抽象+默认 | `ContextMiddleware`：共享近期 N 轮 + 只注入当前模式摘要。摘要键 `(user_id,thread_id,agent)`。**所有模式无条件挂载**（非可选装饰），通用/私厨同样获得工具结果裁剪与记忆管理。 |
| 运行预算（循环/上下文） | `shared/config.py` + `shared/capabilities/middleware.py` | 通用能力 | 工具/模型调用上限、上下文预算集中在 config，默认开启（工具 4 / 模型 6），`AGENT_MAX_*` 可覆盖；限流中间件在 `base_middleware()` 无条件挂载，防 agent 循环失控。模式不重复定义限流。 |
| 会话存储 | `shared/session_store.py` | 共享底座 | 消息/摘要带 `agent` 维度；`thread_summaries` 主键 `(thread_id,agent)`。 |
| 统一编排 | `shared/orchestrator.py` | 共享底座 | 按 `(model,mode)` 缓存 agent、按 `stream_kind` 分发流式；模板方法 `stream()`。 |
| 统一入口 | `server.py` | 应用 | 身份/CORS/账号/静态 + 统一路由。 |
| 模式基类 | `modes/base.py` | 抽象 | `ModeConfig` dataclass + `BaseMode` 模板方法（`build_messages`/`invoke`/`translate_chunk` 钩子）；`get_messages` 统一还原思考/工具步骤/来源/token 用量。工具摘要通用归一：读 artifact 的 `status/summary/total/shown`，缺字段时用正文兜底，不含任何工具名分支。 |
| 历史消息还原 | `modes/base.py` | 通用能力 | 所有模式共用一个 checkpointer，`/api/v1/chat/messages` 固定走基类读取器；按消息 `additional_kwargs.agent` 标记模式，不按线程选模式。 |
| 模式注册表 | `modes/registry.py` | 索引 | `register`/`get_mode`/`iter_modes`，内置 general/chef/genshin。 |

## 3. 具体模式与能力覆盖

| 模式 | 人设段 | 工具 | 中间件 | 模型工厂 | stream_kind | 图片 |
| --- | --- | --- | --- | --- | --- | --- |
| `general` | 通用（无额外领域段） | 继承基础（web_search） | 继承基础 | reasoning | `events` | 否 |
| `chef` | 私人厨师流程 | 继承基础 | 继承基础 | reasoning | `events` | 是 |
| `genshin` | 提瓦特考据流程 | 基础 + `retrieve_lore`（RAG） | 基础 + ContextMiddleware + 限流 | reasoning（带超时/重试） | `events` | 否 |

命名约定：模式 key 按游戏命名（当前仅 `genshin`），便于以后新增其他游戏 agent 时并列扩展；工具名 `retrieve_lore`、collection `genshin_lore`、环境变量 `GENSHIN_*` 保持不变。

思考增量、token 用量、工具调用与来源的**流式翻译**与**历史回放**同属基础能力：`modes/base.py` 的 `translate_chunk` 统一把一次 astream 产出翻译为 `thinking / text / tool_start / tool_end / usage` 事件，`get_messages` 统一从 checkpoint 还原这些字段；所有模式默认走 `events` 流并共用这套翻译，模式只声明差异。`stream_kind` 保留 `text` 仅作兼容（裸文本流会过滤掉非 text 事件）。

**深度思考开关是与"展示思考过程"不同的基础能力**：前者是请求级参数，由前端开关经 `ChatRequest.enable_thinking` 传入，编排层用 `map_request_params()` 映射成网关扩展字段放进 context，`ExtraBodyMiddleware` 在每次模型调用前经 `model_settings` 重新 bind —— 同一 agent 可逐请求开/关，无需按开关重建或缓存多份模型；后者只是把网关返回的 `reasoning_content` 透传展示，取决于模型自身是否默认思考。开关语义（应用层 `enable_thinking`）与网关参数名解耦：**换模型网关只改 `map_request_params()` 一处**，编排、中间件、前端都不动。

领域 heavy 资产（RAG 检索、来源标注的领域逻辑）落在 `domains/genshin/`，由 `modes/genshin.py` 调用；考据模式仅保留 regen 重置、取消清理、超时等专属编排，事件翻译复用基类。上下文裁剪已泛化进基础层 `shared/capabilities/context.py`（共享近期 + 只注入当前模式摘要）。`domains/chef/` 收纳图片上传，`domains/genshin/config.py` 收纳考据专用配置，二者都不是应用入口也不是编排。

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
- 2026-12-20：agent 基建专项复审（严格审查后分 5 轮修复）——（1）工具正文目录补 `snippet` 摘要片段（模型看不到内容才反复搜，即查天气失控的诱因）；（2）所有预算集中 `shared/config.py` 并用健壮解析（非法环境变量不再让模型调用崩溃），删除 `context.py` 私有 `_env_int`；（3）记忆写入闭环：`_resolve_summary` 生成→落库→命中，启用 `_failures` 失败退避，不再只写不读；（4）`clip_tool_output` 提升为 `shared/text.py` 公共能力，消除跨模块私有引用与三处硬编码上限；（5）裁剪纳入中间 AIMessage 的 thinking 字段、工具限流改 `end` 杜绝空转、流式路径过滤限流提示文案；（6）取消清理/重生成重置下沉基类，所有模式统一；context 形状读取收敛到 `context_value`/`context_field` 单一事实源。新增 `test_context.py` 行为测试。影响模式：全部。

## 5. 已知限制

> 明确留待未来处理的事项统一记在根目录 `TODO.md`，不在此处堆积；当前设计下有意接受的边界才列在下方。

- 滚动摘要当前用规则摘要（纯字符串压缩）落库并注入，未接入 LLM 生成摘要；`_resolve_summary` 已留替换点，未来可升级为 LLM 摘要而不改调用方。
- 上下文预算按字符数（非 token）控制，中文/英文 token 密度不同，属保守上界而非精确 token 上限。
- 流式协议保留 `text`/events` 两种，按模式分发，未强行统一为 SSE。

## 6. 新增 Agent 步骤（清单）

1. `modes/<new>.py`：用 `dataclasses.replace(BASE_MODE_CONFIG, ...)` 声明差异（人设段/工具/中间件/模型工厂/stream_kind/图片）。
2. `modes/registry.py`：注册一行。
3. `frontend/src/config/agents.ts`：`AGENTS` 加一个 key、`AGENT_ORDER` 加值。
4. 本文：第 3 节表格加一行、第 4 节记录变更理由。
5. 若新增基础工具/中间件：先改 `shared/capabilities/` 并更新第 2 节索引，再在模式里启用。
