"""抽象能力扩展点：基础能力是可替换的接口/默认实现，不是固定清单。

- prompts: 提示词分层（prompts/*.md 按 mode key 加载，base + domain）
- tools: 工具注册与合并 + 通用 web_search 默认实现
- middleware: 中间件注册与按 name 去重合并 + 基础/可选中间件
- models: 模型工厂抽象（含思考字段兼容）
- context: 上下文组装（共享近期 + 只注入当前模式摘要）

具体能力随业务演进；变更须同步 idoc/Agent能力分层设计.md。
"""
