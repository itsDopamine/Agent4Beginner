# 前端项目结构优化方案（按业务域就近 + 按真实职责归类）

> 状态：**已实施完成，待用户确认提交**。代码已按本方案改造完毕，**未提交、未切换分支**（`dev-front`）。
> 参考：<https://dools.cc/docs/nextjs/basics/project-structure#next.js项目结构>（参考就近与 one-folder-per-component，不照抄）。
> 本版修正：**不靠名字猜归属，逐个看实现**——service/hook 里混着通用件和 chat 专属件，按真实职责拆开。
> 实施基线：用户选择「撤回前端照抄版改动重做」——先 `git restore`/`git clean` 掉 frontend 下的照抄版（lib/ + app/components/features/），backend 与根目录文档改动保留；功能范围选「按方案完整重建」——从 HEAD 单一 useChat 拆出 Provider 分层 + settings 页 + 改名改密码。
>
> **实施结果（2026-12-21）**：`npx tsc --noEmit` 全绿；`npm run build` 成功静态导出 `/`、`/chat`、`/settings`；端到端浏览器验证 `/`→`/chat` 重定向、chat 页完整渲染、发消息/回复全链路正常、settings 页渲染与「返回对话」跳转正常、console 无错误；冒烟测试数据已清理。设置页入口已优化：登录后点击侧栏头像进入个人中心，路由走 `config/routes.ts` 的 `SETTINGS_HREF`；右侧只保留退出按钮。tsc/build 全绿，浏览器验证头像跳转 `/settings` 正常，临时账号数据已清理。`npm run lint` 剩 2 个既有基线 error（`useChatStore` 的 `chatRef.current = chat`、`useChatSessions` 的 `messageIdCounter.current`，HEAD 原样逻辑，未改动）。

## 1. 结论摘要

- **chat 路由可见**：真实路由 `app/chat/page.tsx` → URL `/chat/`；默认入口 `/` 重定向到 `/chat`。
- **按真实职责归类**：看完每个文件实现后重分——service 里 `models/images/sse` 是通用件，留全局；`chat/events/stream` 是 chat 专属，进 `app/chat/`。hook 里 `useChatAutoScroll` 通用化后留全局 `hooks/`（改名 `useAutoScroll`、去业务耦合）；其余 4 个是 chat 状态机，进 `app/chat/`。
- **组件形态**（不变）：`tsx+css` 成对 → 文件夹 `X/`（含 `index.ts`）；只有 `tsx` → 平铺 `X.tsx`。
- **不要 `lib/`**：保留 `services/`、`utils/`、`config/` 分层；`API_BASE` 放 `config/api.ts`。
- 本轮不改代码，先看方案。

## 2. service 逐个判定（图 1 的质疑）

逐个读实现后，6 个 service 不是都一样：

| 文件 | 实际职责（看代码） | 判定 |
| --- | --- | --- |
| `sse.ts` | `parseSseFrame` / `asRecord`，纯 SSE 帧解析，无请求、无业务 | **通用** → `utils/sse.ts` |
| `models.ts` | `getModels` 请求模型列表；注释明确"全局接口，与具体模式无关" | **通用** → `services/models.ts`（全局） |
| `images.ts` | `uploadImage` 上传图片到 OSS，带 5MB 校验；当前仅私厨用，但能力不绑 chat 状态 | **通用** → `services/images.ts`（全局） |
| `chat.ts` | 会话列表/历史/重命名/删除 + 裸文本流（会话 API） | **chat 专属** → `app/chat/services/chat.ts` |
| `events.ts` | `streamChatEvents` 解析结构化事件、分发思考/工具/来源/usage | **chat 专属** → `app/chat/services/events.ts` |
| `stream.ts` | `runAgentStream` 按 `AGENTS[agent].streamKind` 分发到两种流 | **chat 专属** → `app/chat/services/stream.ts` |

结论：图 1 里"有些从名字看像通用"是对的——`sse/images/models` 确实通用，不该塞进 chat 专属层。

