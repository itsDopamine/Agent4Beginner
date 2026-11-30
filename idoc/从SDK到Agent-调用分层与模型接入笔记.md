---
title: 从 SDK 到 Agent：调用分层与模型接入笔记
tags: [LangChain, OpenAI, 百炼, API, Agent, 排错]
source: 2026-11-30 实战排查讨论整理
---

# 从 SDK 到 Agent：调用分层与模型接入笔记

> 起因：同一个项目里同时出现了 `client.chat.completions.create`、`client.responses.create`、`ChatOpenAI`、`init_chat_model`、`create_agent`，还有 DeepSeek / 百炼模型名推断失败、`@tool` 未导入等问题。本文把这次讨论按层次重新编排，作为以后遇到“为什么又有一种新写法”时的查阅笔记。

### 依据说明（先说清楚）

本文的结论分三类，阅读时可以据此判断可信度：

| 类型          | 来源                                      | 例子                                                                                                                 |
| ------------- | ----------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| **实测事实**  | 本机运行命令与 notebook 得到的输出        | 版本号、报错原文、`init_chat_model` 各写法的成败、`.env` 键名                                                        |
| **官方文档**  | LangChain / OpenAI 官方文档（文末列链接） | `ChatOpenAI` 的定义与 API 范围、`init_chat_model` 的用法、`create_agent` 的 loop 定义、Responses vs Chat Completions |
| **判断/建议** | 基于前两类推导                            | 学习顺序、该用哪个方法、哪些写法不要混用                                                                             |

文中凡是“官方文档说”的地方都给了可核对的链接；凡是本机现象都注明“实测”。不要把我的建议当成官方文档原文。

## 0. 先立住一张图

混乱的根源是把**不同抽象层**的东西放在一起比较了。它们其实是一条自下而上的链：

```text
HTTP 接口层    /chat/completions   /responses   /realtime   /embeddings ...
                    ↑                   ↑
SDK 方法层     client.chat.completions.create   client.responses.create ...
                    ↑
框架模型层     ChatOpenAI / init_chat_model → model.invoke() / model.stream()
                    ↑
Agent 封装层   create_agent(model, tools=...) → agent.invoke()
                    ↑
图编排层       LangGraph StateGraph → compile()
```

以后看到任何新 API，先问三句话：

1. 它是 **HTTP 端点**、**SDK 方法**、**框架封装**，还是 **Agent 封装**？
2. 它在这张图的哪一层？
3. 我当前的 `base_url` 支持它吗？

---

## 1. HTTP 接口层：决定“走哪条路”

### 1.1 最核心的两条文本接口

|           | Chat Completions                        | Responses                                                                |
| --------- | --------------------------------------- | ------------------------------------------------------------------------ |
| SDK 调用  | `client.chat.completions.create(...)`   | `client.responses.create(...)`                                           |
| HTTP 路径 | `POST {base_url}/chat/completions`      | `POST {base_url}/responses`                                              |
| 输入      | `messages` 数组                         | `input` + `instructions`                                                 |
| 输出      | `completion.choices[0].message.content` | `response.output_text`                                                   |
| 数据单位  | `Message`                               | `Item`（message / function_call / function_call_output 等都是 item）     |
| 推理参数  | `reasoning_effort`                      | `reasoning={"effort": "low"}`                                            |
| 状态      | 每轮重传历史                            | 可 `store: true` + `previous_response_id`                                |
| 内置工具  | 有限                                    | web search / file search / code interpreter / computer use / 远程 MCP 等 |
| 定位      | 旧接口，仍受支持，事实上的兼容标准      | OpenAI 推荐新项目使用；推理模型、Agent 场景更强                          |

官方迁移指南的原话要点：Chat Completions 仍有支持，但新项目推荐 Responses；Responses 在推理模型上表现更好、具备内置工具、有状态上下文和更好的缓存利用率。（见文末参考链接）

### 1.2 为什么厂商之间方法不一样

`client.chat.completions.create` 和 `client.responses.create` **是同一个 `openai` SDK 里的两个资源命名空间**，方法名决定的是 HTTP 路径，不是模型。

