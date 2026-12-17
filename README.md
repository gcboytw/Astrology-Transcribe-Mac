# Astrology-Transcribe-Mac（本地＋雲端占星課程字幕與筆記工作流程）

專為 **Apple Silicon Mac（M1/M2/M3/M4）** 設計長時數中文占星／專業課程處理管線。結合 **本地 `mlx-whisper` 語音辨識**、**純 Python 確定性字幕清洗** 與 **Antigravity IDE（`astro-notes` Skill）單次雙區塊處理**，同時產出**「零漏字、低錯字的高品質逐字稿」**與**「忠於老師原意的全域重點筆記（含不確定清單）」**。

---

## 系統運行流程

```mermaid
flowchart LR
    A["audio/<br/>放入課程音檔"] -->|"Step 0：uv run src/transcribe_engine.py"| B["output/*.srt<br/>本地 MLX 語音辨識"]
    B -->|"Step 1：uv run src/srt_pipeline.py"| C["final_output/*_逐字稿.md<br/>過濾雜訊 / s2t / 自然斷段 / 套用 typo_map"]
    C -->|"Step 2+3：Antigravity 觸發 astro-notes"| D["單次讀取＋雙區塊確定性套用"]
    D -->|回寫| E["final_output/*_逐字稿.md<br/>+ .patched / .patch_log.json"]
    D -->|提案累積| F["config/typo_candidates.json<br/>（待人工審核收編）"]
    D -->|切出筆記| G["final_output/*_重點筆記.md<br/>（含文末不確定清單）"]
```

---

## 環境需求與安裝

- **硬體／系統**：配備 Apple Silicon 晶片的 macOS
- **核心工具**：Python `>= 3.13`、[uv](https://docs.astral.sh/uv/)、`ffmpeg`、Antigravity IDE

1. **安裝專案依賴**
   ```bash
   uv sync
   ```
2. **建立設定檔（設定 Whisper 模型路徑與目錄）**
   ```bash
   cp .env.example .env
   ```
   主要設定項（由 `src/config.py` 讀取）：
   - `WHISPER_REPO_ID`：例如 `mlx-community/whisper-large-v3-mlx` 或繁體微調版 `Kenji8000/Breeze-ASR-25-mlx`
   - `WHISPER_MODEL_DIR`：本地 MLX Whisper 模型資料夾絕對路徑（可先用 `uv run hf download ... --local-dir ...` 下載）
   - `AUDIO_DIR`（預設 `audio`）、`OUTPUT_DIR`（預設 `output`）、`FINAL_OUTPUT_DIR`（預設 `final_output`）

---

## 日常使用三步驟

### Step 0｜音檔轉字幕（`.srt`）
將音檔（支援 `.aac`、`.mp3`、`.mp4`、`.m4a`、`.wav`）放入 `audio/`，執行：
```bash
uv run src/transcribe_engine.py
```
辨識完成的 `.srt` 會輸出到 `output/`。

### Step 1｜本地確定性清洗（`.srt` → 初版 `*_逐字稿.md`）
不透過 LLM，純用 Python 確定性處理，執行：
```bash
uv run src/srt_pipeline.py
```
此步驟預設讀取 `output/*.srt`，並將初版 `*_逐字稿.md` 輸出至 `final_output/`：
- 自動過濾開頭 Whisper 跳針雜訊（如連續重複的「謝謝大家／我會想到」）與後製殘留字樣
- 執行 OpenCC `s2t` 字元級簡轉繁（保留台灣慣用詞彙）
- 每 **2～3 分鐘**（優先於句尾標點或停頓 `>= 1.5` 秒處）自然斷段
- 依鍵長由長到短套用 `config/typo_map.json` 高信心詞庫，並執行覆蓋率驗算確認零漏字

> [!TIP]
> 若只想處理特定檔案或強制覆蓋重洗，可指定路徑與 `--force`：
> `uv run src/srt_pipeline.py prepare "路徑/檔名.srt" --force`

### Step 2 ＋ Step 3｜Antigravity 雲端修訂與重點筆記
在 Antigravity IDE 對話中觸發 `.gemini/skills/astro-notes/SKILL.md`（任選一句即可）：
> **「用 astro-notes 處理 final_output/」**（或「跑 astro-notes」、「整理逐字稿筆記」）

Skill 會對每份尚未處理的逐字稿**只讀取一次**，並透過 `src/srt_pipeline.py apply-dual` 完成：
1. **錯字 Patch 確定性回寫**：只針對 100% 確定的同音誤聽（帶前後文錨點）替換回 `*_逐字稿.md`，絕不重寫全文。
2. **新錯字提案至候補區**：將跨堂課通用的新錯字存入 `config/typo_candidates.json`，**不會自動修改**正式詞庫。
3. **產出 `*_重點筆記.md`**：全域脈絡重組、忠實保留老師比喻與真實個案、嚴禁腦補，並將字幕壞損或不明處集中在文末**「不確定清單」**。

---

## 檔案與詞庫管理說明

| 檔案路徑 | 角色與用途 |
| :--- | :--- |
| `src/srt_pipeline.py` | Step 1 本地清洗（`prepare`）、Step 2 Patch 套用（`patch`）與雙區塊解析（`apply-dual`）核心工具。 |
| `.gemini/skills/astro-notes/SKILL.md` | Antigravity Workspace Skill，定義單次讀取＋雙區塊輸出與防腦補規範。 |
| `config/typo_map.json` | **正式高信心詞庫**（Step 1 無條件替換，只收錄幾乎不會誤殺正常詞彙的對照）。 |
| `config/typo_candidates.json` | **錯字候補區**（累積各堂課 Step 2 新抓到的通用錯字，累積數堂後可請 AI 分級整理，經人工審核再收編進 `typo_map.json`）。 |
| `final_output/*_逐字稿.patched` | 斷點續跑完成旗標；存在時 `astro-notes` 會自動略過，想重跑該集時刪除此檔即可。 |
| `final_output/*_逐字稿.patch_log.json` | 單堂課 Step 2 Patch 執行明細（含替換次數與未匹配項目），方便抽查校對。 |

---

## Step 4｜人工回聽與定稿微調

1. 只需針對 `*_重點筆記.md` 文末**「不確定清單」**標出的幾分鐘回聽音檔。
2. 將確認後的結果直接貼在 Antigravity 對話（或直接附記在筆記的清單後方），請 AI 做**局部更新**即可同步修正 `*_逐字稿.md` 與 `*_重點筆記.md`（不需重跑 `prepare`，也極省 Token）。

---

> [!NOTE]
> 舊版基於本地 Ollama 逐句校正的腳本（`transcribe.py`、`src/sub_edit.py`、`src/sub_summary.py`）與舊版說明文件已保留封存於 `archive/README.md`，供參考對照。
