# 后端（FastAPI + LangChain）

私厨 Agent 的后端服务与课程 notebook。仓库总览、环境变量模板与开发方式见根目录的 [README](../README.md)。

- 应用代码：`src/app/`（`agents/`、`api/v1/`、`common/`、`models/`）
- 课程 notebook：`src/*.ipynb`
- 环境变量：`.env`（已被 git 忽略）
- 启动：`uv run uvicorn app.main:app --port 8001 --reload`
- 运行 notebook：`uv run jupyter notebook`

前端代码在 `../frontend/`，其构建产物 `../frontend/out` 会被 `src/app/main.py` 直接托管，无需复制。
