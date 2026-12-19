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

- `NEXT_PUBLIC_API_BASE`：AI 私人厨师后端，默认 `http://localhost:8001`
- `NEXT_PUBLIC_GENSHIN_API_BASE`：原神考据助手后端，默认 `http://localhost:8002`
- 同源部署时留空，请求走相对路径

> 项目使用 `output: "export"`，不能使用 server actions、依赖服务端的 route handler 或 `rewrites`；新增交互需写成客户端组件。

## 目录结构

```text
frontend/
├── src/
│   ├── app/                 # App Router：根布局、Server Component 首页、错误边界与全局样式入口
│   │   ├── globals.css
│   │   ├── layout.tsx       # metadata + viewport
│   │   ├── page.tsx         # Server Component，渲染 HomeClient
│   │   ├── error.tsx        # 路由段错误边界
│   │   ├── global-error.tsx # 根布局错误兜底
│   │   └── not-found.tsx    # 404 页面
│   ├── components/
│   │   ├── chat/            # 对话组件：消息、输入框、过程面板、模型选择
│   │   └── layout/          # 应用外壳：HomeClient、侧栏、顶栏、空状态
│   ├── config/
│   │   └── agents.ts        # 双 Agent 配置与接口地址
│   ├── hooks/               # useChat 状态机
│   ├── services/            # 接口与流式适配：http / identity / chat / events / images / models / sse / stream
│   ├── utils/               # 纯工具与本地存储：会话摘要、历史转换、格式化、storage、uuid
│   ├── styles/              # tokens / base / shell / chat / composer
│   └── types/               # TypeScript 类型
├── next.config.ts
├── postcss.config.mjs
├── eslint.config.mjs
├── tsconfig.json
├── package.json
└── out/                     # 构建产物（已忽略）
```

## 约定

- 源码统一放在 `src/`，路径别名 `@/*` 指向 `src/*`。
- 不使用 `lib/` 这类含义不清的兜底目录，也不使用 `index.ts` 聚合导出；按 `config` / `services` / `utils` / `hooks` / `components` / `styles` / `types` 分层，导入直接指向具体文件。
- 组件使用 PascalCase，hooks 以 `use` 开头，样式按职责拆分。
- 样式 token 定义在 `src/styles/tokens.css`，主题通过 `.theme-chef` / `.theme-genshin` 切换。
- 密钥不能写入前端；`NEXT_PUBLIC_*` 会被打包进产物。
- 历史会话列表与消息正文均由后端 SQLite 统一保存（会话摘要表 `chat_sessions` + checkpoint）；前端启动时请求 `GET /api/v1/chat/sessions` 拉取列表，删除走 `DELETE /api/v1/chat/sessions/{thread_id}`，`localStorage` 只记录当前选中的 `thread_id`（读写统一经过 `src/utils/storage.ts`，隐私模式下不抛错）。

## 接口与交互约定

### 请求与身份

- 所有接口统一走 `src/services/http.ts` 的 `apiFetch(agent, path, init)`：自动拼接 `getAgentBase(agent)`、默认携带 `credentials: "include"`、解析非 2xx 的 `detail` / `message` 文案，并统一网络失败与超时提示。
- 页面启动时 `useChat` 先 `await ensureIdentity()`：调用一次 `GET /api/v1/identity` 建立 `agent0_uid` HttpOnly Cookie，先请求 8001，失败回退 8002；全部失败时记录错误并允许页面继续。
- Cookie 按 host 共享，开发时必须保持 `localhost` 或 `127.0.0.1` 一致；其他来源需在后端 `CORS_ORIGINS` 白名单中配置，否则跨端口请求拿不到身份 Cookie。
- 会话与消息按匿名 Cookie 用户隔离；清 Cookie 等同新身份，无法跨设备恢复。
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