## 3. hook 逐个判定（图 2 的疑问：useChat 是干什么的）

`useChat` 是**聊天域总控状态机**：自己不实现细节，只把 3 个子 hook 组装成一个 `ChatApi` 交给 `ChatProvider`，并处理"账号身份变化时重置会话"。5 个 hook 逐个看：

| hook | 职责（看代码） | 判定 |
| --- | --- | --- |
| `useChat` | 总控：组装 store+sessions+stream，读 `useAuth` 身份，身份切换时重置会话，对外暴露 `ChatApi` | **chat 专属** → `app/chat/hooks/useChat.ts` |
| `useChatStore` | 纯状态容器：`messages/sessions/threadId` 与各类 ref，无业务逻辑 | **chat 专属** → `app/chat/hooks/useChatStore.ts` |
| `useChatSessions` | 会话管理：历史加载、列表刷新/搜索、新建/切换/删除/重命名 | **chat 专属** → `app/chat/hooks/useChatSessions.ts` |
| `useChatStream` | 消息流：`handleSend`/停止/重新生成 + 流式 handlers + 图片上传编排 | **chat 专属** → `app/chat/hooks/useChatStream.ts` |
| `useChatAutoScroll` | 基于 TanStack Virtual 的虚拟滚动 + 末尾锚定；**定稿：改造成通用 hook** | **通用 UI** → `hooks/useAutoScroll.ts`（全局，改名去 Chat 前缀） |

`useChat` 与 `ChatProvider` 的关系：`useChat` 产出状态，`ChatProvider` 把它挂到 Context 跨路由共享（`settings` 页也读）。名字里的 "Chat" 指聊天工作台这个业务域，不是"通用聊天 SDK"。

### 3.1 `useAutoScroll` 通用化改造（本轮定稿）

现在它叫 `useChatAutoScroll`，签名 `useChatAutoScroll(messages: Message[], threadId: string)`，内部还硬编码了 `message.role === "user"` 判定——虽放全局却仍绑 chat 业务，不算真通用。改造为：

- **改名**：`useChatAutoScroll` → `useAutoScroll`，路径 `hooks/useAutoScroll.ts`（全局 `hooks/`）。
- **泛型化**：签名改为 `useAutoScroll<T>(items: T[], opts)`，不依赖 `Message`/`@/types/chat`。
- **业务参数外置**：把 chat 专属的两个概念改为调用方传入——
  - `getItemKey: (item: T, index: number) => string` 取代内部按 `id` 取值；
  - `anchorKey: string` 取代内部 `threadId` + `role === "user"` 的最后一条用户消息 id（贴底触发键）。
- **保留**：TanStack Virtual 的末尾锚定、跟随/解除跟随、`scrollToEnd`、`onScroll` 等滚动行为逻辑不变。
- **调用方**：`app/chat/components/ChatWorkspace/` 改为 `useAutoScroll(messages, {getItemKey: m => m.id, anchorKey: <最后一条 user 消息 id + threadId>})`；`anchorKey` 的计算留在 chat 组件里（那是业务）。

这样 hook 本身零业务依赖，任何"追加列表 + 末尾跟随"场景都能复用。

## 4. utils 逐个判定（chat 专属 vs 通用）

| 文件 | 实际职责 | 判定 |
| --- | --- | --- |
| `chatHistory.ts`（原 `chat-history.ts`） | 后端历史 → 前端消息映射 | chat 专属 → `app/chat/utils/` |
| `chatSessions.ts`（原 `chat-sessions.ts`） | 会话摘要的乐观更新（touch 排序） | chat 专属 → `app/chat/utils/` |
| `chatMessage.ts` | 流式消息 patch（占位、apply 工具/思考、finalize） | chat 专属 → `app/chat/utils/` |
| `citations.ts` | 正文 `[n]` 引用解析，与后端 citations.py 共用编号 | chat 专属 → `app/chat/utils/` |
| `normalize.ts` | 后端字段 → 前端模型归一化（usage/source/token），事件流与历史共用 | chat 专属 → `app/chat/utils/` |
| `sse.ts` | 纯 SSE 帧解析（从 service 挪来） | 通用 → `utils/sse.ts` |
| `classes/format/uuid/storage.ts` | classnames、时间/额度格式化、UUID、localStorage | 通用 → `utils/` |

