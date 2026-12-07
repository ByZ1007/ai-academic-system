"""应用配置"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

# 会话数据目录
SESSIONS_DIR = Path(__file__).parent / "sessions"

# 数据库路径
DATABASE_PATH = Path(__file__).parent / "app.db"

# OpenAI Responses API 配置
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4.1-mini")
REVIEW_MODEL = os.getenv("REVIEW_MODEL", LLM_MODEL)
# 默认直连模型代理，避免继承失效的系统 HTTP(S)_PROXY（可显式设为 true 恢复代理继承）
OPENAI_TRUST_ENV = os.getenv("OPENAI_TRUST_ENV", "false").lower() in {"1", "true", "yes", "on"}
OPENAI_CONNECT_TIMEOUT = float(os.getenv("OPENAI_CONNECT_TIMEOUT", "15"))
OPENAI_READ_TIMEOUT = float(os.getenv("OPENAI_READ_TIMEOUT", "120"))

# arXiv API 配置
ARXIV_MAX_RESULTS = 20

# 上传文件限制（字节）
MAX_UPLOAD_SIZE = 50 * 1024 * 1024  # 50MB

# VPN 配置（北理工）
VPN_USERNAME = os.getenv("VPN_USERNAME", "")
VPN_PASSWORD = os.getenv("VPN_PASSWORD", "")

# CORS 允许的来源
CORS_ORIGINS = ["http://localhost:1040", "http://127.0.0.1:1040"]
