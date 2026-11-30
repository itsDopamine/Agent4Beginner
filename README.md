# AI 应用开发学习仓库

从「调通一次大模型 API」到「搭出可管控、可检索、可编排的 Agent」的学习笔记与代码仓库。

- 课程笔记：[AI 应用开发全程笔记（飞书）](https://my.feishu.cn/wiki/PAb6wSNnziRrlEk1PtNcH38LnJZ) · [本地 Markdown 版](docs/AI应用开发全程笔记.md) · [本地 HTML 版](docs/AI应用开发全程笔记.html)
- 配套视频：[黑马程序员 2026 最新版 LangChain + LangGraph 开发实战](https://www.bilibili.com/video/BV178w1z7EHQ)（共 87 集，约 32 小时）
- 课程内容：基于 Python 的 LangChain / LangGraph / LangSmith 技术栈，覆盖 RAG 与 Agent 开发。

## 仓库结构

```text
.
├── README.md                       # 本文件：总览与快速开始
├── docs/
│   ├── AI应用开发全程笔记.md        # 完整笔记（六模块 + 速查 + 踩坑 + 自测）
│   └── AI应用开发全程笔记.html      # 同上，浏览器阅读版
├── idoc/
│   └── 从SDK到Agent-调用分层与模型接入笔记.md  # API 分层 / 参数判断 / 排错笔记
├── src/
│   ├── 00-init.ipynb               # OpenAI SDK 多轮对话示例
│   ├── 01-langchain.ipynb          # LangChain Agent 入门
│   ├── 02-langchain-ollama.ipynb   # Ollama 本地模型与 thinking
│   ├── 03-message.ipynb            # 消息类型与多模态
│   ├── 04-prompts.ipynb            # 提示词与结构化输出
│   └── 05-tools.ipynb              # 工具调用
└── test.py
```

`.env` 用于存放 API 密钥、Base URL 和模型名，已被 `.gitignore` 排除，不会提交到仓库。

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

前提：安装 [uv](https://docs.astral.sh/uv/) 和 Python（课程使用 3.12/3.13）。

```bash
uv init --python 3.13
uv add openai python-dotenv notebook
uv sync
uv run jupyter notebook
```

在仓库根目录创建 `.env`（已忽略，不会提交），按你使用的模型服务商填写：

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

打开 `src/00-init.ipynb`，运行单元格即可看到多轮对话示例：先用 OpenAI SDK 构造 `client`，再维护 `messages` 数组把历史对话带回给模型。模型名从 `.env` 的 `QWEN4_MAX_MODEL` 读取，改一处即可全局切换。

进阶模块还会用到：

```bash
uv add langchain langchain-deepseek   # 厂商包不能漏，OpenAI 用 langchain-openai
uv add langgraph-checkpoint-sqlite    # 需要数据库持久化记忆时
```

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
