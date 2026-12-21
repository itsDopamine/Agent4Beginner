"""HTTP 接口层：deps.py 公共依赖 + routes/ 路由模块。

依赖方向：api 只向下依赖 services/core，core 不依赖 api/services/agent。
"""
