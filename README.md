# Astrology-Transcribe-Mac (語音轉錄、AI 校正與重點整理工具)

專為 **Apple Silicon Mac (M1/M2/M3/M4)** 設計的本地端語音轉錄與整理管線。結合 `mlx-whisper` 的 GPU 加速語音辨識，與本地 `Ollama` 大型語言模型進行字幕校正及結構化筆記產出，無需將音檔上傳雲端即可完成整套作業。

---

## 系統運行流程

```mermaid
flowchart LR
    A["將音檔放入 audio/<br/>執行 uv run transcribe.py"] -->|主流程控制器| B["transcribe.py<br/>依序排程執行"]
    B -->|Step 1：語音辨識| C["src/transcribe_engine.py<br/>mlx-whisper 轉出 output/*.srt"]
    C -->|Step 2：AI 字幕校正| D["src/sub_edit.py<br/>修錯字與標點並輸出<br/>final_output/*.srt 與 *.md"]
    D -->|Step 3：重點筆記整理| E["src/sub_summary.py<br/>分段整理並續寫<br/>final_output/*_重點整理.md"]
```

---

## 環境需求與安裝

- **硬體／系統**：配備 Apple Silicon 晶片的 macOS（建議 16 GB RAM 以上）
- **核心工具**：Python `>= 3.13`、[uv](https://docs.astral.sh/uv/)、`ffmpeg`、[Ollama](https://ollama.com/)

1. **安裝專案依賴**
   ```bash
   uv sync
   ```
2. **下載本地 Ollama 模型**（依需求調整，可對應 `.env` 設定）
   ```bash
   ollama pull qwen2.5:14b
   ollama pull gemma3:12b-it-q4_K_M
   ```
3. **建立設定檔**
   ```bash
   cp .env.example .env
   ```

---

## `.env` 可修改設定全覽（重點）

專案所有常用模型、效能參數與資料夾路徑皆集中由 `src/config.py` 從根目錄的 `.env` 讀取（不需修改 Python 程式碼）。

> [!TIP]
> - `.env` 支援整行 `#` 與**行內 `#` 註解**（例如 `EDIT_BATCH_SIZE=10 # 10句做一段校正`）。
> - `.env` 已被 `.gitignore` 排除，不會被推送到 GitHub。

### 1. Ollama 模型與校正參數

| 變數名稱 | 範例／預設值 | 說明與調整建議 |
| :--- | :--- | :--- |
| `OLLAMA_HOST` | `http://localhost:11434` | 本地或區域網路 Ollama 服務位址。 |
| `EDIT_MODEL` | `qwen2.5:14b` | **Step 2 字幕校正模型**。也可切換為 `gemma4:12b` 等模型；若為 `gemma4` / `qwen3` / `deepseek-r1` 等思考模型，程式會自動帶入 `think=False` 避免卡住無輸出。 |
| `EDIT_BATCH_SIZE` | `12` | **Step 2 每次送進 AI 的字幕句數**。建議設為 `10`～`12`（約 150～250 字上下文）；過小容易缺乏語境，過大則較容易打亂 `[編號]` 行數。 |
| `EDIT_NUM_CTX` | `4096` | **Step 2 的上下文窗口大小（KV Cache）**。建議與 `EDIT_BATCH_SIZE` 搭配使用 `4096`（單句搶救模式也會共用此值，避免 Ollama 反覆重建快取）。 |
| `SUMMARY_MODEL` | `gemma3:12b-it-q4_K_M` | **Step 3 重點整理模型**。負責將校正後逐字稿分段整理成結構化筆記。 |

### 2. 資料夾路徑設定（相對於專案根目錄）

| 變數名稱 | 預設值 | 說明 |
| :--- | :--- | :--- |
| `AUDIO_DIR` | `audio` | 放置待轉錄音檔／影片（支援 `.aac`、`.mp3`、`.mp4`、`.m4a`、`.wav`）。 |
| `OUTPUT_DIR` | `output` | Step 1 產出的原始 `.srt` 字幕檔存放位置。 |
| `FINAL_OUTPUT_DIR` | `final_output` | Step 2 校正後的 `.srt` / `.md`，以及 Step 3 `*_重點整理.md` 的存放位置。 |

### 3. Whisper 語音辨識模型設定

| 變數名稱 | 預設值 | 說明與調整建議 |
| :--- | :--- | :--- |
| `WHISPER_REPO_ID` | `mlx-community/whisper-large-v3-mlx` | Hugging Face 上的 MLX Whisper 模型 ID。可切換為台灣繁體中文微調版（例如 `Kenji8000/Breeze-ASR-25-mlx`）。 |
| `WHISPER_MODEL_DIR` | `/path/to/mlx-whisper-large-v3` | **Whisper 模型的本地儲存絕對路徑**。若已先用 `uv run hf download` 下載到本地，請將此路徑與 `WHISPER_REPO_ID` 同步對應，避免重覆下載或覆蓋。 |

---

## 使用方式與可用指令

### 1. 一鍵執行全流程（`transcribe.py`）

```bash
# 占星課程模式（預設：套用占星專有名詞庫與助教筆記格式）
uv run transcribe.py

# 一般內容模式（切換為通用學習筆記格式，不使用占星詞庫）
uv run transcribe.py --normal

# 只跑「語音轉錄 + AI 校正」，跳過 Step 3 重點整理
uv run transcribe.py --skip-summy

# 已有 output/*.srt，跳過 Step 1 語音轉錄，直接跑校正與重點整理
uv run transcribe.py --skip-transcribe
```

### 2. 單獨執行特定步驟

```bash
# 只跑 Step 1：語音轉字幕 (output/*.srt)
uv run src/transcribe_engine.py

# 只跑 Step 2：AI 字幕校正與逐字稿 (final_output/*.srt, *.md)
uv run src/sub_edit.py

# 只跑 Step 3：AI 重點整理 (final_output/*_重點整理.md，支援中斷續跑)
uv run src/sub_summary.py
uv run src/sub_summary.py --normal
```

> [!NOTE]
> - 程式會自動略過目標資料夾中已存在輸出的檔案；若要使用新模型重新測試舊音檔，請先將 `output/` 或 `final_output/` 中對應的舊檔移走或刪除。
> - 若手動下載 Whisper 模型到本地資料夾，可使用內建 CLI：
>   `uv run hf download Kenji8000/Breeze-ASR-25-mlx --local-dir /path/to/Breeze-ASR-25-mlx`

---

## 詞庫與 Prompt 客製化

- **`config/astrology_data.json`**：
  - `whisper_initial_prompt`：Whisper 前導提示詞（須控制在 **224 tokens** 上限內，避免遭靜默截斷）。
  - `astrology_terms`：後段 AI 校正與占星筆記整理參考的專有名詞清單。
  - `common_corrections`：常見同音誤判的確定性替換對照表。
  - `hallucination_keywords`：轉錄時自動過濾的靜音／幻覺關鍵字（如「訂閱」、「點讚」等）。
- **`config/prompts/astrology.md` & `general.md`**：
  - Step 3 筆記整理的 Markdown 模板，使用 `{glossary_str}`、`{time_range_str}`、`{chunk}` 佔位符，可視需求直接編輯排版。

---

## 專案目錄結構

```text
Astrology-Transcribe-Mac/
├── transcribe.py               # 主流程控制入口
├── .env                        # 本地環境與模型設定（不進版控）
├── .env.example                # 環境設定範本
├── pyproject.toml              # uv 專案依賴設定
├── src/
│   ├── config.py               # 統一載入 .env、路徑與 JSON 詞庫
│   ├── transcribe_engine.py    # Step 1：FFmpeg 前處理 + mlx-whisper 轉錄
│   ├── sub_edit.py             # Step 2：Ollama 批次校正 + 局部單句搶救
│   └── sub_summary.py          # Step 3：Ollama 分段摘要 + 疊加續跑
├── config/
│   ├── astrology_data.json     # Whisper 提示詞、名詞庫、錯字對照與幻覺過濾表
│   └── prompts/
│       ├── astrology.md        # 占星模式摘要模板
│       └── general.md          # 一般模式摘要模板
├── audio/                      # 來源音檔／影音檔
├── output/                     # Step 1 原始 SRT 輸出
├── final_output/               # Step 2、3 最終字幕、逐字稿與重點整理
└── archive/                    # 舊版腳本備份
```
