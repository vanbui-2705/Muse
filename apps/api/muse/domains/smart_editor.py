from __future__ import annotations

import re
from typing import Any, Literal

from muse.domains.common import ValidationDomainError
from muse.domains.production import ManifestSubtitleCue

ReframeLayoutMode = Literal["blur_canvas_16x9", "split_top_bottom", "center_crop"]

_TIME_PART = r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[,.](\d{1,3})"
_TIMECODE_ARROW_RE = re.compile(rf"^\s*{_TIME_PART}\s*-->\s*{_TIME_PART}")
_INLINE_STAMP_RE = re.compile(r"^\s*\[?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]?\s+(.+)$")

_HOOK_KEYWORDS = (
    "sai lầm",
    "bí mật",
    "bí quyết",
    "tại sao",
    "vì sao",
    "đừng",
    "quy tắc",
    "sự thật",
    "nhưng",
    "ít người biết",
    "quan trọng nhất",
    "3 bước",
    "ba bước",
    "cách ",
    "mẹo ",
    "mistake",
    "secret",
    "why ",
    "never ",
    "truth",
)


def _parts_to_ms(h: str | None, m: str, s: str, frac: str) -> int:
    hours = int(h) if h else 0
    mins = int(m)
    secs = int(s)
    ms = int(frac.ljust(3, "0")[:3])
    return ((hours * 3600 + mins * 60 + secs) * 1000) + ms


def parse_srt_or_vtt_cues(
    raw_text: str,
    *,
    max_words_per_cue: int = 7,
) -> list[ManifestSubtitleCue]:
    """Parses .srt, .vtt, or timestamped lines `[MM:SS] text` into Shorts-ready ManifestSubtitleCues (0 AI tokens)."""
    cleaned = raw_text.replace("\ufeff", "").replace("\r\n", "\n").strip()
    if not cleaned:
        return []

    raw_blocks: list[tuple[int, int, str]] = []
    lines = cleaned.split("\n")
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i].strip()
        if not line or line.upper().startswith("WEBVTT") or line.isdigit():
            i += 1
            continue

        m_arrow = _TIMECODE_ARROW_RE.match(line)
        if m_arrow:
            start_ms = _parts_to_ms(m_arrow.group(1), m_arrow.group(2), m_arrow.group(3), m_arrow.group(4))
            end_ms = _parts_to_ms(m_arrow.group(5), m_arrow.group(6), m_arrow.group(7), m_arrow.group(8))
            i += 1
            text_lines: list[str] = []
            while i < n and lines[i].strip() and not _TIMECODE_ARROW_RE.match(lines[i].strip()):
                # Skip numeric cue index if immediately preceding next arrow
                if lines[i].strip().isdigit() and (i + 1 < n and _TIMECODE_ARROW_RE.match(lines[i + 1].strip())):
                    break
                stripped_tags = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if stripped_tags:
                    text_lines.append(stripped_tags)
                i += 1
            joined = " ".join(text_lines).strip()
            if joined and end_ms > start_ms:
                raw_blocks.append((start_ms, end_ms, joined))
            continue

        m_inline = _INLINE_STAMP_RE.match(line)
        if m_inline:
            start_ms = _parts_to_ms(m_inline.group(1), m_inline.group(2), m_inline.group(3), "000")
            txt = m_inline.group(4).strip()
            est_dur = max(1800, round((len(txt.split()) / 2.3) * 1000))
            raw_blocks.append((start_ms, start_ms + est_dur, txt))
        i += 1

    # Fix overlapping inline timestamps if generated from `[MM:SS]`
    for idx in range(len(raw_blocks) - 1):
        s_cur, e_cur, t_cur = raw_blocks[idx]
        s_nxt = raw_blocks[idx + 1][0]
        if e_cur > s_nxt > s_cur:
            raw_blocks[idx] = (s_cur, s_nxt, t_cur)

    # Split long blocks into crisp <= max_words_per_cue chunks for Shorts readability
    cues: list[ManifestSubtitleCue] = []
    cue_idx = 1
    for s_ms, e_ms, txt in raw_blocks:
        words = [w for w in txt.split() if w]
        if not words:
            continue
        chunks = [words[j : j + max_words_per_cue] for j in range(0, len(words), max_words_per_cue)]
        total_dur = max(200, e_ms - s_ms)
        total_words = len(words)
        cursor = s_ms
        for c_i, chunk in enumerate(chunks):
            if c_i == len(chunks) - 1:
                c_end = max(cursor + 120, e_ms)
            else:
                share = max(120, round(total_dur * (len(chunk) / total_words)))
                c_end = min(e_ms, cursor + share)
            if c_end > cursor:
                cues.append(
                    ManifestSubtitleCue(
                        index=cue_idx,
                        start_ms=cursor,
                        end_ms=c_end,
                        text=" ".join(chunk)[:120],
                    )
                )
                cue_idx += 1
                cursor = c_end

    return cues


