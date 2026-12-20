# 前端（Next.js 16 静态导出）

AI 私人厨师与原神考据助手的单页前端，使用 App Router + React 19 + TypeScript。构建产物为 `frontend/out`，生产环境由 FastAPI 直接托管。

## 命令

```bash
npm ci            # 安装依赖
npm run dev       # 开发服务 http://localhost:3000
npm run lint      # ESLint
npx tsc --noEmit  # 类型检查
npm run build     # 静态构建，输出到 out/
```

接口地址从 `.env.local` 读取（参考 `.env.local.example`）：

- `NEXT_PUBLIC_API_BASE`：AI 私人厨师后端，默认 `http://<当前页面主机名>:8001`
- `NEXT_PUBLIC_GENSHIN_API_BASE`：原神考据助手后端，默认 `http://<当前页面主机名>:8002`
- 未配置时跟随浏览器当前 hostname（`localhost` / `127.0.0.1` / 局域网地址），保证页面与接口同站、登录 Cookie 正常携带
- 同源部署时留空，请求走相对路径

> 项目使用 `output: "export"`，不能使用 server actions、依赖服务端的 route handler 或 `rewrites`；新增交互需写成客户端组件。

## 目录结构

```text
frontend/
├── src/
│   ├── app/                 # App Router：根布局、Server Component 首页、错误边界与全局样式入口
│   │   ├── globals.css      # 全局样式入口：Tailwind + tokens + base
│   │   ├── status.module.css # 404/错误页共用样式
│   │   ├── layout.tsx       # metadata + viewport
│   │   ├── page.tsx         # Server Component，渲染 HomeClient
│   │   ├── error.tsx        # 路由段错误边界
│   │   ├── global-error.tsx # 根布局错误兜底
│   │   └── not-found.tsx    # 404 页面
│   ├── components/
│   │   ├── auth/            # 账号弹窗：本地用户名密码登录/注册
│   │   ├── chat/            # 对话组件：消息、输入框、过程面板、模型选择
│   │   ├── layout/          # 应用外壳：HomeClient、侧栏（含账号区）、顶栏、空状态
│   │   └── ui/              # 通用 UI 基础组件（如 IconButton）
│   ├── config/
│   │   └── agents.ts        # 双 Agent 配置与接口地址
│   ├── hooks/               # useChat 状态机
│   ├── services/            # 接口与流式适配：http / auth / identity / chat / events / images / models / sse / stream
│   ├── utils/               # 纯工具与本地存储：classes / 会话摘要 / 历史转换 / 格式化 / storage / uuid
│   ├── styles/              # 全局共享样式：tokens.css（设计变量）/ base.css（基础 reset）
│   └── types/               # TypeScript 类型（chat / auth）
├── next.config.ts
├── postcss.config.mjs
├── eslint.config.mjs
├── tsconfig.json
├── package.json
└── out/                     # 构建产物（已忽略）
```

## 约定

- 源码统一放在 `src/`，路径别名 `@/*` 指向 `src/*`。
- 不使用 `lib/` 这类含义不清的兜底目录，也不使用 `index.ts` 聚合导出；按 `config` / `services` / `utils` / `hooks` / `components` / `types` 分层，导入直接指向具体文件。
- 组件使用 PascalCase，hooks 以 `use` 开头。
- 样式分两层：全局共享样式放 `src/styles/`（`tokens.css` 设计变量、`base.css` 重置与通用排版），由 `src/app/globals.css` 统一引入；组件样式一律使用与组件同目录的 `Component.module.css`（CSS Modules），通过 `cx` 组合类名，不再向全局追加组件选择器。主题通过 `.theme-chef` / `.theme-genshin` 全局类切换。
- 密钥不能写入前端；`NEXT_PUBLIC_*` 会被打包进产物。
- 历史会话列表与消息正文均由后端 SQLite 统一保存（会话摘要表 `chat_sessions` + checkpoint）；前端启动时请求 `GET /api/v1/chat/sessions` 拉取列表，删除走 `DELETE /api/v1/chat/sessions/{thread_id}`，`localStorage` 只记录当前选中的 `thread_id`（读写统一经过 `src/utils/storage.ts`，隐私模式下不抛错）。

## 接口与交互约定

### 请求与身份

- 所有接口统一走 `src/services/http.ts`：
  - `apiFetch(agent, path, init)`：按 Agent 拼接 `getAgentBase(agent)`、默认携带 `credentials: "include"`、解析非 2xx 的 `detail` / `message` 文案，并统一网络失败与超时提示。
  - `apiFetchAnyAgent(path, init)`：账号/身份类公共接口按 8001、8002 顺序尝试，仅网络失败或超时回退下一个服务，4xx/5xx 业务错误与主动中止直接抛出。
