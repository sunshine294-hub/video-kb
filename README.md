# 유튜브 영상 지식화기 (video-kb)

유튜브 링크를 넣으면 자막을 받아 Amazon Bedrock Knowledge Base에 쌓고, Claude Code에서 한국어로 물으면 **"몇 분 몇 초"까지 클릭 가능한 인용**과 함께 답하는 지식베이스입니다. 생성형 AI 심화 수업(Day3~8) 최종 프로젝트입니다.

> 🚧 작업 중 (2026-12-12). 지금은 설계 문서만 있습니다: [docs/design.md](docs/design.md)

## 하는 일

- **근거 검색**: 답마다 `[ai-01 12:34](https://youtu.be/...?t=754)` 형식 인용. 누르면 그 장면부터 재생됩니다.
- **요약 노트·퀴즈**: `/video-notes <별칭>`
- **교차검증**: `/compare-videos <컬렉션> "<질문>"` → 영상별 주장·인용·일치/상충 표
- **인용 강제**: Stop 훅이 검색해 놓고 출처 없이 끝내는 답을 막습니다.

## 수업 기술이 쓰인 곳

| 수업 | 기술 | 이 프로젝트에서 |
|---|---|---|
| Day4 | Bedrock Knowledge Base | 60초 자막 창을 No chunking으로 임베딩(Titan V2, S3 Vectors), `retrieve`로 검색 |
| Day5·6 | MCP | `video_server.py` — `search_videos` / `show_source` / `list_videos` |
| Day7 | Hooks | `require-citations.py`(Stop), `guard-demo.py`(PreToolUse 삭제 차단) |
| Day8 | Skills | `/ingest-videos`, `/video-notes`, `/compare-videos` |

## 컬렉션

`ai`(RAG는 이제 필요 없나?), `study`(몰아서 vs 나눠서 공부), `econ`(2027 금리 전망) — 각 3개 영상. 목록은 [docs/design.md](docs/design.md)의 "Grilling 결정" 절에 있습니다.

## 자막 저작권

자막 원문과 창 파일(`data/`)은 영상 제작자의 저작물이라 저장소에 올리지 않습니다. 직접 `fetch_subs.py`로 받아 쓰세요.
