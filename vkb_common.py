"""video-kb 공통 규약: 시각 형식, 헤더·인용 정규식, 영상 등록부(videos.json)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parent)
VIDEOS_PATH = ROOT / "videos.json"
WINDOWS_DIR = ROOT / "data" / "windows"

ALIAS_RE = re.compile(r"^[a-z]+-\d{2}$")
_TS = r"(?:\d+:)?\d{1,2}:\d{2}"
HEADER_RE = re.compile(rf"^\[([a-z]+-\d{{2}}) ({_TS})–({_TS})\]")
CITE_RE = re.compile(rf"\[([a-z]+-\d{{2}}) ({_TS})\]")
WINDOW_NAME_RE = re.compile(r"([a-z]+-\d{2})_(\d+)\.txt$")
CUE_LINE_RE = re.compile(rf"^\[({_TS})\] (.*)$")
WINDOW_SEC = 60


def parse_ts(ts: str) -> int:
    """'12:34' -> 754, '1:02:15' -> 3735. 형식이 틀리면 ValueError."""
    if not re.fullmatch(_TS, ts or ""):
        raise ValueError(f"시각 형식이 아닙니다: {ts!r}")
    parts = [int(p) for p in ts.split(":")]
    if any(p >= 60 for p in parts[1:]):
        raise ValueError(f"분·초는 60 미만이어야 합니다: {ts!r}")
    sec = 0
    for p in parts:
        sec = sec * 60 + p
    return sec


def fmt_ts(sec: float) -> str:
    """754 -> '12:34', 3735 -> '1:02:15' (1시간 미만 m:ss, 이상 h:mm:ss)."""
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def youtube_url(youtube_id: str, start_sec: int) -> str:
    return f"https://youtu.be/{youtube_id}?t={int(start_sec)}"


def load_videos(path: Path | None = None) -> dict:
    p = path or VIDEOS_PATH
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))
