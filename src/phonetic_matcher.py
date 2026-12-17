"""動態近音偵測模組：透過中文拼音與台灣常見模糊音比對，找出疑似被聽錯的占星術語。"""

from dataclasses import dataclass
from functools import lru_cache
import re
from typing import Iterable

from pypinyin import Style, lazy_pinyin

from src.config import ASTROLOGY_TERMS, COMMON_CORRECTIONS, PHONETIC_IGNORE_WORDS

_HANZI_CHUNK_RE = re.compile(r"[\u4e00-\u9fff]+")

# 常見虛詞/助詞（用於過濾 3 字視窗跨詞邊界黏著，如「凱隆的」「凱隆是」）
_FUNCTION_CHARS = frozenset("的了著是在跟和與就都也嗎呢啊吧")

# 聲母相近音群（用於 2 字詞嚴格同韻母條件下的聲母混淆比對）
_INITIAL_CONFUSION_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"b", "p", "f", "m"}),
    frozenset({"d", "t", "n", "l"}),
    frozenset({"g", "k", "h"}),
    frozenset({"j", "q", "x"}),
    frozenset({"z", "c", "s"}),
    frozenset({"f", "h"}),
)


@dataclass(frozen=True)
class PhoneticCandidate:
    """命中近音比對的候選詞資訊。"""

    matched_text: str
    target_term: str
    matched_pinyin: tuple[str, ...]
    target_pinyin: tuple[str, ...]
    exact_match: bool


@dataclass(frozen=True)
class _IndexedTerm:
    """詞庫快取項目。"""

    match_key: str
    display_term: str
    length: int
    norm_pinyin: tuple[str, ...]


def normalize_syllable(syllable: str) -> str:
    """將單一無聲調拼音正規化為台灣華語常見模糊音形式。"""
    s = syllable.lower().strip()
    if not s:
        return s

    # 平翹舌正規化：zh/ch/sh -> z/c/s
    if s.startswith(("zh", "ch", "sh")):
        s = s[0] + s[2:]

    # 前後鼻音正規化：ang/eng/ing -> an/en/in
    if s.endswith(("ang", "eng", "ing")):
        s = s[:-1]

    return s


def text_to_norm_pinyin(text: str) -> tuple[str, ...]:
    """將中文詞彙轉換為正規化拼音元組。"""
    raw_syllables = lazy_pinyin(text, style=Style.NORMAL)
    return tuple(normalize_syllable(syl) for syl in raw_syllables)


def _levenshtein(a: str, b: str) -> int:
    """計算兩字串的 Levenshtein 編輯距離。"""
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)

    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _split_initial_final(syllable: str) -> tuple[str, str]:
    """拆分正規化拼音的聲母與韻母。"""
    if not syllable:
        return "", ""
    if syllable[0] in "bpmfdtnlgkhjqxzcsryw":
        return syllable[0], syllable[1:]
    return "", syllable


def _is_close_syllable(a: str, b: str) -> bool:
    """判斷兩音節是否為「同韻母且聲母屬於相近音群」。"""
    if a == b:
        return True
    init_a, fin_a = _split_initial_final(a)
    init_b, fin_b = _split_initial_final(b)
    if not fin_a or fin_a != fin_b:
        return False
    return any(init_a in grp and init_b in grp for grp in _INITIAL_CONFUSION_GROUPS)


def _is_phonetic_match(src: tuple[str, ...], tgt: tuple[str, ...]) -> tuple[bool, bool, int]:
    """
    判斷兩組同長拼音是否達到近音門檻。
    - 3 字詞：完全同音，或至少 2 個音節完全相同且第 3 個音節編輯距離 ≤ 2。
    - 2 字詞：僅保留完全同音（避免日常 2 字詞大量誤報誘導模型硬改）。
    回傳 (是否命中, 是否完全同音, 總編輯距離)。
    """
    if len(src) != len(tgt) or len(src) not in (2, 3):
        return False, False, 999

    if src == tgt:
        return True, True, 0

    if len(src) == 3:
        same_count = sum(1 for s_syl, t_syl in zip(src, tgt) if s_syl == t_syl)
        if same_count < 2:
            return False, False, 999
        dist = sum(_levenshtein(s_syl, t_syl) for s_syl, t_syl in zip(src, tgt))
        if dist <= 2:
            return True, False, dist
        return False, False, 999

    return False, False, 999


