import boto3
import pytest
from botocore.stub import ANY, Stubber
from mcp.server.fastmcp.exceptions import ToolError

import video_server as vs

VIDEOS = {
    "ai-01": {"youtube_id": "AAAAAAAAAAA", "title": "영상1", "channel": "c", "duration_sec": 4000,
              "lang": "ko", "collection": "ai", "url": "u"},
    "ai-02": {"youtube_id": "BBBBBBBBBBB", "title": "영상2", "channel": "c", "duration_sec": 600,
              "lang": "ko", "collection": "ai", "url": "u"},
    "study-01": {"youtube_id": "CCCCCCCCCCC", "title": "영상3", "channel": "c", "duration_sec": 600,
                 "lang": "ko", "collection": "study", "url": "u"},
}


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, tmp_path):
    monkeypatch.setattr(vs, "load_videos", lambda: VIDEOS)
    monkeypatch.setattr(vs, "_windows_dir", lambda: tmp_path)
    (tmp_path / "ai-01_720.txt").write_text(
        "[ai-01 12:00–13:00] 영상1\n[12:01] 가\n[12:30] 나\n[12:34] 다\n[12:38] 라\n[12:58] 마\n", encoding="utf-8")
    (tmp_path / "ai-01_780.txt").write_text("[ai-01 13:00–14:00] 영상1\n[13:02] 바\n", encoding="utf-8")
    return tmp_path


def r(text, uri="s3://b/windows/ai-01_754.txt", score=0.5, meta=None):
    return {"content": {"text": text}, "location": {"type": "S3", "s3Location": {"uri": uri}},
            "score": score, "metadata": meta or {}}


def stubbed(results, expect_cfg):
    c = boto3.client("bedrock-agent-runtime", region_name="us-east-1",
                     aws_access_key_id="x", aws_secret_access_key="x")
    st = Stubber(c)
    st.add_response("retrieve", {"retrievalResults": results},
                    {"knowledgeBaseId": "KBID000001", "retrievalQuery": {"text": ANY},
                     "retrievalConfiguration": {"vectorSearchConfiguration": expect_cfg}})
    st.activate()
    return c, st


def test_header_ok():
    c, st = stubbed([r("[ai-01 12:00–13:00] 영상1\n[12:34] 본문")], {"numberOfResults": 5})
    out = vs.search(c, "KBID000001", "질문")
    p = out["passages"][0]
    assert (p["video"], p["start"], p["end"], p["start_sec"], p["end_sec"]) == ("ai-01", "12:00", "13:00", 720, 780)
    assert p["url"] == "https://youtu.be/AAAAAAAAAAA?t=720" and p["text"] == "[12:34] 본문"
    assert out["filter_mode"] == "metadata"
    st.assert_no_pending_responses()


def test_header_over_hour():
    c, _ = stubbed([r("[ai-01 1:02:15–1:03:15] 영상1\n본문")], {"numberOfResults": 5})
    p = vs.search(c, "KBID000001", "q")["passages"][0]
    assert (p["start_sec"], p["end_sec"], p["start"]) == (3735, 3795, "1:02:15")


def test_no_header_uses_uri_and_default_end():
    c, _ = stubbed([r("본문만", uri="s3://b/windows/ai-02_120.txt")], {"numberOfResults": 5})
    p = vs.search(c, "KBID000001", "q")["passages"][0]
    assert (p["video"], p["start_sec"], p["end_sec"]) == ("ai-02", 120, 180)


def test_metadata_filter_in_request():
    c, st = stubbed([r("[ai-01 12:00–13:00] t\nx")],
                    {"numberOfResults": 3, "filter": {"equals": {"key": "video", "value": "ai-01"}}})
    out = vs.search(c, "KBID000001", "q", top_k=3, video="ai-01")
    assert out["filter_mode"] == "metadata"
    st.assert_no_pending_responses()


def test_postfilter_mode():
    res = [r("[ai-02 0:00–1:00] t\nx", uri="s3://b/windows/ai-02_0.txt")] + \
          [r(f"[ai-01 {i}:00–{i + 1}:00] t\nx") for i in range(5)]
    c, st = stubbed(res, {"numberOfResults": 100})
    out = vs.search(c, "KBID000001", "q", top_k=2, video="ai-01", mode="postfilter")
    assert out["filter_mode"] == "postfilter"
    assert [p["video"] for p in out["passages"]] == ["ai-01", "ai-01"]


def test_collection_postfilter():
    res = [r("[study-01 0:00–1:00] t\nx", uri="s3://b/windows/study-01_0.txt"), r("[ai-01 0:00–1:00] t\nx")]
    c, _ = stubbed(res, {"numberOfResults": 100})
    out = vs.search(c, "KBID000001", "q", collection="ai", mode="postfilter")
    assert [p["video"] for p in out["passages"]] == ["ai-01"]


def test_top_k_out_of_range_no_aws_call():
    c, st = stubbed([], {"numberOfResults": 5})
    with pytest.raises(ToolError):
        vs.search(c, "KBID000001", "q", top_k=99)
    with pytest.raises(ToolError):
        vs.search(c, "KBID000001", "q", video="zz-99")


def test_client_error_one_line():
    c = boto3.client("bedrock-agent-runtime", region_name="us-east-1",
                     aws_access_key_id="x", aws_secret_access_key="x")
    st = Stubber(c)
    st.add_client_error("retrieve", "AccessDeniedException", "arn:aws:iam::123456789012:user/x denied")
    st.activate()
    with pytest.raises(ToolError) as e:
        vs.search(c, "KBID000001", "q")
    assert "123456789012" not in str(e.value) and "AccessDeniedException" in str(e.value)


def test_show_source_nearest_three():
    out = vs.source("ai-01", "12:34")
    assert [c["t"] for c in out["cues"]] == ["12:30", "12:34", "12:38"]
    assert (out["start_sec"], out["end_sec"]) == (750, 768)


def test_show_source_crosses_window():
    out = vs.source("ai-01", "12:59")
    assert [c["t"] for c in out["cues"]] == ["12:58", "13:02"]


def test_show_source_errors():
    for args in [("zz-01", "1:00"), ("ai-01", "12:3"), ("ai-02", "20:00"), ("ai-01", "30:00")]:
        with pytest.raises(ToolError):
            vs.source(*args)