### 4.1 组件逐个判定（是否通用）

逐个看 14 个组件的 import 与职责，不是全部"非通用"，分三档：

| 档位 | 组件 | 依据 |
| --- | --- | --- |
| **chat 强专属**（读状态/编排/模式配置） | `ChatShell`、`ChatWorkspace`、`AppSidebar`、`ChatInput`、`AgentPicker`、`ChatMessage`、`EmptyState`、`ModeSwitchNotice`、`WorkspaceHeader` | import `useChatApp`/`useAuth`/`AGENTS`/`AgentConfig`，是聊天工作台的状态与模式编排 |
| **通用化后上提** | `ModelSelector`、`ProcessPanel`、`SourceItem`、`RecipeCard` | 功能本就通用：只接 props + 展示数据，不读任何 chat 状态；仅因 import 了 `types/chat` 的类型被误判为"领域内"（见 4.3） |
| **跨业务通用原语** | `IconButton` + 上提的 4 个 | 见 4.3 通用化改造 |
| **取消（业务内联）** | `SourceList` | 只是 `<ul>` + `map` + 查 `displayMap` 的过薄包装，仅 2 个调用点；序号重编逻辑本就在 `ChatMessage` 算好，让调用方自己 map，见 4.3.1 |

- 定稿：4 个上提到 `components/`，按通用组件改造（见 4.3）；`SourceList` 取消、由业务内联（见 4.3.1）；chat 强专属 9 个留 `app/chat/components/`。
- 与 service/hook 的处理一致：靠 import 与职责判定，不靠名字。

### 4.2 命名规范（按文件类型区分，不是不统一）

混用 PascalCase 与 camelCase 是**按类型有意区分**，符合 React/Next.js 生态惯例：

| 文件类型 | 规范 | 例子 |
| --- | --- | --- |
| 组件文件夹与 `.tsx` | PascalCase | `ChatShell/`、`ModelSelector.tsx`、`IconButton.tsx` |
| CSS Module | 与组件同名 + `.module.css` | `ChatShell.module.css` |
| Hook `.ts` | camelCase + `use` 前缀 | `useChat.ts`、`useAutoScroll.ts` |
| service / utils / config `.ts` | camelCase | `chat.ts`、`sse.ts`、`api.ts`、`chatMessage.ts` |
| Next.js 特殊文件 | 全小写固定名 | `page.tsx`、`layout.tsx`、`loading.tsx`、`error.tsx` |
| 类型 `.ts` | camelCase | `auth.ts`、`chat.ts` |

- dools.cc 文档示例组件用 kebab-case（`user-card.tsx`），那是 Tailwind/shadcn 生态风格；本项目 AGENTS.md 约定组件 PascalCase。方案沿用项目约定，不照抄 kebab-case。
- **utils 统一 camelCase**（本轮定稿）：原 `chat-history.ts`/`chat-sessions.ts` 是 kebab-case，与同目录 `chatMessage.ts` 及本节规范冲突，统一改为 `chatHistory.ts`/`chatSessions.ts`；保留 `chat-` 前缀不去掉，与 `chatMessage.ts` 保持一致。
- 目录名 `_` 前缀那套已取消；路由段（`chat/`、`settings/`）小写，组件目录（`ChatShell/`）PascalCase——这是类型差异，不是命名冲突。

### 4.3 4 个组件通用化改造（本轮定稿）

它们"领域内"的标签只因类型从 `types/chat` 导入，逻辑本身零业务。改造 = **把依赖的纯数据类型抽到通用 `types/`，组件改认通用类型**：

