#!/usr/bin/env python3
"""Stop 훅: 이번 턴에 search_videos를 불렀다면, 마지막 답에 유효한 인용이 있어야 끝낼 수 있다.

유효한 인용 = [별칭 시각] 에서 별칭이 videos.json에 있고, 시각이 이번 턴 search_videos /
show_source 결과 중 하나의 [start_sec-5, end_sec+5] 안에 드는 것.
exit 2 + stderr 로 막으면 Claude Code가 그 내용을 Claude에게 돌려준다.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

PROJECT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(PROJECT))

from vkb_common import CITE_RE, load_videos, parse_ts  # noqa: E402

SEARCH = "mcp__video-kb__search_videos"
SOURCE = "mcp__video-kb__show_source"
PREFIX = "검색 결과에 있는 영상·시각으로만"
MAX_BLOCKS = 2
SLACK = 5


class ParseError(Exception):
    pass


def log(msg: str) -> None:
    p = PROJECT / ".claude" / "hook.log"
    with p.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} require-citations: {msg}\n")


def blocks(msg: dict) -> list:
    c = (msg or {}).get("content")
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    return c if isinstance(c, list) else []


def texts(line: dict) -> list[str]:
    return [b.get("text", "") for b in blocks(line.get("message")) if isinstance(b, dict) and b.get("type") == "text"]


def is_feedback(line: dict) -> bool:
    if line.get("isMeta"):
        return True
    return any(PREFIX in t or "Stop hook feedback" in t for t in texts(line))


def is_turn_start(line: dict) -> bool:
    return line.get("type") == "user" and bool(texts(line)) and not is_feedback(line)


def read_transcript(path: str) -> list[dict]:
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if ln:
                    out.append(json.loads(ln))
    except (OSError, json.JSONDecodeError) as e:
        raise ParseError(f"transcript를 읽을 수 없음: {e}") from None
    return out


def result_payload(block: dict) -> dict:
    c = block.get("content")
    if isinstance(c, list):
        t = next((b.get("text") for b in c if isinstance(b, dict) and b.get("type") == "text"), None)
    else:
        t = c
    if not isinstance(t, str):
        raise ParseError("tool_result에 text 블록이 없음")
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        raise ParseError("tool_result가 JSON이 아님") from None
    if isinstance(data, dict) and "result" in data and isinstance(data["result"], dict):
        data = data["result"]  # 일부 MCP 클라이언트의 구조화 출력 래퍼
    if not isinstance(data, dict):
        raise ParseError("tool_result JSON이 객체가 아님")
    return data


def analyze(lines: list[dict]) -> dict:
    """이번 턴의 검색 여부, 허용 범위, 마지막 답을 뽑는다."""
    start = max((i for i, ln in enumerate(lines) if is_turn_start(ln)), default=-1)
    turn = lines[start + 1:]
    start_line = lines[start] if start >= 0 else {}
    turn_key = start_line.get("uuid") or start_line.get("timestamp") or str(start)
    names: dict[str, str] = {}
    for ln in turn:
        if ln.get("type") == "assistant":
            for b in blocks(ln.get("message")):
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in (SEARCH, SOURCE):
                    names[b.get("id")] = b["name"]
    ranges: list[tuple[str, int, int]] = []
    searches = errors = 0
    for ln in turn:
        if ln.get("type") != "user":
            continue
        for b in blocks(ln.get("message")):
            if not (isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in names):
                continue
            name = names[b["tool_use_id"]]
            if name == SEARCH:
                searches += 1
            if b.get("is_error"):
                errors += name == SEARCH
                continue
            data = result_payload(b)
            items = data.get("passages") if name == SEARCH else [data]
            if not isinstance(items, list):
                raise ParseError("passages가 목록이 아님")
            for p in items:
                try:
                    ranges.append((p["video"], int(p["start_sec"]), int(p["end_sec"])))
                except (KeyError, TypeError, ValueError):
                    raise ParseError("결과에 video/start_sec/end_sec가 없음") from None
    last_user = max((i for i, ln in enumerate(lines) if ln.get("type") == "user"), default=-1)
    answer = "\n".join(t for ln in lines[last_user + 1:] if ln.get("type") == "assistant" for t in texts(ln))
    called = SEARCH in names.values()
    return {"called": called, "searches": searches, "errors": errors, "ranges": ranges,
            "answer": answer, "turn_key": turn_key}


def check(answer: str, ranges, videos: dict, presence: bool) -> list[str]:
    cites = CITE_RE.findall(answer)
    if not cites:
        return ["(인용 없음)"]
    bad = []
    for alias, ts in cites:
        if alias not in videos:
            bad.append(f"[{alias} {ts}] 모르는 별칭")
            continue
        if presence:
            continue
        try:
            t = parse_ts(ts)
        except ValueError:
            bad.append(f"[{alias} {ts}] 시각 형식 오류")
            continue
        if not any(v == alias and s - SLACK <= t <= e + SLACK for v, s, e in ranges):
            bad.append(f"[{alias} {ts}] 검색 결과 범위 밖")
    return bad


def state_update(session: str, turn_key: str, blocked: bool) -> int:
    d = PROJECT / ".claude" / "state"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"cite-{session}.json"
    try:
        st = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        st = {}
    if st.get("turn_start_uuid") != turn_key:
        st = {"turn_start_uuid": turn_key, "blocks": 0}
    if blocked:
        st["blocks"] += 1
    p.write_text(json.dumps(st), encoding="utf-8")
    return st["blocks"]


def main() -> int:
    hook = json.load(sys.stdin)
    session = str(hook.get("session_id") or "unknown")
    presence = os.environ.get("CITE_HOOK_MODE") == "presence"
    try:
        info = analyze(read_transcript(hook["transcript_path"]))
    except (ParseError, KeyError) as e:
        print(f"{PREFIX} 끝낼 수 있습니다: 인용 검사기가 대화 기록을 해석하지 못했습니다({e}).", file=sys.stderr)
        log(f"해석 실패 → 차단: {e}")
        return 2
    if not info["called"]:
        return 0
    if info["searches"] and info["errors"] == info["searches"]:
        log("이번 턴 검색이 모두 오류 → 통과")
        return 0
    answer = hook.get("last_assistant_message") or info["answer"]
    bad = check(answer, info["ranges"], load_videos(), presence)
    if not bad:
        state_update(session, info["turn_key"], blocked=False)
        return 0
    if state_update(session, info["turn_key"], blocked=True) > MAX_BLOCKS:
        log(f"인용 강제 실패(같은 턴 {MAX_BLOCKS}회 차단 후 통과): {', '.join(bad)}")
        return 0
    print(f"{PREFIX} 인용해야 끝낼 수 있습니다: {', '.join(bad)}. "
          "search_videos 결과의 start로 [별칭 m:ss](url) 형식 인용을 붙여 다시 답하세요.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
