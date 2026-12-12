"""data/raw의 VTT를 60초 창 파일로 바꾼다 (KB에서 창 하나 = 청크 하나).

출력: data/windows/<별칭>_<시작초>.txt  (+ .txt.metadata.json)
  1행: [ai-01 12:00–13:00] <영상 제목>
  이후: [12:03] 정리된 자막 한 줄   (영상 전체 기준 절대 시각)
"""
from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

from vkb_common import ROOT, WINDOW_SEC, fmt_ts, load_videos

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "windows"

TIMING_RE = re.compile(r"^(\d+:)?(\d{2}):(\d{2})[.,](\d{3}) -->")
TAG_RE = re.compile(r"<[^>]+>")
NOISE_RE = re.compile(r"^\[(음악|박수|웃음|Music|Applause|Laughter)\]$", re.I)


def _sec(m: re.Match) -> float:
    h = int(m.group(1)[:-1]) if m.group(1) else 0
    return h * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000


def parse_vtt(text: str) -> list[tuple[float, str]]:
    """VTT를 (큐 시작초, 정리된 줄) 목록으로. 태그·잡음 표기·롤링 중복을 없앤다."""
    # 타이밍 줄이 새 큐를 시작한다(빈 줄로 나누면 큐 안의 빈 줄 때문에 시각이 어긋난다).
    cues: list[tuple[float, list[str]]] = []
    for ln in text.splitlines():
        m = TIMING_RE.match(ln.strip())
        if m:
            cues.append((_sec(m), []))
        elif cues:
            cues[-1][1].append(ln)
    out: list[tuple[float, str]] = []
    last = ""
    for t, body in cues:
        for ln in body:
            clean = re.sub(r"\s+", " ", html.unescape(TAG_RE.sub("", ln))).strip().lstrip(">").strip()
            if not clean or NOISE_RE.match(clean):
                continue
            if clean == last:
                continue  # 롤링 자막: 앞 큐의 줄이 다시 나온 것
            full = clean
            if last and clean.startswith(last):
                clean = clean[len(last):].strip()  # 누적형 자막: 겹치는 접두 제거
            last = full
            if clean:
                out.append((t, clean))
    return out


def build_windows(alias: str, meta: dict, cues: list[tuple[float, str]]) -> dict[int, list[str]]:
    wins: dict[int, list[str]] = {}
    for t, line in cues:
        start = int(t // WINDOW_SEC) * WINDOW_SEC
        wins.setdefault(start, []).append(f"[{fmt_ts(t)}] {line}")
    return wins


def write_windows(alias: str, meta: dict, wins: dict[int, list[str]], out: Path) -> int:
    dur = meta.get("duration_sec") or 0
    n = 0
    for start, lines in sorted(wins.items()):
        end = min(start + WINDOW_SEC, dur) if dur else start + WINDOW_SEC
        end = max(end, start + 1)
        header = f"[{alias} {fmt_ts(start)}–{fmt_ts(end)}] {meta.get('title', '')}"
        name = f"{alias}_{start}.txt"
        (out / name).write_text(header + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
        attrs = {"video": alias, "collection": meta["collection"], "start_sec": start, "end_sec": end}
        (out / f"{name}.metadata.json").write_text(json.dumps({"metadataAttributes": attrs}), encoding="utf-8")
        n += 1
    return n


def main() -> None:
    videos = load_videos()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    total = 0
    for alias, meta in videos.items():
        vtt = RAW / meta["vtt"]
        cues = parse_vtt(vtt.read_text(encoding="utf-8"))
        n = write_windows(alias, meta, build_windows(alias, meta, cues), OUT)
        total += n
        print(f"{alias}: 큐 {len(cues)}줄 → 창 {n}개")
    print(f"합계 창 {total}개 → {OUT}")


if __name__ == "__main__":
    main()