| 组件 | 依赖的 `types/chat` 类型 | 通用化做法 |
| --- | --- | --- |
| `ModelSelector` | `ModelOption` | `ModelOption` 移到 `types/model.ts`；组件从那里 import（数据来自全局 `services/models`，本就通用） |
| `ProcessPanel` | `Message`、`ProcessStep`、`ThoughtGroup` | 过程相关类型（`ProcessStep`/`ThoughtGroup`/`ProcessStepStatus`）移到 `types/process.ts`；组件 props 改为 `steps`/`thoughtGroups` 等，不再吃整个 `Message` |
| `SourceItem` | `ProcessSource` | `ProcessSource` 移到 `types/process.ts`（或 `types/source.ts`），组件从通用类型 import；`cleanSnippet` 若仅引用解析用，可保留从 `utils/citations` 导入（纯函数、无业务状态）或一并上提 `utils/` |
| `RecipeCard` | `Recipe` | `Recipe` 移到 `types/recipe.ts`；组件从通用类型 import |

- **类型归属**：`Message`/`AgentKey`/`AgentConfig`/`ChatSession`/`ChatRequest` 等仍是 chat 专属，留 `types/chat.ts`；被通用组件复用的纯数据结构（model/process/source/recipe）抽到独立类型文件，`types/chat.ts` 可 re-export 保持兼容。
- **结果**：4 个组件零 `types/chat` 依赖，放 `components/`（PascalCase 文件夹 + index.ts），任何路由可复用。
- **调用方**：`app/chat/components/` 里引用它们的组件（`ChatWorkspace`、`ChatMessage`、`ProcessPanel` 等）改 import 到 `@/components/X`。

#### 4.3.1 `SourceList` 取消，业务内联（本轮定稿）

`SourceList` 只是 `<ul>` + `sources.map()` + 查 `displayMap` 的过薄包装，仅 2 个调用点，不值得单独成组件。真正有价值的是 `SourceItem`（单条来源的 hostOf、折叠摘要、页码、外链、序号徽标），它保留为通用组件。`SourceList` 删除，逻辑下沉到各调用方：

- **`ChatMessage`**（来源卡片行，需连续序号）：自己写 `<ul className={styles["sources-strip__list"]}>`，在 `map` 里用已有的 `displayMap` 查表算序号：`const display = source.ref !== undefined && displayMap.has(source.ref) ? displayMap.get(source.ref)! : index + 1;`，再 `<SourceItem source={source} index={display}/>`。`displayMap` 本来就由它在 `useMemo` 里用 `buildCitationDisplayMap` 算出，无需组件承载。
- **`ProcessPanel`**（工具步骤来源，不需序号）：自己写 `<ul>` + `map`，直接 `<SourceItem source={source}/>`（不传 index，无徽标）。
- **样式**：`SourceList.module.css` 的 `.source-list`/`--popover`/`--strip` 迁到各调用方自己的 CSS Module（list-style/ flex-wrap/ gap 几行，重复可接受）；`SourceList.tsx` + `.module.css` 一并删除。
- **key**：map 的 key 生成随内联移到调用方。

### 4.4 特殊文件与 chat 专属 utils 说明（答疑）

- **`global-error.tsx` / `not-found.tsx`**：Next.js 框架特殊文件，文件名和位置由框架约定，必须留在 `app/` 根，参与不了组件归类；`error.tsx`、`loading.tsx`、`layout.tsx`、`page.tsx` 同理。它们只放路由级 UI，不算业务组件。
- **`chatHistory.ts`**（原 `chat-history.ts`）：后端历史 → 前端 `Message` 的映射，依赖 `Message`/`ProcessStep`/`ThoughtGroup` 和 `ChatHistoryMessage`，是纯 chat 数据转换 → 留 `app/chat/utils/`。
- **`chatSessions.ts`**（原 `chat-sessions.ts`）：会话摘要截断 + 乐观更新（`touchSession`），依赖 `ChatSession`，是 chat 会话域纯函数 → 留 `app/chat/utils/`。
- 两者都只服务 chat、不被其他路由用，归 `app/chat/utils/` 正确；名字带 `chat` 正是其业务归属的体现，不是命名不一致。

