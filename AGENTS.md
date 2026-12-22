# AGENTS.md

给在本仓库工作的编码 Agent 的项目指南（人类维护者同样适用）。目标：改代码前知道去哪改、改完怎么验、哪些东西不能动。

## 项目是什么

- 一个可运行的「单应用多能力 Agent」全栈应用：一个 FastAPI 进程、一条会话，用户可在对话内切换通用 / 私厨 / 考据模式。
- 前后端同仓：`backend/`（FastAPI + LangChain/LangGraph）、`frontend/`（Next.js 静态导出）。
- 同时保留课程学习资料：`docs/` 是完整的 LangChain 学习笔记，`backend/tutorials/*.ipynb` 是课程 notebook。
- 数据流：浏览器（开发 3000 / 演示 8001）→ 单一 FastAPI 8001 → 百炼 OpenAI 兼容接口；图片经 FastAPI 中转上传 OSS（≤5MB，按 IP 限频）。

## 目录职责

```text
backend/
├── src/app/             # 唯一 Python 包（src-layout）：HTTP 层 / 底座 / 服务 / Agent 能力层 / 领域资产 / 外部适配
│   ├── main.py          # 唯一 FastAPI 入口：身份/CORS/路由挂载/静态托管（替代旧 src/server.py）
│   ├── api/             # HTTP 层：deps.py + routes/（chat/auth/identity/models/images/rag），不承载编排
│   ├── core/            # 共享底座：config/identity/schemas/db/cache/logging/session_store/text
│   │                    #   + thread_key（用户维度复合键）/ ratelimit（滑动窗口限流）/ errors（超时等判定）
│   ├── services/        # 业务服务：auth（账号）/ models（模型列表）/ orchestrator（模式编排）
│   ├── agent/           # Agent 能力层（与 HTTP 解耦）：contracts/state/base/registry + modes/
│   │                    #   tools/ middleware/ models/ prompts/ citations.py（契约→注册表→实现三层）
│   ├── rag/             # RAG 基础能力：config（RagProfile 注册表）/ contracts / sources / manifest / updater / vectorstore / retriever / tool_factory
│   ├── domains/         # 领域资产（非入口、非编排）：chef/（图片）、genshin/{config,rag/tool}（只留实例声明、素材与领域工具）
│   └── infrastructure/  # 外部 SDK 适配：bailian（额度查询与模型选择）
├── src/data/            # 运行时数据（不提交）：sessions.db、accounts.db、genshin_lore/ RAG 库、legacy/ 迁移源归档
├── tutorials/           # 课程 notebook，不要批量执行或格式化
├── assets/              # 静态素材
├── scripts/             # 一次性脚本：migrate_unify.py（双库合并）/ migrate_user_scope.py（checkpoint 用户维度迁移）
├── pyproject.toml       # 依赖（uv 管理，Python 3.12；packages.find.include = ["app*"]；含 ruff/mypy 配置）
└── .env                 # 密钥与模型名（不提交）
frontend/
├── src/app/             # 路由 + 特殊文件；业务组件按域就近放在路由段下（无 route group、无 _ 私有目录）
│   ├── layout.tsx       # 根布局：挂 AuthProvider + ChatProvider，跨路由常驻
│   ├── page.tsx         # 默认入口 / → 重定向到 /chat
│   ├── chat/            # 路由 /chat —— chat 业务域
│   │   ├── page.tsx / ChatProvider.tsx（chat 状态容器，平铺）
│   │   ├── components/  # chat 强专属组件（有 css → 文件夹 + index.ts）
│   │   ├── hooks/       # useChat 状态机（.ts 平铺）
│   │   ├── services/    # chat 专属请求 chat/events/stream
│   │   └── utils/       # chat 专属纯函数（历史/会话/引用/归一化）
│   ├── settings/        # 独立设置页 /settings：page.tsx + components/SettingsPage/
│   ├── components/      # 账号域全局组件：AuthProvider.tsx（平铺）+ AuthDialog/（文件夹）
│   ├── loading.tsx      # 全局加载态
│   └── error / global-error / not-found / globals.css / status.module.css
├── src/components/      # 通用组件（有 css → 文件夹 + index.ts，跨路由复用）
│   ├── IconButton/ ModelSelector/ ProcessPanel/ SourceItem/ RecipeCard/
├── src/styles/          # 全局共享样式：tokens.css / base.css（仅放设计变量与基础 reset）
├── src/config/          # api.ts（API_BASE）+ agents.ts（模式 registry）+ routes.ts（账户路由）
├── src/services/        # 全局请求层：http/auth/identity/models/images/rag
├── src/hooks/           # 通用 hook：useAutoScroll（泛型虚拟滚动，无业务依赖）
├── src/utils/           # 全局纯工具：sse/cleanSnippet/classes/format/uuid/storage
└── src/types/           # auth/chat + 通用类型 model/process/recipe
```