- 页面启动时 `useChat` 先 `await ensureIdentity()`：调用 `GET /api/v1/identity` 建立游客 Cookie `agent0_uid` 并解析当前登录态（`{ok, authenticated, user}`）；全部失败时按游客继续运行。
- 登录/注册/退出由 `src/services/auth.ts` 调用 `POST /api/v1/auth/login|register|logout`（登录态查询与 `/identity` 同源）。账号库与登录 Cookie `agent0_session` 由两个服务共用并在各页面 8001/8002 间共享；同一账号在任意浏览器/设备登录都能读取绑定的历史会话。
- 侧栏账号区展示登录状态：游客显示「游客试用中」与「登录 / 注册」入口，登录后显示用户名与退出按钮；生成回答期间禁止切换账号。账号弹窗（`components/auth/AuthDialog.tsx`）负责本地表单校验并展示后端错误文案（如用户名或密码错误、用户名已被占用）。
- 游客试用再合并：未登录也可以正常聊天；登录/注册成功后 `useChat.applyIdentity` 会用新身份重新拉取两个 Agent 的会话列表并加载匹配会话。首个注册账号还会一次性继承旧库历史；本机游客会话由后端合并进账号。
- 身份切换后会重置 `localStorage` 中不匹配当前身份的 `thread_id`：若账号下没有该会话则生成新 UUID，避免向上一身份的会话发消息导致 404。
- Cookie 按 host 共享：默认接口地址跟随页面 hostname，避免页面在 `127.0.0.1` 而接口指向 `localhost` 形成跨站请求，导致 `SameSite=Lax` 登录 Cookie 不携带、刷新后丢登录态。手工覆盖 `NEXT_PUBLIC_*` 时需保持与页面主机一致；跨来源访问还要在后端 `CORS_ORIGINS` 白名单中配置。清 Cookie 会回到游客态，登录同一账号仍可找回账号数据；游客数据仅存在当前浏览器，未登录前清 Cookie 或换设备不会带到其他设备。
- 图片上传只保留给私厨（`POST /api/v1/images`）；原神侧栏不显示上传入口，请求体只携带文本字段。

### 流式回答

- 私厨走旧版纯文本流 `POST /api/v1/chat/stream`（可带 `image_url`），原神走 SSE `POST /api/v1/chat/stream/events`（事件：`thinking` / `text` / `tool_start` / `tool_end` / `usage` / `done` / `error`）。
- 两种流都接收 `AbortSignal`；生成中发送按钮切换为停止按钮，点击立即停止读取、标记消息「已停止」、运行中的步骤标为 `cancelled`，不写入 `[错误]`，并解锁输入与侧栏。停止不等于删除后端已生成的记录。
- 流式读取有 60 秒空闲超时，超时或连接异常走错误路径并提示「响应超时」/网络错误。
- 重新生成仅对原神开放：`POST /api/v1/chat/stream/events` 传 `{message: "", thread_id, model, regenerate: true}`，前端只替换最后一条助手消息，不追加用户消息；私厨按钮暂不显示。
- 助手消息底部提供复制（`navigator.clipboard.writeText`，失败时临时 `textarea` 兜底，成功后短暂显示「已复制」）与重新生成；最后一条助手消息之外不显示重新生成。

### 滚动与来源

- `.workspace-main` 是滚动容器，距底部约 80px 内才自动跟随流式输出；发送消息、切换 Agent/会话时强制回到底部。
- 用户向上滚动后暂停跟随，右下角出现「回到最新」按钮；上方期间有新内容时按钮带小红点提示，点击回到底部并恢复跟随。
- 过程面板展示工具步骤、摘要与来源；来源项有 `snippet` 时默认折叠在 `<details>` 中，有 `url` 时渲染为 `target="_blank" rel="noopener noreferrer"` 外链，旧历史没有摘要时保持原有简单展示。
- 助手消息元信息区在有来源时显示「来源 N」按钮，点击展开来源摘要/链接，默认保持正文干净；Markdown 正文中的来源引用保持不变。历史消息的 `doc_type` 在 `utils/chat-history.ts` 中转换为前端 `docType`。

### 会话侧栏

- 会话搜索走后端：`GET /api/v1/chat/sessions?q=` 匹配标题、预览与消息正文；输入防抖 250ms，清空立即恢复完整列表，请求序号防止慢响应覆盖新结果。
- 会话重命名调用 `PATCH /api/v1/chat/sessions/{thread_id}`，标题 1~60 字；编辑态自动聚焦，Enter/失焦保存、Esc 取消，空标题不保存，失败保留原标题并在侧栏提示错误。
- 发送、重命名、删除后的列表刷新会带当前搜索词；删除仍使用浏览器 `confirm` 确认。
- 旧的上下文摘要用于模型上下文裁剪，前端不提供跨会话长期记忆入口。

### 模型列表

- `GET /api/v1/models` 由前端在挂载和展开菜单时请求（后端带 TTL 缓存）；手动刷新按钮请求 `GET /api/v1/models?refresh=1` 强制绕过缓存。原神侧会排除不支持工具调用的模型。