- 阿里云百炼 / DeepSeek 等通常实现的是 **OpenAI Chat Completions 兼容端点**。
- 本项目 `.env` 的地址形如 `ws-***.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`，其中 `compatible-mode` 就是兼容 Chat Completions 协议。
- 因此把 `client.responses.create` 指向百炼地址，通常路径不存在；而现在用的 OpenAI SDK 3.26.0 两个方法都有，只是**服务端未必都支持**。

> 一句话：**方法选路径，模型名选服务端跑哪个模型，账号决定能不能跑。**

---

## 2. SDK 方法层：同一个客户端，两种调用

```python
# 直接 SDK：Chat Completions 风格
from openai import OpenAI

client = OpenAI(
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url=os.getenv("DASHSCOPE_BASE_URL"),
)
resp = client.chat.completions.create(
    model="qwen4-max",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "你是谁？"},
    ],
)
print(resp.choices[0].message.content)
```

这一层是你自己手写请求：自己维护 `messages`、自己处理多轮历史、流式输出、工具调用和错误重试。

换个接口就换方法：

```python
resp = client.responses.create(
    model="gpt-5",
    input="你是谁？",
)
print(resp.output_text)
```

两者没有谁对谁错，取决于你要走哪条 HTTP 路径、服务端支持哪条。

---

## 3. 框架模型层：ChatOpenAI 与 init_chat_model

### 3.1 ChatOpenAI 到底是什么（官方文档）

LangChain 官方把这页就叫做 _ChatOpenAI integration_，集成信息表写明：

- 类名：`ChatOpenAI`
- 所属包：`langchain-openai`
- 定位：LangChain Python 中集成 OpenAI 聊天模型的类

实例化与调用（官方示例）：

```python
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-5-nano", api_key="...", base_url="...")
ai_msg = llm.invoke([("system", "..."), ("human", "I love programming.")])
print(ai_msg.text)   # 返回的是 LangChain 的 AIMessage
```

官方还明确说明几个容易忽略的点：

1. **API 范围**：原文为 `ChatOpenAI targets official OpenAI API specifications only.` 第三方 provider 的非标准响应字段（如 `reasoning_content`、`reasoning_details`）不会被提取或保留；对扩展了 Chat Completions / Responses 格式的服务（如 OpenRouter、LiteLLM、vLLM、DeepSeek），官方建议改用对应的 provider-specific 包。
2. **base_url 解析顺序**：显式 `base_url` / `openai_api_base` 参数 → `OPENAI_API_BASE` → 底层 `openai` SDK 读 `OPENAI_BASE_URL`。
3. **不只是旧接口**：官方 `Responses API` 章节写明需要 `langchain-openai>=0.3.9`，可以用 `use_responses_api=True` 显式启用；使用内置工具、会话状态、reasoning 输出，或 `gpt-6` 模型带工具调用时，`ChatOpenAI` 会**自动路由到 Responses API**。
4. **标准模型接口**：官方示例展示 `bind_tools()`、`with_structured_output()`，说明它遵循 LangChain chat model 的统一接口，而不是只有裸 `invoke()`。

把它翻译成人话：`ChatOpenAI` 是 LangChain 里的一个**模型类**，不是一家公司、不是一种协议、也不是 Agent。你可以把它指向任何严格遵守 OpenAI API 规范的地址（比如百炼的 compatible-mode），但它默认按官方规范工作；厂商自己加的私有字段它不保证保留。

> 实测补充：本机 `langchain-openai 1.8.5` 里 `ChatOpenAI(model='gpt-5', api_key='dummy', use_responses_api=True)` 可以成功构造。官方文档明确允许这个参数。

### 3.2 init_chat_model 与 ChatOpenAI 的关系（官方文档）

官方 Models 文档把 `init_chat_model` 称为“初始化独立聊天模型最简单的方式”，并说明：

> “LangChain supports all major model providers through dedicated integration packages. Each provider package implements the same standard interface, so you can swap providers without rewriting application logic.”

也就是说：