## 5. 目标目录树

```text
frontend/src/
├── app/
│   ├── page.tsx                          # 默认入口 / → 重定向到 /chat
│   ├── layout.tsx                        # 挂账号 AuthProvider + chat ChatProvider
│   │
│   ├── chat/                             # 路由 /chat —— chat 业务域
│   │   ├── page.tsx                      # 聊天页入口
│   │   ├── ChatProvider.tsx              # chat 状态容器（无 css → 平铺）
│   │   ├── components/                   # chat 强专属 9 组（有 css → 文件夹 + index.ts）
│   │   │   ├── ChatShell/ ChatWorkspace/ AppSidebar/ WorkspaceHeader/
│   │   │   ├── ChatInput/ AgentPicker/ ChatMessage/
│   │   │   └── EmptyState/ ModeSwitchNotice/
│   │   ├── hooks/                        # chat 状态机（.ts 平铺）
│   │   │   ├── useChat.ts / useChatStore.ts
│   │   │   ├── useChatSessions.ts / useChatStream.ts
│   │   ├── services/                     # chat 专属请求（.ts 平铺）
│   │   │   └── chat.ts / events.ts / stream.ts
│   │   └── utils/                        # chat 专属纯函数（.ts 平铺）
│   │       └── chatHistory.ts / chatSessions.ts / chatMessage.ts / citations.ts / normalize.ts
│   │
│   ├── settings/
│   │   ├── page.tsx
│   │   └── components/SettingsPage/      # 有 css → 文件夹 + index.ts
│   │
│   ├── components/                       # 账号域全局组件（root layout 挂）
│   │   ├── AuthProvider.tsx              # 无 css → 平铺
│   │   └── AuthDialog/                   # 有 css → 文件夹 + index.ts
│   │
│   ├── loading.tsx                       # 【新增】全局加载态
│   ├── error.tsx / global-error.tsx / not-found.tsx
│   └── globals.css / status.module.css / favicon.ico
│
├── hooks/
│   └── useAutoScroll.ts                  # 通用虚拟滚动（泛型，无 chat 业务依赖）
├── services/                             # 全局请求层（跨业务）
│   └── http.ts / auth.ts / identity.ts / models.ts / images.ts
├── utils/                                # 全局纯工具（跨业务）
│   └── sse.ts / classes.ts / format.ts / uuid.ts / storage.ts
├── config/
│   ├── api.ts                            # 【新增】API_BASE / resolveBase / defaultBase
│   ├── agents.ts                         # 【调整】移除 API_BASE，只留模式 registry
│   └── routes.ts                         # 账户路由常量
├── types/                                # auth.ts / chat.ts / index.ts【新增】+ model.ts / process.ts / recipe.ts【新增】
├── styles/                               # tokens.css / base.css
└── components/                           # 通用组件（有 css → 文件夹 + index.ts，跨路由复用）
    ├── IconButton/                       # 通用 UI 原语
    ├── ModelSelector/                    # 上提通用化（4.3）
    ├── ProcessPanel/
    ├── SourceItem/
    └── RecipeCard/
```

`SourceList` 不建组件、由 `ChatMessage`/`ProcessPanel` 内联（见 4.3.1）。

删除清空的旧目录：`app/components/features/`、`lib/`。

## 6. 组织约定

- **按真实职责，不靠名字**：通用件（无业务状态依赖）留全局层；业务专属件进对应路由域。判定逐个看 import 与职责，不凭文件名。
- **按域就近**：chat 的组件/Provider/状态机/专属 service 与 utils 在 `app/chat/`。
- **组件形态**：`tsx+css` → 文件夹 `X/`（含 `index.ts`）；只有 `tsx` → 平铺。不加 `_`。
- **.ts 文件平铺**：hook/service/utils 是纯逻辑 `.ts`，平铺不建文件夹。
- **跨路由复用**：通用原语与工具放 `app/` 外对应层；通用组件/hook 不得 import `app/` 或 `types/chat` 等业务类型——`useAutoScroll` 用泛型 + 传 key，4 个通用组件把数据类型抽到 `types/model|process|recipe`，实现零业务耦合。
- **框架特殊文件**：`layout/page/loading/error/global-error/not-found` 位置与命名由 Next.js 约定，固定留 `app/` 根，不适用组件分类规则。

