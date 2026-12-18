---
name: astro-notes
description: 執行占星與專業課程的「本地＋雲端語音字幕處理工作流程」。當使用者要求從 .srt 產出高品質逐字稿、執行錯字 Patch 並存入候補詞庫、從逐字稿產出忠於老師原意的重點筆記與不確定清單，或整理審核 config/typo_candidates.json 收編進 config/typo_map.json 時觸發。
---

# 占星課程字幕 → 高品質逐字稿 → 重點筆記工作流程

本 Skill 採用 Antigravity IDE 的目前選用模型（如 Gemini 4），搭配專案的確定性 Python 工具 [src/srt_pipeline.py](file:///Users/mac4/Documents/google-code/Astrology-Transcribe-Mac/src/srt_pipeline.py)，以**「Step 1 本地確定性清洗 → Step 2+3 單次讀取＋雙區塊輸出 → Python 確定性回寫與筆記切分」**完成整套流程。

---

## 執行步驟

### Step 1：本地 Python 確定性清洗（`output/*.srt` → 初版 `final_output/*_逐字稿.md`）

若 `output/` 內有新轉錄好的 `.srt`、且 `final_output/` 尚未產出對應的 `*_逐字稿.md`，先執行：

```bash
uv run python src/srt_pipeline.py prepare
```

（預設會讀取 `output/` 內的所有 `.srt`，並將初版 `*_逐字稿.md` 輸出到 `final_output/`；也可自行指定單一 `.srt` 路徑，或加 `--out-dir` 變更輸出位置。）

這會純用 Python 過濾開頭跳針雜訊與後製殘留字樣、執行 OpenCC `s2t` 簡轉繁、依 2～3 分鐘（優先於句尾標點或停頓 >= 1.5 秒）自然斷段、長詞優先套用 `config/typo_map.json`，並產出初版 `*_逐字稿.md` 與覆蓋率驗算。

---

### Step 2 ＋ Step 3：單次讀取＋雙區塊輸出（省 Token 版）

對每一份待處理的 `*_逐字稿.md`（若同檔名已存在 `*_逐字稿.patched` 且已存在 `*_重點筆記.md` 則可略過）：

1. **只讀取一次**該份 `*_逐字稿.md` 的完整內容。
2. **絕對不要重寫整篇逐字稿**。請在單次分析後，將結果寫入一個暫存檔（例如專案根目錄的 `.tmp_dual_<檔名>.txt`），格式必須嚴格包含以下兩個區塊：

```text
===PATCH_JSON_START===
[
  {
    "wrong": "含前後2~4字的原文錯字片段",
    "correct": "修正後片段",
    "candidate": true
  }
]
===PATCH_JSON_END===

===NOTES_START===
# <課程標題> 重點筆記

> 用辨識逐字稿整理。術語已依課程脈絡校正；判讀沒把握且影響理解之處，集中在文末「不確定清單」，回聽該幾段即可。

## 一句話主旨
...

## 課程脈絡
### 1. <主題一>（HH:MM - HH:MM）
...

## 本課出現術語與案例索引
- 術語：...
- 人名與案例：...

## 不確定清單（只需回聽這些段落）
1. **HH:MM:SS–HH:MM:SS** 原文可疑片段與判讀不明處，說明對理解的影響。
===NOTES_END===
```

#### 區塊一：`PATCH_JSON` 嚴格規則
- 只收錄「尚未被 Step 1 修正、且依上下文與占星／塔羅常識可 **100% 確定**為同音誤聽」的片段。
- 必須包含前後 2～4 字作為定位錨點（例如 `"抽到漁人" -> "抽到愚人"`、`"使用金星務必謹慎" -> "使用金錢務必謹慎"`），避免誤殺正常詞彙。
- 若沒有需要修正的錯字，輸出空陣列 `[]`。
- `"candidate"` 欄位：`true` 表示跨堂課通用的高信心錯字（會存入 `config/typo_candidates.json` 候補區）；`false` 表示僅限本堂課的一次性語境或人名（只修本次逐字稿，不進候補區）。
- **嚴禁腦補**：無法 100% 確定原意的壞掉字幕，**不要**放進 JSON，改列入重點筆記的「不確定清單」。

#### 區塊二：`NOTES` 嚴格規則
- **全域脈絡重組**：不要逐段機械式摘要，也不要加入「助教總結」「特別提醒」等重複套話。先給「一句話主旨」，再依課程實際推進的主題／宮位脈絡分節整理，每節附上 `[HH:MM - HH:MM]` 區間。
- **保留原汁原味**：忠實保留老師的比喻（如「翻土」「藏寶圖」）、自述經歷、真實個案與具體數字／時間。**嚴禁**自行改編成「一位朋友」「一位年輕人」等虛構案例。
- **嚴禁腦補（最高優先）**：遇到字幕嚴重錯亂、發音跑偏或漏字導致無法 100% 確定原意的片段，絕對禁止猜測並編造合理故事；請略過或保留模糊處，並集中列入文末「不確定清單」。

---

### 收尾：Python 確定性套用與清理暫存

寫好暫存檔後，執行：

```bash
uv run python src/srt_pipeline.py apply-dual "路徑/檔名_逐字稿.md" ".tmp_dual_<檔名>.txt"
```

腳本會自動完成：
1. 解析 `PATCH_JSON` 並確定性替換回本次的 `*_逐字稿.md`（同時產生 `.patch_log.json` 與 `.patched` 旗標）。
2. 將 `"candidate": true` 的新通用錯字存入 `config/typo_candidates.json` 候補區（**絕不寫入**正式 `config/typo_map.json`）。
3. 切出 `NOTES` 區塊存成 `*_重點筆記.md`。
4. 執行覆蓋率驗算，確認逐字稿零漏字。

最後記得刪除暫存檔 `.tmp_dual_<檔名>.txt`：

```bash
rm -f ".tmp_dual_<檔名>.txt"
```

---

## 詞庫維護：整理 `config/typo_candidates.json`

當使用者說「整理 `typo_candidates.json`」或要求審核候補詞庫時，依以下步驟執行（**未經使用者確認前，絕不直接寫入正式 `config/typo_map.json`**）：

1. 讀取 `config/typo_candidates.json` 與 `config/typo_map.json`，比對並排除已收錄的重複項目。
2. 將候補項目依誤殺風險與語意穩定度整理、濃縮（剝除不必要的前後文長句）並分為三類列給使用者確認：
   - **🟢 一、高信心無歧義（建議濃縮後直接收編）**：幾乎不會誤殺正常詞彙的專有名詞或固定錯字。
   - **🟡 二、保留短錨點再收編**：單字有歧義，但保留 2～4 字短詞邊界後即安全（例如保留「第五工」不單收「工」）。
   - **🔴 三、建議直接丟棄**：含日常高頻歧義詞（如單獨的「對象」、「公衛」）或僅限單一堂課的一次性語境。
3. 待使用者確認同意收編的組別或項目後：
   - 將核准項目寫入 `config/typo_map.json`（保持分類排版與合法 JSON）。
   - 清空 `config/typo_candidates.json` 中的 `candidates` 陣列（保留 `_說明`）。
   - 執行一次 JSON 解析驗證確認兩份檔案皆格式正確。