@lru_cache(maxsize=1)
def _build_term_index() -> tuple[_IndexedTerm, ...]:
    """從 ASTROLOGY_TERMS 建立 2~3 字詞與常見詞根的拼音快取索引。"""
    entries: list[_IndexedTerm] = []
    seen_pairs: set[tuple[str, str]] = set()

    def _add_entry(match_key: str, display_term: str) -> None:
        if len(match_key) not in (2, 3):
            return
        pair = (match_key, display_term)
        if pair in seen_pairs:
            return
        seen_pairs.add(pair)
        entries.append(
            _IndexedTerm(
                match_key=match_key,
                display_term=display_term,
                length=len(match_key),
                norm_pinyin=text_to_norm_pinyin(match_key),
            )
        )

    for term in ASTROLOGY_TERMS:
        clean_term = term.strip()
        if not clean_term:
            continue
        _add_entry(clean_term, clean_term)

        # 將 3 字術語的常見 2 字詞根納入比對（例如「四分相」->「四分」）
        if len(clean_term) == 3 and clean_term.endswith(("相", "星", "座")):
            root = clean_term[:2]
            if root not in ASTROLOGY_TERMS:
                _add_entry(root, clean_term)

    return tuple(entries)


@lru_cache(maxsize=1)
def _excluded_words() -> frozenset[str]:
    """不參與近音提示的排除詞集合（既有術語、常見簡稱、已知固定校正詞與忽略詞）。"""
    excluded: set[str] = set(ASTROLOGY_TERMS)
    for term in ASTROLOGY_TERMS:
        clean_term = term.strip()
        if len(clean_term) == 3 and clean_term.endswith(("相", "星", "座")):
            excluded.add(clean_term[:2])
    excluded.update(COMMON_CORRECTIONS.keys())
    excluded.update(COMMON_CORRECTIONS.values())
    excluded.update(PHONETIC_IGNORE_WORDS)
    return frozenset(excluded)


def _should_skip_window(sub_text: str, excluded: set[str]) -> bool:
    """過濾排除詞與跨詞邊界黏著（如開頭/結尾為助詞，或子詞已屬於固定校正詞）。"""
    if sub_text in excluded:
        return True
    if sub_text[0] in _FUNCTION_CHARS or sub_text[-1] in _FUNCTION_CHARS:
        return True
    if len(sub_text) == 3 and (sub_text[:2] in COMMON_CORRECTIONS or sub_text[1:] in COMMON_CORRECTIONS):
        return True
    return False


def find_phonetic_candidates(
    texts: str | Iterable[str],
    ignore_words: Iterable[str] | None = None,
) -> list[PhoneticCandidate]:
    """
    掃描單句或多句字幕，回傳去重後的疑似近音錯字候選清單。
    """
    if isinstance(texts, str):
        text_list = [texts]
    else:
        text_list = list(texts)

    term_index = _build_term_index()
    excluded = set(_excluded_words())
    if ignore_words:
        excluded.update(ignore_words)

    candidates: list[PhoneticCandidate] = []
    seen_pairs: set[tuple[str, str]] = set()

    for sentence in text_list:
        for chunk in _HANZI_CHUNK_RE.findall(sentence):
            chunk_len = len(chunk)
            if chunk_len < 2:
                continue

            chunk_pinyin = text_to_norm_pinyin(chunk)

            # 優先比對 3 字視窗，再比對 2 字視窗
            for window_len in (3, 2):
                if chunk_len < window_len:
                    continue
                for start in range(chunk_len - window_len + 1):
                    sub_text = chunk[start : start + window_len]
                    if _should_skip_window(sub_text, excluded):
                        continue

                    sub_pinyin = chunk_pinyin[start : start + window_len]
                    window_matches: list[tuple[bool, int, _IndexedTerm]] = []
                    for entry in term_index:
                        if entry.length != window_len:
                            continue
                        matched, exact, dist = _is_phonetic_match(sub_pinyin, entry.norm_pinyin)
                        if matched:
                            window_matches.append((exact, dist, entry))

                    if not window_matches:
                        continue

                    # 若有完全同音目標，只保留完全同音；否則取編輯距離最小的最多 2 個目標
                    exact_matches = [m for m in window_matches if m[0]]
                    selected = exact_matches if exact_matches else sorted(window_matches, key=lambda x: x[1])[:2]

                    for exact, _, entry in selected:
                        pair = (sub_text, entry.display_term)
                        if pair in seen_pairs:
                            continue
                        seen_pairs.add(pair)
                        candidates.append(
                            PhoneticCandidate(
                                matched_text=sub_text,
                                target_term=entry.display_term,
                                matched_pinyin=sub_pinyin,
                                target_pinyin=entry.norm_pinyin,
                                exact_match=exact,
                            )
                        )

    return candidates


def format_phonetic_hint(candidates: list[PhoneticCandidate]) -> str:
    """將近音候選清單格式化為插入 Prompt 的提示段落。"""
    if not candidates:
        return ""

    lines = ["【疑似同音誤判提醒（僅供參考，須依上下文判斷）】："]
    for c in candidates:
        lines.append(f"- 「{c.matched_text}」發音接近「{c.target_term}」")
    lines.append(
        "⚠️ 請依前後文語意判斷：若該處確實是在講占星概念但被聽錯，請修正；若原本就是正常日常用語，請維持原字，嚴禁硬改。"
    )
    return "\n".join(lines)