## 7. chat 路由与默认进入

- **路由可见**：`app/chat/page.tsx` → 静态产物 `out/chat/index.html`，URL `/chat/`；符合「不用 route group」。
- **默认进入 `/`**：`app/page.tsx` 重定向到 `/chat`。静态导出推荐 `redirect("/chat")`；若构建报错，退化为 client `useEffect` + `router.replace("/chat")`。
- **备选**：`/` 直接复用 `app/chat/page.tsx` 页面组件，两 URL 同内容（代价：内容重复）。主推重定向。
- **设置页跳转**：`config/routes.ts` 与 `AppSidebar`「返回对话」目标改为 `/chat`。
- **跨路由依赖**：`ChatProvider` 在 `app/chat/` 后，root `layout.tsx` 与 `settings` 页从 `@/app/chat/ChatProvider` 导入；仅路径变化。

## 8. 依赖方向

```text
app/layout ──▶ app/components（AuthProvider）+ app/chat/ChatProvider
app/chat/page ──▶ chat/components/* ──▶ chat/ChatProvider ──▶ chat/hooks ──▶ chat/services、chat/utils
app/chat/components/* ──▶ components/{ModelSelector,ProcessPanel,SourceItem,RecipeCard}（通用组件）
chat/components/ChatWorkspace ──▶ hooks/useAutoScroll（泛型，仅传 items/getItemKey/anchorKey）
chat/services（events/stream）──▶ services/http、utils/sse、chat/utils/normalize
全局 services（http/models/images/auth）──▶ config/api、utils
components/* 与 hooks/useAutoScroll ──▶ types/{model,process,recipe}（通用类型），不 import types/chat
config ──▶ types（仅类型）
```

- chat 域内部直接 import，不绕全局；全局层不 import `app/`。
- `sse.ts` 移到 `utils/` 后，`chat/services/events.ts` 从 `@/utils/sse` 导入。
- `useAutoScroll` 在全局 `hooks/`，不 import `types/chat`；chat 组件传入 `getItemKey`/`anchorKey` 完成适配。
- 4 个通用组件只读 `types/model|process|recipe`，chat 组件把领域数据（如 `Message.steps`）作为 props 传进去；`SourceList` 已取消，来源列表由 `ChatMessage`/`ProcessPanel` 自己 map + `<SourceItem>`（见 4.3.1）。

## 9. 需同步更新的项目约束

- `AGENTS.md`：目录职责改为「按真实职责归类 + 按域就近；chat 的组件/状态机/专属 service-utils 在 `app/chat/`，通用件留 `services/utils/hooks`；有 css 组件建文件夹、无 css 平铺」；对话页改为 `chat/page.tsx`、`page.tsx` 重定向；`/settings`「返回对话」目标改 `/chat`。
- `README.md`：首页地址同步为 `/chat`（或说明 `/` 会跳转）。
- 「不用 route group」约定不变（本方案用真实路由段）。

## 10. 实施步骤（确认后）

