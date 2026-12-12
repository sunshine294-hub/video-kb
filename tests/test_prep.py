import json

from prep import build_windows, parse_vtt, write_windows
from vkb_common import CUE_LINE_RE, HEADER_RE

ROLLING = """WEBVTT
Kind: captions
Language: ko

00:00:00.120 --> 00:00:02.190 align:start position:0%

레그<00:00:00.320><c> 대신</c><00:00:00.760><c> LLM</c>

00:00:02.190 --> 00:00:02.200 align:start position:0%
레그 대신 LLM


00:00:02.200 --> 00:00:04.510 align:start position:0%
레그 대신 LLM
걸까요?<00:00:02.800><c> 결론부터</c>

00:00:05.000 --> 00:00:06.000
[음악]

01:02:15.000 --> 01:02:17.000
한 시간 넘는 큐
"""


def test_rolling_dedupe_and_tags():
    cues = parse_vtt(ROLLING)
    assert [c[1] for c in cues] == ["레그 대신 LLM", "걸까요? 결론부터", "한 시간 넘는 큐"]
    assert cues[0][0] == 0.12 and cues[1][0] == 2.2


def test_cumulative_prefix_trimmed():
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n안녕하세요\n\n00:00:02.000 --> 00:00:03.000\n안녕하세요 반갑습니다\n"
    assert [c[1] for c in parse_vtt(vtt)] == ["안녕하세요", "반갑습니다"]


def test_windows_files(tmp_path):
    meta = {"title": "제목", "collection": "ai", "duration_sec": 3800}
    cues = parse_vtt(ROLLING)
    wins = build_windows("ai-01", meta, cues)
    assert sorted(wins) == [0, 3720]
    assert write_windows("ai-01", meta, wins, tmp_path) == 2
    first = (tmp_path / "ai-01_0.txt").read_text(encoding="utf-8").splitlines()
    assert HEADER_RE.match(first[0]).groups() == ("ai-01", "0:00", "1:00")
    assert CUE_LINE_RE.match(first[1]).group(1) == "0:00"
    late = (tmp_path / "ai-01_3720.txt").read_text(encoding="utf-8").splitlines()
    assert HEADER_RE.match(late[0]).groups() == ("ai-01", "1:02:00", "1:03:00")
    assert late[1] == "[1:02:15] 한 시간 넘는 큐"
    md = json.loads((tmp_path / "ai-01_3720.txt.metadata.json").read_text())
    assert md == {"metadataAttributes": {"video": "ai-01", "collection": "ai", "start_sec": 3720, "end_sec": 3780}}


def test_last_window_clipped_to_duration(tmp_path):
    meta = {"title": "t", "collection": "ai", "duration_sec": 75}
    write_windows("ai-02", meta, {60: ["[1:05] 끝"]}, tmp_path)
    head = (tmp_path / "ai-02_60.txt").read_text(encoding="utf-8").splitlines()[0]
    assert head.startswith("[ai-02 1:00–1:15]")
