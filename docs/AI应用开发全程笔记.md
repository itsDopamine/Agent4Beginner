---
title: AI 应用开发全程笔记
aliases: [LangChain 与 LangGraph 全程笔记, 黑马 AI 应用开发]
tags: [LangChain, LangGraph, RAG, Agent, 大模型, 笔记]
source: B 站课程字幕 87 集
---

# AI 应用开发全程笔记

> 从调用一次 API，到搭出一个会自己规划、查资料、被人管的 Agent。
> 按「地基 → 上手 → 进阶 → 检索 → 编排」编排，每节保留集号与时间点，方便回看原片。

## 00 · 课程地图与学习路线

先看清全局：这门课不是"学一个库"，而是补齐一条从模型服务到可上线 Agent 的完整链路。每一层的产出都是下一层的输入。

> 图 0-1 课程的五层能力栈与对应集号

一个常被忽略的事实：**这门课真正的分水岭在集 28**。前 27 集是在"用"LangChain，从 28 集起开始拆它的运行时——context 怎么注入、state 怎么落地、中间件怎么拦、图怎么走。学完前半段你能写出 demo，学完后半段你才知道 demo 为什么在线上会崩。

| 模块           | 集号                                                      | 你学到的东西                                         | 能不能独立交付                 |
| -------------- | --------------------------------------------------------- | ---------------------------------------------------- | ------------------------------ |
| AI 通识        | [00–12](https://www.bilibili.com/video/BV178w1z7EHQ?p=1)  | 模型的边界在哪、API 长什么样、环境怎么搭             | 能调通任意一家模型             |
| LangChain 入门 | [13–27](https://www.bilibili.com/video/BV178w1z7EHQ?p=14) | 模型/消息/提示词/工具/记忆五大件                     | 能交付一个带工具和记忆的 Agent |
| Agent 进阶     | [28–42](https://www.bilibili.com/video/BV178w1z7EHQ?p=29) | 身份注入、状态累积、流程拦截、外部工具协议、多智能体 | 能做可管控、可审计的业务 Agent |
| RAG            | [43–69](https://www.bilibili.com/video/BV178w1z7EHQ?p=44) | 私有知识从文档到可检索的全链路                       | 能做企业知识库问答             |
| LangGraph      | [70–86](https://www.bilibili.com/video/BV178w1z7EHQ?p=71) | 把 Agent 从"黑盒循环"改成"可画出来的图"              | 能做流程确定、可回滚的复杂系统 |

> **怎么用这份笔记**
>
> - **第一遍**：只读每节的「一句话结论」和对比表，建立地图。
> - **第二遍**：跟着代码块敲，遇到报错先查文末「高频踩坑清单」。
> - **复习**：只看时间戳和加粗的 API 名，能回忆出上下文就算过。
> - **跳视频**：每张卡片的集号点开就是该集；正文里带 ▶ 的时间码只标了「必须看画面才懂」的地方（界面操作、报错现场、实测对比）。

#### [00](https://www.bilibili.com/video/BV178w1z7EHQ?p=1) 课程介绍：为什么是这版课

交代 Agent 的进化史与企业需求，并指出一个选课陷阱：还在讲"链式开发"的课，讲的是旧 API。

- `[00:00]` **Agent 时间线**：2022-11-30 ChatGPT 发布 → 2023 AutoGPT（能按任务自动生成提示词、自主运行）→ 2024 Deep Research（自主 Web 搜索与深度推理）→ 2025 Manus（多智能体协作）。
- `[01:07]` **企业需求**：自动化工作流、AI 数据分析辅助战略规划、7×24 智能客服替代人工——Agent 开发岗位需求井喷。
- `[01:24]` **复杂度从哪来**：单个平台内部就要做接入网关、路由、深度推理、记忆管理、工具执行、会话管理等多层细节，所以才需要 LangChain 这类框架来收敛。
- `[02:33]` **版本陷阱**：开课时 LangChain 已到 1.2，但市面课程仍大量讲链式开发；官网首页标题已改成 _ship agents that wow_，chain 这个词从首页消失了。
- `[03:09]` **框架排序**：零代码的 LangSmith Agent Builder 排第一，其后是 deep agents（复杂多智能体）、LangChain（基础 Agent 开发）、LangGraph（工作流编排）。
- `[04:34]` **课程四部分**：① Agent 入门（通识 + LangChain 核心组件 + LangSmith + 私厨案例）② Agent 进阶（上下文、runtime、中间件、MCP、multi-agent）③ RAG（原理、Milvus、检索优化、知识库）④ LangGraph（概念、流程控制、记忆、workflow 模式）。

> **这条判断标准现在依然有效**
> 看一门 LangChain 课是不是新的，就看它还在不在讲 chain。1.x 之后 API 与设计理念整体重写，**"链"这个名字本身都被放弃了**——本课程后半段出现的 context / state / middleware / graph，全是重写后的产物。

## 01 · AI 通识地基

这一段回答三个问题：AI 为什么这几年才突然好用？大模型内部到底在算什么？它能干什么、不能干什么？搞不清第二问，后面所有"提示词技巧"都只是背口诀。

### 1.1 AI 不是突然变强，是三个条件同时到位

#### [01](https://www.bilibili.com/video/BV178w1z7EHQ?p=2) 认识人工智能

用四次技术突破和三要素，解释 AI 的能力为什么在 2020 年代突然跃升。

- `[00:52]` **定义**：Artificial Intelligence，让机器像人一样思考、学习、解决问题的技术。
- `[01:31]` **四次突破**：1950–70 年代基于规则与符号（依赖专家经验，只能用于专业领域）→ 1980 年代机器学习（符号主义转向连接主义）→ 21 世纪深度学习（人脸识别、语音助手）→ 2020 年代大语言模型。
- `[02:20]` **三要素**：模型算法（大脑，核心是神经网络）、海量数据、超级算力。2017 年 Transformer 架构是关键节点。
- `[03:24]` **数据规模**：维基百科、新闻、书籍、代码库，达到数万亿级词汇量。
- `[03:39]` **算力**：成千上万块顶级 GPU 协同，不间断跑数周甚至数月，电费与硬件成本极高。

> **为什么值得记**
> 三要素长期是制约 AI 的三座大山，直到近几年**同时**越过临界点。这解释了为什么"同一套算法"在 2015 年没用、在 2023 年好用——不是算法忽然聪明了，是数据与算力终于喂得起了。

#### [02](https://www.bilibili.com/video/BV178w1z7EHQ?p=3) 神经网络原理

从单个神经元的加权求和，推到反向传播——讲清"权重"是被训练出来的，不是人写的。

- `[01:20]` **三层结构**：输入层接收数据、多个隐藏层做核心处理、输出层产出结果；上一层每个神经元的输出会传给下一层每个神经元。
- `[03:29]` **单神经元三步**：① 对 N 个输入 X₀…X_N 按权重 W₀…W_N 加权求和 → ② 减去偏置 b（阈值，超过才生效）→ ③ 交给激活函数 g 把结果压到 0~1。合起来就是 `g(ΣWi·Xi − b)`。
- `[06:27]` **手写数字案例**：28×28 图片 = 784 个像素 → 输入层 784 个神经元记录灰度（0 纯黑、1 纯白）；输出层 10 个神经元对应 0–9；隐藏层第一层认像素块、第二层认笔画。
- `[09:52]` **权重的含义**：不关心的像素权重设 0，重点区域设正数；加权和越大，说明这个形状被"点亮"得越明显。
- `[11:46]` **参数爆炸**：单神经元就要 784 个权重；隐藏层每层 16 个神经元则需 1.3 万个权重；GPT 级模型参数千亿，不可能人工调。
- `[12:19]` **反向传播**（1986，David Rumelhart）：前向传播（权重随机初始化）→ 损失函数算误差 → 反向追责，倒推每层每个连接对误差的贡献 → 梯度下降按贡献大小调权重，贡献大的调得多 → 逐层往前推到输入层，反复迭代到误差足够小。

> **一个容易误解的点**
> 训练不追求 100% 准确率，"大多数情况能算对"就视为学会。这一点直接决定了大模型的性格——**它是被训练成"猜得大概率对"，而不是"保证算对"**。后面所有幻觉、胡说、算错数，根子都在这里。

### 1.2 文字是怎么变成数学的

#### [03](https://www.bilibili.com/video/BV178w1z7EHQ?p=4) 大语言模型

拆开一次生成：token → 向量 → 注意力 → 概率分布 → 采样，顺带讲清 temperature 和"两个大"。

- `[00:17]` **起点**：Bengio 2003 年论文《A Neural Probabilistic Language Model》首次提出 word embedding（词向量）。
- `[00:54]` **词向量两步**：① 把文字拆成 token（可以是单词、汉字、标点，也可以是长单词的一部分）→ ② token 经 embedding 模块转成浮点数数组。embedding 本身是带参数的函数，初始权重随机、没有意义。
- `[04:16]` **维度**：数组里有几个浮点数就是几维；GPT-3 的一个词向量有 12288 个浮点数，即 12288 维。
- `[06:09]` **语义方向**：woman − man ≈ queen − king ≈ aunt − uncle ≈ mom − dad；father +（woman − man）可推出 mother —— 某些方向编码性别，某些方向编码亲属关系。
- `[08:38]` **Transformer**：2017 年 Google 论文《Attention Is All You Need》，核心是 self-attention，按上下文调整 token 向量——"知名男艺人"后面跟唱歌/跳舞/打篮球/穿背带裤，向量会逐步被推向对应方向。
- `[10:47]` **处理链**：embedding → attention 层（按上下文调向量）→ MLP 多层感知机（深度推理再调）→ 重复 attention/MLP → softmax 反向量化，输出候选 token 及概率，再按概率随机采样（保证多样性，不总取最大值）。
- `[15:10]` **temperature**：越大，softmax 后的概率分布越均匀、越有创造性；调到 0，最可能的词接近 100%，确定性最强，适合精确任务。
- `[18:11]` **涌现**：GPT-2 参数几千万 → GPT-3 约 1 亿 → GPT-3.5 千亿，比 GPT-2 提升上千倍；数据从 GB 级到 TB 级。参数与数据越过临界点后能力"突然出现"，称为**涌现**。
- `[20:42]` **两个缺陷**：本质是概率运算，temperature 不当就一本正经胡说；上下文窗口有限（GPT-3.5 约 2000 多 token，现在约 100 多 K），超长直接截断，多轮后前面的内容被"遗忘"。

> 图 1-1 "生成一段话"就是这条环路跑了几百次

> **这句话解释了一切**
> 模型每输出一个 token 就把它和前文拼起来重新送进模型。所以"写长文"不是一次写出来的，是几百次"接下一个字"接出来的。也所以：**上下文里有什么，它就只能基于什么**——这正是后面 RAG 存在的全部理由。

### 1.3 它擅长什么，不擅长什么

#### [04](https://www.bilibili.com/video/BV178w1z7EHQ?p=5) 大模型应用

分清 GPT 与 ChatGPT，给出"大模型应用 = 模型能力 + 传统编程"这个贯穿全课的定义。

- `[00:34]` **GPT 拆字**：G = Generative 生成式（按上文预测下一个 token）；P = Pre-trained 预训练（海量数据练出语法与词性理解）；T = Transformer。
- `[02:52]` **Chatbot 多出来的东西**：图形界面、聊天、记住名字、文件上传、外部搜索——全部超出模型本身，属传统编程范畴。同类产品：通义千问、文心一言、豆包。
- `[03:56]` **让它"会对话"的最小做法**：写一段背景（"接下来是用户与一个热心且知识渊博的 AI 助手之间的对话"）→ 拼上 user 提问 → 再拼一个 "AI:" 开头留空 → 整段丢给模型续写。
- `[06:41]` **定义**：大模型应用 = 大模型的推理分析与文本生成能力 + 传统编程的精确计算与控制能力。
- `[09:08]` **应用结构**：传统外部应用作入口（界面、登录、鉴权、上传）→ 需要聊天时调模型服务的 HTTP API → 拿到回答再回给用户。
- `[10:43]` **合规**：用户提问进模型前、模型结果回用户前都要过滤，拦截非法提问与敏感输出——这部分也得传统应用来扛。

| 任务类型     | 例子               | 谁更擅长 | 原因                                   |
| ------------ | ------------------ | -------- | -------------------------------------- |
| 模糊问题处理 | 写一首关于秋天的诗 | 大模型   | 没有唯一答案，需要语义理解与创造       |
| 复杂模式识别 | 判断图片是猫还是狗 | 大模型   | 特征空间高维，规则写不出来             |
| 确定性逻辑   | 算 987×654         | 传统程序 | 模型本质是预测 token，做不了真正的运算 |
| 精确控制     | 订单支付、扣库存   | 传统程序 | 要求 100% 可靠、可审计、可回滚         |

> **开发大模型应用只需盯两件事**
> ① 划分能力边界（哪些交给模型、哪些必须写代码）；② 学会正确调用模型 API。剩下的都是这两件事的排列组合。

### 1.4 模型从哪来：三条路，其实两类

#### [05](https://www.bilibili.com/video/BV178w1z7EHQ?p=6) 大模型服务

把三种获取方式归纳成"公有云 vs 私有部署"，给出按数据敏感度选型的判断标准。

- `[00:50]` **云平台**：阿里云百炼、百度千帆、字节火山方舟，聚合多家模型的 API，不用自己部署，付费即用。
- `[01:22]` **厂商自营**：DeepSeek、月之暗面（Kimi）、智谱，只卖自家模型 API，本质仍是云服务。
- `[02:24]` **私有部署**：自购服务器与显卡；最省事的方案是 Ollama——装完即对外暴露 HTTP 接口，但默认不带任何模型，定位类似 Docker。

| 维度     | 公有云 API               | 私有化部署                   |
| -------- | ------------------------ | ---------------------------- |
| 初始成本 | 低，按 token 付费        | 高，显卡 + 运维              |
| 长期成本 | 调用量大时很贵           | 边际成本接近零               |
| 数据安全 | 数据经第三方服务器       | 不出内网                     |
| 网络依赖 | 依赖外网                 | 内网可跑                     |
| 可定制   | 只能调参，不能改权重     | 可微调、可换模型             |
| 适合谁   | 小团队快速上线、验证想法 | 国企、政府、医疗等强隐私场景 |

> **一句话选型**
> 判断维度就两个：**钱花在哪、数据给谁**。三种方式对比完其实只有两类——公共云服务 vs 私有化部署。

> 06 DeepSeek 手机号注册 → 先充值（最低 1 元够本课用）→ 建 API Key。**Key 只在创建那一刻可见**，必须立刻复制。base_url 为 `https://api.deepseek.com`，接口与 OpenAI 完全兼容。

> 07 阿里云百炼 开通服务 → 支付宝实名认证（一个支付宝最多认证 6 个账号）→ 密钥管理建 Key。新账号每个模型 **100 万免费 token**（有有效期），Key 可无限次查看。

> 08 Ollama 本地跑模型。装完监听 `11434`，**不需要 API Key**。模型标签 `:2b/4b/9b…` 是参数量，B = billion。命令体系对标 Docker：run / stop / pull / push。

> **Ollama 三个必知**
>
> - 别双击安装——默认装 C 盘且模型也堆在 C 盘。用 `OllamaSetup.exe /DIR="D:\develop\Ollama"` 指定目录。
> - 装模型前先去 Settings → **Model location** 改盘，否则几十 G 全塞系统盘。
> - **11434 端口绝不能暴露到公网**，没有鉴权，会被盗刷。要对外必须先架网关拦截。

选模型的现实约束是显存：122B 模型体积 81G、运行占几十 G 内存；12G 显存的机器只能跑 12G 以内的模型，也就是 2B/4B/9B 这几档。任务管理器 → 性能 → GPU 可查显存。

### 1.5 API 规范：三个参数撑起全部调用

#### [09](https://www.bilibili.com/video/BV178w1z7EHQ?p=10) 接口规范

拆解 OpenAI 风格的 model / messages / stream，外加 temperature 与 top_p 的调参含义。

- `[01:19]` **四件套一致**：POST + 各自 URL + 请求头（JSON 格式 + API Key）+ JSON 请求体。Ollama 是唯一不要 Key 的，因为本地私有。
- `[03:39]` `model`：DeepSeek 有 `deepseek-chat`（非思考）与 `deepseek-reasoner`（思考）；reasoner 会在回答前多输出一个 `reasoning_content` 字段。
- `[07:15]` `messages`：数组，每条 `{role, content}`。`system` 设定背景/角色/任务说明，影响后续**所有**轮次；`user` 是用户提问；另有 `assistant`、`tool` 两种角色。
- `[10:27]` `stream`：false 阻塞式，等全部生成完才返回；true 流式，每生成一个 token 就推送，走 SSE 事件流。
- `[13:35]` `temperature`：0~2，作用于 softmax 后的分布。越高越随机，越低越确定。精确任务调低，写诗画图 1.1~1.2 足够，别上 2。
- `[15:15]` `top_p`：只让概率超过阈值的 token 参与采样；与 temperature **二选一**，不要都设。

```python
POST https://api.deepseek.com/chat/completions
Content-Type: application/json
Authorization: Bearer <你的 API Key>

{
  "model": "deepseek-chat",
  "messages": [
    {"role": "system", "content": "你现在扮演火箭队的武藏，以她的身份与用户互动"},
    {"role": "user",   "content": "你是谁"}
  ],
  "stream": false,
  "temperature": 1.9
}
```

> **不用按平台分别学**
> 三家（DeepSeek / 百炼 / Ollama）的请求体结构一致，差别只有 **URL** 和 **Key**。学会一套，其余照抄改两行。

#### [10](https://www.bilibili.com/video/BV178w1z7EHQ?p=11) 会话记忆

用一次失败的对话证明：大模型 API 无状态，"记得你"是客户端自己拼出来的。

- `[00:49]` **实测翻车**：先说"你好我是虎哥"，再问"你还记得我吗我叫什么"，模型答成"小智"。它没有记住上一轮。
- `[01:54]` **原因**：大模型是模型服务而不是对话产品。API 无状态，每一轮请求-响应就是一次独立会话。
- `[02:39]` **官方说法**：DeepSeek「API 指南 → 多轮对话」与百炼「文本生成 → 多轮对话」说的一致——服务端不记录上下文，客户端每次必须把**之前所有历史**拼进去。
- `[04:15]` **实现**：维护 `messages` 数组，每轮把用户新提问和模型上一轮回复（角色 `assistant`）追加进去。
- `[08:06]` **不是所有场景都要**：文档摘要、生成图片这类一次性任务不必拼历史，拼了反而浪费 token。

```python
{
  "messages": [
    {"role": "system",    "content": "你是一个热心的AI助手"},
    {"role": "user",      "content": "你好，我是虎哥，我爱编程"},
    {"role": "assistant", "content": "你好虎哥，很高兴认识你……"},
    {"role": "user",      "content": "你还知道我是谁吗"}
  ]
}
```

> **这个认知很值钱**
> "记忆"不是模型的能力，是客户端维护的数组。理解这一点，集 21 的 checkpointer 就不是新知识，而是**把这个数组自动化、持久化**而已。

### 1.6 从手写 HTTP 到 SDK，再到独立环境

#### [11](https://www.bilibili.com/video/BV178w1z7EHQ?p=12) 开发环境

用 uv 建每项目独立的 Python 环境，接 PyCharm，用 Jupyter 边写边看结果。

- `[00:32]` **为什么用 uv**：Python 官方的项目/依赖/打包工具难用；uv 底层用 Rust 写、支持多线程装包，比传统方式快十几到几十倍。
- `[03:14]` `uv init --python 3.13` 自动建项目；本机没有该版本会自动下载。生成 `.gitignore`、`.python-version`、`main.py`、`pyproject.toml`、`.venv`。
- `[04:46]` **pyproject.toml 是依赖清单**：`uv add openai` 后依赖与版本号直接写进该文件；`.venv` 说明环境与其他项目隔离。
- `[05:17]` **交付方式**：把 `pyproject.toml` + 源码给对方，执行 `uv sync` 即可还原全部环境。
- `[05:50]` **镜像源必配**：uv 默认从国外拉，需配清华/阿里/腾讯源，否则装包极慢。
- [▶ 10:43](https://www.bilibili.com/video/BV178w1z7EHQ?p=12&t=643) **Jupyter**：`Shift+Enter` 运行单元格；首次启动 jupyter server 端口 **8888**，浏览器访问需粘贴终端里的 token。

```python
uv init --python 3.13
uv add openai
uv add notebook      # Jupyter 支持
uv sync              # 按 pyproject.toml 还原环境
```

> **别所有项目共用一个环境**
> 依赖必然冲突，且出问题极难排查。每项目一个 `.venv` 是底线。`uv add` 装的包必须出现在 `pyproject.toml` 里，才算真正加入项目依赖。

#### [12](https://www.bilibili.com/video/BV178w1z7EHQ?p=13) 编程调用大模型

用 OpenAI SDK 三步调通，并把密钥从硬编码改成环境变量。

- `[00:30]` **SDK 已成事实标准**：DeepSeek、百炼的文档点开 Python 标签页，给的都是 OpenAI SDK 代码。
- `[01:16]` **版本陷阱**：OpenAI SDK 新版 API 变化很大，但新版里同时保留老版 API；国内模型仍按老版方式调用，必须用老写法。
- `[03:25]` **SDK 三步**：`OpenAI(api_key, base_url)` 建客户端 → `client.chat.completions.create(...)` 发请求 → 从 `response.choices[0].message.content` 取文本。
- `[04:33]` **为什么要先建客户端**：服务商和密钥在一次会话里不变，客户端建一次，之后每次请求只传参数。
- `[05:34]` **base_url 只填域名**：不能带 `/chat/completions`，SDK 会按调用的方法自动补全路径。
- `[12:57]` **密钥不许硬编码**：用 `python-dotenv` 读 `.env`；变量名按厂商命名（`DEEPSEEK_API_KEY` / `DASHSCOPE_API_KEY`）。

```python
from openai import OpenAI
from dotenv import load_dotenv
import os

load_dotenv()
client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"),
                base_url="https://api.deepseek.com")

resp = client.chat.completions.create(
    model="deepseek-chat",
    messages=[{"role": "system", "content": "你是一名友好的AI助教"},
              {"role": "user",   "content": "你好，你是谁"}],
    stream=False, temperature=0.7)

print(resp.choices[0].message.content)
```

> **两个高频错误**
> ① `base_url` 写成完整路径 → 404；② 直接 `print(resp)` 得到一坨对象，要用 `resp.model_dump_json(indent=2)`，且 `choices` 是数组必须先取 `[0]`。

## 02 · LangChain 入门

这一段的目标很具体：把"调模型"升级成"给模型装上手和记忆"。五个组件——模型、消息、提示词、工具、记忆——学完就能交付一个真正能干活的 Agent。

### 2.1 先搞清你要用哪一层

#### [13](https://www.bilibili.com/video/BV178w1z7EHQ?p=14) 认识 LangChain

LangChain 已经不是"一个链式框架"，而是一套分层产品：平台 + 三个开源框架，难度从零代码到全手搓。

- `[00:32]` **出身**：Harrison Chase 于 2022 年 10 月创建；官网 slogan 已从"chain"改为 ship agents that wow。
- `[01:51]` **LangSmith**（平台，不是开发工具）：监控 Agent 每一步运行细节、基于数据集测试评估、优化提示词、一键部署成生产架构；内含 **Fleet**（原 Agent Builder），可零代码搭 Agent，类似 Coze。
- `[03:16]` **三个开源框架**： · **Deep Agents** —— 自带任务拆解、进度跟踪、重试、记忆，等于半成品 Agent，拿来二次定制； · **LangChain** —— 各模块可替换，像拿乐高块拼装； · **LangGraph** —— 流程、内存、人机交互全部自己安排，从螺丝钉开始手搓。
- `[04:07]` **难度与依赖方向**：易用度 Deep Agents > LangChain > LangGraph；依赖关系也是这个方向（Deep Agents 依赖 LangChain，LangChain 依赖 LangGraph）。企业多数要自定义内部细节，所以重点在 LangChain + LangGraph。
- `[05:26]` **Agent 与聊天机器人的三点差异**：① 交互——机器人被动问答，Agent 给一条命令就自主执行；② 执行力——机器人只能生成文本，Agent 能操作软件、发邮件、联网、订票；③ 自主性——机器人要你一步步指挥，Agent 只给目标就自己规划路径。
- `[12:09]` **本质**：传统编程给大模型装"手脚"（工具）提供执行与感知，大模型当"大脑"做推理规划。

> **五天北京游 8000 元的例子**
> Agent 先规划（查机票、查五天天气、找景点酒店、核算是否超预算），再靠封装好的工具（机票 API / 天气 API / 搜索 API）执行，最后感知反馈整合方案；结果不达标就回到调工具那一步重来，直到满足需求。这个"规划—执行—观察—再规划"的环，就是后面所有 Agent 代码的骨架。

#### 2.2 第一个 Agent：模型是怎么"看见"工具的

#### [14](https://www.bilibili.com/video/BV178w1z7EHQ?p=15) 快速入门与 Agent 原理

用 create_agent + @tool 跑通天气 Agent，再拆开"模型只返回 JSON、真正执行在本地"这个关键机制。

- [▶ 01:04](https://www.bilibili.com/video/BV178w1z7EHQ?p=15&t=64) **先证伪**：直接问 DeepSeek"明天杭州天气"，它会编出一个具体日期的天气——既暴露训练数据截止，也暴露没有外界交互，更暴露"不知道时照样一本正经胡说"。
- `[02:23]` **两个依赖**：`uv add langchain` 装核心；`uv add langchain-deepseek` 装厂商适配层。**厂商包漏装必报错**（OpenAI 则是 `langchain-openai`）。
- `[04:31]` **不用 os.getenv**：LangChain 会自动从环境变量读 Key，并内置了 DeepSeek 的 base_url，只 `load_dotenv()` 即可。
- `[06:07]` **create_agent 两个参数**：`model`（大脑）与 `tools`（数组，说明可传多个）。
- `[13:46]` **模型怎么知道有哪些工具**：请求里多一个 `tools` 数组，元素 `type` 目前只支持 `function`；`function` 下含 `name`、`description`（模型据此判断该不该调）、`parameters`（参数名、类型、说明）。
- `[16:42]` **模型怎么"调"工具**：它其实**不执行任何东西**，只返回一段文字，格式是 `tool_calls` 数组（含 `id`、`type`、`function.name`、`function.arguments`）。由 LangChain 解析出要调哪个工具、传什么参数，在本地执行，再把结果回传模型。

```python
from langchain.agents import create_agent

@tool                       # 工具本质是一个被装饰的函数
def get_weather(location: str) -> str:
    """Get the weather in given location"""
    return f"Current weather in {location} is sunny"

agent = create_agent(model="deepseek-chat", tools=[get_weather])
resp = agent.invoke({"messages": [{"role": "user", "content": "杭州今天天气如何"}]})

for m in resp["messages"]:
    print(m.model_dump_json(indent=2), "\n---")
```

> 图 2-1 ReAct 回路：模型只做决策，执行永远在本地

> **三个必踩的坑**
>
> - 漏装 `langchain-deepseek`——后面所有 `init_chat_model("deepseek-...")` 直接报错。
> - 工具返回值用英文（`sunny` 而不是"晴"），模型识别更稳。
> - 直接 `print(resp)` 得到一团对象，用 `model_dump_json(indent=2)` 逐条打印才能看清执行链路。

#### 2.3 模型：怎么初始化、怎么调用

#### [15](https://www.bilibili.com/video/BV178w1z7EHQ?p=16) 初始化模型

一行 init_chat_model 按模型名自动选厂商；不支持的模型要"伪装成 OpenAI"。

- `[01:04]` **1.0 的分拆**：以前厂商依赖和核心库混在一起很臃肿，现在按需引入（`langchain-openai`、`langchain-deepseek`…）。
- `[01:20]` **老方式仍兼容**：`ChatOpenAI`、`ChatDeepSeek`、`ChatOllama` 一一对应，手动 new 对象。缺点是切模型要 import 一堆类。
- `[02:24]` **推荐方式**：`init_chat_model` 只传模型名，LangChain 按前缀推断厂商（`gpt-`、`claude-`、`gemini-`、`deepseek-`），自动读环境变量与内置 base_url。
- `[03:27]` **三步**：装 `langchain` + 厂商包 → 配环境变量（`DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`，**键名写错就加载不到**）→ 调用。
- `[09:55]` **推断不了的模型**：百炼 `qwen4-max` 不在推断列表，要 `model_provider="openai"` 伪装 + 手动传 `base_url` / `api_key`，否则会去连 OpenAI 的地址；Ollama、HuggingFace 同理。
- `[14:24]` **完全不兼容时**：装 `langchain-community` + `dashscope`，用 `ChatTongyi`，它会自己读 `DASHSCOPE_API_KEY`。

```python
from langchain.chat_models import init_chat_model

# 1) 自动推断
model = init_chat_model("deepseek-chat")

# 2) 百炼 qwen4-max：伪装 OpenAI + 手动 base_url/api_key
qwen = init_chat_model(
    "qwen4-max",
    model_provider="openai",
    base_url=os.getenv("DASHSCOPE_BASE_URL"),
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    temperature=0.7, top_p=0.9, max_tokens=1024)
```

> **三个名字都不能猜**
> 模型名、依赖包名、环境变量键名，三者都要查官方 Integration 页确认。自动推断只覆盖官方支持的有限模型，"不支持"不等于"不能用"，而是必须手动指定 provider 与 base_url。

#### [16](https://www.bilibili.com/video/BV178w1z7EHQ?p=17) 调用模型

LangChain 用方法名区分阻塞与流式，不再有 stream 参数；stream 是生成器，遍历才发请求。

- `[01:20]` **invoke 只传消息**：模型名、temperature、max_tokens 在初始化时已固定，调用只传消息数组。
- `[01:51]` **传字符串即 user 消息**：`model.invoke("...")` 会当作 user 内容；要设 system 背景则传消息数组。
- `[05:33]` **stream 返回 Generator**：要 `for` 遍历；而且**调用那一刻并没发请求**，开始遍历才真正发起——所以生成器用完了再打印必须重新调一次。
- `[11:06]` **agent 的调用不同**：`agent.invoke` 必须传 `{"messages": [...]}` 字典，返回也带 `messages`。
- `[13:13]` **agent.stream 必须给 stream_mode**：`stream_mode="messages"` 才逐字；遍历得到的是 `(chunk, metadata)` 二元组。

```python
model.invoke("你好")
model.invoke([SystemMessage(content="你扮演武藏"), HumanMessage(content="...")])

stream = model.stream("你好")          # 返回 Generator
for chunk in stream:
    print(chunk.content, end="")

agent = create_agent(model="deepseek-chat")
for chunk, metadata in agent.stream(
    {"messages": [...]}, stream_mode="messages"
):
    if chunk.content:
        print(chunk.content, end="")
```

#### 2.4 消息：别再用裸 dict 了

#### [17](https://www.bilibili.com/video/BV178w1z7EHQ?p=18) 消息（Message）

用 BaseMessage 家族替代松散字典，顺带讲多模态图片消息的两种写法。

- `[01:19]` **四个子类**：`SystemMessage` ↔ system、`HumanMessage` ↔ user、`AIMessage` ↔ assistant、`ToolMessage` ↔ tool。
- `[04:11]` **导入路径**：`from langchain_core.messages import ...`。**不传 role 只传 content**——类型本身已表达角色。
- `[07:37]` **pretty_print 调试**：对每条消息调 `.pretty_print()`，先打类型再打内容，能看清 AI 的 `tool_calls`、ToolMessage 的工具返回、最终回答的完整链路。
- `[11:26]` **多模态前提**：必须选支持 multimodal 的模型（查 integration → models 页）。ChatOpenAI、ChatAnthropic 支持；DeepSeek、Ollama、HuggingFace **不支持**。
- `[14:04]` **在线图片**：`content` 改成列表——一段 `{"type":"text"}`，一段 `{"type":"image_url","image_url":{"url":...}}`。
- `[20:16]` **本地图片**：先读字节再 base64，拼成 `{"type":"image","base64":...,"mime_type":"image/jpeg"}`，结构与在线 URL 不同。

```python
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

msgs = [
    SystemMessage("请使用工具来获取天气信息"),
    HumanMessage("你好我是虎哥"),
    AIMessage("你好虎哥，很高兴认识你"),
    HumanMessage("北京天气如何"),
]
resp = agent.invoke({"messages": msgs})
for m in resp["messages"]:
    m.pretty_print()

# 在线图片
HumanMessage(content=[
    {"type": "text", "text": "describe the content of the image"},
    {"type": "image_url", "image_url": {"url": "https://..."}},
])
```

#### 2.5 提示词：写在 Agent 上，而不是每轮传

#### [18](https://www.bilibili.com/video/BV178w1z7EHQ?p=19) 提示词工程

系统提示词用 system_prompt 一次设定；四段式结构 + 结构化输出，把"自由发挥"变成"按格式交付"。

- `[00:31]` **影响是长期的**：system message 每轮都会和用户问题拼成上文，所以不是一次性生效。
- `[03:26]` **写进 create_agent**：`create_agent(..., system_prompt="用海盗的口吻回答")`，一次设定后续全部生效，不要每轮传 SystemMessage。
- `[05:17]` **四段结构**：identity（身份/职责/风格/目标）→ instructions（细则，该做什么不该做什么）→ examples（对话示例）→ context（训练数据之外的背景，如 RAG 检索结果）。按任务取舍。
- `[06:39]` **格式建议**：markdown 标题与列表划分段落，XML 标签框住外部加载的内容（如 `<context>...</context>`），与指令区分开。
- `[08:59]` **指令案例**：AI 编程助手写"变量用 snake_case 不用 camelCase""只返回代码不返回讲解"，输出就从长篇说明变成一行 `school_name = "黑马程序员"`——省的是 token，也是注意力。
- `[12:14]` **few-shot**：风格难以用语言描述时，给两轮 user/AI 示例比写十条规则有效。
- `[16:29]` **结构化输出两步**：pydantic 的 `BaseModel` 定义结构 → `create_agent(response_format=CapitalInfo)`；结果在 `resp["structured_response"]`，直接是对象，不用自己解析 JSON。

```python
from pydantic import BaseModel

class CapitalInfo(BaseModel):
    name: str
    location: str
    population: int
    economy: str

agent = create_agent(
    model="deepseek-chat",
    system_prompt="你是一个科幻作家",
    response_format=CapitalInfo,
)
resp = agent.invoke({"messages": [{"role": "user", "content": "月球的首都是什么"}]})
print(resp["structured_response"])
```

> **提示词工程是迭代，不是作文**
> 写一遍就最优是不存在的。判断标准只有一条：**输出是否符合下游要用的格式**。凡是下游要 JSON、要代码、要短答，就必须在指令里明确禁止长篇解释。

#### 2.6 工具：模型不执行，它只"点菜"

#### [19](https://www.bilibili.com/video/BV178w1z7EHQ?p=20) 工具（Tools）

@tool 的三种描述方式，重点是用 args_schema + Literal 把参数约束死。

- `[05:15]` **为什么必须描述工具**：工具在本地、模型在云端。智能体先把所有工具的名字、作用、参数组装进请求发给模型，模型才知道有哪些工具、该不该调、调哪个。
- `[08:05]` **方式一（不推荐）**：`@tool("square_root", description="...")`，参数堆在装饰器上。
- `[09:31]` **方式二（推荐）**：装饰器不传参，**函数名 = 工具名、参数名 = 参数、文档注释 = 描述**。复杂参数在 docstring 里用 `Args:` 段逐个说明。
- `[14:21]` **方式三：args_schema**：参数复杂时用 pydantic `BaseModel` + `Field(description=...)`，枚举用 `Literal["celsius","fahrenheit"]` 限死，再 `@tool(args_schema=WeatherInput)`。
- `[18:53]` **一次可返回多个 tool_calls**：问"467 和 529 的平方根"，模型一次返回两个调用，本地各调一次得到两个 ToolMessage，再一起交给模型作答。

```python
from langchain_core.tools import tool
from pydantic import BaseModel, Field
from typing import Literal

@tool
def square_root(x: float) -> float:
    """计算数字的平方根"""
    return pow(x, 0.5)

class WeatherInput(BaseModel):
    location: str = Field(description="城市名或坐标")
    unit: Literal["celsius", "fahrenheit"] = Field(default="celsius", description="温度单位")
    include_forecast: bool = Field(default=False, description="是否包含五天预报")

@tool(args_schema=WeatherInput)
def get_weather(location, unit, include_forecast): ...

agent = create_agent(model="deepseek-chat", tools=[square_root, get_weather])
```

> **不加 Literal 的后果**
> 模型可能传中文"摄氏度"，你业务里判断的是 `"celsius"`，于是静默错。参数约束不是可选项，是把模型的自由度收窄到你能处理的范围。

#### [20](https://www.bilibili.com/video/BV178w1z7EHQ?p=21) 预定义工具 Tavily

让 Agent 联网，并处理两个副作用：token 浪费与答案无出处。

- `[01:33]` **它是什么**：给 AI 用的搜索引擎，搜到相关网页后整理成结构化数据返回，slogan 是 connect your agent to the web。
- `[04:13]` **环境变量固定**：`TAVILY_API_KEY`，名字写错工具就读不到。
- `[07:07]` **初始化即得工具**：`TavilySearch(max_results=5, topic="general")`；topic 可选 general / news / finance，返回 JSON 含 `query`、`response_time`、`results`（每条有 url、title、content）。
- `[09:26]` **模型会自己改写 query**：问"真棒什么梗"，传给工具的是"真棒是什么梗 网络用语 含义"，还可能连搜多轮——所以整体比单次搜索慢得多。
- `[11:16]` **问题一：token 浪费**。官方工具内部参数极多，全部作为描述发给模型。解法：自己写一个 `web_search`，内部仍调 Tavily，但只对外暴露 `query`。
- `[13:20]` **问题二：可信度低**。解法：结构化输出，用 pydantic 定义 `Reference(url, title)` 与含 `answer` + `references` 的模型，作为 `response_format` 传入，强制给出处。

```python
from langchain_tavily import TavilySearch

class Reference(BaseModel):
    url: str
    title: str

class Answer(BaseModel):
    answer: str
    references: list[Reference]

tavily = TavilySearch(max_results=5, topic="general")
agent = create_agent(model="deepseek-chat", tools=[tavily],
                     response_format=Answer)
```

> **用预定义工具的统一套路**
> 查官方文档 → 注册拿 Key → 配环境变量 → 装依赖 → 初始化工具 → 塞进 `tools=[...]`。全课所有第三方工具（Tavily、MCP、社区 loader）都是这个流程。

#### 2.7 记忆：无状态的模型，怎么"记得住"

#### [21](https://www.bilibili.com/video/BV178w1z7EHQ?p=22) 短期记忆

checkpointer 保存每一次 state 快照，thread_id 决定读哪一组——这就是"记忆"的全部机制。

- `[00:31]` **现象**：先说"我最喜欢猫猫"，再问"我最喜欢的动物是什么"，模型答"作为 AI 我无法了解你的个人喜好"。因为 `messages` 里只有本次请求与本次响应。
- `[02:07]` **记忆按作用域分类**（不是按存储方式）：短期记忆 = 当前任务/会话的上下文（历史消息、工具查询结果、任务执行状态、临时数据）；长期记忆 = 跨会话的经验与知识（外挂知识库、用户偏好、失败经验）。
- `[05:06]` **checkpointer 两个作用**：每次交互给 agent state 生成快照；① 记忆——取最近快照拿历史消息，与新消息拼接后发给模型；② **time travel**——回退到任意历史快照（类似 AI 编程工具的代码回滚）。
- `[07:02]` **thread_id 分组**：同一会话的多个快照用 thread_id 归为一组，等价于"会话 ID"。
- `[09:13]` **三步**：导入 checkpointer → 创建 agent 时传 `checkpointer` → 调用时传 `config={"configurable":{"thread_id":...}}`。

```python
from langgraph.checkpoint.memory import InMemorySaver

agent = create_agent(model="deepseek-chat", checkpointer=InMemorySaver())

config = {"configurable": {"thread_id": "1"}}   # 同一会话必须复用同一 thread_id
agent.invoke({"messages": [{"role": "user", "content": "你好我是虎哥，我喜欢猫猫"}]}, config)
```

> **为什么导入的是 langgraph**
> `from langgraph.checkpoint.memory import ...` —— 因为 LangChain 底层依赖 LangGraph，记忆能力本来就来自 LangGraph 的 checkpointer。这也预告了第五部分：**LangChain 的 agent 就是一张 LangGraph 图**。

#### [22](https://www.bilibili.com/video/BV178w1z7EHQ?p=23) 持久存储

把 InMemorySaver 换成数据库 checkpointer，服务重启后记忆还在。

- `[00:17]` **内存的瓶颈**：轮次越多历史越长，可能撑爆内存。生产环境按官方 "in production" 章节建议换数据库。
- `[01:27]` **依赖命名规律**：`langgraph-checkpoint-<实现>`，如 `-postgres`、`-sqlite`。
- `[03:55]` **家族**：基类 `BaseCheckpointSaver`；实现有 InMemorySaver、SqliteSaver、PostgresSaver、Cosmos DB、MongoDB、Redis 等。
- `[05:45]` **四步（比内存多一步建表）**：装依赖 → 建连接 → `setup()` 自动建表 → 传给 agent。
- `[09:34]` **表结构**：`checkpoints` 表含 `thread_id`（会话）、`checkpoint_id`（快照 ID）、加密后的快照数据、`metadata`（来源、步骤、父节点）。

```python
# uv add langgraph-checkpoint-sqlite
import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver

conn = sqlite3.connect("resource/checkpoint.db", check_same_thread=False)
checkpointer = SqliteSaver(conn)
checkpointer.setup()          # 自动建表，数据库方案必做

agent = create_agent(model="deepseek-chat", checkpointer=checkpointer)
```

> **两个细节**
> ① `check_same_thread=False` 必加——SQLite 默认校验建连接与执行 SQL 是否同一线程，Jupyter 多单元格必然不是。② 测试时**换新 thread_id**，否则直接读到上次记忆，看不出持久化效果。

#### [23](https://www.bilibili.com/video/BV178w1z7EHQ?p=24) 记忆管理策略

上下文有窗口上限，超了不是报错而是静默截断。四种策略里只有"摘要"能既要记忆又要长度。

- `[01:20]` **硬约束**：Transformer 计算量随 token 数增长，模型有窗口上限（DeepSeek 约 128K），超出部分**直接截断丢弃**——等于记忆丢失，而且没有任何报错。
- `[02:23]` **四类策略**：trim（修剪）、delete（删除）、summarize（摘要）、custom（自定义）。前三种有内置实现。
- `[03:10]` **trim**：只取最近 N 条，移除前面的。不超限但记忆不完整。**delete**：直接删快照里的消息，省内存但快照被破坏、无法回滚，风险更大。
- `[05:02]` **summarize（推荐）**：把超阈值的历史交给一个（可独立的、更小的）模型生成摘要，用摘要替换原快照。体积小、不丢关键信息、可反复压缩，理论上支持无限轮。
- `[08:12]` **SummarizationMiddleware 三个参数**：`model`（做摘要的模型）、`trigger`（何时触发）、`keep`（保留多少）。

```python
from langchain.agents.middleware import SummarizationMiddleware

middleware = SummarizationMiddleware(
    model="deepseek-chat",
    trigger={"messages": 3},   # 也可按 tokens 或上下文占比 0~1
    keep={"messages": 1},
)
agent = create_agent(model="deepseek-chat", middleware=[middleware],
                     checkpointer=InMemorySaver())
```

> **两个容易忽略的点**
> ① `trigger` 与 `keep` 的三种配置（比例 / tokens / messages）可共存，**任意一个满足即触发**。② 中间件**不能替代 checkpointer**：没有快照，摘要无处落地。

#### 2.8 实战：AI 私厨管家

这是全课第一个端到端案例，也是把前七节拼起来的地方：**多模态模型 + Tavily 工具 + SQLite 记忆 + 一条四段式提示词**。它的价值不在代码，而在"提示词怎么写才不让模型偷懒"。

#### [24](https://www.bilibili.com/video/BV178w1z7EHQ?p=25) 需求分析与功能验证

上传食材照片 → 识别 → 搜食谱 → 双维度打分排序 → 输出报告。

- `[00:16]` **五个功能**：图片识别（多模态）、食谱搜索（Tavily）、智能排序（营养 + 难度两个维度打分）、创意建议（搜不到时凭训练数据给搭配）、对话交互（流式 + 图文）。
- `[03:43]` **模型必须换**：纯文本模型不能用，选百炼 `qwen3.5-plus`；百炼不被默认识别，必须 `init_chat_model(model_provider="openai", base_url=..., api_key=...)`。
- `[06:50]` **四步工作流提示词**：① 识别评估食材（按外观判断新鲜度与可用量，整理成"当前可用食材清单"）→ ② 智能检索（**优先调用外部搜索工具**，以清单为核心关键词，明确写"搜不到才自行发挥"）→ ③ 多维度评估排序（营养、难度量化打分，简单者靠前）→ ④ 结构化输出（食谱、得分、推荐理由、参考图）。
- `[12:22]` **验证**：识别出豆腐、西红柿、青椒、西兰花、茄子、虾、腊肠；第一名"豆腐西兰花烩虾仁"带营养分、难度分、理由、参考图；追问"第三道菜能详细说说吗"时能带全历史并再次检索。

> **提示词里两处"优先调用 web 搜索"不是废话**
> 不写这句，模型会跳过工具、直接用训练数据编菜谱——因为"编"比"搜"快。约束模型偷懒，靠的是明确指令，不是指望它自觉。

#### [25](https://www.bilibili.com/video/BV178w1z7EHQ?p=26) 对接 LangSmith

把代码挪进 LangGraph 工程，用 langgraph.json + langgraph dev 起服务，用 Studio 调试。

- `[01:23]` **为什么不需要 FastAPI**：智能体底层是 LangGraph，自带完整后端与 RESTful API；LangSmith 再提供调试监控与一键部署。
- `[04:14]` **.env 三行**：`LANGSMITH_API_KEY`、开启自动追踪、项目名称。
- `[05:21]` **代码组织**：建包 `app/agents/personal_chef.py`，内容只有工具、模型、提示词、`create_agent`——**不需要自己写 invoke**。
- `[07:26]` **本地部署**：装 `langgraph-cli`，根目录写 `langgraph.json`，然后 `uv run langgraph dev`；API 端口 **2024**，文档在 **2024/docs**。
- [▶ 12:54](https://www.bilibili.com/video/BV178w1z7EHQ?p=26&t=774) **Studio**：`smith.langchain.com/studio/?baseUrl=...`，能看 graph 视图、chat 图文对话、Show tool calls 展示工具链。
- `[16:21]` **追踪**：Graph 页按 turn 分轮展示输入、图片、模型调用、工具参数与输出，可在任意一步改参数重跑；**未加 checkpointer 也自带记忆**。

```python
{
  "dependencies": ["."],
  "graphs": { "chief_agent": "./app/agents/personal_chef.py:agent" },
  "env": ".env"
}
# uv run langgraph dev   ->  http://localhost:2024
```

> **三个坑，每个都能卡一小时**
>
> - **千万不要在代码里加 checkpointer**——一键部署模式下平台自动提供，自己加了反而报错。
> - `langgraph.json` 里 `:agent` 是文件内的变量名，路径写错就启动失败。
> - 启动报 GBK 编码错误：该命令按本地编码读文件，**.env 里不要写中文注释**。

#### [26–27](https://www.bilibili.com/video/BV178w1z7EHQ?p=27) 自建服务端并对接 OSS

不用托管，改为 FastAPI + 阿里云 OSS；补齐记忆、流式、历史、清空四个接口。

- `[26 · 02:36]` **base64 传图的代价**：图片 base64 会作为会话历史每轮都带上，token 烧得厉害。正确做法：先上传拿 URL，只把地址发给模型。
- `[26 · 03:55]` **OSS 直传流程**：服务端出签名接口（`oss_presign`）→ 前端拿签名自己直传 → 再把 URL + 用户信息提交服务端。
- `[26 · 06:49]` **目录**：`agents/`、`api/`（chat、oss）、`models/schema.py`、`common/`（日志）、`statics/`（预编译前端）、`main.py`；端口 **8001**。
- [▶ 26 · 16:15](https://www.bilibili.com/video/BV178w1z7EHQ?p=27&t=975) **OSS 配置**：RAM 用户走 OpenAPI 访问拿 AK/SK，授权 `AliyunOSSFullAccess`；建桶后关"阻止公共访问"、改公共读（测试完改回）；跨域规则来源 `*`、方法 POST、Headers `*`、缓存 3600 秒。
- `[27 · 05:13]` **流式片段有三种类型**：内容为空的 `AIMessageChunk`（模型准备调工具）→ `tool_call_chunks`（工具名与参数分多次吐出）→ `ToolMessage`（有 content）。**不过滤会把工具消息打到前端**。
- `[27 · 08:22]` **checkpointer 三个 API**：`get(config)` 查快照、`list()` 查列表、`delete()` 清空。快照结构是 `snapshot.values["messages"]`。
- `[27 · 17:27]` **接口层**：流式用 `StreamingResponse` 包异步迭代器、`media_type="text/event-stream"`；历史与清空返回 `{"messages":[...]}` / `{"success":true}`。

```python
# models/schema.py
class ChatRequest(BaseModel):
    message: str
    image_url: str | None = None   # 图片可能没有，业务里必须判空
    thread_id: str

# agents/personal_chef.py
async def search_recipes(prompt, image, thread_id):
    messages = [HumanMessage(content=[...图文...])] if image else [HumanMessage(content=prompt)]
    async for chunk, metadata in agent.astream(
        {"messages": messages},
        {"configurable": {"thread_id": thread_id}},
        stream_mode="messages",
    ):
        if isinstance(chunk, AIMessageChunk) and chunk.content:
            yield chunk.content
```

> **两个必踩**
> ① 启动报"找不到 db 文件"：`main.py` 在 `app` 下，db 路径相对它解析，**把 db 目录挪到 app 外层**。② 工具消息绝大多数业务不需要回显，必须用类型判断过滤。

## 03 · Agent 进阶

从这一章开始，课程从"怎么用"转向"它内部怎么跑"。三个 Runtime 对象、六个中间件钩子、一个外部工具协议、四种多智能体协作——这四样决定了你的 Agent 能不能上生产。

#### 3.1 先跟上版本：模型换代与流式 API 重写

#### [28](https://www.bilibili.com/video/BV178w1z7EHQ?p=29) 版本升级

DeepSeek 换成 flash / pro 两档，思考模式变成开关参数；流式改走 stream_events(v3)。

- `[00:48]` **模型换代**：原来的 `deepseek-chat` / `deepseek-reasoner` 改为 `flash` / `pro`。flash 更快、更便宜、支持多模态图像识别，后续统一用 `deepseek-flash`。
- `[02:09]` **思考模式开关**：参数 `thinking`，结构 `{"type": "enabled" | "disabled"}`。强度另有 `reasoning_effort`（low/high/max，OpenAI 系）与 `output_config.effort`（Anthropic 系），课程只控开关。
- `[03:14]` **怎么传**：OpenAI SDK 走 `extra_body`；LangChain 里 `init_chat_model` 第一个参数是位置参数（模型名），`extra_body` 是关键字参数必须写 key。
- `[05:52]` **怎么验证**：响应里带 `reasoning_content` 就是开了；改成 disabled 后该字段消失、响应更快。
- `[07:27]` **流式换代**：不再 `agent.stream(..., version="v2")`，改 `agent.stream_events(..., version="v3")`，再从 `stream.messages` 取 `message.text`。
- `[13:22]` **依赖升级**：V3 是 LangChain 1.3 之后才有（课程环境 1.4.0）。`uv sync --upgrade` 一次性把所有依赖升到最新。

```python
model = init_chat_model(
    "deepseek-flash",
    extra_body={"thinking": {"type": "disabled"}},   # enabled / disabled
)

stream = agent.stream_events(
    {"messages": [HumanMessage(content="你好，讲个笑话")]},
    version="v3",
)
for message in stream.messages:
    for token in message.text:
        print(token, end="", flush=True)
```

> **一个务实的判断**
> 不显式关思考会明显变慢且多耗 token，日常全用 `disabled`，只有需要推理的复杂任务才开。`version="v3"` 目前是实验特性，会打警告，但官方已推荐。

#### 3.2 Runtime 三件套：身份、状态、长期记忆

这是全课最容易混的一段，因为三个对象都叫"记忆"，但作用域完全不同。记住一句话：**context 是"你是谁"，state 是"这次聊到哪了"，store 是"我一直记得你"。**

> 图 3-1 三层作用域嵌套：越往里生命周期越短

| 对象    | 生命周期       | 读写 | 典型用途                       | 怎么用                            |
| ------- | -------------- | ---- | ------------------------------ | --------------------------------- |
| context | 单次调用       | 只读 | 用户身份、租户、配置开关       | context_schema= + 调用时 context= |
| state   | 同一 thread_id | 读写 | 历史消息、任务中间状态、计数器 | state_schema= + checkpointer      |
| store   | 跨会话         | 读写 | 用户偏好、长期画像             | store=，工具内手动 get/put        |

#### [29](https://www.bilibili.com/video/BV178w1z7EHQ?p=30) Runtime · Context

把 tenant_id / user_id 这类隐私信息注入工具，让 Agent 与用户身份解耦。

- `[00:36]` **Runtime 是什么**：agent 运行时可拿到的对象，常见成员 `context`、`state`、`store`。
- `[09:49]` **结构定义**：`@dataclass` 省掉手写 `__init__`，`frozen=True` 让结构不可变。
- `[11:42]` **工具里取**：签名加 `runtime: ToolRuntime[UserContext]`，泛型写 context 类型，用 `runtime.context` 取值。这个参数**由框架自动注入，模型看不见**。
- `[15:17]` **agent 要知道类型**：`create_agent(..., context_schema=UserContext)`，不加这步框架不知道 context 长什么样。
- `[16:06]` **调用时注入**：`agent.invoke({...}, context=UserContext(user_id="U001", tenant_id="school_a"))`。

```python
from dataclasses import dataclass
from langchain.tools import tool, ToolRuntime

@dataclass(frozen=True)
class UserContext:
    user_id: str
    tenant_id: str

@tool
def get_current_user_profile(runtime: ToolRuntime[UserContext]) -> str:
    """查询当前登录用户的资料"""
    ctx = runtime.context
    user = USER_DATABASE.get(ctx.tenant_id, {}).get(ctx.user_id, {})  # 用 get 避免 KeyError
    return f"{user.get('name')}，正在学习：{user.get('courses')}"

agent = create_agent(model=model, tools=[get_current_user_profile],
                     context_schema=UserContext)
agent.invoke({"messages": [("user", "帮我查询正在学习的课程")]},
             context=UserContext(user_id="U001", tenant_id="school_a"))
```

> **最容易误解的一点**
> `runtime` 不是给模型调用的参数，是**框架注入的内置参数**，模型完全看不到。另外工具里查字典一律用 `.get(key, {})`，key 不存在时下标会抛异常。

#### [30](https://www.bilibili.com/video/BV178w1z7EHQ?p=31) Runtime · State

继承 AgentState 加自定义字段，让 Agent 在会话内累积"模型调用次数"——典型的限流实现。

- `[01:20]` **默认 state 只有 messages**，格式是 `TypedDict`，由 checkpointer 持久化；同一 thread 的多个快照拼起来就是完整会话历史。
- `[03:44]` **要存中间状态就继承**：`class CustomState(AgentState)` 自动获得 messages 能力，再加 `call_count`。
- `[06:19]` **为什么不能用 context 记计数**：context 单次有效，第二次传进去还是原值，不会累加。
- `[08:14]` **state 本质是字典**：继承 TypedDict，取值用 `state["call_count"]` 或 `.get()`，不要用属性访问。
- `[12:03]` **改 state 要返回 Command**：普通工具 return 字符串是给模型看的；改 state 必须 `return Command(update={...})`。
- `[15:20]` **messages 只放本次新消息**：LangChain 自动与历史拼接；必须是 `ToolMessage` 格式，`tool_call_id` 从 `runtime.tool_call_id` 拿。

```python
from langchain.agents import AgentState
from langchain.messages import ToolMessage
from langgraph.types import Command

class CustomState(AgentState):
    call_count: int

@tool
def update_model_call_count(runtime: ToolRuntime) -> Command:
    """记录模型调用次数"""
    count = runtime.state.get("call_count", 0)
    return Command(update={
        "call_count": count + 1,
        "messages": [ToolMessage(
            content="successfully updated agent state",
            tool_call_id=runtime.tool_call_id,
        )],
    })

agent = create_agent(model=model, tools=[update_model_call_count],
                     state_schema=CustomState, checkpointer=checkpointer)
```

> **三个必配**
> `state_schema` 不指定，自定义字段根本不会被保存；用了 state 就必须配 `checkpointer`，否则快照无处落地、计数不会累加；`Command.update["messages"]` 只放最新一条，别把历史塞进去。

#### [31](https://www.bilibili.com/video/BV178w1z7EHQ?p=32) Runtime · Store

store 是唯一跨会话的存储：namespace + key 唯一对应一份 JSON 文档。

- `[04:02]` **数据结构**：多级目录。`namespace` 是**元组**（当目录），`key` 是**字符串**（当文件名），操作必须同时给两者。
- `[05:06]` **两个核心 API**：`get(namespace, key)` 读、`put(namespace, key, value)` 写、`delete` 删；带 `a` 前缀是异步版。
- `[06:26]` **多租户设计**：`("heima-platform", "school-a", "U001")` = 平台 / 租户 / 用户。单机场景直接放 user_id 也行。
- `[10:07]` **两种实现**：`InMemoryStore` 与 `PostgresStore`，用法一致，只是初始化不同。
- `[13:37]` **写入逻辑**：参数由模型从对话中抽取；先 `get` 旧 dict（无则空 dict），覆盖后 `put` 写回。
- `[26:39]` **跨会话验证**：thread_a 说"我喜欢先看代码再看原理"，换 thread_b 问"怎么实现结构化输出"，Agent 先调 `get_learning_preference` 再答，仍先给代码。

```python
from langgraph.store.memory import InMemoryStore
store = InMemoryStore()

@tool
def save_learning_preference(preference_name: str, preference_name_value: str,
                             runtime: ToolRuntime[UserContext]) -> str:
    namespace = ("heima-platform", runtime.context.tenant_id, runtime.context.user_id)
    item = runtime.store.get(namespace, "learning preference")
    preference = item.value if item else {}
    preference[preference_name] = preference_name_value
    runtime.store.put(namespace, "learning preference", preference)
    return "偏好已保存"

agent = create_agent(model="deepseek-chat", tools=[...],
                     context_schema=UserContext,
                     checkpointer=checkpointer, store=store)
```

> **Store 与 State 的写法差在哪**
> State 由 LangGraph 维护，工具返回 `Command` 写回；Store 全靠自己手动 `get`/`put`，工具直接返回字符串。**一个声明式，一个命令式**，别记混。

#### 3.3 Middleware：在 Agent 黑盒上开六个口

#### [32](https://www.bilibili.com/video/BV178w1z7EHQ?p=33) 什么是 Middleware

往 Agent 内部流程插钩子的技术。默认流程由模型自主决定、不可控，中间件让你在关键节点插入逻辑。

- `[01:39]` **Agent 默认循环**：模型判断要不要调工具 → 调工具 → 结果回给模型 → 模型再判断，如此循环。
- `[02:44]` **六个钩子**：`before_agent` / `after_agent`（整次调用前后）、`before_model` / `after_model`（每次模型调用前后）、`wrap_model_call` / `wrap_tool_call`（环绕调用）。
- `[03:30]` **触发次数不同**：`before/after_agent` 一次调用只触发一次；`before/after_model` 因为循环里模型会被调多次，**会触发多次**。
- `[04:02]` **wrap 的含义**：函数内部执行"调模型"那行代码，前后都能处理，等于 before + after + 异常处理三合一。
- `[05:34]` **典型用途**：请求合法性校验、PII 脱敏、会话摘要压缩、危险操作人工审核、动态选模型、运行状态管理。

> 图 3-2 六个钩子在 Agent 循环中的位置

#### [33](https://www.bilibili.com/video/BV178w1z7EHQ?p=34) 预定义 Middleware

官方已经写好九个，最常用的是 PII 脱敏与模型 fallback。

| 中间件                                             | 解决什么                                             |
| -------------------------------------------------- | ---------------------------------------------------- |
| ToolErrorMiddleware                                | 捕获工具报错，把错误信息发给模型，而不是整个流程崩掉 |
| ToolRetryMiddleware / ModelRetryMiddleware         | 工具 / 模型失败自动重试                              |
| ModelFallbackMiddleware                            | 主模型失败自动换备用模型                             |
| SummarizationMiddleware                            | 历史消息超限时压缩成摘要                             |
| HumanInTheLoopMiddleware                           | 危险操作前中断，等人工批准                           |
| ModelCallLimitMiddleware / ToolCallLimitMiddleware | 调用次数限流，防死循环烧钱                           |
| PIIDetectionMiddleware                             | 检测并处理邮箱、信用卡、手机号等敏感信息             |

- `[06:16]` **四种处理策略**：`redact`（固定格式替换）、`mask`（星号）、`hash`（哈希值）、`block`/`reject`（抛异常终止）。默认是 **reject**。
- `[06:16]` **作用范围**：`apply_to_input` 只处理用户消息、`apply_to_output` 只处理 AI 消息；默认 input=true、output=false。
- `[08:19]` **自定义类型**：手机号这类非预定义类型要自己写 detector（正则或函数）；先用 block 试，会直接抛异常。
- `[12:27]` **Fallback**：`first_model` + `additional_models`。故意写错模型名来验证，正确返回但耗时明显变长（先失败一次）。

```python
from langchain.agents.middleware import PIIDetectionMiddleware, ModelFallbackMiddleware

middleware = [
    PIIDetectionMiddleware(detector="email", strategy="redact",
                           apply_to_input=False, apply_to_output=True),
    PIIDetectionMiddleware(detector=<手机号正则>, strategy="mask",
                           apply_to_input=True, apply_to_output=False),
    ModelFallbackMiddleware(first_model="<错误模型名>",
                            additional_models=["deepseek-chat"]),
]
```

#### [34](https://www.bilibili.com/video/BV178w1z7EHQ?p=35) 人工审核 HITL

HumanInTheLoopMiddleware 把工具调用挂在半空，等 approve / reject / edit 三种决定。

- `[05:40]` **原理**：本质是用 `wrap_tool_call` 把工具调用包起来，官方已预定义。
- `[06:13]` **核心参数 `interrupt_on`**：字典，key 是工具名，value 含 `description`（给用户看的中断原因）与 `allowed_decisions`。
- [▶ 07:47](https://www.bilibili.com/video/BV178w1z7EHQ?p=35&t=467) **三种 decision**：`approve`、`reject`、`edit`。edit 会把全部参数发给前端，改完再执行；不必三个都写。
- `[14:08]` **中断信息在哪**：response 字典有两个字段，`messages` 和中断信息（含工具名、参数、allowed_decisions）。
- `[16:57]` **恢复执行**：改传 `Command(resume={"decisions":[...]})`；decisions 是列表（可能有多个中断），reject 时还要 `message` 说明原因。
- `[20:36]` **拒绝之后**：LangChain 自动组装一条含拒绝原因的 ToolMessage 发给模型；模型重写后再调同一工具，**会再次被中断**。
- `[23:17]` **是暂停不是重跑**：批准/拒绝后从原中断点继续，之前已执行的步骤不会重复。

```python
from langchain.agents.middleware import HumanInTheLoopMiddleware

hitl = HumanInTheLoopMiddleware(
    interrupt_on={
        "send_email": {
            "description": "请确认邮件内容",
            "allowed_decisions": ["approve", "reject", "edit"],
        }
    }
)

agent = create_agent(model=..., tools=[check_inbox, send_email],
                     middleware=[hitl], checkpointer=checkpointer)

# 恢复被中断的执行
agent.invoke(
    Command(resume={"decisions": [{"type": "reject", "message": "语气太书面了"}]}),
    config=config,
)
```

#### [35](https://www.bilibili.com/video/BV178w1z7EHQ?p=36) 自定义 Middleware

三种写法：节点型装饰器、环绕型装饰器、继承 AgentMiddleware。

- `[02:22]` **两类钩子**：node style（`before_agent` / `before_model` / `after_model` / `after_agent`）与 wrap style（`wrap_model_call` / `wrap_tool_call`）。
- `[05:04]` **为什么弃用"工具计数"**：以前让模型主动调工具来累加，属于为计数而调用，浪费 token 且不准（那次调用本身没被计）。改用 `after_model` 后 Agent 完全感知不到。
- `[07:30]` **节点型签名硬约束**：必须且只能两个参数 `state` + `runtime`；**返回值必须是字典**，key 是要更新回 state 的字段。
- `[14:59]` **环绕型适用场景**：需要捕获异常再重试，只有 `wrap_model_call` 做得到。
- `[16:20]` **环绕型签名**：`request: ModelRequest` + `handler`；函数内调 `handler(request)` 就是调模型，对 it 做 try/except 即完成增强。
- `[20:30]` **类继承**：继承 `AgentMiddleware`，父类已定义六个方法，覆写即可；好处是多个钩子聚在一个类。

```python
from langchain.agents.middleware import (
    AgentMiddleware, after_model, wrap_model_call, ModelRequest, ModelResponse,
)

class CustomState(AgentState):
    count: int

@after_model(state_schema=CustomState)
def increment_counter(state: CustomState, runtime: Runtime) -> dict:
    return {"count": state.get("count", 0) + 1}

@wrap_model_call
def retry_model(request: ModelRequest, handler) -> ModelResponse:
    for i in range(3):
        try:
            return handler(request)
        except Exception as e:
            print(f"retry {i}")
            if i == 2:
                raise e

class MyMiddleware(AgentMiddleware):
    def after_model(self, state, runtime):
        print(state, runtime)
```

> **签名不能乱写**
> 节点型多一个参数、少一个参数都不行，LangChain 只认 `state` + `runtime`；返回值不是字典也不行。用中间件统计 state 必须配 `checkpointer`。

#### [36](https://www.bilibili.com/video/BV178w1z7EHQ?p=37) 动态改请求参数

wrap_model_call 在发请求前拿到 ModelRequest，用 override 改任何东西——模型、提示词、工具、温度、思考开关。

- `[01:52]` **request.override** 支持 `model`、`system_prompt`、`messages`、`tools`、`response_format`、`model_settings`。
- `[02:56]` **model_settings**：`extra_body`（思考模式等）与温度等都走这个字典——等价于"请求里的一切都能动态改"。
- `[05:40]` **开关走 context**：动态开关由用户每次调用决定，所以用 context 传，而不是写死在 create_agent。
- `[07:30]` **关键技巧**：wrap 函数签名只有 `request` 和 `handler`，没有 runtime——要用 `request.runtime` 拿。

```python
@wrap_model_call
def dynamic_thinking(request: ModelRequest, handler):
    thinking = request.runtime.context.thinking
    settings = {"extra_body": {"thinking": {"type": "enabled" if thinking else "disabled"}}}
    return handler(request.override(model_settings=settings))

agent = create_agent(model="deepseek-flash", middleware=[dynamic_thinking],
                     context_schema=UserContext)
agent.invoke({"messages": [...]}, context=UserContext(thinking=False))
```

#### [37](https://www.bilibili.com/video/BV178w1z7EHQ?p=38) 条件跳转

用 jump_to 打破顺序执行：校验不通过就直接结束，连模型都不调。

- `[00:34]` **语义**：跳过中间节点，直接进入指定节点。典型场景是身份/合规校验不通过时直接拒绝。
- `[03:34]` **三个合法目的地**：`end`、`model`、`tools`，是常量，不能随便写。
- `[02:48]` **必须声明 can_jump_to**：装饰器写 `@before_model(can_jump_to=["end"])`；类写法用 `@hook_config(can_jump_to=["end"])`。
- `[05:10]` **jump_to 是 state 字段**：所有钩子返回的字典都是对 state 的更新。
- `[14:09]` **必须自己补返回内容**：跳到 end 就绕过模型，模型不会产出答案，所以要连 `messages` 一起返回一条 `AIMessage`。

```python
class ModelCallLimitMiddleware(AgentMiddleware[CustomAgentState]):
    def __init__(self, max_limit: int = 10):
        self.max_limit = max_limit

    def after_model(self, state, runtime):
        return {"model_call_count": state.get("model_call_count", 0) + 1}

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime):
        count = state.get("model_call_count", 0)
        if count + 1 > self.max_limit:
            return {"jump_to": "end",
                    "messages": [AIMessage(f"模型调用次数已超过最大限制 {self.max_limit}")]}
```

> **实测数据很说明问题**
> `max_limit=2` 时第三次调用耗时仅 44ms——因为 `before_model` 就跳走了，根本没碰模型。这就是"在正确的位置拦截"的价值。

#### 3.4 MCP：把"连外部系统"标准化

#### [38–40](https://www.bilibili.com/video/BV178w1z7EHQ?p=39) MCP 协议、连接与自定义

Anthropic 的开放协议，统一了 AI 应用与外部系统的接口；三个角色、两种传输、一个 FastMCP 脚手架。

- `[38 · 04:54]` **三个角色**：**MCP Server** 定义工具并暴露"获取/调用工具"接口；**MCP Client** 内置 `list_tools` / `call_tool`；持有 Client 的 AI 应用叫 **MCP Host**，一个 Host 可持多个 Client 连多个 Server。
- `[38 · 13:01]` **两种传输**：`stdio`（Server 是本地进程、Client 的子进程，走标准输入输出，无网络延迟）；`streamable_http`（Server 是独立云服务，全球可访问但有延迟）。
- `[38 · 10:07]` **协议的价值**：接口、请求格式、响应格式都定死，任何 Server 接口都一样、只有地址不同，Client 换地址就能连另一个——能力可插拔。
- `[39 · 08:24]` **客户端**：`MultiServerMCPClient({"mcpServers": {...}})`，直接粘网站给的配置。
- `[39 · 10:06]` **LangChain 特有**：必须额外补 `transport`，网站配置里没有；stdio 配 `"stdio"`，HTTP 配 `"streamable_http"`。
- `[39 · 12:32]` **全链路异步**：`await client.get_tools()`，agent 也必须 `ainvoke`。
- `[40 · 02:45]` **自定义 Server**：`FastMCP("math")` + `@mcp.tool`，接口由 FastMCP 自动生成，不用实现协议细节。

```python
from fastmcp import FastMCP

mcp = FastMCP("math")

@mcp.tool
def square_root(x: float) -> float:
    """求平方根"""
    return x ** 0.5

if __name__ == "__main__":
    mcp.run(transport="stdio")

# ---- Client 侧 ----
client = MultiServerMCPClient({
    "time": {"command": "uvx", "args": ["mcp-server-time", "--local-timezone", "Asia/Shanghai"],
             "transport": "stdio"},
    "kiwi": {"url": "https://mcp.kiwi.com", "transport": "streamable_http"},
})
tools = await client.get_tools()
agent = create_agent(model=model, tools=tools)
resp = await agent.ainvoke({"messages": [...]})
```

> **四个实战细节**
>
> - Windows 上必须先在 notebook 顶部执行事件循环配置段，否则直接报错。
> - stdio 模式**不要手动启动 Server**——它要作为 client 的子进程被拉起；且必须写成独立 `.py` 文件。
> - 每个工具函数必须写 docstring，模型靠它判断何时调用。
> - Kiwi 的 locale 要 `zh-CN`，模型容易只传 `zh` 导致报错，需在 system prompt 里强制。

#### 3.5 Multi-Agent：四种协作模式

#### [41](https://www.bilibili.com/video/BV178w1z7EHQ?p=42) Agent 合作模式

四个维度（分布式开发 / 并行 / multi-hop / 能否直接对话用户）对比四种模式。

| 模式       | 结构                                                           | 分布式开发 | 并行 | multi-hop | 子 Agent 直面用户 |
| ---------- | -------------------------------------------------------------- | ---------- | ---- | --------- | ----------------- |
| sub agents | 主 Agent + 多个子 Agent，子 Agent 结果必须回传主 Agent         | ✓          | ✓    | ✓         | ✗                 |
| hand off   | 无主次，流程固定，需 LangGraph 预定义                          | ✓          | ✗    | ✓         | ✓                 |
| skills     | 只有一个 Agent，按需动态加载能力（类似 Claude Code）           | ✗          | ✗    | ✗         | ✓                 |
| router     | 路由 Agent 做意图识别，分发到互斥子 Agent，再经审核 Agent 输出 | ✓          | ✗    | ✗         | ✗                 |

#### [42](https://www.bilibili.com/video/BV178w1z7EHQ?p=43) 案例：婚礼策划 Agent

sub agents 模式的完整落地：主 Agent 收集信息，并行调度三个专家，汇总成方案。

- `[01:50]` **结构**：主 Agent 收集 origin / destination / guest_count / 风格 → 并行派发 travel（航班）、venue（场馆）、playlist（歌单）→ 三者回传汇总。
- `[05:49]` **travel agent**：`MultiServerMCPClient` 同时接旅行（KB）与 time 两个 server，`get_tools()` 取工具。
- `[10:03]` **venue agent**：用 `TavilySearch(max_results=5, topic="general")`，提示词要求"可能需要多次搜索以迭代最佳选项"，实测会连搜 3–4 轮。
- `[14:33]` **playlist agent**：`SQLDatabase.from_uri("sqlite:///resource/xxx.db")`，自定义工具把 SQL 交给 `db.run()`。模型会自己 `select * from songs` 报错、再查 `sqlite_master` 摸表结构。
- `[21:41]` **state 选型**：这是同一次策划、同一会话多轮共享，属短期记忆 → 用 state。context 每次全新，store 面向长期。
- [▶ 24:06](https://www.bilibili.com/video/BV178w1z7EHQ?p=43&t=1446) **子 Agent 当工具**：主 Agent 通过 `search_flights` / `search_venues` / `suggest_playlist` 调子 Agent——从 runtime 取 state 拼提示词，`agent.invoke()` 后取 `result["messages"][-1].content`。

```python
class WeddingState(AgentState):
    origin: str
    destination: str
    guest_count: int
    general: str          # 婚礼风格

@tool
def update_state(origin: str, destination: str, guest_count: int,
                 general: str, runtime: ToolRuntime) -> Command:
    return Command(update={"origin": origin, "destination": destination,
                           "guest_count": guest_count, "general": general})
```

> **子 Agent 的三个提示词约束**
>
> - 必须明写"你不能追问任何后续问题"——它无法与用户交互，追问没人回答。
> - 必须给出"最佳"的判定标准（价格最低 / 时长最短 / 容量满足 / 评价最高），否则模型无从判断。
> - locale 参数传 `zh-CN`，传 `zh` 或 `CN` 都不对（这是 KB 工具的 bug，工具描述写的是国家码，实际要语言码）。

## 04 · RAG 全链路

前三章解决"模型能干活"，这一章解决"模型知道你的业务"。RAG 不是一个库，是一条流水线：加载 → 切分 → 向量化 → 入库 → 检索 → 增强 → 生成。每一步都有独立的坑。

#### 4.1 为什么需要 RAG，以及它的两大阶段

#### [43](https://www.bilibili.com/video/BV178w1z7EHQ?p=44) 基本原理

两个限制催生 RAG：知识不在训练数据里，以及全量塞进去又贵又超限。

- `[01:43]` **两个限制**：训练数据都是通用数据，企业私有知识（员工手册、保险条款细节）拿不到；训练数据有滞后性——模型截止日期通常落后现实好几个月。
- `[03:19]` **幻觉**：不知道却一本正经胡说。例子：拍毒蘑菇照片问模型能不能吃，答"放心大胆吃"。
- `[04:26]` **朴素方案**：提问时把相关条款随问题一起发过去，让它照着条款生成。本质是**对上下文做增强**。
- `[06:33]` **朴素方案两个坑**：单个产品条款就是几十 MB 的 PDF，远超上下文（DeepSeek 约 1M，小模型只允许几百 K）；即便不超限，一次塞几百万 token 也要几块钱。
- `[08:29]` **切分策略**：先按产品拆文档，再把每份切成 1000 token 以内的片段；只把相关片段随问题发过去，成本降到百万 token 几毛钱。
- `[11:29]` **三步得名**：**R**etrieval 检索片段 → **A**ugmented 片段与问题拼接增强 → **G**eneration 生成答案。

> **判断该不该上 RAG 的两条线**
> ① 知识是否超出训练数据（内容限制 + 时间限制）；② 全量塞入是否超上下文或爆成本。两条中任一条成立，就该上 RAG。

#### [44](https://www.bilibili.com/video/BV178w1z7EHQ?p=45) 向量检索技术

两步：文本转向量、算向量相似度。为什么推荐余弦而不是欧式——方向才承载语义。

- `[03:17]` **专用向量模型**：不是大模型那种逐词转向量，而是能把一句话甚至一整段话直接压成一个向量——因为要比的是"用户问题（一句）"与"知识片段（一段）"。
- `[04:52]` **三种算法**：欧式距离（两点直线距离）、余弦距离（1 − cos θ）、内积。
- `[06:13]` **为什么用余弦**：欧式看空间位置，余弦只看方向。V1 与"方向完全一致但长度更短"的 V3 语义几乎相同，欧式却判为"差老远"；多维空间里**方向才承载语义**。
- `[07:48]` **换算**：欧式转相似度用 `1 / (1 + 距离)`；余弦相似度本身就是 cos θ，用起来更顺。

#### [45](https://www.bilibili.com/video/BV178w1z7EHQ?p=46) RAG 完整流程

离线 4 步 + 在线 3 步。这一段是面试高频题，必须能背出来并解释每步作用。

> 图 4-1 RAG 的两阶段七步

> 离线 4 步 加载（统一成纯文本）→ 切分（避免超上下文）→ 向量化（片段转坐标）→ 入库（片段 + 向量）。**上线前跑一次**，不用重复。

> 在线 3 步 问题向量化 → 检索召回（top-k）→ 增强生成（拼上下文再调模型）。**每次提问都跑**。

> 为什么 要加载 PDF、网页、Excel 都是超文本，无法直接切分加工，必须先清洗成统一纯文本。这一步的质量直接决定后面全错还是全对。

#### 4.2 加载：从 PDF 到纯文本，损失了多少信息

#### [46](https://www.bilibili.com/video/BV178w1z7EHQ?p=47) 加载器基础 API

BaseLoader 只定义规范，load() 返回 list[Document]；Document 三个字段。

- `[00:32]` **离线四步对应的 API**：`BaseLoader` → `TextSplitter` → `EmbeddingModel` → `VectorStore`（统一接口，不同实现对接不同向量库）。
- `[01:57]` **在线阶段没有新 API**：问题向量化仍用 embedding，检索仍调 vector store，增强就是拼提示词。优化手段另算——问题侧有查询重写、假设文档、问题拆分；检索侧有稀疏/稠密、多路融合、重排。
- `[04:35]` **Document 结构**：`page_content`（纯文本正文）、`id`（可选，默认空）、`metadata`（dict，如 file_name、size，由 loader 自动填）。
- `[07:26]` **文档在哪**：不在 RAG 章节，在官网 `integrations` 页，含 loader / splitter / embedding / vector store 四类。

```python
class Document(BaseMedia):
    page_content: str      # 纯文本正文
    id: str | None         # 唯一标识，默认为空
    metadata: dict         # file_name / size 等描述信息

docs = loader.load()       # -> list[Document]
```

#### [47](https://www.bilibili.com/video/BV178w1z7EHQ?p=48) PyPDFLoader

最简单的 PDF 加载器，适合结构简单的文档；复杂排版会散架。

- `[02:11]` **两个构造参数**：`file_path`（相对或绝对）；`mode` 取 `single`（整份一个 Document）或 `page`（按页切，10 页出 10 个）。
- `[07:19]` **实测**：6 页研报在 page 模式返回 6 个 Document；metadata 含 producer、author、modDate、source、title、`total_pages=6`、`page`（从 0 开始）、`page_label`（从 1 开始）。
- `[11:27]` **局限**：PDF 是超文本（加粗、分栏、背景图、折线图、表格），转纯文本后分栏与层级丢失，表格被打乱成一锅粥，日期与金额对不上行。**只适合结构简单的 PDF**。

```python
from langchain_community.document_loaders import PyPDFLoader

loader = PyPDFLoader("./resource/贵州茅台研报.pdf", mode="page")
docs = loader.load()          # 6 页 -> 6 个 Document
```

> **两个小坑**
> `langchain-community` 已停止更新，导入即报 deprecation 警告，可忽略；`page` 从 0 开始、`page_label` 从 1 开始，取页时别混用。

#### [48](https://www.bilibili.com/video/BV178w1z7EHQ?p=49) MinerU：复杂 PDF 的正解

扫描件、双栏、公式、合并单元格表格——换用专门解析服务，输出 Markdown。

- `[01:18]` **四个工具对比**：Docling、Marker、MinerU、Unstructured。Marker 只处理 PDF 和图片；其余支持 PDF/Word/PPT/Excel/HTML/图片。Unstructured 部分高级功能闭源收费，**完全免费的是 MinerU 与 Docling**。
- `[02:09]` **为什么选 MinerU**：上海人工智能实验室开源、文档全中文、公式识别最强、表格（合并单元格、横竖排版）准、多栏与页眉页脚处理好、速度快。Docling 是 IBM 的，示例全英文。
- `[05:39]` **两种 API**：`extract`（精准，支持单文件与批量）与 `flash_extract`（轻量，限制大小与页数）。都免费，每日上限 5000 个文档；轻量免登录，精准需注册拿 token。
- [▶ 15:02](https://www.bilibili.com/video/BV178w1z7EHQ?p=49&t=902) **产物**：`result.markdown`（带标题层级与公式语法，人和模型都易读）；`result.save(dir)` 输出全套（content_list JSON、原始 PDF、JSON、Markdown、图片）。
- `[21:06]` **OCR**：扫描件用 `extract(path, ocr=True)`，`ocr` 是 bool 关键字参数。
- `[23:16]` **LangChain 版**：`MinerULoader(source=..., mode="flash"|"precision")`，token 自动读环境变量。缺点是 `source` 创建时就定死，一个 loader 只能解析一个文件——所以更推荐官方 SDK。

```python
from mineru import MinerU

client = MinerU(token=os.getenv("MINERU_TOKEN"))
result = client.extract("resource/sample.pdf", ocr=True)   # 精准 + OCR
md = result.markdown
result.save("output")
```

> **模式由函数名决定，不是参数**
> `flash_extract` 与 `extract` 是两个方法。轻量版会把页脚误并进表格单元格，精准版能修正；但本地文件走云服务，首次要上传 + 排队，明显更慢。

#### 4.3 切分：块太大检索不准，块太小答不全

#### [49](https://www.bilibili.com/video/BV178w1z7EHQ?p=50) 切分策略与基础 API

五种策略，两个指标：语义完整度决定答得好不好，向量精准度决定能不能检索到。

- `[00:35]` **核心权衡**：块小 → 向量语义精准但信息量少；块大 → 语义泛化（相似度算不准）但完整度高。
- `[06:12]` **两个指标分工**：语义完整度决定生成质量（例："等待期 180 天"+"意外无等待期"+"合同终止条款"必须在一起）；向量精准度决定能否命中。二者都重要。

| 策略     | 怎么做                           | 代价                     | 适用                 |
| -------- | -------------------------------- | ------------------------ | -------------------- |
| 语义切分 | 算相邻句子语义相似度，在骤降处切 | 最准，但成本最高         | 准确率优先、不计成本 |
| 固定长度 | 数够 N 个字符/token 就切         | 简单暴力，常把句子拦腰断 | 快速验证             |
| 递归切分 | 多级分隔符，超长才降级细分       | 实现简单，效果稳         | 实际最常用           |
| 滑动窗口 | 相邻块重叠 10%–20%               | 增加存储与召回冗余       | 与前两种组合         |
| 结构感知 | 按 Markdown 标题 / HTML 标签切   | 要求文档本身结构严格     | 结构化文档           |

\*\* **统一接口只有两个方法**：`split_text(str) -> list[str]` 与 `split_documents(docs) -> list[Document]`。给大字符串还小字符串列表，给大 Document 还小 Document 列表。

#### [50](https://www.bilibili.com/video/BV178w1z7EHQ?p=51) 固定长度与递归切分

CharacterTextSplitter 与 RecursiveCharacterTextSplitter 的参数、取值、实测差异。

- `[01:38]` **三个参数**：`separator`（传空串即逐字符切）、`chunk_size`（块上限）、`chunk_overlap`（块间重叠）——本质是"固定长度 + 滑动窗口"的融合。
- `[04:03]` **取值建议**：`chunk_size` ≤ 1000；`chunk_overlap` 取 10%–20%；先按经验值试（500/100 或 800/200），跑出效果再调。
- `[04:54]` **按 token 切**：用静态方法 `from_tiktoken_encoder(encoding_name="cl100k_base", ...)`；`cl100k_base` 是 OpenAI 开源的编码器，GPT 系列底层用它。
- [▶ 10:11](https://www.bilibili.com/video/BV178w1z7EHQ?p=51&t=611) **实测（固定长度）**：706 字符、size 200、overlap 0 → 4 块，首块 199 字符，句子被从中间劈开。加 overlap 40 只是缓解，不断根。
- `[12:24]` **实测（递归）**：`separators=["\n\n","\n","。","，"]`、size 200、overlap 40 → 6 块。逻辑是逐段累加不超 200 就合并，超了按行、再超按句，并保留 overlap。**不会出现句子被切半**。

```python
from langchain_text_splitters import CharacterTextSplitter, RecursiveCharacterTextSplitter

splitter = CharacterTextSplitter(separator="", chunk_size=200, chunk_overlap=40)
chunks = splitter.split_text(text)      # -> list[str]

token_splitter = CharacterTextSplitter.from_tiktoken_encoder(
    encoding_name="cl100k_base", chunk_size=200, chunk_overlap=40)

recursive = RecursiveCharacterTextSplitter(
    chunk_size=200, chunk_overlap=40,
    separators=["\n\n", "\n", "。", "，"])
```

#### [51](https://www.bilibili.com/video/BV178w1z7EHQ?p=52) Markdown 结构感知切分

按标题层级切，切片自带 h1/h2/h3 元数据——这让"按章节过滤检索"成为可能。

- `[00:58]` **三个切分器**：`MarkdownHeaderTextSplitter`、`RecursiveJsonSplitter`、`HTMLHeaderTextSplitter`。
- `[01:48]` **headers_to_split_on**：列表元素是元组，第一项是标题符号（`#` / `##` / `###`），第二项是别名（`h1` / `h2`）。别名不是随便起的——它会成为 metadata 的 key。
- `[02:21]` **切分优先级**：一级标题下有正文就产出；若直接是二级标题，就把一级 + 二级 + 正文并为一个片段；仍无则继续下探。
- `[04:11]` **strip_headers**：True 表示片段里去掉标题只留正文；False 则保留在 `page_content` 里。
- `[05:22]` **与普通切分器的关键差异**：它**没有继承 TextSplitter**。`split_text` 入参是 str、返回 `list[Document]`；普通切分器返回 `list[str]`。

```python
from langchain_text_splitters import MarkdownHeaderTextSplitter

splitter = MarkdownHeaderTextSplitter(
    headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")],
    strip_headers=True,
)
chunks = splitter.split_text(doc)      # str -> list[Document]
for c in chunks:
    print(c.model_dump_json())
```

> **别把它返回的当字符串列表**
> 返回的是 `list[Document]`，可 `model_dump_json()` 打印。而且这套切法**依赖原文结构完整**，结构乱的文档不适合。

#### 4.4 向量化：选模型就是选"语义坐标系"

#### [52](https://www.bilibili.com/video/BV178w1z7EHQ?p=53) 常见向量模型与基础 API

小模型 0.6B 拿 60 多分、大模型 8B 拿 70 分——差距远小于成本差距。

- `[01:22]` **小模型**：`Qwen3-Embedding-0.6B`、`bge-m3`（0.56B），维度多在 1024 左右，很少有超过 1024 的。
- `[02:30]` **小模型够用**：MTEB 上 Qwen3-Embedding-0.6B 得 64.34 分，普遍在 60 多分。
- `[03:17]` **大模型**：8B 级、几千维，70 分左右（2025 年排名，会变）。**70 vs 60 多，差距不大，但成本差一个数量级**。
- `[04:25]` **选型**：要同时出稠密 + 稀疏 → `bge-m3`；否则通义千问系列（性能好、成本低）。
- `[07:20]` **统一接口 Embeddings**：`embed_query(str) -> list[float]` 处理单条查询（在线阶段）；`embed_documents(list[str]) -> list[list[float]]` 批量处理片段（离线阶段）。

#### [53–54](https://www.bilibili.com/video/BV178w1z7EHQ?p=54) Ollama 与百炼两种接法

本地免费 vs 云端省事，写法一模一样，只差一个 API Key。

- `[53 · 03:19]` **Ollama**：`OllamaEmbeddings(model="qwen3-embedding:0.6b", dimensions=1024)`。`model` 必须显式指定（Ollama 是平台，可挂多个模型），`dimensions` 要与模型支持的最大维度对齐。
- `[53 · 07:05]` **自测语义**："我爱上班" vs 三条，余弦相似度 0.4 / 0.87 / 0.42，"我爱工作"最高，符合预期。
- `[54 · 05:14]` **百炼**：`DashScopeEmbeddings(model="text-embedding-v4")`，只传 model 即可，`dimensions` 默认 1024。
- `[54 · 04:43]` **唯一差异**：云服务必须先 `load_dotenv()` 且 `DASHSCOPE_API_KEY` 配好，否则创建对象就失败。

```python
from langchain_ollama import OllamaEmbeddings
embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b", dimensions=1024)

vector  = embeddings.embed_query("我爱上班")                       # len == 1024
vectors = embeddings.embed_documents(["我要躺平", "我爱工作", "拒绝加班"])  # 3 x 1024

# 云端版：写法完全一致
# from langchain_community.embeddings import DashScopeEmbeddings
# embeddings = DashScopeEmbeddings(model="text-embedding-v4")
```

#### 4.5 向量库：VectorStore 是"向量模型 + 数据库"的合体

#### [55–56](https://www.bilibili.com/video/BV178w1z7EHQ?p=56) VectorStore 概念与增删查

三个 API 走天下：add_documents / delete / similarity_search。换库只换实现类。

- `[55 · 01:04]` **痛点**：存之前要转向量、查之前又要转向量。`VectorStore` 把向量模型和向量库合并封装，内部自带 embedding。
- `[56 · 01:21]` **add_documents 收 Document 不收向量**：传切片列表，它自动转向量再入库，返回 `list[str]` 类型的 ID。
- `[56 · 02:43]` **delete 按 ID 批量删**：参数是 ID 列表。
- `[56 · 03:13]` **similarity_search**：`query` 传原始问题字符串、`k` 是返回条数（**默认 4**）。返回 Document 列表而非单个——单片完整度不够，多给几段更完整。
- `[56 · 15:58]` **要分数换函数**：`similarity_search_with_score` 返回 `(Document, float)`；实测 doc_3 得 0.72、doc_4 得 0.6。

```python
from langchain_core.vectorstores import InMemoryVectorStore

for i, d in enumerate(documents, start=1):
    d.id = f"doc_{i}"

store = InMemoryVectorStore(embedding=embeddings)   # 必须指定 embedding
ids = store.add_documents(documents)
store.delete(["doc_1", "doc_2"])
docs = store.similarity_search("论语中教育的目的是什么", k=2)
docs = store.similarity_search_with_score("...", k=2)   # [(Document, score)]
```

> **InMemoryVectorStore 的定位**
> 它不是"能上生产的小库"，而是**用来学接口的教具**：内部用一个字典模拟向量库，所以能在 notebook 变量面板里直接看到 21 条文档。接口一致，所以学完这套换 Chroma / Milvus 零成本。

#### 4.6 RAG Agent：检索是"固定步骤"还是"一个工具"

#### [57](https://www.bilibili.com/video/BV178w1z7EHQ?p=58) 三种架构设计

2-Step / Agentic / Hybrid，取舍是一个三角：可控性、拓展性、延迟。

- `[03:21]` **RAG 本质是调模型前加两步**：VectorStore 做检索 → 片段与问题拼成提示词 → 再调模型。比普通 Agent 只多这两步。
- `[04:40]` **2-Step（固定流程）**：每次调模型前强制"检索 → 增强"。最简单、最可控、最快；缺点是不管问什么都检索——用户只发"你好"也去查库。适合文档问答机器人。
- `[06:10]` **Agentic（动态判断）**：把"要不要检索"交给模型。简单问题直接答，复杂才检索。拓展性强、可绑更多工具，但可控性弱。
- `[07:28]` **Hybrid**：两者结合 + **答案验证**环节。可控性与拓展性中等、延迟更高、实现最复杂，必须用 LangGraph，适合对质量要求极高的领域。

| 架构    | 检索时机            | 可控性 | 拓展性 | 延迟 | 典型场景               |
| ------- | ------------------- | ------ | ------ | ---- | ---------------------- |
| 2-Step  | 每次必检索          | 最高   | 弱     | 最低 | 文档问答机器人         |
| Agentic | 模型决定            | 弱     | 最强   | 中   | 多工具智能助手         |
| Hybrid  | 模型决定 + 结果验证 | 中     | 中     | 最高 | 医疗、法律等高质量场景 |

#### [58](https://www.bilibili.com/video/BV178w1z7EHQ?p=59) 2-Step 架构

用 dynamic_prompt 装饰器把"检索 + 拼接"挂到 before_model 上——函数返回值直接成为系统提示词。

- `[04:21]` **dynamic_prompt**：加在普通函数上即成为中间件，执行时机正是 before_model，**函数返回值会作为新的系统提示词**。
- `[05:40]` **签名硬要求**：参数必须是 `ModelRequest`。`request.state["messages"][-1].text` 取用户刚发的那句话。
- `[12:48]` **检索与拼接**：`similarity_search(user_input, k=2)`；Document 模型不认，要 `"\n\n".join(d.page_content for d in docs)`。
- `[15:00]` **提示词模板**：'你是教资考试专家，根据下文回答，不能编造，答案简短、直接引用原文' + context。这是 RAG 系统提示词的通用写法。
- `[19:41]` **实测缺陷**：问论语能答对；但发"你好"，日志显示仍执行了检索、拼了上下文——这就是 2-Step 固化的代价。

```python
from langchain.agents.middleware import dynamic_prompt, ModelRequest

@dynamic_prompt
def rag_prompt(request: ModelRequest) -> str:
    user_input = request.state["messages"][-1].text
    docs = store.similarity_search(user_input, k=2)
    context = "\n\n".join(d.page_content for d in docs)
    return f"你是教资考试专家，要根据下文回答，不能编造。\n上下文：{context}"

agent = create_agent(model=model, tools=[...], middleware=[rag_prompt])
```

#### [59](https://www.bilibili.com/video/BV178w1z7EHQ?p=60) Agentic RAG

把检索封成一个 tool，剩下的交给模型。实现反而更简单，而且自带查询重写。

- `[02:41]` **核心思路**：丢掉中间件，只保留"向量化 + 检索"两步，封成 **tool**。模型像用普通工具一样判断要不要调、调完还能反思调整、多轮检索。
- `[06:46]` **query 由模型重写**：工具参数只有一个 `query`，但传进来的不是用户原话——模型会去掉口语化部分，只传精准关键词（"论语 教育 目的"）。这叫 **query rewrite**，是 Agentic 模式自带的优势。
- `[07:54]` **工具内部只做两步**：`similarity_search(query)`（默认 k=4）→ 拼成字符串**直接 return**。不拼提示词，因为返回值会直接给模型。
- `[09:26]` **提示词设计**："回答与教资相关的问题时**必须**调用工具"——只在相关时强制，其它留给模型判断。
- `[10:15]` **实测**：教资问题出现 `tool_call: retrieve_docs`，参数是重写后的 query；发"你好"**没有任何 tool_call**，秒回问候。

```python
@tool
def retrieve_docs(query: str) -> str:
    """检索知识库，获取与用户提问相关的知识片段"""
    docs = store.similarity_search(query)             # 默认 k=4
    return "\n\n".join(d.page_content for d in docs)

agent = create_agent(
    model=model,
    tools=[retrieve_docs],
    system_prompt="你是教资考试专家，回答教资相关问题时必须调用工具，"
                  "根据文档回答，不能编造，答案简短、直接引用原文",
)
```

#### 4.7 Milvus：从教学玩具换到生产级

#### [60](https://www.bilibili.com/video/BV178w1z7EHQ?p=61) 认识 Milvus 与部署

三种部署形态，课程用 Docker Compose 起单机版；四个容器、两个端口。

- `[02:24]` **名字与特性**：Milvus 是鹰科猛禽。飞得快 → 检索毫秒级；视力锐 → 精度高；适应强 → 场景广。由 **Zilliz** 开源，免费。
- `[03:45]` **三种形态**：`Lite`（pip 装的 Python 库，开发测试）→ `Standalone`（docker compose 单机，中小企业）→ `Distributed`（Kubernetes 集群，数十亿向量）。
- [▶ 07:34](https://www.bilibili.com/video/BV178w1z7EHQ?p=61&t=454) **四个容器**：MinIO（对象存储）、etcd（元数据与集群管理）、Milvus（主体）、Attu（图形界面）。全部 healthy 即成功。
- `[09:03]` **两个端口**：Milvus **19530**（代码连这个）、Attu **3000**（界面）。
- `[09:53]` **Attu 首次要建管理员**：密码 8–128 位，且至少含大写/小写/数字/符号中的**任意三种**。

```python
cd deploy
docker compose up -d
docker compose ps      # milvus / etcd / minio / attu 全部 healthy
```

#### [61](https://www.bilibili.com/video/BV178w1z7EHQ?p=62) 基本概念：用 MySQL 对照着记

table↔Collection、column↔Field、row↔Entity。建库顺序也和 MySQL 一样：先结构、再索引、才写数据。

| MySQL  | Milvus           | 说明                                                                              |
| ------ | ---------------- | --------------------------------------------------------------------------------- |
| table  | Collection       | 一组结构相同的数据；不同业务用不同 collection 隔离                                |
| column | Field            | 描述某个属性；有 field_name / data_type / is_primary / auto_id / max_length / dim |
| row    | Entity           | 一条数据                                                                          |
| schema | CollectionSchema | 字段与类型的约束                                                                  |
| index  | IndexParams      | 标量用 BITMAP / INVERTED，向量用 IVF / HNSW / AUTOINDEX                           |

**数据类型**：`VARCHAR`（长度由 max_length 指定，不是 `varchar(255)` 那种写法）、`INT32` / `INT64`、`ARRAY`、`FLOAT_VECTOR`（稠密）、`SPARSE_FLOAT_VECTOR`（稀疏）。

#### [62](https://www.bilibili.com/video/BV178w1z7EHQ?p=63) 稀疏向量与稠密向量

这是理解"混合检索为什么必要"的唯一入口。稠密懂语义但会漏专有名词，稀疏精确但不懂近义。

- `[00:34]` **稠密**：大多数维度非零，每个维度表达语义，擅长语义检索（1024 维里只有少数位置为 0）。
- `[03:10]` **语义能力**：文档写"笔记本开不了机怎么排查"，用户问"电脑无法启动怎么办"，字面不同也能召回；有错别字也可能命中。
- `[05:05]` **短板**：文档 A 讲甲状腺乳头状癌、B 讲甲状腺髓样癌，语义上都属甲状腺癌，问"髓样癌能否赔付"时可能把错的排更前。**医疗术语、地名人名、产品型号必须精确匹配**。
- `[06:43]` **稀疏**：大多数维度为 0，非零位置表示关键词权重。构造依赖**词表**（几万到几十万词，示例长度 100001）。
- `[09:10]` **构造**：分词 → 查词表索引（"被保人"→3、"等待期"→4）→ 算权重（1.2、2、0.6）填到对应位 → 其余补 0。
- `[13:52]` **打分**：问题侧同样取权重，同位置相乘再求和：1×2 + 0.8×0.6 = 2.48。文档没有的词权重为 0，**只能字面完全一致才得分**。
- `[16:46]` **权重算法两类**：统计式（TF-IDF、BM25，不用神经网络，快且便宜，最常用）与学习式（神经网络，慢、要 GPU，还可能违背关键词匹配的初衷）。课程用 **BM25**。

> 图 4-2 两种向量的"值"含义完全不同

#### [63–65](https://www.bilibili.com/video/BV178w1z7EHQ?p=64) 建库、写入与增删改

用 pymilvus 走一遍：准备工作 → 建 Collection（字段 + 函数 + 索引）→ Entity 增删改。

- `[63 · 01:08]` **用官方 SDK 而非 LangChain**：直接 `pymilvus`，这样企业里用不用 LangChain 都能操作 Milvus。
- `[64 · 03:38]` **字段取舍**：id（INT 自增）、dense（FLOAT_VECTOR）、sparse（SPARSE_FLOAT_VECTOR）、h2（VARCHAR 128，用于按标题过滤）、content（VARCHAR 2048）。要不要存某字段，取决于业务是否需要按它过滤。
- `[64 · 11:22]` **Function 自动转向量**：Milvus 支持 **BM25**（输入 content，输出字段固定叫 `sparse_vector`）与 **text embedding**（provider 只支持云厂商，选 DashScope + `text-embedding-v3`）。
- `[64 · 15:08]` **Key 配置**：deploy 目录下 `user.em` 里配 `DASHSCOPE_API_KEY`，BM25 / embedding / rerank 共用；改完**必须重启 Milvus**。
- `[65 · 03:20]` **向量交给 function**：建 collection 时加了函数，入库就不用传 dense / sparse，Milvus 按 content 自动生成。用本地模型才需要自己算。
- `[65 · 10:22]` **upsert 是"先删后插"**：按 id 判断，存在就更新、不存在就新增。理解这点才能解释它为什么兼有更新与新增两种行为。

```python
from pymilvus import MilvusClient, DataType

client = MilvusClient(uri="http://192.168.150.101:19530")  # 本机则 localhost:19530

schema = client.create_schema(auto_id=False)
schema.add_field(field_name="id", datatype=DataType.INT64, is_primary=True)
schema.add_field(field_name="dense", datatype=DataType.FLOAT_VECTOR, dim=1024)
schema.add_field(field_name="sparse", datatype=DataType.SPARSE_FLOAT_VECTOR)
schema.add_field(field_name="h2", datatype=DataType.VARCHAR, max_length=128)
schema.add_field(field_name="content", datatype=DataType.VARCHAR, max_length=2048,
                 enable_analyzer=True, analyzer_params={"type": "chinese"})

index_params = client.prepare_index_params()
index_params.add_index(field_name="dense", index_type="AUTOINDEX", metric_type="COSINE")
index_params.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")

client.create_collection(collection_name="my_collection",
                         schema=schema, index_params=index_params)

data = [{"id": i, "h2": doc.metadata.get("h2"), "content": doc.page_content}
        for i, doc in enumerate(docs, start=1)]
client.insert(collection_name="my_collection", data=data)   # insert_count=21
```

> **真正的难点不是 API**
> 是"按业务想清楚 collection 结构"：id 与 dense/sparse 必有，其余字段取决于你要不要按它过滤。这一步想错，后面检索再优化也白搭。

#### 4.8 检索优化：从单路召回到"召回 + 重排"

#### [66](https://www.bilibili.com/video/BV178w1z7EHQ?p=67) 稠密与稀疏检索

同一个 search 方法，只换 anns_field，就从语义检索切成关键词检索。

- `[02:07]` **索引与代价**：`FLAT` 暴力比对（召回 100%，最慢）；`IVF_FLAT` 聚类后先比中心点（Milvus 默认）；还有 `IVF_SQ8`、`IVF_PQ`、`HNSW`。**索引换来的是内存占用与召回率下降**。
- `[06:17]` **必填四参数**：`collection_name`、`data`、`anns_field`、`limit`。`data` 是列表，支持一次传多个条件批量检索。
- `[08:13]` **anns_field 决定类型**：`"dense"` 走相似度，`"sparse"` 走 BM25，代码完全一样。
- `[09:48]` **可选参数**：`param`（metric_type、offset 分页）、`filter`（标量过滤，如 `price <= 10`）、`output_fields`（相当于 select，默认只返回 id）、`order_by`、`ids`。
- `[15:38]` **效果对照**：稠密问"教育的负面作用"能命中讲"负向/消极功能"的段落，但问"给教师的建议是谁写的"搜不到；稀疏正好相反。

```python
def dense_search(query):
    res = client.search(
        collection_name=COLLECTION,
        data=[query],
        anns_field="dense",          # 换 "sparse" 即为稀疏检索
        limit=3,
        output_fields=["h2", "content"],
    )
    for hits in res:                 # 外层对应每个查询条件
        for hit in hits:
            print(hit)
```

两种检索各有盲区，于是有了"多路召回 + 融合"。课程给了三种融合方式，差别在**用什么信息决定排序**：分数、名次、还是让模型重读一遍。

| 方式           | 依据                  | 公式 / 做法                     | 优点                         | 缺点                                       |
| -------------- | --------------------- | ------------------------------- | ---------------------------- | ------------------------------------------ |
| WeightedRanker | 归一化后的分数        | score = Σ wᵢ·sᵢ                 | 可给某一路加权               | 必须先归一化；权重和为 1；路数一多不好分摊 |
| RRFRanker      | 名次                  | score = Σ 1/(k+rank)，k 默认 60 | 与分数量级解耦，支持任意路数 | 不能加权，各路地位相同                     |
| Cross-Encoder  | 模型重读「问题+文档」 | 初筛 top 5/10 → reranker 精排   | 精度最高                     | 慢，只能处理少量候选                       |

#### [67](https://www.bilibili.com/video/BV178w1z7EHQ?p=68) 加权融合

两路召回后加权求和。最大的坑是分数量级不一致，不归一化权重就失去意义。

- `[04:31]` **公式**：`0.5×0.6 + 0.8×0.4 = 0.62`。各路权重之和建议为 1。
- `[07:02]` **量级陷阱**：BM25 常在 0–10 甚至更高，余弦只在 −1–1，直接加权会让 BM25 起决定作用。要先归一化到 0–1（min-max / z-score / softmax）；Milvus 内部已代做。
- `[13:44]` **建请求不写 collection_name 与 output_fields**：`AnnSearchRequest` 只给 data / anns_field / param / limit，其余留到 `hybrid_search`。

```python
from pymilvus import AnnSearchRequest, WeightedRanker

def hybrid_search(query, ranker):
    dense_req  = AnnSearchRequest(data=[query], anns_field="dense",  param={}, limit=3)
    sparse_req = AnnSearchRequest(data=[query], anns_field="sparse", param={}, limit=3)
    return client.hybrid_search(
        collection_name=COLLECTION,
        reqs=[dense_req, sparse_req],
        ranker=ranker,
        limit=3,
        output_fields=["h2", "content"],
    )

res = hybrid_search("教育的负面作用是什么", WeightedRanker(0.5, 0.5))
```

> **两个必错点**
> ① `param` 是必传项，没参数也要给空字典 `{}`。② 不能直接调 `search`——请求会立刻发出去；混合检索只负责"构建请求"，发请求的是 `hybrid_search`。

#### [68](https://www.bilibili.com/video/BV178w1z7EHQ?p=69) RRF 融合

只看名次不看分数，专治加权融合的三个毛病。代价是不能给某一路加权。

- `[01:55]` **公式**：`score = Σ 1/(k + rank)`。文档 A 在稠密排第 0、稀疏排第 6 → `1/60 + 1/66`；B 排第 4、第 3 → `1/64 + 1/63`。
- `[03:12]` **优点**：与分数量级完全解耦，2 路到 10 路都支持；**缺点**：无法加权。
- `[05:08]` **实测**：与加权融合结果几乎一致——语义题第 2、关键词题第 1。选哪个看评估结果，没有先验优劣。

```python
from pymilvus import RRFRanker
res = hybrid_search(query, RRFRanker())        # k 默认 60
res = hybrid_search(query, RRFRanker(k=60))    # 显式指定
```

#### [69](https://www.bilibili.com/video/BV178w1z7EHQ?p=70) Reranker 重排

Bi-Encoder 快但粗，Cross-Encoder 准但慢——所以两阶段：先初筛，再精排。

- `[00:46]` **两种编码**：**Cross-Encoder** 把「问题 + 文档」拼起来一起送进模型打分，能精确判断相关性；**Bi-Encoder** 是问题与文档各自独立转向量再比相似度——离线转文档、在线转问题，快但精度差。**稠密检索本质就是 Bi-Encoder**。
- `[02:59]` **两阶段**：混合检索初筛每路 top 5/10，合计十几二十篇，再交给 cross encoder 精排——既保证精度又不让它处理全库。
- `[04:07]` **选型**：千问系列（`qwen3-reranker`、`gte-rerank-v2`）与 BGE 系列；千问上下文 30 多 K，BGE 约 8K。演示用百炼 `gte-rerank-v2`，免部署。
- `[09:30]` **ranker 形态不同**：Weighted / RRF 可一次建多次用；cross encoder 的 ranker 是 `Function` 且**绑定唯一 query**，每次提问都要新建。
- `[12:47]` **实测**：加精排后"负向功能"从第 2 升到第 1——排序质量优于加权与 RRF。

```python
from pymilvus import Function, FunctionType

def create_cross_encoder_ranker(query):
    return Function(
        name="cross_encoder_ranker",
        input_field_names=["content"],
        function_type=FunctionType.RERANK,
        params={
            "reranker": "model",
            "provider": "dashscope",
            "model_name": "gte-rerank-v2",    # 必须是 Milvus 支持的模型名
            "queries": query,                 # 绑定当前问题
            "max_batch_size": 10,
        },
    )

res = hybrid_search(query, create_cross_encoder_ranker(query))
```

## 05 · LangGraph

最后一章回答一个问题：Agent 越自主就越不可控，怎么在保留智能的同时把稳定性拿回来？答案是**把流程画成图**，该稳定的节点用代码写，该聪明的节点交给模型。（集 70 只是本篇导览，无新知识）

#### 5.1 从"链"到"图"

#### [71](https://www.bilibili.com/video/BV178w1z7EHQ?p=72) AI 应用发展历程

四个阶段，一条主线：流程的决定权从代码慢慢交给模型，稳定性随之下降。

- `[01:19]` **阶段一：简单 LLM 应用**。单次调用做输入输出。例：商品评论批量判断好评差评；2023 年的"哄哄模拟器"（模型扮演女友、随机生成生气理由，初始开心值 20，加到 100 赢）。
- `[02:40]` **边界**：只能对话与生成，不能调工具、不能访问外部数据、不能做多步骤任务。优点是简单可控。
- `[03:11]` **阶段二：链式（chain）**。在调用中嵌入检索、工具调用，形成固定工作流。流程写死，跑一百次都一样。**LangChain 之名就来自 chain**，还配了管道式的 LCEL。
- `[04:37]` **链式的缺陷**：流程固定不可变，缺乏自主性，距真正的智能体很远。
- `[04:57]` **阶段三：带分支的简单智能体**。决策权交给模型，模型自己判断走第二步还是第三步。
- `[06:18]` **阶段四：完全自主智能体**。整任务丢进去，自行规划、执行、校验。Codex / Claude Code 已接近，但中间仍需人为介入。
- `[07:14]` **核心矛盾**：模型对流程控制力越强，智能性越高，**稳定性越差**。纯代码零智能但最可靠；完全自主最聪明但最不可控。LangGraph 要做的就是在保持智能的同时拿回稳定性。

#### [72](https://www.bilibili.com/video/BV178w1z7EHQ?p=73) LangGraph 的作用

允许自定义工作流里每一个节点：要稳定的用代码，要聪明的给模型，两者交织。

- `[01:25]` **核心本领**：自定义每个节点。需要稳定的节点用传统编程实现，需要智能的交模型——两种节点交织，稳定性与智能性同时拿到。
- `[02:16]` **形态变了**：不再是链，而是像真实业务那样有分支、有循环的**图**。LangChain 是基于链的 agent，LangGraph 是基于图的 agent。
- `[03:55]` **checkpointer 带来的三件事**：每个节点生成快照 → 任意点中断后可恢复（故障恢复）→ 任意点可中断等人工确认（人机交互）→ 快照持久化（短期与长期记忆）。
- `[05:00]` **比喻**：模型是能力卓越却跳脱的野马，LangGraph 是缰绳（harness）。官方说法：**agent = model + harness**。
- `[06:33]` **怎么区分**：LangChain 提供统一 API（模型调用、embedding、vector store、加载切分），但 `create_agent` 一行创建的 agent 内部是黑盒；要精细控制每个节点每条边就用 LangGraph。

> **一句话记住定位**
> LangGraph 不是"调模型的框架"，它的工作流本质是**数据加工流水线**。很多人第一次看会困惑"怎么没有模型"，因为模型只是流水线上的一个工位。

#### 5.2 三个概念：state 是流水线上的物料

#### [73–74](https://www.bilibili.com/video/BV178w1z7EHQ?p=74) 核心概念与 Node

state 定义结构、node 干活、edge 连线。最小图就是 START → node → END。

- `[73 · 03:46]` **图的输入输出都是 state**：原始 state 进、加工后的 state 出。记住这句，后面所有节点定义都不会写错。
- `[74 · 01:27]` **节点函数签名是硬约束**：必须且只能有一个 state 类型参数；内部可调模型、调工具、查数据库，也可以什么都不做。
- `[74 · 02:01]` **节点与模型无关**：整个工作流可以完全不涉及模型，只做计算或查询。LangGraph 不是"只能调 agent"的框架。
- `[74 · 08:01]` **state 必须继承 TypedDict**：LangGraph 的硬性规定。TypedDict 是"带类型的字典"，成员变量约束字段，用时又能直接当字典。
- `[74 · 15:49]` **StateGraph 返回 builder 不是图**：必须 `add_node` / `add_edge` 再 `compile()`。
- `[74 · 22:22]` **调用**：`graph.invoke({"name": "杰克"})`，传字典即可（state 本质就是字典），没值的字段不用传；返回同样是 state。

```python
from typing import TypedDict
from langgraph.graph import StateGraph, START, END

class SimpleState(TypedDict):
    name: str
    greeting: str

def greet_node(state: SimpleState) -> dict:
    return {"greeting": f"Hello {state['name']}"}

def upper_case_node(state: SimpleState) -> dict:
    return {"greeting": state["greeting"].upper()}

builder = StateGraph(SimpleState)
builder.add_node("greet", greet_node)
builder.add_node("upper_case", upper_case_node)
builder.add_edge(START, "greet")
builder.add_edge("greet", "upper_case")
builder.add_edge("upper_case", END)

graph = builder.compile()
graph.invoke({"name": "杰克"})
```

> 图 5-1 最小图：三个节点、两条边、一份共享 state

#### [75](https://www.bilibili.com/video/BV178w1z7EHQ?p=76) State 的默认语义与自定义 Reducer

默认是"覆盖"，所以列表收集会丢数据。要累加就得用 Annotated 指定 reducer。

- `[02:26]` **默认语义 = 覆盖**：节点 return 的字典不是新建 state，而是用新值覆盖共享 state 的对应字段。
- [▶ 02:41](https://www.bilibili.com/video/BV178w1z7EHQ?p=76&t=161) **失效场景**：用列表收集每个节点的产出，node1 返回 A、node2 返回 B——默认行为下 B 覆盖 A，只剩最后一个。
- `[03:49]` **reducer 机制**：每个字段都配一个 reducer，接收旧值与新值，处理结果写回。不写也有默认 reducer——**默认 reducer 把新值原样返回，等于丢弃旧值**。
- `[06:16]` **自定义写法**：`Annotated[list[str], operator.add]`，第一个参数是真实类型，第二个是 reducer。
- `[07:21]` **为什么 add 就是拼接**：`[1,2] + [3]` 得 `[1,2,3]`，所以"旧值 + 新值"天然实现累加。

```python
import operator
from typing import Annotated, TypedDict

class CustomReducerState(TypedDict):
    count: int                                   # 默认 reducer，覆盖
    nodes: Annotated[list[str], operator.add]    # 自定义 reducer，拼接

def node1(state: CustomReducerState) -> dict:
    return {"count": state["count"] + 1, "nodes": ["node1"]}

def node2(state: CustomReducerState) -> dict:
    return {"count": state["count"] + 1, "nodes": ["node2"]}

graph.invoke({"count": 0, "nodes": []})
```

> **字典要合并时 add 不成立**
> 只要节点 return 新值，就一定交给该字段的 reducer 处理，reducer 的返回值才写回 state。列表拼接能用 `operator.add` 省事，但字典合并必须自己写 reducer。

#### 5.3 三种边：普通、条件、Command

#### [76](https://www.bilibili.com/video/BV178w1z7EHQ?p=77) 普通边与并行

一个节点同时连多个节点就是并行。两条铁律：共享 state 副本、同字段必须自定义 reducer。

- `[02:09]` **串行 vs 并行**：串行依次连接；并行是 A 同时连 B、C、D，A 执行完后三者同时跑。用的都是普通边，只是连接方式不同。
- `[04:59]` **两条铁律**：① 并行节点拿到**完全相同的 state 副本**分别处理再汇总；② 若多个并行节点改同一字段，**必须自定义 reducer**——默认覆盖在同时执行时谁覆盖谁都不合理，直接报错。
- `[14:34]` **汇总顺序**：D 会等所有并行节点完成，但合并顺序与执行先后无关，**跟节点名称的字典序有关**。把 C 改名 AC 后结果变成 A、AC、B。
- `[17:24]` **删掉 reducer 的报错**：提示该字段每 step 只能接收一个值，但 D 那一步同时收到 B、C 两个更新。

```python
class ParallelState(TypedDict):
    nose: Annotated[list[str], add]   # 不加 reducer 会因多值报错

builder.add_edge(START, "A")
builder.add_edge("A", "B"); builder.add_edge("A", "C")
builder.add_edge("B", "D"); builder.add_edge("C", "D")
builder.add_edge("D", END)
```

#### [77](https://www.bilibili.com/video/BV178w1z7EHQ?p=78) 条件边

起点固定、终点由路由函数决定。返回值必须标 Literal，否则图建不出分支。

- `[01:33]` **三个参数**：起点节点、route 路由函数、mapping/path_map（可选，返回值与节点名不一致时才用）。
- `[02:07]` **路由函数签名**：参数是 state，返回值必须标注字面量类型 `Literal["success","fail"]`，可以把 END 也列进去。
- `[09:36]` **不加 Literal 的后果**：图能编译，但 score 直接连到 END，两条分支边消失——LangGraph 在执行前不知道会返回哪些字符串，无法建边。
- `[11:19]` **验证**：98 → success → "恭喜考试通过"；58 → fail → "考试没通过"。

```python
def route(state: ScoreState) -> Literal["success", "fail"]:
    return "success" if state["score"] > 60 else "fail"

builder.add_conditional_edges("score", route)   # 第三个参数可省
```

> **最容易忘的一句**
> 路由函数**一定要加返回值类型声明**，否则条件边不生效、图结构错误。建议直接返回目标节点名，这样不用再写 path_map。

#### [78](https://www.bilibili.com/video/BV178w1z7EHQ?p=79) 用 Command 做路由

把"更新 state"和"决定下一站"塞进同一个返回值，省掉路由函数与条件边。

- `[03:59]` **矛盾点**：节点本职是更新 state（return 字典），路由要求返回节点名字符串，两者无法共存于一个返回值。
- `[06:24]` **Command 解决**：`Command(update={...}, goto="...")`，一个装两件事。
- `[09:09]` **泛型声明**：返回值写 `Command[Literal["success","fail"]]`，LangGraph 才知道后面连哪两个节点。
- `[09:24]` **效果**：删掉条件边后只剩三条普通边，画出的图与条件边版本**完全一致**。

```python
from langgraph.types import Command

def score_node(state: ScoreState) -> Command[Literal["success", "fail"]]:
    score = int(input("请输入分数："))
    goto = "fail"
    if score >= 60:
        goto = "success"
    return Command(update={"score": score}, goto=goto)
```

两种都可行：节点业务逻辑本来就多时不要塞路由，会太乱；想少写代码就这么做。

#### 5.4 把 Agent 画成图

#### [79–80](https://www.bilibili.com/video/BV178w1z7EHQ?p=80) 带模型调用与消息历史

从"打印型节点"换成"模型调用节点"，再把 state 收敛到官方的 MessagesState。

- `[79 · 04:33]` **多一步初始化**：原有三步之前要先创建模型，变成"初始化模型 → 定义 state → 定义节点 → 连边成图"。
- `[79 · 06:23]` **调用方式**：`model.invoke(msg)` 可直接传字符串，返回 AIMessage，取 `response.text`。
- `[80 · 03:55]` **为什么用列表**：多轮消息条数不确定，无法用固定字段；列表只追加不覆盖，天然按对话顺序排列——**所以必须加 reducer**。
- `[80 · 08:37]` **还不够"记忆"**：只是把历史存在列表里，要持久化必须加 checkpointer。
- `[80 · 11:23]` **升级为消息对象**：纯字符串看不出谁是用户，改用 `list[BaseMessage]`，写回时直接 return 整个 AIMessage 对象。
- `[80 · 16:35]` **MessagesState**：官方内置，内含 `messages: Annotated[list[AnyMessage], add_messages]`，可直接替代自定义 state。

```python
from langgraph.graph import MessagesState

def llm_node(state: MessagesState):
    response = model.invoke(state["messages"])
    return {"messages": [response]}

graph.invoke({"messages": [HumanMessage(content="你好你是谁")]})
```

#### [81](https://www.bilibili.com/video/BV178w1z7EHQ?p=82) 会话记忆

注入点只有一处：compile(checkpointer=...)。节点与边的代码一行都不用改。

- `[02:13]` **InMemorySaver 来自 langgraph 包**，与 LangChain 里用的是同一个；也有数据库实现。
- `[03:50]` **调用必须带 config**：`graph.invoke({...}, config={"configurable":{"thread_id":"T1"}})`，参数形式和 `agent.invoke` 一样——因为 agent 底层就是 graph。
- `[05:39]` **记忆由 reducer 完成拼接**：第二轮只传新的 HumanMessage，reducer 追加到上一轮末尾。测试：先问"12 个苹果分 3 人"（答 4 个），再问"如果是 4 个人"（答 3 个）。
- `[09:03]` **分工**：`MessagesState`（state + reducer）负责拼接，`checkpointer` 负责快照保存与按 thread_id 召回。

```python
from langgraph.checkpoint.memory import InMemorySaver

graph = builder.compile(checkpointer=InMemorySaver())
config = {"configurable": {"thread_id": "T1"}}
graph.invoke({"messages": [HumanMessage(content="12个苹果分给3个人")]}, config=config)
```

#### [82](https://www.bilibili.com/video/BV178w1z7EHQ?p=83) 工具调用：ReAct 的三个零件

bind_tools + ToolNode + tools_condition，三个零件里只有模型节点要自己写。

- `[00:48]` **ReAct 结构**：模型节点 = reasoning，工具节点 = action，结果回传再判断，可反复循环。
- `[06:06]` **模型节点要改两件事**：把工具信息与问题一起发；把返回的 AIMessage（含 `tool_calls`）更新回 state。
- `[07:12]` **工具节点职责**：取 AIMessage → 解析 `tool_calls` → 执行本地工具 → 结果包成 ToolMessage 写回。
- `[10:30]` **条件边判据**：有 `tool_calls` 走工具节点，没有直接 END；工具节点执行完必须回到模型节点。
- `[13:00]` **两个已预置**：`ToolNode` 与 `tools_condition`，只有模型节点要自己改造。
- `[23:08]` **节点名必须叫 tools**：`tools_condition` 固定返回 `"tools"` 或 `END`，名字写别的就对不上。

```python
model_with_tools = model.bind_tools(tools)   # 自动把工具 schema 随消息发给模型

def llm_node(state: MessagesState):
    resp = model_with_tools.invoke(state["messages"])
    return {"messages": [resp]}

builder.add_node("llm", llm_node)
builder.add_node("tools", ToolNode(tools))
builder.add_edge(START, "llm")
builder.add_conditional_edges("llm", tools_condition)   # -> "tools" 或 END
builder.add_edge("tools", "llm")
graph = builder.compile()
```

> **跑起来会看到什么**
> 问"杭州和上海天气"，依次产生：HumanMessage → 带两个 `tool_calls` 的 AIMessage → 两条 ToolMessage（杭州小雨 22、北京晴天 25）→ 最终 AIMessage（无 tool_calls，条件边直接走 END）。**这条消息序列就是 Agent 的完整"思考痕迹"**。

#### 5.5 五种工作流：其实只有两类

#### [83](https://www.bilibili.com/video/BV178w1z7EHQ?p=84) 常见工作流介绍

官方 workflows + agents 页给了五类。判断标准是"流程由谁决定"。

| 模式                | 结构                                              | 典型场景                             |
| ------------------- | ------------------------------------------------- | ------------------------------------ |
| Prompt chaining     | 前一步输出作为后一步输入，可插入"门控"路由        | 大纲 → 初稿 → 润色 → 校对 → 翻译     |
| Parallelization     | 一节点用普通边连多个节点                          | 拆子任务提效率，或同任务多路对比取优 |
| Orchestrator-worker | worker 数量由 orchestrator 动态决定，用 Send 生成 | deep researcher 这类复杂报告         |
| Evaluator-optimizer | 生成 → 评估 → 不达标重生成，可循环                | 代码生成、翻译质量优化               |
| Routing             | 条件边按意图分流                                  | 智能客服、多功能助手                 |

\*\* \*\* \*\* \*\* \*\* **子图嵌套不算独立工作流**：把多个 graph 拆开各自编排再嵌套，用于控制单图规模（几十上百节点难维护）。

#### [84](https://www.bilibili.com/video/BV178w1z7EHQ?p=85) 路由模式

state 继承 MessagesState 加一个 intent 字段；路由函数直接返回 intent——因为它和节点同名。

- `[03:14]` **继承而非重写**：`class IntentState(MessagesState)` 加 `intent: str`，自动获得 messages 及其 reducer。
- `[07:41]` **意图识别靠提示词约束枚举**：必须列出可选意图只有 chat / weather / translation（可加"未知"），并把用户问题拼进去。
- `[10:43]` **节点只写回意图**：`return {"intent": response.text}`，路由动作留给条件边。也可以节点内直接 `Command(goto=...)`。
- `[12:19]` **节点返回值必须是字典**：天气节点造假数据也要包成 AIMessage 放进 `{"messages":[...]}`。

```python
class IntentState(MessagesState):
    intent: str

builder.add_edge(START, "router")
builder.add_conditional_edges("router", route_intent,
                              {"chat": "chat", "weather": "weather", "translate": "translate"})
for n in ("chat", "weather", "translate"):
    builder.add_edge(n, END)
```

路由模式本身没有新 API，全是既有节点的组合技巧。这也是整章的一个缩影：**LangGraph 的能力来自"组合"，不是来自新函数。**

#### [85](https://www.bilibili.com/video/BV178w1z7EHQ?p=86) 子图嵌套

两种方式：直接把子图当节点（共享 checkpointer），或包成函数调用（数据要手工搬）。

- `[01:21]` **两种模式**：`add_node("weather", sub_graph)` 直接嵌入；或节点仍为函数、内部 `sub_graph.invoke(...)`。
- `[02:09]` **嵌入共享 checkpointer**：父子同名字段也共享——父改子能看到，子改父也能看到。
- `[04:07]` **包装调用是分离的**：不共享 checkpointer，数据要手动传入传出。
- `[08:59]` **create_agent 可直接当子图**：它返回的就是 `CompiledStateGraph`，与 `builder.compile()` 同类型。
- `[18:20]` **最大差别**：嵌入模式下父 state 里能看到子 agent 内部的 AIMessage 与 ToolMessage；包装调用只剩首条用户消息与末条答案，**中间的工具调用全丢**。

```python
# 嵌入模式
builder.add_node("weather", weather_agent)

# 包装调用
def weather_node(state: IntentState):
    resp = weather_agent.invoke({"messages": state["messages"]})
    return {"messages": [resp["messages"][-1]]}
```

> **集 86 · 结课**
> 课程在此收尾，后续会上线一个从零搭建的项目课，把 LangChain、RAG、LangGraph 全部融合进去。就目前这套内容看，**最值得自己动手重做一遍的是 AI 私厨（集 24–27）和婚礼策划（集 42）**——前者练工具 + 记忆 + 多模态，后者练多智能体调度。

## 06 · API 速查表

把全课的 API 按"你要干什么"重新排一遍。复习时盖住右列，看场景能否默写出来。

| 我要干什么        | 怎么写                                            | 关键点                                   |
| ----------------- | ------------------------------------------------- | ---------------------------------------- |
| 按模型名初始化    | init_chat_model("deepseek-chat")                  | 前缀推断厂商 + 自动读环境变量            |
| 用不支持的模型    | model_provider="openai", base_url=...             | 伪装 OpenAI，必须手传 base_url           |
| 阻塞调用          | model.invoke(msg)                                 | 可传字符串或消息列表                     |
| 流式调用          | for chunk in model.stream(...)                    | 生成器，遍历才发请求                     |
| 创建 Agent        | create_agent(model=, tools=, system_prompt=)      | system_prompt 一次设定，别每轮传         |
| 让 Agent 逐字输出 | agent.stream(..., stream_mode="messages")         | 返回 (chunk, metadata) 二元组            |
| 结构化输出        | response_format=PydanticModel                     | 结果取 resp["structured_response"]       |
| 定义工具          | @tool + docstring                                 | 函数名=工具名，注释=描述                 |
| 约束工具参数      | @tool(args_schema=Model)                          | 枚举用 Literal 限死                      |
| 加会话记忆        | create_agent(checkpointer=InMemorySaver())        | 调用传 thread_id                         |
| 换数据库记忆      | SqliteSaver(conn) + setup()                       | check_same_thread=False                  |
| 压缩过长历史      | SummarizationMiddleware(trigger=, keep=)          | 不能替代 checkpointer                    |
| 注入用户身份      | context_schema= + ToolRuntime[T]                  | 框架注入，模型看不见                     |
| 累积会话状态      | state_schema= + Command(update=)                  | 必须配 checkpointer                      |
| 跨会话记偏好      | store.get/put(namespace, key)                     | namespace 是元组                         |
| 拦截请求          | @before_model / @before_agent                     | 返回 dict 更新 state                     |
| 改模型请求参数    | request.override(model_settings=)                 | runtime 从 request.runtime 取            |
| 失败重试          | @wrap_model_call + try/except                     | 只有 wrap 能环绕异常                     |
| 危险操作确认      | HumanInTheLoopMiddleware(interrupt_on=)           | 恢复用 Command(resume=)                  |
| 提前结束流程      | {"jump_to": "end", "messages": [...]}             | 必须声明 can_jump_to                     |
| 连外部 MCP        | MultiServerMCPClient({...}).get_tools()           | 必须补 transport，全链路 await           |
| 自建 MCP Server   | FastMCP("name") + @mcp.tool                       | mcp.run(transport="stdio")，独立 py 文件 |
| 加载文档          | Loader(...).load() → list[Document]               | 统一字段 page_content                    |
| 递归切分          | RecursiveCharacterTextSplitter(...)               | size ≤1000，overlap 10–20%               |
| 按标题切分        | MarkdownHeaderTextSplitter(...)                   | 返回 list[Document] 不是 str             |
| 文本转向量        | embed_query / embed_documents                     | 建库与查询必须同模型                     |
| 向量库增删查      | add_documents / delete / similarity_search        | k 默认 4                                 |
| 2-Step RAG        | @dynamic_prompt                                   | 返回值即系统提示词                       |
| Agentic RAG       | 检索封成 @tool                                    | 返回值就是上下文                         |
| Milvus 建库       | create_schema → add_field → create_collection     | id / dense / sparse 必有                 |
| 稠密/稀疏检索     | client.search(anns_field=...)                     | 换字段即换检索类型                       |
| 混合检索          | AnnSearchRequest + hybrid_search                  | param 必须给 {}                          |
| 按名次融合        | RRFRanker()                                       | k 默认 60                                |
| 精排              | Function(function_type=RERANK, ...)               | 绑定 query，每次新建                     |
| 建 LangGraph 图   | StateGraph(State) → add_node/add_edge → compile() | state 必须继承 TypedDict                 |
| 列表累加字段      | Annotated[list[str], operator.add]                | 默认 reducer 是覆盖                      |
| 条件分支          | add_conditional_edges + Literal                   | 不写 Literal 分支消失                    |
| 节点内路由        | Command(update=, goto=)                           | 泛型 Command[Literal[...]]               |
| 图加记忆          | builder.compile(checkpointer=...)                 | 唯一注入点                               |
| 给模型绑工具      | model.bind_tools(tools)                           | 配 ToolNode + tools_condition            |
| 子图当节点        | add_node("x", sub_graph)                          | 共享 checkpointer 与同名字段             |

## 07 · 高频踩坑清单

这些是课程里被明确点名过的错误，几乎每个都能让人卡半小时以上。按模块排，方便对照排查。

> 环境 开局三坑 ① 漏装厂商包 `langchain-deepseek`；② `base_url` 写了完整路径导致 404；③ 所有项目共用一个 Python 环境，依赖冲突。

> 密钥 加载不到 环境变量**键名写错**（`DEEPSEEK_API_KEY` vs `DASHSCOPE_API_KEY`），或忘了在创建对象前 `load_dotenv()`。

> 流式 重复打印为空 `stream()` 返回生成器，遍历一次就空了。要再打印必须**重新调用一次** `stream()`。

> 工具 模型传错参数 没用 `Literal` 限死枚举，模型传中文"摄氏度"，业务判断 `"celsius"` 直接失配。

> 记忆 没生效 调用时**没传 `thread_id`**，等于没记忆；或测试时复用旧 thread_id，看到的是上一次的会话。

> 部署 启动就崩 一键部署模式下**代码里不要加 checkpointer**，平台会自动提供；`.env` 里别写中文注释，否则 GBK 编码报错。

> Runtime 字段没保存 用了自定义 state 却忘了 `state_schema=`，字段根本不会被保存；或没配 checkpointer，快照无处落地。

> 中间件 签名不对 节点型钩子必须且只能 `state` + `runtime` 两个参数，且**必须返回 dict**。多一个少一个都不行。

> MCP Windows 直接报错 notebook 顶部要先执行事件循环配置段；stdio 模式**不要手动启动 Server**，它要作为子进程被拉起。

> 切分 句子被切断 `separator=""` 就是逐字符硬切。要么用递归切分，要么加 10–20% 的 overlap。

> 向量 检索永远不准 建库用的向量模型与查询用的**不是同一个**。不同模型的向量空间不可比，这是一条铁律。

> Milvus 改了配置不生效 改完 `user.em` 里的 DashScope Key **必须重启 Milvus**；text embedding function 只支持云厂商，本地模型要自己算向量。

> 混合检索 权重失效 BM25 分数 0–10、余弦 −1–1，不归一化直接加权，等于全听 BM25 的。Milvus 内部已归一化，自己实现要处理。

> 精排 速度崩了 把全库丢给 cross encoder。正确做法是先初筛 top 5/10 再精排；且 ranker 绑定 query，**每次检索都要新建**。

> LangGraph 分支消失 路由函数没标 `Literal`。图能编译，但条件边不生效，节点直接连到 END。

> 并行 报"每 step 只能一个值" 多个并行节点改同一字段，却没写自定义 reducer。默认覆盖在同时写入时无法决定谁赢。

## 08 · 自测与下一步

下面十个问题，能不看笔记答出来，说明这条链路真的通了。答不出的，回到对应集号重看那 5 分钟。

1. **为什么大模型 API 没有记忆？**（集 10）— 服务端无状态，每次请求独立；历史由客户端维护 `messages` 数组。
1. **模型调用工具的完整过程是什么？**（集 14）— 工具描述随请求发出 → 模型返回 `tool_calls` → 本地执行 → 结果包成 ToolMessage 回传 → 模型再生成。
1. **context / state / store 各解决什么问题？**（集 29–31）— 单次调用的身份 / 会话内的状态 / 跨会话的偏好。
1. **为什么用 `Literal` 约束工具参数和路由返回值？**（集 19、77）— 前者防模型传错枚举值；后者让 LangGraph 能在编译期建出分支边。
1. **RAG 的离线四步与在线三步分别是什么？**（集 45）— 加载/切分/向量化/入库；问题向量化/检索召回/增强生成。
1. **为什么推荐余弦相似度而不是欧式距离？**（集 44）— 多维空间里方向承载语义，长度不承载。
1. **稀疏向量和稠密向量的"值"分别代表什么？**（集 62）— 语义坐标 vs 关键词权重。
1. **加权融合、RRF、Cross-Encoder 三者的根本差别？**（集 67–69）— 用分数 / 用名次 / 用模型重读原文。
1. **LangGraph 的 state 默认更新语义是什么？什么时候要自定义 reducer？**（集 75）— 默认覆盖；列表累加、字典合并、并行写同一字段时必须自定义。
1. **2-Step RAG 与 Agentic RAG 各自的代价是什么？**（集 57–59）— 前者无条件检索（浪费），后者放弃流程可控性（不可预测）。

#### 如果要从这里继续，建议按这个顺序动手

1. **重做 AI 私厨**（集 24–27）：把多模态、工具、SQLite 记忆、FastAPI 流式、OSS 直传全部串一遍。这是唯一一个"前端到模型"全链路的案例。
1. **加一个中间件**：给私厨加 `ModelCallLimitMiddleware` 与 PII 脱敏，体会"不改业务代码就能加管控"。
1. **做一个小知识库**：拿自己领域的一份 PDF，走完 MinerU → 结构切分 → bge-m3 向量化 → Milvus → 混合检索 + rerank。重点观察"哪一步换掉之后答案变好"。
1. **把 Agent 改成图**：用 LangGraph 重写 2-Step RAG，在检索后加一个"相关性判断"节点——不相关就走"拒答"，这就是 Hybrid RAG 的雏形。
1. **最后再考虑多智能体**：先用 sub agents 模式拆两个角色（检索员 + 审核员），跑通再接第三个。别一上来就搭五个 Agent。

> **使用这份笔记时请注意**
>
> - 课程录制于 2025–2026 年，**模型名与版本变化极快**（如 DeepSeek 从 chat/reasoner 换成 flash/pro、LangChain 已到 1.4）。API 形状可参考，具体名字请查官方文档。
> - 字幕为 ASR 自动转写，个别专有名词已按上下文校正（如"long chain"→LangChain、"欧拉玛"→Ollama），但**不排除仍有听错**。涉及具体参数值时以官方文档为准。
> - 课程中出现的第三方服务（Tavily、MinerU、百炼、Milvus）免费额度与计费规则会变，动手前先确认当前政策。

整理自《AI 应用开发》系列课程共 87 集字幕 · 六个模块 · 约 32 小时 笔记结构：能力地图 → 通识地基 → LangChain 五件套 → Agent 运行时与管控 → RAG 全链路 → 图编排 → 速查与自测
