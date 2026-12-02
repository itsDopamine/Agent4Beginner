from pathlib import Path
from dotenv import load_dotenv

# 对 src/app/models/xxx.py 或 src/app/common/xxx.py 都成立
APP_DIR = Path(__file__).resolve().parents[1]      # src/app
PROJECT_ROOT = APP_DIR.parent.parent               # 项目根目录 Agent0

DB_DIR = APP_DIR / "db"
DB_PATH = DB_DIR / "personal_chief.db"
ENV_PATH = PROJECT_ROOT / ".env"

DB_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(ENV_PATH)
