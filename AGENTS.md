# AGENTS.md

给在本仓库工作的编码 Agent 的项目指南（人类维护者同样适用）。目标：改代码前知道去哪改、改完怎么验、哪些东西不能动。

## 项目是什么

- 一个可运行的「AI 私人厨师」全栈应用：上传食材照片或文字描述，返回可执行的菜谱。
- 前后端同仓：`backend/`（FastAPI + LangChain/LangGraph）、`frontend/`（Next.js 静态导出）。
- 同时保留课程学习资料：`docs/` 是完整的 LangChain 学习笔记，`backend/src/*.ipynb` 是课程 notebook。
- 数据流：浏览器（开发 3000 / 演示 8001）→ FastAPI 8001 → 百炼 OpenAI 兼容接口；图片经 FastAPI 中转上传 OSS（≤5MB，按 IP 限频）。

## 目录职责

```text
backend/
├── src/app/
│   ├── main.py          # FastAPI 实例、CORS、路由挂载、前端静态托管
│   ├── api/v1/          # 路由：chat / models / images
│   ├── agents/          # Agent、工具、系统提示词、checkpoint 读写
│   ├── common/          # config（.env / 路径）、logger
│   ├── models/schemas.py # Pydantic 请求/响应模型
│   └── db/              # SQLite（运行时生成，不提交）
├── src/bailian/         # 百炼额度查询与模型选择 SDK
├── src/*.ipynb          # 课程 notebook，不要批量执行或格式化
├── pyproject.toml       # 依赖（uv 管理，Python 3.12）
└── .env                 # 密钥与模型名（不提交）
frontend/
├── src/styles/          # 全局共享样式：tokens.css / base.css（仅放设计变量与基础 reset）
├── src/components/      # 按域分 auth / chat / layout / ui，样式使用同目录 *.module.css
├── src/services/        # 所有后端请求与流式解析
├── src/hooks/           # useChat 状态机
├── src/utils/           # 纯工具（classes / format / storage 等）
├── src/types/           # Message / ModelOption 等类型
└── src/app/             # App Router 入口、全局样式入口、错误边界与 404
```

## 环境与命令

