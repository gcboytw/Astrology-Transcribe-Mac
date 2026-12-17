"""本地＋雲端占星課程字幕處理工作流程（Step 1 本地確定性清洗 + Step 2/3 雙區塊確定性套用）。"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SRT_DIR = BASE_DIR / "output"
DEFAULT_OUT_DIR = BASE_DIR / "final_output"
TYPO_MAP_PATH = BASE_DIR / "config" / "typo_map.json"
CANDIDATES_PATH = BASE_DIR / "config" / "typo_candidates.json"

try:
    from opencc import OpenCC

    # 字元級簡轉繁（s2t），勿用 s2twp 以免誤改台灣慣用詞（如「對象」→「物件」）
    _s2t = OpenCC("s2t").convert
except ImportError:
    _s2t = lambda text: text  # noqa: E731

_POST_RESIDUE_PATTERNS = (
    "（此處無錯別字，保持原樣）",
    "(此處無錯別字，保持原樣)",
)
_KNOWN_OPENING_NOISE = {"我會想到", "謝謝", "謝謝大家"}
_SENTENCE_END_CHARS = ("。", "？", "！", "?", "!")
_PUNCT_NO_COMMA_AFTER = "。？！，、；：：「」』」）,.?!;:"


def parse_ts(ts: str) -> float:
    """將 SRT 時間戳 HH:MM:SS,mmm 轉為秒數。"""
    h, m, s_ms = ts.split(":")
    s, ms = s_ms.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def fmt_ts(sec: float) -> str:
    """將秒數格式化為 HH:MM:SS。"""
    total = max(0, int(sec))
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def load_typo_map(path: Path = TYPO_MAP_PATH) -> list[tuple[str, str]]:
    """載入正式高信心詞庫，依 key 長度由長到短排序。"""
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    mappings = data.get("mappings", data)
    pairs = [
        (k, v)
        for k, v in mappings.items()
        if not k.startswith("_") and isinstance(v, str) and k != v
    ]
    return sorted(pairs, key=lambda item: len(item[0]), reverse=True)


def _clean_subtitle_text(raw_text: str) -> str:
    """移除後製殘留字樣並執行字元級簡轉繁。"""
    cleaned = raw_text
    for marker in _POST_RESIDUE_PATTERNS:
        cleaned = cleaned.replace(marker, "")
    return _s2t(cleaned.strip())


def _is_opening_hallucination(
    entries_raw: list[tuple[float, float, str]],
) -> tuple[list[tuple[float, float, str]], list[tuple[float, float, str]]]:
    """過濾開頭 180 秒內的 Whisper 跳針雜訊（已知詞或連續重複 >= 3 次的短句）。"""
    if not entries_raw:
        return [], []

    freq_early: dict[str, int] = {}
    for start, _, text in entries_raw:
        if start < 180.0 and len(text) <= 12:
            freq_early[text] = freq_early.get(text, 0) + 1

    repeated_noise = {t for t, count in freq_early.items() if count >= 3}
    noise_set = _KNOWN_OPENING_NOISE | repeated_noise

    kept: list[tuple[float, float, str]] = []
    skipped: list[tuple[float, float, str]] = []
    for item in entries_raw:
        start, _, text = item
        if start < 180.0 and text in noise_set:
            skipped.append(item)
        else:
            kept.append(item)
    return kept, skipped


def srt_to_transcript(
    srt_path: Path,
    out_path: Path,
    typo_map: list[tuple[str, str]],
) -> str:
    """Step 1：確定性合併 SRT 為 2~3 分鐘段落，並套用已知高信心詞庫。"""
    raw = srt_path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\r?\n+", raw.strip())
    entries_raw: list[tuple[float, float, str]] = []

    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        match = re.match(
            r"(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})",
            lines[1],
        )
        if not match:
            continue
        start, end = parse_ts(match.group(1)), parse_ts(match.group(2))
        text = _clean_subtitle_text(" ".join(lines[2:]))
        if text:
            entries_raw.append((start, end, text))

    entries, skipped = _is_opening_hallucination(entries_raw)

    paragraphs: list[tuple[float, float, list[str]]] = []
    cur: list[str] = []
    seg_start: float | None = None

    for idx, (start, end, text) in enumerate(entries):
        if seg_start is None:
            seg_start = start
        cur.append(text)
        dur = end - seg_start
        gap = (entries[idx + 1][0] - end) if idx + 1 < len(entries) else 999.0
        at_boundary = text.endswith(_SENTENCE_END_CHARS) or gap >= 1.5
        if (dur >= 120.0 and at_boundary) or dur >= 175.0:
            paragraphs.append((seg_start, end, cur))
            cur, seg_start = [], None

    if cur and seg_start is not None:
        paragraphs.append((seg_start, entries[-1][1], cur))

    lines_out = [
        f"# {srt_path.stem}（逐字稿）",
        "",
        f"> 來源：`{srt_path.name}`",
        "> 說明：依原始字幕每 2～3 分鐘自動分段（優先於句尾標點或停頓處斷段），並套用高信心詞庫訂正明確同音錯字。",
    ]
    if skipped:
        noise_start = fmt_ts(skipped[0][0])
        noise_end = fmt_ts(skipped[-1][1])
        samples = "／".join(sorted({t for _, _, t in skipped})[:3])
        lines_out.append(
            f"> 備註：`{noise_start}–{noise_end}` 為開頭重複辨識雜訊（{samples}），已自動略過。"
        )
    lines_out.append("")

    for seg_s, seg_e, items in paragraphs:
        merged = items[0]
        for nxt in items[1:]:
            if merged[-1] in _PUNCT_NO_COMMA_AFTER:
                merged += nxt
            else:
                merged += f"，{nxt}"
        for old, new in typo_map:
            merged = merged.replace(old, new)
        lines_out.extend([f"### [{fmt_ts(seg_s)} - {fmt_ts(seg_e)}]", "", merged, ""])

    result = "\n".join(lines_out)
    out_path.write_text(result, encoding="utf-8")
    return result


def verify_coverage(srt_path: Path, transcript: str) -> float:
    """覆蓋驗算：逐字稿正文 vs 原始 SRT 去標點空白比對，確認零漏字。"""
    raw = srt_path.read_text(encoding="utf-8-sig")
    srt_text = "".join(
        ln.strip()
        for ln in raw.splitlines()
        if ln.strip() and not ln.strip().isdigit() and "-->" not in ln
    )
    strip_re = re.compile(r"[\s#\[\]\-–—:：，。？！、；「」『』（）,.?!;:]")
    body = "\n".join(
        ln
        for ln in transcript.splitlines()
        if not ln.startswith("#") and not ln.startswith(">")
    )
    a = strip_re.sub("", _clean_subtitle_text(srt_text))
    b = strip_re.sub("", body)
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    print(
        f"  🔎 覆蓋驗算：SRT {len(a)} 字 vs 逐字稿 {len(b)} 字，相似度 {ratio:.2%}"
        "（差異應只剩開頭雜訊、殘留註記與錯字訂正）"
    )
    return ratio


def _load_candidates(path: Path = CANDIDATES_PATH) -> tuple[dict, list[dict]]:
    """讀取候補詞庫，相容物件格式與純陣列格式。"""
    if not path.exists():
        meta = {
            "_說明": "Step 2 雲端模型提案的新同音錯字候補區（Step 1 不會直接套用，經人工審核後再移入 config/typo_map.json）。"
        }
        return meta, []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {}, data
    meta = {k: v for k, v in data.items() if k != "candidates"}
    return meta, list(data.get("candidates", []))


def _save_candidates(meta: dict, candidates: list[dict], path: Path = CANDIDATES_PATH) -> None:
    """寫回候補詞庫（去重保留順序），絕不修改正式 typo_map.json。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    seen: set[tuple[str, str]] = set()
    deduped: list[dict] = []
    for item in candidates:
        key = (item.get("wrong", ""), item.get("correct", ""))
        if key[0] and key[1] and key not in seen:
            seen.add(key)
            deduped.append(item)
    payload = {**meta, "candidates": deduped} if meta else {"candidates": deduped}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _extract_json_array(raw: str) -> list[dict]:
    """從模型輸出或雙區塊中擷取 PATCH JSON 陣列。"""
    block_match = re.search(
        r"===PATCH_JSON_START===\s*(.*?)\s*===PATCH_JSON_END===",
        raw,
        flags=re.DOTALL,
    )
    target = block_match.group(1) if block_match else raw
    arr_match = re.search(r"\[.*\]", target, flags=re.DOTALL)
    if not arr_match:
        raise ValueError("未找到合法的 JSON 陣列")
    data = json.loads(arr_match.group(0))
    if not isinstance(data, list):
        raise ValueError("Patch JSON 必須為陣列")
    return data