def score_highlight_windows_zero_token(
    cues: list[ManifestSubtitleCue],
    *,
    min_sec: int = 15,
    max_sec: int = 55,
    max_clips: int = 5,
    min_gap_sec: int = 12,
) -> list[dict[str, Any]]:
    """Deterministic 0-token highlight detector scoring candidate Shorts segments by hook, stats & pacing."""
    if not cues:
        raise ValidationDomainError("empty_transcript_cues", "Không tìm thấy mốc thời gian hợp lệ trong nội dung .srt/.vtt.")
    if min_sec < 5 or max_sec > 90 or min_sec >= max_sec:
        raise ValidationDomainError("invalid_window_bounds", "Khoảng thời lượng clip phải nằm trong [5s .. 90s] và min < max.")

    min_ms = min_sec * 1000
    max_ms = max_sec * 1000
    candidates: list[dict[str, Any]] = []

    n = len(cues)
    for i in range(n):
        start_ms = cues[i].start_ms
        # Strongly prefer starting cleanly at sentence boundaries or after a >= 450ms natural pause (never mid-sentence!)
        if i == 0 or cues[i - 1].text.rstrip().endswith((".", "?", "!", ":")) or (start_ms - cues[i - 1].end_ms >= 450):
            boundary_bonus = 22.0
        else:
            boundary_bonus = -10.0

        collected_texts: list[str] = []
        for j in range(i, n):
            collected_texts.append(cues[j].text)
            end_ms = cues[j].end_ms
            dur_ms = end_ms - start_ms
            if dur_ms < min_ms:
                continue
            if dur_ms > max_ms:
                break

            full_text = " ".join(collected_texts)
            opening_text = " ".join(collected_texts[:3]).lower()
            words_count = len(full_text.split())
            wpm = (words_count / max(dur_ms / 1000.0, 1.0)) * 60.0

            score = 45.0 + boundary_bonus
            reasons: list[str] = []

            if "?" in opening_text:
                score += 18.0
                reasons.append("Mở đầu bằng câu hỏi kích thích tò mò")
            matched_hooks = [kw.strip() for kw in _HOOK_KEYWORDS if kw in opening_text]
            if matched_hooks:
                score += min(20.0, 10.0 * len(matched_hooks))
                reasons.append(f"Chứa tín hiệu Hook ('{matched_hooks[0]}')")
            if re.search(r"\d+", full_text):
                score += 10.0
                reasons.append("Có con số / dẫn chứng cụ thể")
            if 105.0 <= wpm <= 175.0:
                score += 10.0
                reasons.append(f"Nhịp nói chuẩn Shorts ({round(wpm)} từ/phút)")
            if cues[j].text.rstrip().endswith((".", "?", "!")):
                score += 6.0

            candidates.append(
                {
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "duration_seconds": round(dur_ms / 1000.0, 1),
                    "hook_preview": " ".join(collected_texts[:2])[:140],
                    "transcript_excerpt": full_text[:360],
                    "score": round(min(99.5, score), 1),
                    "reasons": reasons or ["Đoạn thoại liền mạch phù hợp khung thời lượng Shorts"],
                }
            )

    # Fallback if total transcript is shorter than min_sec: return the whole transcript as 1 clip
    if not candidates:
        full = " ".join(c.text for c in cues)
        return [
            {
                "start_ms": cues[0].start_ms,
                "end_ms": cues[-1].end_ms,
                "duration_seconds": round((cues[-1].end_ms - cues[0].start_ms) / 1000.0, 1),
                "hook_preview": cues[0].text[:140],
                "transcript_excerpt": full[:360],
                "score": 75.0,
                "reasons": ["Toàn bộ đoạn phụ đề ngắn gọn, lấy trọn 1 clip Shorts"],
            }
        ]

    # Non-maximum suppression so top clips do not overlap
    candidates.sort(key=lambda x: x["score"], reverse=True)
    selected: list[dict[str, Any]] = []
    min_gap_ms = min_gap_sec * 1000
    for cand in candidates:
        overlaps = any(
            not (cand["end_ms"] + min_gap_ms <= s["start_ms"] or cand["start_ms"] >= s["end_ms"] + min_gap_ms)
            for s in selected
        )
        if not overlaps:
            selected.append(cand)
            if len(selected) >= max_clips:
                break

    selected.sort(key=lambda x: x["start_ms"])
    return selected


def solve_non_silent_intervals(
    *,
    total_duration_ms: int,
    silence_ranges_ms: list[tuple[int, int]],
    pad_ms: int = 80,
    min_keep_ms: int = 180,
) -> list[tuple[int, int]]:
    """Computes speech intervals `[start_ms, end_ms]` to retain after cutting dead-air silences."""
    if total_duration_ms <= 0 or not silence_ranges_ms:
        return [(0, max(total_duration_ms, 1))]

    # Shrink each silence range by pad_ms on both ends so consonant starts/ends aren't clipped
    effective_silences: list[tuple[int, int]] = []
    for s_start, s_end in sorted(silence_ranges_ms):
        adj_s = max(0, s_start + pad_ms)
        adj_e = min(total_duration_ms, s_end - pad_ms)
        if adj_e - adj_s >= 200:
            effective_silences.append((adj_s, adj_e))

    if not effective_silences:
        return [(0, total_duration_ms)]

    keep: list[tuple[int, int]] = []
    cursor = 0
    for s_start, s_end in effective_silences:
        if s_start - cursor >= min_keep_ms:
            keep.append((cursor, s_start))
        cursor = max(cursor, s_end)
    if total_duration_ms - cursor >= min_keep_ms:
        keep.append((cursor, total_duration_ms))

    return keep or [(0, total_duration_ms)]


def slice_and_rebase_cues(
    cues: list[ManifestSubtitleCue],
    *,
    clip_start_ms: int,
    clip_end_ms: int,
) -> list[ManifestSubtitleCue]:
    """Filters cues overlapping `[clip_start_ms, clip_end_ms]` and shifts timestamps to 0-based clip timeline."""
    rebased: list[ManifestSubtitleCue] = []
    idx = 1
    for c in cues:
        if c.end_ms <= clip_start_ms or c.start_ms >= clip_end_ms:
            continue
        new_s = max(0, c.start_ms - clip_start_ms)
        new_e = min(clip_end_ms - clip_start_ms, c.end_ms - clip_start_ms)
        if new_e - new_s >= 100:
            rebased.append(ManifestSubtitleCue(index=idx, start_ms=new_s, end_ms=new_e, text=c.text))
            idx += 1
    return rebased
