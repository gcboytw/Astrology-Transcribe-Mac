import glob
import os
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import mlx_whisper
from huggingface_hub import snapshot_download
from tqdm import tqdm

from src.config import (
    AUDIO_DIR,
    HALLUCINATION_KEYWORDS,
    OUTPUT_DIR,
    WHISPER_INITIAL_PROMPT,
    WHISPER_MODEL_DIR,
    WHISPER_REPO_ID,
    ensure_dirs,
)

SUPPORTED_FORMATS = ["*.aac", "*.AAC", "*.mp3", "*.MP3", "*.mp4", "*.MP4", "*.m4a", "*.M4A", "*.wav", "*.WAV"]


def format_timestamp(seconds: float) -> str:
    """將秒數轉為 SRT 的時間格式"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds - int(seconds)) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def download_model():
    if (WHISPER_MODEL_DIR / "config.json").exists():
        print(f"✅ 使用本地 Whisper 模型: {WHISPER_MODEL_DIR}\n")
        return
    if not WHISPER_REPO_ID:
        raise FileNotFoundError(f"找不到本地模型 ({WHISPER_MODEL_DIR})，且未設定 WHISPER_REPO_ID 可供下載。")
    print(f"⏳ 正在檢查模型狀態 ({WHISPER_REPO_ID})...")
    WHISPER_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    try:
        print("📥 如果尚未下載，現在會從 Hugging Face 下載 (這可能需要一點時間，請確認網路暢通)...")
        snapshot_download(
            repo_id=WHISPER_REPO_ID,
            local_dir=str(WHISPER_MODEL_DIR),
            local_dir_use_symlinks=False,
        )
        print("✅ 模型準備就緒！\n")
    except Exception as e:
        print(f"❌ 模型下載失敗: {e}")
        raise


def process_file(file_path):
    filename = Path(file_path).stem
    ext = Path(file_path).suffix.lower()
    srt_path = OUTPUT_DIR / f"{filename}.srt"

    if srt_path.exists():
        print(f"⏭️  {filename} 已經轉錄過，略過。")
        return

    print(f"\n🎙️ 開始轉錄: {filename} ...")

    temp_wav_path = None
    transcribe_target = str(file_path)

    if ext in [".aac", ".mp3", ".m4a"]:
        print(f"🔄 正在將 {ext} 轉換為 16kHz 單聲道 wav 格式，讓辨識更精準...")
        temp_wav_path = AUDIO_DIR / f"temp_{filename}.wav"
        cmd = ["ffmpeg", "-y", "-i", str(file_path), "-ar", "16000", "-ac", "1", str(temp_wav_path)]
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            transcribe_target = str(temp_wav_path)
        except Exception as e:
            print(f"❌ FFmpeg 轉換失敗: {e}")
            return

    initial_prompt = WHISPER_INITIAL_PROMPT or (
        "這是一段繁體中文的占星學課程講解，請使用繁體中文與全形標點符號，"
        "討論相位、合相、三分相、六分相、四分相、對相與宮位。"
    )

    try:
        print("⏳ 正在由 Apple Silicon GPU 進行極速推論，請稍候...")
        result = mlx_whisper.transcribe(
            transcribe_target,
            path_or_hf_repo=str(WHISPER_MODEL_DIR),
            initial_prompt=initial_prompt,
            language="zh",
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            fp16=True,
            verbose=False,
        )

        segments = result.get("segments", [])
        total_duration = segments[-1]["end"] if segments else 1.0

        print("\n======================================")
        print("✅ 語音辨識完成！開始清理並寫入字幕檔...")

        with open(srt_path, "w", encoding="utf-8") as f_srt:
            valid_idx = 1
            with tqdm(total=total_duration, desc="建立檔案進度", unit="秒") as pbar:
                for segment in segments:
                    text = segment["text"].strip().replace(" ", "")

                    if any(keyword in text for keyword in HALLUCINATION_KEYWORDS) or not text:
                        pbar.n = min(segment["end"], total_duration)
                        pbar.refresh()
                        continue

                    start_str = format_timestamp(segment["start"])
                    end_str = format_timestamp(segment["end"])
                    f_srt.write(f"{valid_idx}\n{start_str} --> {end_str}\n{text}\n\n")
                    valid_idx += 1

                    pbar.n = min(segment["end"], total_duration)
                    pbar.refresh()

        print(f"\n✅ {filename} 轉錄與檔案生成完成！產出檔案於 output 資料夾。")
    except Exception as e:
        print(f"❌ 處理 {filename} 時發生錯誤: {e}")
    finally:
        if temp_wav_path and temp_wav_path.exists():
            temp_wav_path.unlink()
            print("🧹 已清理暫存 WAV 檔。")


def main():
    print("🚀 啟動 Mac 專用 GPU 加速語音轉錄引擎...")
    ensure_dirs()
    download_model()

    audio_files = []
    for fmt in SUPPORTED_FORMATS:
        audio_files.extend(glob.glob(str(AUDIO_DIR / fmt)))

    if not audio_files:
        print("🤔 找不太到 audio 資料夾中的 aac, mp3, m4a, mp4 或是 wav 檔案喔，確認一下檔案副檔名！")
        return

    print(f"📂 總共找到 {len(audio_files)} 個待處理音檔/影音檔。")

    for file_path in tqdm(audio_files, desc="轉錄總進度"):
        process_file(file_path)

    print("\n🎉 全部處理完成！你可以用 sub_edit.py 來進行 AI 校正囉！")


if __name__ == "__main__":
    main()