- `init_chat_model` 是**统一工厂入口**，底层按 provider 选用对应的集成包（OpenAI → `ChatOpenAI`，Anthropic → `ChatAnthropic` 等）
- 它支持 `provider:model` 写法，例如 `openai:o1`，也支持 `model_provider=` 参数
- 新模型名会直接透传给 provider API，不需要等 LangChain 更新模型表
- provider-specific 类（如 `ChatOpenAI`）则能访问更细的厂商参数，例如 `use_responses_api`

所以二者不是竞争关系，而是“工厂”和“具体产品类”的关系：

```python
from langchain.chat_models.base import init_chat_model

model = init_chat_model("qwen4-max", model_provider="openai", base_url=..., api_key=...)
resp = model.invoke([{"role": "user", "content": "你是谁？"}])
print(resp.content)
```

底层会构造出 `ChatOpenAI`（由 `langchain-openai` 实现，内部再调用 `openai` SDK）。在本项目百炼端点上走的是 Chat Completions；但如果使用 Responses 特性或 `use_responses_api=True`，它也可能走 Responses —— 这也是为什么不能简单说“LangChain 永远走旧接口”。

### 3.3 模型名字符串推断的坑

`create_agent("deepseek-chat", ...)` 这种快捷写法靠**模型名前缀推断厂商**。本机 LangChain 1.5.2 的映射表要点：

- `deepseek...` → `deepseek` ✅
- `gpt...` / `o1...` / `claude...` / `gemini...` 等有映射
- **`qwen...` / `dashscope...` 没有映射** ❌

本次实测结果：

| 写法                                                                               | 结果                                                                  |
| ---------------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| `init_chat_model("deepseek-chat")`                                                 | `ImportError`：需要 `langchain-deepseek`，且还需要 `DEEPSEEK_API_KEY` |
| `init_chat_model("qwen3.8-max")`                                                   | `ValueError: Unable to infer model provider`                          |
| `init_chat_model("qwen4-max")`                                                     | 同样 `Unable to infer model provider`，与模型名对错无关               |
| `init_chat_model("openai:qwen4-max", base_url=..., api_key=...)`                   | 成功，得到 `ChatOpenAI qwen4-max`                                     |
| `init_chat_model("qwen4-max", model_provider="openai", base_url=..., api_key=...)` | 成功，得到 `ChatOpenAI qwen4-max`                                     |

这里的 `"openai"` 指的是**使用 OpenAI 协议客户端**，不是调用 OpenAI 官方服务；真正决定打到哪里的是 `base_url`。

### 3.4 本项目的正确接入方式

```python
import os
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain.chat_models.base import init_chat_model

load_dotenv()

model = init_chat_model(
    "qwen4-max",                         # 按账号实际可用模型名调整
    model_provider="openai",            # 百炼兼容 OpenAI 协议
    base_url=os.getenv("DASHSCOPE_BASE_URL"),
    api_key=os.getenv("DASHSCOPE_API_KEY"),
)

agent = create_agent(model, tools=[getWeather])
```

当前 `.env` 键名已改为 `DASHSCOPE_API_KEY` 和 `DASHSCOPE_BASE_URL`（与 notebook 里的 `os.getenv("DASHSCOPE_BASE_URL")` 对应），**没有 `DEEPSEEK_API_KEY`**，所以不要走 DeepSeek 那条路。若键名写成 `API_BASE_URL`，`os.getenv` 会返回 `None`，参数就等于没传。

> 附带提醒：`@tool` 必须导入，否则函数定义时就抛 `NameError: name 'tool' is not defined`：
>
> ```python
> from langchain_core.tools import tool
> ```

### 3.5 参数可用性：三层判断法

LangChain integration 页的“Instantiation”示例（`model`、`temperature`、`api_key`、`base_url`、`reasoning_effort` 等）列的是**框架类层**能接住的参数。这是必要但不充分的：客户端能传，不代表服务端接受，更不代表某个模型支持。

官方 Models 文档原话：

> “The full set of supported parameters varies by model and provider…”
> “To find all the parameters supported by a given chat model, head to the chat model integrations page.”
> “Each chat model integration may have additional params used to control provider-specific functionality.”

