"""검색 품질 측정: eval/answers.json의 문항마다 search_videos와 같은 경로로 검색해 적중을 센다.

적중: 상위 5개 중 하나가 정답 영상이고 정답 시각 t가 [start-75, end+75] 안.
query_ko(한국어)와 query_src(자막 언어) 둘 다 돌려 하나라도 맞으면 적중.
"""
from __future__ import annotations

import json
import os

import video_server as vs
from vkb_common import ROOT, parse_ts

SLACK = 75


def hit(passages: list[dict], video: str, t: int) -> bool:
    return any(p["video"] == video and p["start_sec"] - SLACK <= t <= p["end_sec"] + SLACK for p in passages)


def main() -> None:
    items = json.loads((ROOT / "eval" / "answers.json").read_text(encoding="utf-8"))
    client, kb = vs._bedrock(), os.environ["KB_ID"]
    mode = os.environ.get("VIDEO_FILTER_MODE", "metadata")
    n_any = n_ko = 0
    rows = []
    for it in items:
        t = parse_ts(it["t"])
        res = {}
        for k in ("query_ko", "query_src"):
            ps = vs.search(client, kb, it[k], 5, collection="ai", mode=mode)["passages"]
            rank = next((i + 1 for i, p in enumerate(ps) if hit([p], it["video"], t)), None)
            res[k] = rank
        ok = any(res.values())
        n_any += ok
        n_ko += bool(res["query_ko"])
        rows.append(f"| {it['id']} | {it['video']} {it['t']} | {res['query_ko'] or '-'} | {res['query_src'] or '-'} | {'O' if ok else 'X'} |")
    print("| # | 정답 | 한국어 질의 순위 | 자막 언어 질의 순위 | 적중 |\n|---|---|---|---|---|")
    print("\n".join(rows))
    print(f"\n적중 {n_any}/{len(items)} (한국어 질의만으로 {n_ko}/{len(items)})")


if __name__ == "__main__":
    main()