def apply_patches_to_transcript(
    transcript_path: Path,
    patches: list[dict],
    candidates_path: Path = CANDIDATES_PATH,
) -> tuple[str, int]:
    """Step 2：確定性套用帶錨點的錯字 Patch 回逐字稿，並將新通用錯字存入候補區。"""
    text = transcript_path.read_text(encoding="utf-8")
    valid = [
        p
        for p in patches
        if isinstance(p, dict)
        and isinstance(p.get("wrong"), str)
        and isinstance(p.get("correct"), str)
        and p["wrong"]
        and p["wrong"] != p["correct"]
    ]

    applied = 0
    log: list[dict] = []
    for patch in sorted(valid, key=lambda x: len(x["wrong"]), reverse=True):
        count = text.count(patch["wrong"])
        if count:
            text = text.replace(patch["wrong"], patch["correct"])
            applied += 1
            log.append({**patch, "occurrences": count})
        else:
            log.append({**patch, "occurrences": 0, "skipped": "原文不存在"})

    transcript_path.write_text(text, encoding="utf-8")
    log_path = transcript_path.with_suffix(".patch_log.json")
    log_path.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    transcript_path.with_suffix(".patched").write_text("done", encoding="utf-8")

    meta, existing = _load_candidates(candidates_path)
    added = 0
    for entry in log:
        if entry["occurrences"] and entry.get("candidate", True):
            existing.append(
                {
                    "wrong": entry["wrong"],
                    "correct": entry["correct"],
                    "source": transcript_path.name,
                }
            )
            added += 1
    _save_candidates(meta, existing, candidates_path)
    print(
        f"  ✨ 已套用 {applied} 處 Patch 至 {transcript_path.name}"
        f"（紀錄：{log_path.name}，新增 {added} 筆至 {candidates_path.name}）"
    )
    return text, applied


