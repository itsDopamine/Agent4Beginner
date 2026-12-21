"""能力模式：general / chef / genshin，每个模式 = 基础能力 + 声明式差异。

新增模式 = 加一个 replace(BASE_MODE_CONFIG, ...) 配置 + registry 注册 + 前端 key + 文档，
不改编排层、不改 DB、不改启动脚本（见方案 v2 §8 剧本 C）。
"""