| 层次            | 判断问题                          | 去哪查                                                                      | 本课例子                                                                                                                                                                                                                                            |
| --------------- | --------------------------------- | --------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ① 框架类层      | `ChatOpenAI` 这个类是否接受该参数 | LangChain integration 页 / API reference / `inspect.signature` 与 `__doc__` | `api_key`、`base_url`、`temperature`、`reasoning_effort`、`use_responses_api`                                                                                                                                                                       |
| ② 提供商 API 层 | 这个端点是否接受该参数            | 百炼 / OpenAI 的 API 参数文档                                               | 百炼兼容文档列出 `model`、`messages`、`top_p`、`temperature`、`max_tokens`、`seed`、`stream`、`stop`、`tools`                                                                                                                                       |
| ③ 具体模型层    | 该模型是否支持、取值范围/默认值   | 模型页 / 模型说明                                                           | `n` 仅 `qwen-plus` 支持；`presence_penalty` 仅部分模型；`temperature` 默认值按模型不同，部分模型低于 `0.6` 会被改成 `0.6`；`enable_thinking` 是非标准参数，Python SDK 需 `extra_body={"enable_thinking": True}` 传，官方建议改用 `reasoning.effort` |

**一个容易踩的检查陷阱**：本机 `inspect.signature(ChatOpenAI.__init__)` 里看不到 `use_responses_api`，因为很多参数通过 `**kwargs` 透传；`ChatOpenAI.__doc__` 里能查到，且实测构造成功。所以**只看函数签名会漏参数**，要看 integration 页 / API reference / docstring。

**base_url 的解析优先级**（官方文档）：显式传入的 `base_url` / `openai_api_base` → `OPENAI_API_BASE` → 底层 `openai` SDK 读 `OPENAI_BASE_URL`。本项目显式传 `os.getenv("DASHSCOPE_BASE_URL")`，优先级最高；键名必须与 `.env` 完全一致，否则 `os.getenv` 返回 `None`，等于没传。

实操流程：

1. 先确认用的是哪个类：`ChatOpenAI`（OpenAI 协议兼容）还是 `ChatQwen`（阿里原生集成，包 `langchain-qwq`），两者参数不同
2. 查该类的官方 integration 页 / API reference —— 看“客户端能不能接住”
3. 查 `base_url` 对应的提供商 API 参数表 —— 看“服务端接不接受”
4. 查具体模型页 —— 看“有没有模型专属限制”
5. 用最小请求实测；传了不支持的参数通常会返回 `400 unsupported parameter`
6. 拿不准 LangChain 到底发了什么，开 LangSmith trace，或直接用 `client.chat.completions.create` 传同样参数做对照

---

## 4. Agent 封装层：create_agent 做了什么

LangChain 官方 Agents 文档的定义：

> “An agent is a model calling tools in a loop until a given task is complete.”
> “Agent = Model + Harness”

也就是说：`ChatOpenAI` 这类模型对象是“大脑”，`create_agent` 是“给大脑装上手脚并自动跑循环”的 harness：

```text
用户目标
  → 模型决定要不要调工具
  → 本地执行工具
  → 结果包成 ToolMessage 回传
  → 模型再生成
  → 直到满足需求
```

官方文档说明它可以接收 `provider:model` 字符串或已初始化的模型实例。字符串形式需要 provider 信息，因此会进入上一节 `init_chat_model` 的推断逻辑——这就是 `qwen...` 在这里失败的原因。返回的是可 `invoke()` / `stream()` 的 Agent。

#### 源码级调用链（本机 langchain 1.5.2 实测）

上面这句不是推测，源码里就是显式判断：

```python
# langchain/agents/factory.py —— create_agent
if isinstance(model, str):
    model = init_chat_model(model)
```

`init_chat_model` 的分派只有三步：

```python
# langchain/chat_models/base.py
model, model_provider = _parse_model(model, model_provider)
creator_func = _get_chat_model_creator(model_provider)
return creator_func(model=model, **kwargs)
```

provider → 具体类的映射示例（源码原文）：