def apply_dual_output(
    transcript_path: Path,
    dual_output_path: Path,
    note_out_path: Path | None = None,
    candidates_path: Path = CANDIDATES_PATH,
) -> Path:
    """解析單次呼叫雙區塊輸出（PATCH_JSON + NOTES），回寫逐字稿並產出重點筆記。"""
    raw = dual_output_path.read_text(encoding="utf-8")
    patches = _extract_json_array(raw)
    updated_text, _ = apply_patches_to_transcript(transcript_path, patches, candidates_path)

    notes_match = re.search(
        r"===NOTES_START===\s*(.*?)\s*===NOTES_END===",
        raw,
        flags=re.DOTALL,
    )
    if not notes_match:
        raise ValueError("未找到 ===NOTES_START=== ... ===NOTES_END=== 區塊")

    if note_out_path is None:
        stem = transcript_path.stem.removesuffix("_逐字稿")
        note_out_path = transcript_path.with_name(f"{stem}_重點筆記.md")

    note_content = notes_match.group(1).strip() + "\n"
    note_out_path.write_text(note_content, encoding="utf-8")
    print(f"  ✅ 已產出重點筆記：{note_out_path.name}")

    srt_candidate = transcript_path.with_name(
        f"{transcript_path.stem.removesuffix('_逐字稿')}.srt"
    )
    if not srt_candidate.exists():
        srt_candidate = DEFAULT_SRT_DIR / srt_candidate.name
    if srt_candidate.exists():
        verify_coverage(srt_candidate, updated_text)

    return note_out_path


def cmd_prepare(
    target: Path,
    out_dir: Path = DEFAULT_OUT_DIR,
    force: bool = False,
) -> None:
    """執行 Step 1：讀取單一 .srt 或資料夾內全部 .srt，輸出初版逐字稿至 out_dir。"""
    typo_map = load_typo_map()
    srt_files = [target] if target.is_file() else sorted(target.glob("*.srt"))
    if not srt_files:
        print(f"⚠️ 在 {target} 找不到任何 .srt 檔案。")
        return

    out_dir.mkdir(parents=True, exist_ok=True)
    for srt in srt_files:
        out_path = out_dir / f"{srt.stem}_逐字稿.md"
        if out_path.exists() and not force:
            print(f"⏭️  已有逐字稿：{out_path.name}（若需重產請加 --force）")
            transcript = out_path.read_text(encoding="utf-8")
        else:
            transcript = srt_to_transcript(srt, out_path, typo_map)
            print(f"✅ Step 1 產出初版逐字稿：{out_path}")
        verify_coverage(srt, transcript)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="占星課程 SRT → 逐字稿 → 重點筆記確定性工具")
    sub = parser.add_subparsers(dest="command", required=False)

    p_prep = sub.add_parser("prepare", help="Step 1：從 output/ 讀取 SRT，確定性洗成初版逐字稿至 final_output/")
    p_prep.add_argument("target", nargs="?", default=str(DEFAULT_SRT_DIR), help="SRT 檔案或資料夾路徑（預設 output/）")
    p_prep.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="逐字稿輸出資料夾（預設 final_output/）")
    p_prep.add_argument("--force", action="store_true", help="覆蓋已存在的逐字稿")

    p_patch = sub.add_parser("patch", help="Step 2：套用 Patch JSON 回寫逐字稿並存入候補區")
    p_patch.add_argument("transcript", help="目標 *_逐字稿.md 路徑")
    p_patch.add_argument("patch_file", help="包含 JSON 陣列或 PATCH_JSON 區塊的檔案路徑")

    p_dual = sub.add_parser("apply-dual", help="Step 2+3：解析雙區塊輸出，回寫逐字稿並產出重點筆記")
    p_dual.add_argument("transcript", help="目標 *_逐字稿.md 路徑")
    p_dual.add_argument("dual_file", help="包含 PATCH_JSON 與 NOTES 雙區塊的檔案路徑")
    p_dual.add_argument("--note-out", default=None, help="自訂重點筆記輸出路徑（選填）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command is None:
        cmd_prepare(DEFAULT_SRT_DIR, out_dir=DEFAULT_OUT_DIR)
    elif args.command == "prepare":
        cmd_prepare(Path(args.target), out_dir=Path(args.out_dir), force=args.force)
    elif args.command == "patch":
        patches = _extract_json_array(Path(args.patch_file).read_text(encoding="utf-8"))
        apply_patches_to_transcript(Path(args.transcript), patches)
    elif args.command == "apply-dual":
        note_out = Path(args.note_out) if args.note_out else None
        apply_dual_output(Path(args.transcript), Path(args.dual_file), note_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
