import argparse
import glob
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import ollama
from tqdm import tqdm

from src.config import (
    ASTROLOGY_TERMS,
    FINAL_OUTPUT_DIR,
    OLLAMA_HOST,
    SUMMARY_MODEL,
    ensure_dirs,
    load_prompt_template,
)

try:
    import opencc

    # s2tw: 簡體轉台灣正體字形（不進行詞彙替換，避免誤傷台灣口語）
    converter = opencc.OpenCC("s2tw.json")
except ImportError:
    converter = None


def split_chunks(content: str, chunk_size: int = 2000):
    """將逐字稿依固定字數切段，並計算每段涵蓋的時間戳記範圍。"""
    timestamp_pattern = r"### \[(?P<time>\d{2}:\d{2}:\d{2})\]"
    matches = list(re.finditer(timestamp_pattern, content))

    chunks = []
    chunk_times = []
    for i in range(0, len(content), chunk_size):
        chunk_start = i
        chunk_end = min(i + chunk_size, len(content))
        chunks.append(content[chunk_start:chunk_end])

        times_in_chunk = [m.group("time") for m in matches if chunk_start <= m.start() < chunk_end]
        if times_in_chunk:
            start_t = times_in_chunk[0]
            end_t = times_in_chunk[-1]
        else:
            prev_matches = [m.group("time") for m in matches if m.start() < chunk_start]
            start_t = prev_matches[-1] if prev_matches else "00:00:00"
            end_t = start_t

        chunk_times.append((start_t, end_t))

    return chunks, chunk_times


def get_completed_chunks(summary_out: Path, total_chunks: int) -> set[int]:
    """檢查已存在的重點整理檔中已完成哪些段落（支援中斷後疊加續跑）。"""
    if not summary_out.exists():
        return set()

    existing = summary_out.read_text(encoding="utf-8")
    if total_chunks == 1 and "## 📑 " in existing:
        return {0}

    done_indices = set()
    for match in re.finditer(r"^## (?:🔮 第|📒 第) (\d+) ", existing, re.MULTILINE):
        done_indices.add(int(match.group(1)) - 1)
    return done_indices


def build_yaml_header(md_file_path: Path, mode: str) -> str:
    """建立重點整理檔案的 YAML Frontmatter 與主標題。"""
    base_name = md_file_path.stem
    now_str = datetime.now().strftime("%Y-%m-%dT%H:%M")

    if mode == "astrology":
        header = (
            f"---\ncreated: {now_str}\nupdated: {now_str}\nin:\n  - \"[[astro-class]]\"\n---\n\n"
            f"# 📝 占星課程重點精華：{base_name}\n\n"
        )
    else:
        header = (
            f"---\ncreated: {now_str}\ntags: \n---\n\n"
            f"# 📝 逐字稿重點整理：{base_name}\n\n"
        )

    header += f"> **整理時間**：{now_str}\n"
    header += f"> **筆記來源**：`{md_file_path.name}`\n\n"
    return header


def generate_summary(md_file_path: Path, mode: str = "astrology"):
    """讀取校正後的 md 檔，拆分段落後逐段呼叫 Ollama 並疊加寫入重點整理。"""
    filename = md_file_path.stem
    summary_out = FINAL_OUTPUT_DIR / f"{filename}_重點整理.md"

    try:
        content = md_file_path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"❌ 讀取檔案失敗: {e}")
        return None

    chunks, chunk_times = split_chunks(content)
    completed = get_completed_chunks(summary_out, len(chunks))

    if len(completed) >= len(chunks) and len(chunks) > 0:
        print(f"⏭️  {filename} 已經有完整的重點整理啦，先略過。")
        return summary_out

    if completed:
        print(f"\n🔄 偵測到 {filename} 上次處理到第 {max(completed) + 1}/{len(chunks)} 段，將接續完成剩餘段落...")
    else:
        print(f"\n📝 準備產生重點整理 ({mode}): {filename} ...")

    try:
        template = load_prompt_template(mode)
    except Exception as e:
        print(f"❌ 讀取 prompt 模板失敗 ({mode}.md): {e}")
        return None

    try:
        client = ollama.Client(host=OLLAMA_HOST, timeout=600)
    except Exception as e:
        print(f"❌ 初始化 Ollama Client 失敗: {e}")
        return None

    if not summary_out.exists():
        summary_out.write_text(build_yaml_header(md_file_path, mode), encoding="utf-8")

    glossary_str = "、".join(ASTROLOGY_TERMS)

    for idx, chunk in enumerate(chunks):
        if idx in completed:
            continue

        start_t, end_t = chunk_times[idx]
        time_range_str = f"[{start_t} - {end_t}]" if start_t != end_t else f"[{start_t}]"
        tqdm.write(f"⏳ [AI 思考中... 正在整理重點筆記，時間範圍 {time_range_str}，進度 {idx + 1}/{len(chunks)}]")

        prompt = template.format(
            glossary_str=glossary_str,
            time_range_str=time_range_str,
            chunk=chunk,
        )

        try:
            response = client.chat(
                model=SUMMARY_MODEL,
                messages=[{"role": "user", "content": prompt}],
                options={"temperature": 0.4, "repeat_penalty": 1.10, "num_ctx": 4096},
                stream=True,
            )

            summary_text = ""
            for r_chunk in response:
                word = r_chunk["message"]["content"]
                summary_text += word
                print(word, end="", flush=True)
            print("\n")

            chunk_summary = summary_text.strip()
            if converter:
                chunk_summary = converter.convert(chunk_summary)

            section_block = ""
            if len(chunks) > 1:
                section_prefix = "🔮" if mode == "astrology" else "📒"
                section_label = "階段筆記" if mode == "astrology" else "段整理"
                section_block += f"\n\n---\n\n## {section_prefix} 第 {idx + 1} {section_label} {time_range_str}\n\n"
            section_block += chunk_summary + "\n"

            with open(summary_out, "a", encoding="utf-8") as f:
                f.write(section_block)

        except Exception as e:
            print(f"\n❌ 第 {idx + 1} 段重點整理時發生錯誤: {e}")
            continue

    print(f"✅ {filename} 重點整理已產生並儲存至 {summary_out}！")
    return summary_out


def main():
    parser = argparse.ArgumentParser(description="AI 逐字稿重點整理腳本")
    parser.add_argument("--normal", action="store_true", help="使用一般模式（預設為占星模式）")
    args = parser.parse_args()
    mode = "general" if args.normal else "astrology"

    print(f"✨ 啟動 AI 重點整理腳本 (模式: {mode}，模型: {SUMMARY_MODEL}) ...")
    ensure_dirs()

    md_files = glob.glob(str(FINAL_OUTPUT_DIR / "*.md"))
    source_files = [Path(f) for f in md_files if "_重點整理" not in os.path.basename(f)]

    if not source_files:
        print("🤔 final_output 資料夾裡面沒有找到可以整理的 .md 檔案。")
        return

    print(f"📂 共找到 {len(source_files)} 個待整理的 Markdown 檔！")

    for file_path in source_files:
        generate_summary(file_path, mode=mode)

    print("\n🎉 所有的重點整理作業都完成了！")


if __name__ == "__main__":
    main()