```python
"openai":       ("langchain_openai",   "ChatOpenAI",      _call)
"deepseek":     ("langchain_deepseek", "ChatDeepSeek",    _call)
"azure_openai": ("langchain_openai",   "AzureChatOpenAI", _call)
```

完整链路：

```text
create_agent("openai:gpt-5")
  → init_chat_model(...)
  → _parse_model → provider="openai", model="gpt-5"
  → _get_chat_model_creator("openai")
  → ChatOpenAI(model="gpt-5", ...)   # 来自 langchain_openai
```

四个要点：

- **传模型对象时跳过这一层**：`create_agent(ChatOpenAI(...), tools=[...])` 不会再调 `init_chat_model`
- **决定用哪个类的是 provider**，模型名只是作为 `model=` 透传给那个类
- provider 来源：`provider:model` 前缀、显式 `model_provider=`、或前缀推断
- 本机源码中 `qwen` / `dashscope` **不存在**，所以裸字符串 `"qwen4-max"` 找不到映射；`deepseek` 有映射但要求 `langchain-deepseek` 包已安装

它还能继续叠加：

| 能力         | API                                                        |
| ------------ | ---------------------------------------------------------- |
| 会话记忆     | `create_agent(checkpointer=InMemorySaver())` + `thread_id` |
| 数据库记忆   | `SqliteSaver(conn)` + `setup()`                            |
| 请求拦截     | `@before_model` / `@before_agent`                          |
| 危险操作确认 | `HumanInTheLoopMiddleware(interrupt_on=...)`               |
| 上下文注入   | `context_schema=` + `ToolRuntime`                          |
| 会话状态     | `state_schema=` + `Command(update=...)`                    |

### 名字撞车：OpenAI Agents SDK

OpenAI 官方另有自己的 Agents SDK：

```python
from agents import Agent, handoffs   # 这是 openai-agents 包，不是 langchain
```

它和 LangChain 的 `create_agent` 是**不同框架的同类产品**。看到 `Agent` 这个词，先看它来自哪个包。

---

## 5. 图编排层：LangGraph（何时才学）

只有当你需要“可控分支”时才需要自己画图，比如：

- 检索完判断相关性，不相关就走拒答
- 某一步失败要回退重试
- 流程中需要人工审批再继续

```python
from langgraph.graph import StateGraph

builder = StateGraph(State)
builder.add_node(...)
builder.add_conditional_edges(...)
graph = builder.compile(checkpointer=...)
```

官方 `create_agent` 的 checkpointer 示例直接使用 `langgraph.checkpoint.memory.InMemorySaver`，课程笔记也指出 LangChain 依赖 LangGraph，所以两者概念是连贯的。可以安全地理解为：`create_agent` 帮你封装好了常见 Agent 循环，`StateGraph` 让你完全掌控流程。至于内部是否每一步都显式编译成图，本文不做超出所查文档范围的断言。

---

## 6. OpenAI API 全景（按需查，不用全学）

官方文档当前列出的端点大致如下：

| 类别        | 端点                                                                                         | 说明                                     |
| ----------- | -------------------------------------------------------------------------------------------- | ---------------------------------------- |
| 文本/推理   | `Responses`、`Chat Completions`                                                              | 日常主力，新项目优先 Responses           |
| 文本/旧版   | `Completions`                                                                                | 旧版，保留兼容                           |
| Agent/托管  | `Assistants`、`Agents SDK`                                                                   | 新项目一般直接用 Responses 或 Agents SDK |
| 批量/训练   | `Batch`、`Fine-tuning`                                                                       | 降本与定制模型                           |
| 语音        | `Realtime`、`v1/live/sessions`、`Audio/speech`、`Audio/transcriptions`、`Audio/translations` | 实时对话、TTS、转录、翻译                |
| 图像        | `Images/generations`、`Images/edits`                                                         | 生成与编辑                               |
| 检索/安全   | `Embeddings`、`Vector Stores`、`Moderations`、`Decisions`                                    | 向量化、文件检索、内容审核               |
| 文件        | `Files`                                                                                      | 上传与管理                               |
| 已停用/退役 | `Videos`（文档显示 2026-09-24 停用）、`v1/prompts`（文档显示 2026-11-30 停用）               | 新项目不要用                             |