1. 建 `app/chat/`：强专属 9 组组件各建文件夹；`ChatProvider.tsx` 平铺；`hooks/` 迁入 4 个 chat hook，`services/` 迁入 chat/events/stream，`utils/` 迁入 chat 专属 5 个纯函数。
2. `app/components/` 只留 `AuthProvider.tsx`（平铺）+ `AuthDialog/`（文件夹）；建 `app/settings/components/SettingsPage/`。
3. 4 个组件上提 `components/`（4.3）：先抽 `types/model.ts`/`process.ts`/`recipe.ts`，改组件 import 为通用类型（`ProcessPanel` props 改为 steps/thoughtGroups 而非整个 Message），再改 chat 调用方 import 到 `@/components/X`。
3a. 取消 `SourceList`（4.3.1）：删 `SourceList.tsx` + `.module.css`；`ChatMessage` 自己写 `<ul>` + map 并用已有 `displayMap` 查表算 index 传 `SourceItem`，`ProcessPanel` 自己写 `<ul>` + map 不传 index；两处样式迁到各自 CSS Module。
4. 通用件归位：`sse.ts`→`utils/`，`models.ts`/`images.ts` 留全局 `services/`；`useChatAutoScroll.ts` 改造为泛型 `hooks/useAutoScroll.ts`（见 3.1），去掉 `Message`/`role==="user"`/`threadId` 业务耦合，调用方 `ChatWorkspace` 改传 `getItemKey`/`anchorKey`。
5. 改 import：`layout.tsx`、两个 `page.tsx`、组件互引、`dynamic()`、hook/service/utils 引用，按第 2/3/4 节逐个替换（不用全局 sed）。
6. 新建 `config/api.ts` 迁入 `API_BASE`；`config/agents.ts` 删除该定义；`services/http.ts` 改从 `@/config/api` 导入。
7. 更新 `config/routes.ts` 与 `AppSidebar`「返回对话」目标为 `/chat`。
8. 删清空的 `app/components/features/`、`lib/`。
9. 新增 `app/loading.tsx`、`types/index.ts`；同步 AGENTS.md / README.md（第 9 节）。
10. 验证（见第 11 节），通过后停止，不提交。

## 11. 验证清单

- `cd frontend && npx tsc --noEmit` 全绿。
- `cd frontend && npm run build` 成功，静态导出 `/`（重定向）、`/chat/`、`/settings/` 三路由；`components/` 不生成路由。
- `cd frontend && npm run lint` 无新增问题（仅既有基线项）。
- 浏览器实测（8001 单端口）：`/` 跳到 `/chat/` 且聊天正常；`/settings/`「返回对话」回到 `/chat/`；模式/模型选择器正常；console 无报错。
- 测试临时会话/账号测完即删，不留备份文件。

## 12. 风险与回滚

- 纯结构调整，逻辑不变；改动均留工作区未提交，出问题可直接按 git 恢复。
- 风险点：① 静态导出下 `/` 重定向若构建报错，按第 7 节退化 client redirect；② 引用面广（含 `dynamic()`、跨路由 `ChatProvider`、`sse.ts` 移动），按对照逐个替换并跑 `tsc`；③ `API_BASE` 确认只从 `@/config/api` 取值；④ `useAutoScroll` 改造后锚定行为（贴底/跟随）需浏览器实测确认与改造前一致。

## 13. 待用户确认

1. service 三分（通用 `sse/models/images` 留全局 / 专属 `chat/events/stream` 进 chat）是否认可？
2. 4 个组件上提通用化已定稿（见 4.3），`SourceList` 取消、业务内联已定稿（见 4.3.1）；仍需定的是**类型拆分边界**：`ProcessSource` 归 `types/process.ts` 还是单独 `types/source.ts`？`cleanSnippet` 是否上提全局 `utils/`？
3. `useAutoScroll` 的通用化接口（泛型 `T` + `getItemKey`/`anchorKey` 外置）是否认可？
4. `/` 默认进入：`redirect("/chat")` 跳转（推荐）还是同内容不跳转？
5. **实施基线（关键）**：工作区现有一批未提交改动，是一版"照抄 dools.cc"的半成品——`lib/`（20 个文件，把 services/utils/config 合并进来）＋ `app/components/features/{auth,chat,settings}/` ＋ `layout.tsx` 引用 features 路径。它与本方案（保留 services/utils/config、取消 features 分类、chat 就近）方向相反。是**在这批改动上继续改造**，还是**先恢复到 HEAD 再按方案重做**？
6. 确认后才进入第 10 节实施；本轮不改动任何代码。