## 环境与命令

前提：Python 3.12（见 `.python-version`）、[uv](https://docs.astral.sh/uv/)、Node.js 20.9+ 与 npm。

| 目的 | 命令 |
| --- | --- |
| 后端装依赖 | `cd backend && uv sync` |
| 后端开发 | `cd backend && uv run python -m uvicorn app.main:app --port 8001 --reload` |
| 接口文档 | `http://127.0.0.1:8001/docs` |
| 跑 notebook | `cd backend && uv run jupyter notebook` |
| 后端 lint | `cd backend && uv run ruff check .` |
| 后端类型检查 | `cd backend && uv run mypy` |
| 前端装依赖 | `cd frontend && npm ci` |
| 前端开发 | `cd frontend && npm run dev`（3000，热更新） |
| 前端构建 | `cd frontend && npm run build`（产物固定为 `frontend/out`） |
| 前端类型检查 | `cd frontend && npx tsc --noEmit` |
| 前端 lint | `cd frontend && npm run lint` |

CI：`.github/workflows/ci.yml` 在 `master` / `dev-back` / `dev-front` 的推送与 PR 上跑后端 ruff + mypy + 单测 + 应用可导入，前端 `tsc --noEmit` + eslint + build。`ruff format` 暂不作为强制项（全量格式化会产生大量无关改动），需要时单独跑 `uv run ruff format .`。

单端口演示：先构建，再只启 FastAPI（`frontend/out` 由 `backend/src/app/main.py` 直接托管，`resolve_static_dir()` 解析 `STATIC_DIR` 环境变量或仓库根 `frontend/out`）。**不要再把产物复制到旧的 `static` 目录**，该流程已废弃。

## 架构要点（改代码前必读）

1. **静态托管优先级**：`STATIC_DIR` 环境变量 > 仓库根 `frontend/out`。逻辑在 `backend/src/app/core/config.py` 的 `resolve_static_dir()`，由 `backend/src/app/main.py` 在挂载 API 路由之后直接 `app.mount("/")`；无构建产物时返回占位响应。
2. **路径基准**：`backend/src/app/core/config.py` 里 `BACKEND_ROOT` 等于 `backend/`（`parents[3]`），`ENV_PATH` 是 `backend/.env`，统一会话库在 `backend/src/data/sessions.db`、账号库在 `backend/src/data/accounts.db`（均被忽略）。因此后端命令必须在 `backend/` 下执行。新增能力前先读 `idoc/Agent能力分层设计.md`（能力体系索引，先更新文档再改代码）。
3. **会话模型**：前端用 `generateUUID()` 生成全局 `thread_id` 存进 localStorage；同一个 thread 内可切换模式，消息与摘要带 `agent` 标签（`general`/`chef`/`genshin`）。单一 checkpointer 存所有模式消息。**用户维度是存储层的第一约束**：checkpoint / writes 的键是「用户 + 会话」复合键 `scoped_thread_id(user_id, thread_id)`（`app/core/thread_key.py`），业务表主键带 `user_id`（`chat_sessions` → `(thread_id, user_id)`，`thread_summaries` → `(user_id, thread_id, agent)`）。`thread_id` 由客户端生成、可被伪造，**不能单独当唯一键**；会话 CRUD 的回调签名统一是 `(user_id, thread_id)`。历史数据用 `cd backend && uv run python scripts/migrate_user_scope.py --apply` 迁移（默认 dry-run）。HTTP 侧：`POST /api/v1/chat/stream`、`GET/PATCH/DELETE /api/v1/chat/sessions`、`GET /api/v1/chat/messages`。
4. **模型与 Agent**：`app/services/orchestrator.py` 按模式持有 BaseMode 实例，实例内按模型名缓存 agent（**LRU 淘汰**，`AGENT_CACHE_MAX_MODELS` 默认 8），共用同一个 checkpointer；具体编排在 `app/agent/`、HTTP 路由在 `app/api/routes/`，两者解耦。默认模型取 `QWEN_OMNI_MODEL`/`AGENT_DEFAULT_MODEL`，单次请求可用 `model` 覆盖，但必须过 `resolve_request_model()`（字符集校验 + 白名单/排除项）。`/api/v1/models` 会实时查百炼额度，通常耗时 4~5 秒。
5. **流式协议**：三种模式统一走结构化 SSE（`POST /api/v1/chat/stream/events`，输出 `event: <name>\ndata: <json>` 帧：思考/工具/来源/token）；`POST /api/v1/chat/stream` 保留为兼容别名，仅 `stream_kind=text` 时输出裸文本分片（当前内置模式均为 `events`）。协议实现在 `app/agent/base.py` 的 `translate_chunk`，改协议时两端要同步改。
6. **静态导出约束**：`next.config.ts` 是 `output: "export"`，不能用 server actions、依赖服务端的 route handler、`rewrites`、`next/image` 优化；`npm start` 会直接报错。新增交互只能是客户端组件（`"use client"`）+ 请求 8001。
7. **跨域**：后端 CORS 默认只放行本地开发来源（`http://localhost:3000` 等，可用 `CORS_ORIGINS` 覆盖）。**通配符 `*` 与凭证不能并用**：`get_cors_origins()` 含 `*` 时 `add_cors_middleware()` 会强制关闭 `allow_credentials`，避免任意站点带着用户 Cookie 调接口。开发时前端从 3000 直连 8001，不需要代理配置。
8. **领域资产与 RAG 基础能力**：`app/rag/` 是通用 RAG 引擎（`RagProfile` 注册表 + 声明/适配/策略/存储/工具工厂），所有知识库实例共用；`app/domains/chef`（图片上传）、`app/domains/genshin`（考据 profile、素材与 `retrieve_lore` 绑定）只放领域能力，不放引擎、应用入口与编排；对应 HTTP 路由收敛在 `app/api/routes/{images,rag}.py`。`genshin` 数据默认仍在 `backend/src/data/genshin_lore`（Milvus Lite 本地库，沿用 `GENSHIN_*` 环境变量）。新增带 RAG 的 Agent 只需加 profile + 必要时加适配器 + 工具绑定，不复制引擎代码。
9. **按域就近 + 按真实职责归类**：业务组件就近放在使用它的路由段下——chat 的组件/状态机/专属 service 与 utils 在 `src/app/chat/`，settings 页组件在 `src/app/settings/components/`；不用 route group、不用 `_` 私有目录。真正跨路由复用的通用组件放 `src/components/`（有 `tsx+css` 才建文件夹 + `index.ts`，单独 `tsx` 平铺），通用 hook 放 `src/hooks/`，通用请求/工具放 `src/services/`、`src/utils/`。判定归属靠 import 与职责、不靠名字。状态按域拆成 `AuthProvider`（账号身份、登录弹窗、改名改密码，`src/app/components/AuthProvider.tsx`）与 `ChatProvider`（会话/消息/侧栏开关，`src/app/chat/ChatProvider.tsx`），挂在 `src/app/layout.tsx` 跨路由常驻且彼此独立；页面只从 `useAuth()` / `useChatApp()` 读状态，不各自持有 `useChat`。账号切换时 `identityGeneration` 递增，聊天域据此重置会话。账户入口用 `frontend/src/config/routes.ts` 的 `SETTINGS_HREF`（侧栏头像点击进入个人中心）。设置页改名/改密码走 `PATCH /auth/me` 与 `POST /auth/password`；静态导出下每个 page 可单独声明 `metadata`。

## 分支策略

仓库有两条长期开发分支，按目录分工；`master` 做集成，同时是唯一发版分支：

| 分支 | 负责范围 | 允许提交的路径 |
| --- | --- | --- |
| `master` | 集成/稳定 + 发版 | 接收合并；根目录文档与配置（`README.md`、`AGENTS.md`、`版本记录.md`、`.gitignore`、`idoc/`、`docs/`）；发版用的版本号（`backend/pyproject.toml`、`backend/uv.lock`、`backend/src/app/main.py`、`frontend/package.json`、`frontend/package-lock.json`）与 tag |
| `dev-back` | 后端 | `backend/` |
| `dev-front` | 前端 | `frontend/` |

规则：

1. 动手前先执行 `git branch --show-current`；不在对应分支就先 `git switch <branch>`。
2. **原则上**功能与业务改动只提交到对应 dev 分支：后端 `backend/` 走 `dev-back`，前端 `frontend/` 走 `dev-front`。不要在前端分支里顺手改 `backend/`，反之亦然。**版本号、版本记录、tag 属于发版动作，统一在 `master` 上做**（见规则 9），不走 dev 分支。前后端同时修改的需求可按下述例外流程在 `master` 上编码（见规则 7）。
3. 根目录文档/配置与发版结果提交到 `master`，随后同步到两条 dev 分支：`git switch dev-back && git merge master`、`git switch dev-front && git merge master`。
4. 功能完成后从 `master` 合并对应分支，保留分支上下文：`git switch master && git merge --no-ff dev-back -m "merge: 后端 <功能>"`。
5. 同步 `master` 到 dev 分支用 merge，不要 rebase 已共享的历史。
6. 跨端功能按「先后端、后前端」推进：后端在 `dev-back` 完成并合并到 `master` 后，`dev-front` 先 `git merge master`，再对接新接口；不要用前端分支临时改后端绕过依赖。
7. **前后端同时修改的例外流程**：为避免迭代过程中来回切换分支导致两端代码状态不一致，这类需求允许直接在 `master` 分支上编码，但**不在 `master` 上提交**。仍按「先后端、后前端」的顺序编码，并在 `master` 上跑完「迭代流程」第 4 步的全部验证；验证通过后，再分别把后端改动拿到 `dev-back`、前端改动拿到 `dev-front` 提交，各自合并回 `master`（见规则 4），最后按规则 3、5 把 `master` 同步到两条 dev 分支。切换分支前先确认工作区改动已妥善保存，避免丢失未提交内容。
8. 合并前在当前分支跑完「迭代流程」里的验证项，验证不通过不合并。
9. **发版只在 `master` 上做**：升三处版本号（`backend/pyproject.toml` 后跑 `uv lock`、`backend/src/app/main.py` 的 `version=`、`frontend/package.json` 用 `npm version <版本> --no-git-tag-version`）→ 更新 `版本记录.md` → 按「迭代流程」第 4 步验证 → 提交 → `git tag -a vX.Y.Z` → `git push origin master && git push origin vX.Y.Z` → 再把 `master` merge 进两条 dev 分支并推送，让版本号在三条分支上一致。

## 迭代流程

0. **确认分支**：按上面的分支策略切到 `dev-back` / `dev-front` / `master`，一次只在一个分支上工作。前后端同时修改的需求按分支策略规则 7 可在 `master` 上编码（不提交）。
1. **定位层**：只改 UI → 前端；只改接口/Agent/记忆 → 后端；改数据形状 → 两端一起。
2. **后端改动顺序**：先更新 `idoc/Agent能力分层设计.md` → 共享底座 `app/core/`（schemas/config/db）→ Agent 能力层 `app/agent/`（契约/注册表/实现，含 tools/middleware/models/prompts/state）→ 模式 `app/agent/modes/` 或领域资产 `app/domains/` → 编排 `app/services/orchestrator.py` → `app/api/routes/` 加路由、`app/main.py` 挂载（新路由必须 `include_router`）。详见 `idoc/Agent能力分层设计.md` 第 6 节新增 Agent 清单。
3. **前端改动顺序**：页面及其专属组件就近放在 `app/` 对应路由段下（普通文件系统路由，无 route group、无 `_` 私有目录）→ 全局状态放 `app/components/AuthProvider.tsx` 与 `app/chat/ChatProvider.tsx` → 跨页通用组件放 `components/` → 数据形状按归属改 `types/chat.ts` 或通用类型 `types/model|process|recipe.ts` → 接口按归属改全局 `services/` 或 `app/chat/services/` → 领域逻辑改 `app/chat/hooks/`、通用 hook 改 `hooks/` → 共享样式改 `styles/tokens.css` / `styles/base.css`。`config/agents.ts` 只管模式 key，后端地址在 `config/api.ts`，账户路由常量在 `config/routes.ts`。状态归属：账号在 `app/components/AuthProvider`、聊天在 `app/chat/ChatProvider`，页面不各自持有 `useChat`。
4. **验证**（按改动类型跑对应项）：
   - 后端导入：`cd backend && uv run python -c "from app.main import app; print(app.title)"`
   - 后端单测：`cd backend && PYTHONPATH=src uv run python -m unittest discover -s tests -p 'test_*.py'`（应全绿）
   - 后端 lint / 类型：`cd backend && uv run ruff check .` + `cd backend && uv run mypy`（应全绿）
   - 能力装配：`cd backend && PYTHONPATH=src uv run python -c "from app.agent.tools import BUILTIN_TOOLS; from app.agent.middleware import base_middleware; print([t.name for t in BUILTIN_TOOLS], len(base_middleware()))"`
   - 接口：启动 8001 后 `curl --noproxy '*' http://127.0.0.1:8001/api/v1/models`，以及 `http://127.0.0.1:8001/api/v1/chat/messages?thread_id=smoke`、`http://127.0.0.1:8001/api/v1/rag/status`
   - 前端：`npx tsc --noEmit` + `npm run build`
   - 端到端：起 8001，浏览器打开 `/`，确认页面渲染、网络请求 200、无 console 报错。
5. **提交**：**必须经用户明确确认后才能提交**；未确认时只把改动留在工作区并向用户说明。确认后按 `<type>: <中文描述>` 提交，`type` 取 `feat / fix / refactor / build / docs / chore`。一次提交只做一件事。提交粒度按具体情况分析：某一端改动较多时，可按改动范围、功能适当拆成多个 commit；不要过粗也不要过细，只有几个文件改动时不必死板拆分。
6. **同步文档**：启动方式、目录职责、接口或已知限制发生变化时，同时更新 `README.md` 与 `AGENTS.md`，避免下一位 Agent 按旧命令操作。

## 编码约定

- 文档、注释、提交信息统一用中文。
- 后端：Pydantic 模型集中在 `app/core/schemas.py`（领域旧包曾 re-export，现已移除），日志用 `app.core.logging.logger`，配置/路径用 `app.core.config`；Agent 能力扩展点放 `app/agent/`（契约/注册表/实现三层），HTTP 路由只在 `app/api/routes/`，业务服务在 `app/services/`，领域资产在 `app/domains/`，外部 SDK 适配在 `app/infrastructure/`。
- 前端：4 空格缩进、双引号、`@/` 路径别名；沿用 `globals.css` 里的 `--paper / --tomato` 等设计变量与手账风，不引入 UI 组件库；全局共享样式只放 `src/styles/`，组件样式使用同目录 CSS Modules。
- 依赖：后端用 `uv add` 并提交 `uv.lock`；前端用 `npm install` 并提交 `package-lock.json`。不要手改 lockfile。
- notebook 保持原样，不要全量执行后提交输出，除非任务明确要求。
- 临时文件放 `idoc/tmp/`，用完清理；方案文档放 `idoc/`。
- **测试数据用完即清理**：冒烟/自检会话（如 `thread_id=check`）、临时账号等测试产生的数据，在本轮测试结束后必须删除，不留到下一次。清理会话数据在 `backend/` 下执行：按 `user_id` / `thread_id` 删除 `chat_sessions`、`session_messages`、`thread_summaries` 以及 `checkpoints`、`writes`——**后两张表的 `thread_id` 键是「用户 + 会话」复合键**（`scoped_thread_id(user_id, thread_id)`，分隔符 `::`），删时要用复合键而不是裸 `thread_id`。删后核对有效用户数据未受影响。**不要创建备份文件或其它临时副本**：若确需临时文件，操作完当场删除，绝不遗留。
- 历史数据不符合新模型时，优先用一次性迁移/清洗脚本把数据规整到新结构；不在读取路径上长期保留兼容分支（如按旧 `thread_id` 前缀、缺省字段回退）来迁就旧数据。

## 禁止事项

- **未经用户明确确认，禁止私自提交或改动 Git 历史**：不得自行执行 `git commit`、`git merge`、`git tag`、`git push`、`git reset` 等操作；完成改动后停在未提交状态，等用户确认再提交。
- 不提交 `.env`、`node_modules/`、`.next/`、`out/`、`.venv/`、`*.db`、`__pycache__/`。
- 不在 `dev-back` / `dev-front` 上单独升版本号或打 tag；版本号只从 `master` 同步下来。
- 不新增或恢复旧的 `static` 构建产物目录；不要恢复「build 后复制」的老流程，前端产物固定由 `frontend/out` 托管。
- 不把密钥写进代码或前端；`NEXT_PUBLIC_*` 会被打进前端包，不能放敏感值。
- 不使用根目录残留的旧 `.venv`（依赖在 `backend/.venv`）。
- 不批量重写 `docs/` 课程笔记，它属于参考资料。

## 已知限制（不要当成 bug 修一半）

- 单会话：localStorage 只有一个 `thread_id`；「新的一餐」调用 `DELETE /api/v1/chat/sessions/{thread_id}` 删除当前会话（该接口已存在，不是 `DELETE /chat/messages`）。
- 会话列表、重命名、删除、搜索**均已实现**（`GET/PATCH/DELETE /api/v1/chat/sessions`、`GET /api/v1/chat/messages`），历史消息带真实时间戳（`MessageTimeMiddleware` 写入 `created_at`）。
- 已有账号体系（注册/登录/改名/改密码）与**多用户隔离**：会话按 `user_id` 隔离，checkpoint 用用户维度复合键，越权在存储层不可能。但所有会话仍共用同一个 SQLite 文件，没有跨库/跨机的物理隔离。
- 限流（登录/注册/对话流/图片上传）**只在进程内生效**：多 worker / 多实例部署时阈值会被放大，公网部署应在网关层再加一层。
- 图片上传需要身份（游客身份也可），限流按 **IP + 用户**双维度；OSS 对象为 `public-read`（模型与浏览器都要匿名读取），当前依赖「URL 不可猜测（uuid4）+ 5MB 体积上限 + 文件头校验 + 限流」兜底；要做私有读需改预签名 URL 方案。
- 测试套件：`backend/tests/` 共 181 个 unittest 用例（未接入 pytest，已接入 GitHub Actions）。`api/routes/chat.py`、`services/orchestrator.py` 与解耦后的 RAG manifest/适配器/全量增量策略/在线维护接口均已有行为测试；真实 MinerU/OCR 与 Milvus 读写仍属离线链路，靠人工验证。
- `/api/v1/models` 依赖百炼外网额度接口，断网或额度接口异常时模型选择器会为空。

## 常见坑

- **curl 访问本地返回 502 / upstream connect failed**：终端有 `HTTP_PROXY`，请求被代理拦截。加 `--noproxy '*'`，或把 `127.0.0.1,localhost` 放进 `NO_PROXY`。
- **单端口页面不更新**：该模式不热更新，改完前端要重新 `npm run build`。
- **端口占用**：后端 8001、前端 3000；先结束旧进程再启动。
- **SQLite 并发**：checkpointer 与业务表共用同一文件，新增写入逻辑请用短连接，并考虑 `PRAGMA journal_mode=WAL` 与 `busy_timeout`。
- **模型列表慢**：属于外部额度接口耗时，不是前端死循环。

## 相关文档

- `README.md`：总览、启动方式、常见问题。
- `版本记录.md`：tag、提交号与归档链接；发版时在这里追加一行。
- `backend/README.md`：后端启动与目录说明。
- `docs/AI应用开发全程笔记.md`：课程完整笔记（学习用）。
- `idoc/`：专题笔记与方案文档。
- `idoc/Agent能力分层设计.md`：能力体系索引（新增能力先改它，再改代码）。
- `idoc/后端代码审查报告与修复记录.md`：2026-12-21 后端全面审查的 19 项问题、影响评估与修复状态。
