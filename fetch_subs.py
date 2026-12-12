"""노트북에서 실행: 유튜브 URL의 원어 자막 하나와 메타데이터를 받아 videos.json에 등록한다.

사용: python fetch_subs.py --collection ai URL [URL ...]
결과: data/raw/<youtube_id>.info.json, data/raw/<youtube_id>.<트랙>.vtt, videos.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
VIDEOS = ROOT / "videos.json"


def base_lang(code: str | None) -> str | None:
    return code.split("-")[0].lower() if code else None


def choose_track(info: dict) -> tuple[str, str, str] | None:
    """원어 자막 트랙을 고른다. (트랙 키, 종류 'manual'|'auto', 언어) 또는 None.

    1) 수동 자막에 language 또는 기본 코드 키가 있으면 그것
    2) automatic_captions["<기본 코드>-orig"]
    3) language가 없을 때만, -orig 키가 정확히 하나면 그것 (여러 개면 None)
    자동 번역 트랙(원어가 아닌 언어)은 고르지 않는다.
    """
    lang = info.get("language")
    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    if lang:
        base = base_lang(lang)
        for key in (lang, base):
            if key in subs:
                return key, "manual", base
        key = f"{base}-orig"
        if key in auto:
            return key, "auto", base
        return None
    origs = [k for k in auto if k.endswith("-orig")]
    if len(origs) == 1:
        return origs[0], "auto", base_lang(origs[0][: -len("-orig")])
    return None


def next_alias(videos: dict, collection: str) -> str:
    nums = [int(a.split("-")[1]) for a in videos if a.startswith(collection + "-")]
    return f"{collection}-{(max(nums) + 1) if nums else 1:02d}"


def ytdlp(*args: str) -> None:
    cmd = [sys.executable, "-m", "yt_dlp", "--skip-download", "-o", str(RAW / "%(id)s.%(ext)s"), *args]
    subprocess.run(cmd, check=True)


def fetch_one(url: str, collection: str, videos: dict) -> str | None:
    import yt_dlp

    with yt_dlp.YoutubeDL({"skip_download": True, "quiet": True}) as ydl:
        info = ydl.sanitize_info(ydl.extract_info(url, download=False))
    vid = info["id"]
    (RAW / f"{vid}.info.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    if any(v["youtube_id"] == vid for v in videos.values()):
        print(f"[건너뜀] 이미 등록됨: {vid}")
        return None
    track = choose_track(info)
    if not track:
        print(f"[경고] {vid}: 원어 자막을 정할 수 없어 등록하지 않습니다. videos.json에 lang을 직접 적으세요.")
        return None
    key, kind, lang = track
    flag = "--write-subs" if kind == "manual" else "--write-auto-subs"
    ytdlp(flag, "--sub-langs", key, "--sub-format", "vtt", url)
    vtt = RAW / f"{vid}.{key}.vtt"
    if not vtt.exists():
        print(f"[경고] {vid}: 자막 파일이 없습니다({vtt.name}). 등록하지 않습니다.")
        return None
    alias = next_alias(videos, collection)
    videos[alias] = {
        "youtube_id": vid,
        "title": info.get("title", ""),
        "channel": info.get("channel") or info.get("uploader", ""),
        "duration_sec": int(info.get("duration") or 0),
        "lang": lang,
        "collection": collection,
        "url": f"https://www.youtube.com/watch?v={vid}",
        "vtt": vtt.name,
        "sub_kind": kind,
    }
    print(f"[등록] {alias} ← {info.get('title')} ({key}, {kind})")
    return alias


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--collection", required=True)
    ap.add_argument("urls", nargs="+")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    videos = json.loads(VIDEOS.read_text(encoding="utf-8")) if VIDEOS.exists() else {}
    for url in a.urls:
        fetch_one(url, a.collection, videos)
        VIDEOS.write_text(json.dumps(videos, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
