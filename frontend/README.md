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
│   ├── services/            # 接口与流式适配：chat / events / images / models / sse / stream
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
