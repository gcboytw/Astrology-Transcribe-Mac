"""專案統一設定與詞庫載入模組。"""

import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env(env_path: Path) -> None:
    """從 .env 檔案載入環境變數，不覆蓋已存在於系統環境的設定。"""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        raw_val = value.strip()
        if len(raw_val) >= 2 and raw_val[0] in ('"', "'") and raw_val[-1] == raw_val[0]:
            clean_val = raw_val[1:-1]
        else:
            clean_val = raw_val.split("#", 1)[0].strip()
        os.environ.setdefault(key.strip(), clean_val)


_load_env(BASE_DIR / ".env")

# 路徑設定
AUDIO_DIR = BASE_DIR / os.getenv("AUDIO_DIR", "audio")
OUTPUT_DIR = BASE_DIR / os.getenv("OUTPUT_DIR", "output")
FINAL_OUTPUT_DIR = BASE_DIR / os.getenv("FINAL_OUTPUT_DIR", "final_output")
WHISPER_REPO_ID = os.getenv("WHISPER_REPO_ID", "mlx-community/whisper-large-v3-mlx")
WHISPER_MODEL_DIR = Path(
    os.getenv(
        "WHISPER_MODEL_DIR",
        "/Users/mac4/Documents/google-code/MLX_models/mlx-whisper-large-v3",
    )
)

# Ollama 設定
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
EDIT_MODEL = os.getenv("EDIT_MODEL", "qwen2.5:14b")
EDIT_BATCH_SIZE = int(os.getenv("EDIT_BATCH_SIZE", "12"))
EDIT_NUM_CTX = int(os.getenv("EDIT_NUM_CTX", "4096"))
SUMMARY_MODEL = os.getenv("SUMMARY_MODEL", "gemma3:12b-it-q4_K_M")

# 占星詞庫與提示詞（從 config/astrology_data.json 讀取）
_DATA_PATH = BASE_DIR / "config" / "astrology_data.json"
_DATA = json.loads(_DATA_PATH.read_text(encoding="utf-8")) if _DATA_PATH.exists() else {}

WHISPER_INITIAL_PROMPT: str = _DATA.get("whisper_initial_prompt", "")
ASTROLOGY_TERMS: list[str] = _DATA.get("astrology_terms", [])
COMMON_CORRECTIONS: dict[str, str] = _DATA.get("common_corrections", {})
HALLUCINATION_KEYWORDS: list[str] = _DATA.get("hallucination_keywords", [])
PHONETIC_IGNORE_WORDS: list[str] = _DATA.get("phonetic_ignore_words", [])


def ensure_dirs() -> None:
    """確保音訊與輸出資料夾皆已建立。"""
    for directory in (AUDIO_DIR, OUTPUT_DIR, FINAL_OUTPUT_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def load_prompt_template(mode: str) -> str:
    """讀取 config/prompts/<mode>.md 提示詞模板。"""
    prompt_path = BASE_DIR / "config" / "prompts" / f"{mode}.md"
    return prompt_path.read_text(encoding="utf-8")
