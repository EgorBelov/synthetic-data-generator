import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
KEY = os.getenv("GIGACHAT_API_KEY", "").strip().removeprefix("Bearer ").strip()
PASSWORD = os.getenv("APP_PASSWORD", "")
