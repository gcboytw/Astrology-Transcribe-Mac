"""
transcribe.py — 一鍵完成逐字稿全流程整合腳本

執行順序：
  Step 1: src/transcribe_engine.py  → 語音 → SRT
  Step 2: src/sub_edit.py           → SRT → AI 校正 + Markdown
  Step 3: src/sub_summary.py        → Markdown → 重點筆記

用法：
  uv run transcribe.py
  uv run transcribe.py --normal       (使用一般模式進行重點整理)
  uv run transcribe.py --skip-summy   (只跑轉錄與校正，跳過重點整理)
  uv run transcribe.py --only-edit    (只跑校正，跳過轉錄與重點整理)
"""

import argparse
import os
import subprocess
import sys
import time
from datetime import timedelta

# ─── 設定 ────────────────────────────────────────────────
PYTHON = sys.executable  # 使用與目前相同的 venv Python
SCRIPTS = {
    "transcribe": "src/transcribe_engine.py",
    "edit": "src/sub_edit.py",
    "summy": "src/sub_summary.py",
}


# ─── 工具函式 ─────────────────────────────────────────────
def banner(step: int, title: str):
    width = 52
    print("\n" + "=" * width)
    print(f"  Step {step}: {title}")
    print("=" * width + "\n")


def run_script(name: str, script: str, extra_args: list[str] | None = None) -> float:
    """呼叫子腳本，回傳執行秒數，失敗則回傳 -1"""
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), script)
    if not os.path.exists(script_path):
        print(f"❌ 找不到 {script}，請確認檔案存在。")
        return -1.0

    cmd = [PYTHON, script_path] + (extra_args or [])
    start_time = time.time()
    result = subprocess.run(cmd)
    elapsed = time.time() - start_time

    if result.returncode != 0:
        print(f"\n❌ {script} 執行失敗 (returncode={result.returncode})")
        return -1.0

    print(f"\n✅ {name} 完成，耗時 {elapsed:.2f} 秒。")
    return elapsed


# ─── 主流程 ──────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="🎙️ 逐字稿全流程整合轉錄工具")
    parser.add_argument("--only-edit", action="store_true", help="只執行 Step 2 AI 校正")
    parser.add_argument("--skip-transcribe", action="store_true", help="跳過 Step 1 語音轉錄")
    parser.add_argument("--skip-summy", action="store_true", help="跳過 Step 3 重點整理")
    parser.add_argument("--normal", action="store_true", help="Step 3 重點整理使用一般模式（預設為占星模式）")
    args = parser.parse_args()

    skip_transcribe = args.only_edit or args.skip_transcribe
    skip_edit = False
    skip_summy = args.skip_summy

    print("""
╔══════════════════════════════════════════════╗
║   🎙️  逐字稿全流程整合轉錄工具                ║
║   transcribe.py                              ║
╚══════════════════════════════════════════════╝
    """)

    start_total = time.time()
    timings = {}

    # ── Step 1: 語音轉錄 ──────────────────────────────────
    if not skip_transcribe:
        banner(1, "語音轉錄 (Whisper → SRT)")
        t1 = run_script("轉錄", SCRIPTS["transcribe"])
        if t1 < 0:
            print("⛔ 轉錄失敗，流程中止。")
            sys.exit(1)
        timings["Step 1: 轉錄"] = t1
    else:
        print("⏭️  [Step 1] 已略過語音轉錄。")

    # ── Step 2: AI 校正 ───────────────────────────────────
    if not skip_edit:
        banner(2, "AI 智能校正 (SRT → Markdown)")
        t2 = run_script("AI 校正", SCRIPTS["edit"])
        if t2 < 0:
            print("⛔ AI 校正失敗，流程中止。")
            sys.exit(1)
        timings["Step 2: 校正"] = t2
    else:
        print("⏭️  [Step 2] 已略過 AI 校正。")

    # ── Step 3: 重點整理 ──────────────────────────────────
    if not skip_summy:
        banner(3, "重點筆記整理 (Markdown → 重點整理)")
        mode_args = ["--normal"] if args.normal else []
        t3 = run_script("重點整理", SCRIPTS["summy"], extra_args=mode_args)
        if t3 >= 0:
            timings["Step 3: 整理"] = t3
        else:
            print("⚠️  重點整理失敗，但前兩步的成果已儲存在 final_output/。")
    else:
        print("⏭️  [Step 3] 已略過重點整理。")

    total_elapsed = time.time() - start_total

    # ── 統計工作時間 ──────────────────────────────────────
    print("\n" + "=" * 52)
    print("📊 工作時間統計")
    print("-" * 52)
    for step, duration in timings.items():
        print(f"{step:<20}: {str(timedelta(seconds=int(duration)))} ({duration:.2f}s)")

    print("-" * 52)
    print(f"{'總計時間':<20}: {str(timedelta(seconds=int(total_elapsed)))} ({total_elapsed:.2f}s)")
    print("=" * 52)

    print("\n🎉 全部流程完成！請至 final_output/ 查看成果。\n")


if __name__ == "__main__":
    main()