前提：Python 3.12（见 `.python-version`）、[uv](https://docs.astral.sh/uv/)、Node.js 20.9+ 与 npm。

| 目的 | 命令 |
| --- | --- |
| 后端装依赖 | `cd backend && uv sync` |
| 后端开发 | `cd backend && uv run uvicorn app.main:app --port 8001 --reload` |
| 接口文档 | `http://127.0.0.1:8001/docs` |
| 跑 notebook | `cd backend && uv run jupyter notebook` |
| 前端装依赖 | `cd frontend && npm ci` |
| 前端开发 | `cd frontend && npm run dev`（3000，热更新） |
| 前端构建 | `cd frontend && npm run build`（产物固定为 `frontend/out`） |
| 前端类型检查 | `cd frontend && npx tsc --noEmit` |
| 前端 lint | `cd frontend && npm run lint` |

单端口演示：先构建，再只启 FastAPI（`frontend/out` 由 `backend/src/app/main.py` 直接托管）。**不要再把产物复制到 `backend/src/app/static`**，该目录已废弃。

## 架构要点（改代码前必读）

1. **静态托管优先级**：`STATIC_DIR` 环境变量 > 仓库根 `frontend/out` > 旧的 `backend/src/app/static`（仅兜底）。逻辑在 `backend/src/app/main.py` 的「挂载前端资源」段。
2. **路径基准**：`backend/src/app/common/config.py` 里 `PROJECT_ROOT` 等于 `backend/`，`ENV_PATH` 是 `backend/.env`，SQLite 在 `backend/src/app/db/personal_chief.db`（已被忽略）。因此后端命令必须在 `backend/` 下执行。
3. **会话模型**：前端用 `generateUUID()` 生成 `thread_id` 存进 localStorage；LangGraph 的 `SqliteSaver` 按 `thread_id` 存 checkpoint。前端只维护一条活动会话，没有会话列表接口；`POST /api/v1/chat/stream`、`GET/DELETE /api/v1/chat/messages` 都以 `thread_id` 为唯一键。
4. **模型与 Agent**：`agents/personal_chief.py` 按模型名缓存 agent，共用同一个 checkpointer；默认模型取 `QWEN_OMNI_MODEL`，单次请求可用 `model` 覆盖。`/api/v1/models` 会实时查百炼额度，通常耗时 4~5 秒。
5. **流式协议**：`POST /api/v1/chat/stream` 声明 `text/event-stream`，但服务端 `yield` 的是纯文本分片；前端 `lib/api.ts` 直接按字节拼接，没有解析 `data:` 帧。改协议时两端要同步改。
6. **静态导出约束**：`next.config.ts` 是 `output: "export"`，不能用 server actions、依赖服务端的 route handler、`rewrites`、`next/image` 优化；`npm start` 会直接报错。新增交互只能是客户端组件（`"use client"`）+ 请求 8001。
7. **跨域**：后端 CORS 全开，开发时前端从 3000 直连 8001，不需要代理配置。

## 分支策略

仓库有两条长期开发分支，按目录分工；`master` 做集成，同时是唯一发版分支：

| 分支 | 负责范围 | 允许提交的路径 |
| --- | --- | --- |
| `master` | 集成/稳定 + 发版 | 接收合并；根目录文档与配置（`README.md`、`AGENTS.md`、`版本记录.md`、`.gitignore`、`idoc/`、`docs/`）；发版用的版本号（`backend/pyproject.toml`、`backend/uv.lock`、`backend/src/app/main.py`、`frontend/package.json`、`frontend/package-lock.json`）与 tag |
| `dev-back` | 后端 | `backend/` |
| `dev-front` | 前端 | `frontend/` |

规则：

1. 动手前先执行 `git branch --show-current`；不在对应分支就先 `git switch <branch>`。
2. 功能与业务改动只提交到对应 dev 分支：后端 `backend/` 走 `dev-back`，前端 `frontend/` 走 `dev-front`。不要在前端分支里顺手改 `backend/`，反之亦然。**版本号、版本记录、tag 属于发版动作，统一在 `master` 上做**（见规则 8），不走 dev 分支。
3. 根目录文档/配置与发版结果提交到 `master`，随后同步到两条 dev 分支：`git switch dev-back && git merge master`、`git switch dev-front && git merge master`。
4. 功能完成后从 `master` 合并对应分支，保留分支上下文：`git switch master && git merge --no-ff dev-back -m "merge: 后端 <功能>"`。
5. 同步 `master` 到 dev 分支用 merge，不要 rebase 已共享的历史。
6. 跨端功能按「先后端、后前端」推进：后端在 `dev-back` 完成并合并到 `master` 后，`dev-front` 先 `git merge master`，再对接新接口；不要用前端分支临时改后端绕过依赖。
7. 合并前在当前分支跑完「迭代流程」里的验证项，验证不通过不合并。
8. **发版只在 `master` 上做**：升三处版本号（`backend/pyproject.toml` 后跑 `uv lock`、`backend/src/app/main.py`、`frontend/package.json` 用 `npm version <版本> --no-git-tag-version`）→ 更新 `版本记录.md` → 按「迭代流程」第 4 步验证 → 提交 → `git tag -a vX.Y.Z` → `git push origin master && git push origin vX.Y.Z` → 再把 `master` merge 进两条 dev 分支并推送，让版本号在三条分支上一致。

## 迭代流程

0. **确认分支**：按上面的分支策略切到 `dev-back` / `dev-front` / `master`，一次只在一个分支上工作。
1. **定位层**：只改 UI → 前端；只改接口/Agent/记忆 → 后端；改数据形状 → 两端一起。
2. **后端改动顺序**：`models/schemas.py` → `agents/` 或新服务模块 → `api/v1/` 路由 → `main.py` 挂载（新路由必须 `include_router`）。
3. **前端改动顺序**：`types/chat.ts` → `services/` → `hooks/` → `components/`（含同目录 `*.module.css`）→ 需要共享样式时改 `styles/tokens.css` / `styles/base.css`。
4. **验证**（按改动类型跑对应项）：
   - 后端导入：`cd backend && uv run python -c "import app.main"`
   - 静态目录：`cd backend && uv run python -c "import app.main as m; print(m.static_dir)"`（应为 `.../frontend/out`）
   - 接口：启动 8001 后 `curl --noproxy '*' http://127.0.0.1:8001/api/v1/models`，以及 `http://127.0.0.1:8001/api/v1/chat/messages?thread_id=smoke`
   - 前端：`npx tsc --noEmit` + `npm run build`
   - 端到端：起 8001，浏览器打开 `/`，确认页面渲染、网络请求 200、无 console 报错。
5. **提交**：**必须经用户明确确认后才能提交**；未确认时只把改动留在工作区并向用户说明。确认后按 `<type>: <中文描述>` 提交，`type` 取 `feat / fix / refactor / build / docs / chore`。一次提交只做一件事。
6. **同步文档**：启动方式、目录职责、接口或已知限制发生变化时，同时更新 `README.md` 与 `AGENTS.md`，避免下一位 Agent 按旧命令操作。

## 编码约定

- 文档、注释、提交信息统一用中文。
- 后端：路由按域拆分，Pydantic 模型集中在 `models/schemas.py`，日志用 `app.common.logger.logger`。
- 前端：4 空格缩进、双引号、`@/` 路径别名；沿用 `globals.css` 里的 `--paper / --tomato` 等设计变量与手账风，不引入 UI 组件库；全局共享样式只放 `src/styles/`，组件样式使用同目录 CSS Modules。
- 依赖：后端用 `uv add` 并提交 `uv.lock`；前端用 `npm install` 并提交 `package-lock.json`。不要手改 lockfile。
- notebook 保持原样，不要全量执行后提交输出，除非任务明确要求。
- 临时文件放 `idoc/tmp/`，用完清理；方案文档放 `idoc/`。

## 禁止事项

- **未经用户明确确认，禁止私自提交或改动 Git 历史**：不得自行执行 `git commit`、`git merge`、`git tag`、`git push`、`git reset` 等操作；完成改动后停在未提交状态，等用户确认再提交。
- 不提交 `.env`、`node_modules/`、`.next/`、`out/`、`.venv/`、`*.db`、`__pycache__/`。
- 不在 `dev-back` / `dev-front` 上单独升版本号或打 tag；版本号只从 `master` 同步下来。
- 不新增或恢复 `backend/src/app/static` 构建产物；不要恢复「build 后复制」的老流程。
- 不把密钥写进代码或前端；`NEXT_PUBLIC_*` 会被打进前端包，不能放敏感值。
- 不使用根目录残留的旧 `.venv`（依赖在 `backend/.venv`）。
- 不批量重写 `docs/` 课程笔记，它属于参考资料。

## 已知限制（不要当成 bug 修一半）

- 单会话：localStorage 只有一个 `thread_id`；「新的一餐」目前会调用 `DELETE /chat/messages` 删除当前会话历史。
- 没有会话列表、重命名、删除、搜索；历史消息没有真实时间戳（前端按加载顺序伪造）。
- 没有自动化测试与 CI；验证依赖上面的构建 + curl + 浏览器清单。
- 没有鉴权与多用户隔离，所有会话共用同一个 SQLite 文件。
- 图片上传接口同样没有鉴权，只靠 5MB 体积上限、图片文件头校验和每 IP 20 次/分钟兜底；公网部署前应加网关限流或鉴权。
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