> 状态信息会变，动手前以官方文档为准。

---

## 7. 本次排查记录（事实与结论）

### 7.1 环境事实

- conda `23.1.0`，通道为清华 `pkgs/main`、`pkgs/free` 加 `defaults`，`channel_priority: flexible`
- `py312` 环境：Python `3.12.12`
- 当时安装：OpenAI SDK `3.26.0`
- 后来通过 pip 装上：`langchain 1.5.2`、`langchain-core 1.8.5`、`langchain-openai 1.8.5`
- `.env` 键名：`DASHSCOPE_API_KEY`、`DASHSCOPE_BASE_URL`（此前是 `API_BASE_URL`，后来改成现名，notebook 已同步）；host 为 `ws-***.cn-beijing.maas.aliyuncs.com`，路径 `/compatible-mode/v1`，Key 已配置

### 7.2 conda install 看起来“失败”

终端里那段：

```text
Solving environment: failed with initial frozen solve. Retrying with flexible solve.
... will retry with next repodata source.
```

是 conda 23.1 的默认 classic solver 在多通道、大 `repodata` 下的**正常重试流程**，不是最终错误。事后 `conda install -n py312 --dry-run langchain langchain-openai` 求解成功，计划安装 14.2 MB 新包，无冲突。

另外踩了一个操作坑：在 `conda clean -i` 的 `Proceed ([y]/n)?` 提示后直接敲了 `conda install ...`，被当成无效选择，install 根本没执行。**先回答 `y` 完成当前命令，再另起一行运行新命令。**

建议：这类纯 Python 包直接用 uv/pip，绕开 conda 求解器：

```bash
conda activate py312
uv pip install --python D:/ProgramData/anaconda3/envs/py312/python.exe langchain langchain-openai
```

### 7.3 “缺依赖会不会卡死不报错”

不会。缺依赖在 import 那一刻就抛 `ModuleNotFoundError`，本次 `python test.py` 就是证据。notebook 看着像卡住，通常是另外三件事：

1. 单元格没真正执行（`[ ]` 是没跑，`[*]` 才是在跑）
2. 卡在 `agent.invoke()` 的网络请求，key/base_url 不对时 SDK 会重试很久
3. notebook 内核和终端解释器不是同一个 —— 在 notebook 里 `import sys; print(sys.executable)` 确认

### 7.4 模型名的两层问题

- **协议层**：`qwen...` 不在 LangChain 厂商推断表里，必须显式 `model_provider="openai"` 或写 `openai:qwen4-max`
- **业务层**：`qwen4-max` / `qwen3.8-max` 只是字符串透传给百炼，是否有效取决于工作空间实际开通了哪个模型；报 `model not found` 就按控制台里的名称改

---

## 8. 学习路线建议

| 阶段 | 只做什么                                                                    | 什么时候算过                            |
| ---- | --------------------------------------------------------------------------- | --------------------------------------- |
| 0    | 用 `client.chat.completions.create` 跑通一次百炼调用                        | 能解释 `messages`、`role`、取内容的路径 |
| 1    | 换成 `ChatOpenAI` / `init_chat_model`，练 `invoke()` / `stream()` / `@tool` | 能说清 SDK 方法和框架封装的区别         |
| 2    | 用 `create_agent(model, tools=[...])`，加 `checkpointer` 和 `thread_id`     | 能说清它替你省了哪个循环                |
| 3    | 需要可控分支时再学 LangGraph `StateGraph`                                   | 能画出分支、回退、中断                  |
| 4    | 按需要查 OpenAI 其他端点：语音 / 图像 / Embeddings                          | 用到哪个查哪个，不顺手全学              |

**核心原则**：一次只在一个层里解决问题。当前你的卡点在第 1 步，不需要往前跳。

---

## 附录：结论依据对照

