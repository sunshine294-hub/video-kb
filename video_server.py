"""MCP 서버 video-kb: 유튜브 자막 지식베이스(Bedrock KB) 근거 검색 도구.

도구는 근거만 돌려준다. 답은 호스트 모델이 쓰고, 돌려받은 start로 인용한다.
"""
from __future__ import annotations

import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from vkb_common import (
    CUE_LINE_RE,
    HEADER_RE,
    ROOT,
    WINDOW_NAME_RE,
    WINDOW_SEC,
    fmt_ts,
    load_videos,
    parse_ts,
    youtube_url,
)


def _load_env() -> None:
    env = ROOT / ".env"
    if env.exists():
        for ln in env.read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()
mcp = FastMCP("video-kb")
_client = None


def _bedrock():
    global _client
    if _client is None:
        import boto3

        _client = boto3.client("bedrock-agent-runtime", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    return _client


def _windows_dir() -> Path:
    return ROOT / "data" / "windows"


def _passage(r: dict, videos: dict) -> dict | None:
    text = (r.get("content") or {}).get("text", "")
    uri = ((r.get("location") or {}).get("s3Location") or {}).get("uri", "")
    meta = r.get("metadata") or {}
    lines = text.splitlines()
    m = HEADER_RE.match(lines[0]) if lines else None
    if m:
        video, start_sec, end_sec = m.group(1), parse_ts(m.group(2)), parse_ts(m.group(3))
        body = "\n".join(lines[1:])
    else:
        n = WINDOW_NAME_RE.search(uri)
        if not n:
            return None
        video, start_sec = n.group(1), int(n.group(2))
        end_sec = int(float(meta.get("end_sec", start_sec + WINDOW_SEC)))
        body = text
    v = videos.get(video, {})
    return {
        "video": video,
        "start": fmt_ts(start_sec),
        "end": fmt_ts(end_sec),
        "start_sec": start_sec,
        "end_sec": end_sec,
        "url": youtube_url(v.get("youtube_id", ""), start_sec) if v else "",
        "title": v.get("title", ""),
        "text": body.strip(),
        "score": round(float(r.get("score", 0.0)), 4),
    }


def search(client, kb_id: str, query: str, top_k: int = 5, video: str | None = None,
           collection: str | None = None, mode: str = "metadata") -> dict:
    if not query or not query.strip():
        raise ToolError("query가 비어 있습니다.")
    if not 1 <= int(top_k) <= 10:
        raise ToolError("top_k는 1~10이어야 합니다.")
    videos = load_videos()
    if video and video not in videos:
        raise ToolError(f"모르는 영상 별칭입니다: {video}. list_videos로 확인하세요.")
    key, value = ("video", video) if video else (("collection", collection) if collection else (None, None))
    cfg: dict = {"numberOfResults": int(top_k)}
    if key and mode == "metadata":
        cfg["filter"] = {"equals": {"key": key, "value": value}}
    elif key:
        cfg["numberOfResults"] = 100
    try:
        resp = client.retrieve(
            knowledgeBaseId=kb_id,
            retrievalQuery={"text": query},
            retrievalConfiguration={"vectorSearchConfiguration": cfg},
        )
    except Exception as e:  # botocore ClientError 등: 계정 정보·스택 없이 한 줄로
        code = getattr(e, "response", {}).get("Error", {}).get("Code", type(e).__name__)
        raise ToolError(f"지식베이스 검색 실패({code}). 잠시 후 다시 시도하세요.") from None
    passages = []
    for r in resp.get("retrievalResults", []):
        p = _passage(r, videos)
        if not p:
            continue
        if key and mode != "metadata":
            pv = videos.get(p["video"], {})
            if (key == "video" and p["video"] != value) or (key == "collection" and pv.get("collection") != value):
                continue
        passages.append(p)
        if len(passages) >= int(top_k):
            break
    return {"filter_mode": "postfilter" if (key and mode != "metadata") else "metadata", "passages": passages}


def _read_cues(alias: str, window_start: int) -> list[tuple[int, str]]:
    f = _windows_dir() / f"{alias}_{window_start}.txt"
    if not f.exists():
        return []
    out = []
    for ln in f.read_text(encoding="utf-8").splitlines()[1:]:
        m = CUE_LINE_RE.match(ln)
        if m:
            out.append((parse_ts(m.group(1)), m.group(2)))
    return out


def source(video: str, start: str) -> dict:
    videos = load_videos()
    if video not in videos:
        raise ToolError(f"모르는 영상 별칭입니다: {video}")
    try:
        t = parse_ts(start)
    except ValueError as e:
        raise ToolError(str(e)) from None
    dur = int(videos[video].get("duration_sec") or 0)
    if dur and t > dur:
        raise ToolError(f"영상 길이({fmt_ts(dur)}) 밖의 시각입니다: {start}")
    wins = {((t + d) // WINDOW_SEC) * WINDOW_SEC for d in (-10, 0, 10) if t + d >= 0}
    cues = sorted(c for w in wins for c in _read_cues(video, w))
    near = [c for c in cues if abs(c[0] - t) <= 10]
    if not near:
        raise ToolError("이 시각 근처(±10초)에 자막이 없습니다.")
    near.sort(key=lambda c: (abs(c[0] - t), c[0]))
    picked = sorted(near[:3])
    return {
        "video": video,
        "start_sec": picked[0][0],
        "end_sec": picked[-1][0] + 10,
        "url": youtube_url(videos[video]["youtube_id"], picked[0][0]),
        "cues": [{"t": fmt_ts(s), "text": x} for s, x in picked],
    }


@mcp.tool()
def search_videos(query: str, top_k: int = 5, video: str | None = None, collection: str | None = None) -> dict:
    """유튜브 자막 지식베이스에서 질문과 관련된 근거 문단(60초 창)을 찾는다.

    근거 문단만 돌려준다. 답은 직접 쓰고, 돌려받은 문단의 video와 start로
    [별칭 시각](url) 형식으로 인용하라. 예: [ai-01 18:00](https://youtu.be/...?t=1080)
    query는 대상 영상의 자막 언어로 쓴다(list_videos의 lang). 언어가 섞인 컬렉션이면
    한국어와 영어로 한 번씩 검색한다. video(별칭) 또는 collection으로 범위를 좁힐 수 있다.
    """
    return search(_bedrock(), os.environ["KB_ID"], query, top_k, video, collection,
                  os.environ.get("VIDEO_FILTER_MODE", "metadata"))


@mcp.tool()
def show_source(video: str, start: str) -> dict:
    """인용한 시각 주변(±10초)의 실제 자막 줄을 최대 3개 보여 준다. "정말 그렇게 말했나?"를 확인할 때 쓴다.

    start는 'm:ss' 또는 'h:mm:ss'. 돌려받은 start_sec~end_sec 구간도 인용에 쓸 수 있다.
    """
    return source(video, start)


@mcp.tool()
def list_videos(collection: str | None = None) -> dict:
    """등록된 영상 목록(별칭, 제목, 채널, 길이, 자막 언어, URL)을 돌려준다."""
    vids = load_videos()
    rows = [
        {"video": a, "title": v["title"], "channel": v["channel"], "duration": fmt_ts(v["duration_sec"]),
         "lang": v["lang"], "collection": v["collection"], "url": v["url"]}
        for a, v in vids.items() if not collection or v["collection"] == collection
    ]
    return {"videos": rows}


if __name__ == "__main__":
    mcp.run()
