# AI 应用开发学习仓库

从「调通一次大模型 API」到「搭出可管控、可检索、可编排的 Agent」的学习笔记与代码仓库。

- 课程笔记：[AI 应用开发全程笔记（飞书）](https://my.feishu.cn/wiki/PAb6wSNnziRrlEk1PtNcH38LnJZ) · [本地 Markdown 版](docs/AI应用开发全程笔记.md) · [本地 HTML 版](docs/AI应用开发全程笔记.html)
- 配套视频：[黑马程序员 2026 最新版 LangChain + LangGraph 开发实战](https://www.bilibili.com/video/BV178w1z7EHQ)（共 87 集，约 32 小时）
- 课程内容：基于 Python 的 LangChain / LangGraph / LangSmith 技术栈，覆盖 RAG 与 Agent 开发。

## 仓库结构

```text
.
├── README.md                       # 本文件：总览与启动方式
├── backend/                        # Python 后端（FastAPI + LangChain）
│   ├── src/
│   │   ├── app/                    # FastAPI 应用（agents / api / common / models）
│   │   ├── bailian/                # 百炼额度查询与模型选择 SDK
│   │   ├── 00-init.ipynb ~ 06-memory.ipynb   # 课程 notebook
│   │   └── 07-fastapi.py
│   ├── pyproject.toml  uv.lock
│   └── test.py
├── frontend/                       # Next.js 前端（静态导出）
│   ├── app/ components/ lib/ types/
│   ├── out/                        # npm run build 产物，由 FastAPI 直接托管
│   └── package.json  next.config.ts
├── docs/                           # 完整课程笔记（Markdown / HTML）
└── idoc/                           # 专题笔记与临时文件
```

密钥与模型名放在 `backend/.env`（已忽略，不会提交）；前端接口地址放在 `frontend/.env.local`（参考 `.env.local.example`）。

## 学习路线

笔记按「能力栈」组织，每节保留课程集号和时间戳，点击集号即可跳到对应视频。

| 模块 | 集号 | 核心内容 | 学完能做到 |
| --- | --- | --- | --- |
| [00 课程地图](docs/AI应用开发全程笔记.md) | [00–12](https://www.bilibili.com/video/BV178w1z7EHQ?p=1) | 课程版本陷阱、整体能力栈 | 判断一门 LangChain 课是不是旧的 |
| [01 AI 通识地基](docs/AI应用开发全程笔记.md) | [00–12](https://www.bilibili.com/video/BV178w1z7EHQ?p=1) | 神经网络、Token/向量/注意力、模型能力边界、API 规范、SDK、环境搭建 | 调通任意一家模型 API |
| [02 LangChain 入门](docs/AI应用开发全程笔记.md) | [13–27](https://www.bilibili.com/video/BV178w1z7EHQ?p=14) | 模型、消息、提示词、工具、记忆五大件；AI 私厨案例 | 交付带工具和记忆的 Agent |
| [03 Agent 进阶](docs/AI应用开发全程笔记.md) | [28–42](https://www.bilibili.com/video/BV178w1z7EHQ?p=29) | context / state / store、中间件、人机交互、MCP、多智能体 | 做可管控、可审计的业务 Agent |
| [04 RAG 全链路](docs/AI应用开发全程笔记.md) | [43–69](https://www.bilibili.com/video/BV178w1z7EHQ?p=44) | 文档加载与切分、向量化、Milvus、混合检索、Rerank、2-Step/Agentic RAG | 做企业知识库问答 |
| [05 LangGraph](docs/AI应用开发全程笔记.md) | [70–86](https://www.bilibili.com/video/BV178w1z7EHQ?p=71) | StateGraph、条件分支、记忆、ToolNode、workflow 模式 | 做流程确定、可回滚的复杂系统 |
| [06–08 速查与复盘](docs/AI应用开发全程笔记.md) | — | API 速查表、高频踩坑清单、十道自测题与后续练习 | 复习与排错 |

> 课程的分水岭在**第 28 集**：之前是「用」LangChain，之后开始拆它的运行时（context / state / middleware / graph）。只学前半段能写 demo，学完后半段才知道 demo 在线上为什么崩。

## 快速开始

前提：安装 [uv](https://docs.astral.sh/uv/) 和 Python 3.12。

```bash
cd backend
uv sync
uv run jupyter notebook
```

在 `backend/` 下创建 `.env`（已忽略，不会提交），按你使用的模型服务商填写：

```dotenv
# 百炼兼容模式
DASHSCOPE_API_KEY=你的API密钥
DASHSCOPE_BASE_URL=模型服务商的OpenAI兼容模式地址

# 模型名（仅使用控制台可用模型，代码中统一用 os.getenv 读取）
QWEN4_MAX_MODEL=qwen4-max
DEEPSEEK_MODEL=deepseek-v4.1-flash
QWEN_MT_FLASH_MODEL=qwen-mt-flash
QWEN_OMNI_MODEL=qwen3.5-omni-plus
DECISION_MODEL=decision-model

# Ollama 本地模型（本地例外，不在百炼列表中）
OLLAMA_MODEL=mimo-v2.6
```

打开 `backend/src/00-init.ipynb`，运行单元格即可看到多轮对话示例：先用 OpenAI SDK 构造 `client`，再维护 `messages` 数组把历史对话带回给模型。模型名从 `backend/.env` 的 `QWEN4_MAX_MODEL` 读取，改一处即可全局切换。

进阶模块还会用到（在 `backend/` 下执行）：

```bash
uv add langchain langchain-deepseek   # 厂商包不能漏，OpenAI 用 langchain-openai
uv add langgraph-checkpoint-sqlite    # 需要数据库持久化记忆时
```

## 运行私厨应用

后端在 `backend/`（FastAPI，8001），前端在 `frontend/`（Next.js，开发端口 3000）。前后端在同一仓库，改前端不需要打包复制。

### 方式一：双进程开发（推荐）

```bash
# 终端 1：后端
cd backend
uv sync
uv run uvicorn app.main:app --port 8001 --reload
```

```bash
# 终端 2：前端
cd frontend
npm ci
npm run dev
```

打开 <http://localhost:3000>。修改 `frontend/app`、`frontend/components`、`frontend/lib` 保存即热更新；修改 `backend/src` 后由 `--reload` 自动重启。接口文档：<http://127.0.0.1:8001/docs>。

### 方式二：单端口演示

```bash
cd frontend && npm run build      # 产物固定输出到 frontend/out
cd ../backend && uv run uvicorn app.main:app --port 8001
```

打开 <http://127.0.0.1:8001>。`backend/src/app/main.py` 直接托管 `frontend/out`（可用 `STATIC_DIR` 环境变量覆盖），不需要复制；此模式下前端改动需重新 build。

### 前端接口地址

默认 `http://localhost:8001`。需要修改时复制 `frontend/.env.local.example` 为 `.env.local`：

```dotenv
NEXT_PUBLIC_API_BASE=http://localhost:8001
```

跨机器访问前把地址改成对端可访问的地址；同源部署（FastAPI 托管前端）可留空，请求会走相对路径。

## 笔记怎么用

1. **第一遍**：只看每节的「一句话结论」和对比表，建立地图。
2. **第二遍**：跟着代码块敲；报错先查笔记第 7 节「高频踩坑清单」。
3. **复习**：只看时间戳和加粗的 API 名，能回忆起上下文就算过。
4. **回看视频**：每节标题的集号就是该集链接；带 ▶ 的时间码是需要看画面才懂的地方（界面操作、报错现场、实测对比）。

几个贯穿全课的结论：

- **大模型应用 = 模型推理/生成能力 + 传统编程的精确计算与控制能力**。模型服务端无状态，历史由客户端的 `messages` 维护。
- **context / state / store 三者作用域不同**：分别是单次调用的身份、会话内的状态、跨会话的偏好。
- **建库和查询必须用同一个向量模型**，不同模型的向量空间不可比。
- **LangGraph 的 state 默认更新语义是覆盖**；列表累加、字典合并、并行写同一字段时必须自定义 reducer，路由函数要标 `Literal`。
- **1.x 之后 LangChain 已放弃「链」的设计**：判断课程新旧，看它还在不在讲 chain。

## 注意事项

- 课程录制于 2025–2026 年，模型名与版本变化很快（如 DeepSeek 从 `chat/reasoner` 换成 `flash/pro`，LangChain 已更新到 1.4）。API 形状可参考，具体名称以官方文档为准。
- 笔记源自 ASR 字幕自动转写，专有名词已按上下文校正，但不排除仍有听错；涉及具体参数值请以官方文档为准。
- 第三方服务（Tavily、MinerU、百炼、Milvus）的免费额度与计费规则会变，动手前先确认当前政策。
- `base_url` 只填域名，不带 `/chat/completions`；密钥不要硬编码，务必通过 `.env` 加载。