| 本文结论                                                                                                           | 依据                                                                   | 类型      |
| ------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------- | --------- |
| `ChatOpenAI` 是 `langchain-openai` 包里的 chat model 类，`invoke()` 返回 `AIMessage`                               | LangChain《ChatOpenAI integration》Overview / Invocation               | 官方文档  |
| `ChatOpenAI targets official OpenAI API specifications only`，第三方私有字段不保证保留                             | 同上，API scope                                                        | 官方文档  |
| `use_responses_api=True` 可显式切到 Responses；部分特性/模型会自动路由                                             | 同上，Responses API 章节                                               | 官方文档  |
| `init_chat_model` 是统一工厂，支持 `provider:model` 和 `model_provider=`                                           | LangChain《Models》文档                                                | 官方文档  |
| 各 provider 集成包实现同一标准接口，换模型不用改业务逻辑                                                           | 同上                                                                   | 官方文档  |
| 参数集合因模型和 provider 而异，完整参数去 integration 页查，provider 专属参数看具体类                             | LangChain《Models》文档                                                | 官方文档  |
| `ChatQwen` 是 `langchain-qwq` 包里的类，读 `DASHSCOPE_API_KEY`；不等于 `init_chat_model` 能推断 `qwen` 前缀        | LangChain《ChatQwen integration》                                      | 官方文档  |
| `create_agent` 是“模型在循环里调用工具”，Agent = Model + Harness                                                   | LangChain《Agents》文档                                                | 官方文档  |
| `create_agent` 可传 `provider:model` 字符串或模型实例，可用 `langgraph` 的 checkpointer                            | 同上，Model / Invocation 章节                                          | 官方文档  |
| `create_agent` 收到字符串时显式调用 `init_chat_model`；provider → 具体模型类由 `_get_chat_model_creator` 映射      | 本机 `inspect.getsource(create_agent)` 与 `langchain.chat_models.base` | 实测事实  |
| Responses 是 Chat Completions 的演进，新项目推荐 Responses，内置工具/状态上下文/推理更强                           | OpenAI《Migrate to the Responses API》                                 | 官方文档  |
| OpenAI 端点清单与 Videos / prompts 停用时间                                                                        | OpenAI API 参考、模型页、数据控制页                                    | 官方文档  |
| 百炼 OpenAI 兼容端点支持的参数及模型限制（`n` / `presence_penalty` / `temperature` / `enable_thinking`）           | 阿里云百炼《OpenAI兼容-Chat》《通用接入指南》《创建响应》              | 官方文档  |
| 本机 `qwen...` 无法推断 provider、`deepseek-chat` 缺 `langchain-deepseek`、两种 `openai` 写法均能构造 `ChatOpenAI` | 本机 `init_chat_model` 实测                                            | 实测事实  |
| conda 求解器重试、`@tool` 未导入报 `NameError`、`.env` 键名与 endpoint                                             | 本机终端与 notebook 输出                                               | 实测事实  |
| 学习顺序与“该用哪个方法”的建议                                                                                     | 由上述文档与实测推导                                                   | 判断/建议 |

> 说明：官方文档内容会随版本变化；本文引用的是 2026-11-30 查到的页面。本机实测结果只对你当前的 `py312` 环境负责。

## 参考

- LangChain：ChatOpenAI integration <https://docs.langchain.com/oss/python/integrations/chat/openai>
- LangChain：ChatQwen integration <https://docs.langchain.com/oss/python/integrations/chat/qwen>
- LangChain：Models（init_chat_model） <https://docs.langchain.com/oss/python/langchain/models>
- LangChain：Agents（create_agent） <https://docs.langchain.com/oss/python/langchain/agents>
- OpenAI：Migrate to the Responses API <https://platform.openai.com/docs/guides/migrate-to-responses>
- OpenAI：API 参考 <https://platform.openai.com/docs/api-reference>
- OpenAI：Reasoning models <https://platform.openai.com/docs/guides/reasoning>
- OpenAI Agents SDK：<https://openai.github.io/openai-agents-python/zh/agents/>
- 阿里云百炼：OpenAI 兼容 Chat <https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions>
- 阿里云百炼：通用接入指南 <https://help.aliyun.com/zh/document_detail/3023092.html>
- 课程视频：<https://www.bilibili.com/video/BV178w1z7EHQ>
- 课程完整笔记：`docs/AI应用开发全程笔记.md`
