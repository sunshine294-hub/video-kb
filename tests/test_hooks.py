"""require-citations / guard-demo 훅을 실제처럼 subprocess로 실행해 검사한다."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CITE = REPO / ".claude" / "hooks" / "require-citations.py"
GUARD = REPO / ".claude" / "hooks" / "guard-demo.py"
VIDEOS = {"ai-01": {"youtube_id": "AAAAAAAAAAA", "title": "t", "channel": "c", "duration_sec": 4000,
                    "lang": "ko", "collection": "ai", "url": "u"}}


@pytest.fixture
def proj(tmp_path):
    shutil.copy(REPO / "vkb_common.py", tmp_path / "vkb_common.py")
    (tmp_path / "videos.json").write_text(json.dumps(VIDEOS), encoding="utf-8")
    (tmp_path / ".claude").mkdir()
    return tmp_path


# ---- transcript 줄 만들기 ----
def user(text, uuid="u1", **kw):
    return {"type": "user", "uuid": uuid, "message": {"role": "user", "content": text}, **kw}


def asst(*blocks):
    return {"type": "assistant", "message": {"role": "assistant", "content": list(blocks)}}


def tool_use(i, name="mcp__video-kb__search_videos"):
    return {"type": "tool_use", "id": i, "name": name, "input": {}}


def text(t):
    return {"type": "text", "text": t}


def result(i, payload, is_error=False):
    c = payload if isinstance(payload, str) else json.dumps(payload)
    b = {"type": "tool_result", "tool_use_id": i, "content": [{"type": "text", "text": c}]}
    if is_error:
        b["is_error"] = True
    return {"type": "user", "message": {"role": "user", "content": [b]}}


def search_payload(start=720, end=780):
    return {"filter_mode": "metadata", "passages": [{"video": "ai-01", "start_sec": start, "end_sec": end,
                                                     "start": "12:00", "end": "13:00"}]}


def searched_turn(answer, uuid="u1", payload=None):
    return [user("질문", uuid), asst(text("찾아볼게요"), tool_use("t1")),
            result("t1", payload or search_payload()), asst(text(answer))]


def run(proj, lines, cwd=None, env_extra=None, hook_extra=None, script=CITE):
    tp = proj / "t.jsonl"
    tp.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")
    hook = {"session_id": "s1", "transcript_path": str(tp), "stop_hook_active": False, **(hook_extra or {})}
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(proj), **(env_extra or {})}
    env.pop("CITE_HOOK_MODE", None) if not env_extra or "CITE_HOOK_MODE" not in env_extra else None
    p = subprocess.run([sys.executable, str(script)], input=json.dumps(hook), capture_output=True,
                       text=True, encoding="utf-8", env=env, cwd=cwd or proj)
    return p.returncode, p.stderr


GOOD = "답입니다 [ai-01 12:34](https://youtu.be/AAAAAAAAAAA?t=754)"


def test_01_search_without_citation_blocks(proj):
    assert run(proj, searched_turn("인용 없는 답"))[0] == 2


def test_02_valid_citation_passes(proj):
    assert run(proj, searched_turn(GOOD))[0] == 0


def test_03_range_edges(proj):
    assert run(proj, searched_turn("[ai-01 11:54](u)"))[0] == 2   # start-6
    assert run(proj, searched_turn("[ai-01 13:05](u)", uuid="u2"))[0] == 0  # end+5


def test_04_unknown_alias(proj):
    assert run(proj, searched_turn("[ai-09 12:30](u)"))[0] == 2


def test_05_one_fake_among_valid(proj):
    assert run(proj, searched_turn(GOOD + " 그리고 [ai-01 30:00](u)"))[0] == 2


def test_06_show_source_range(proj):
    lines = [user("질문"), asst(tool_use("t1")), result("t1", search_payload()),
             asst(tool_use("t2", "mcp__video-kb__show_source")),
             result("t2", {"video": "ai-01", "start_sec": 1500, "end_sec": 1512, "cues": []}),
             asst(text("[ai-01 25:05](u)"))]
    assert run(proj, lines)[0] == 0


def test_07_chat_turn_not_checked(proj):
    assert run(proj, [user("안녕"), asst(text("안녕하세요"))])[0] == 0


def test_08_tool_result_line_not_turn_start(proj):
    # tool_result 줄이 user 줄이어도 턴 시작으로 보지 않아 검색이 잡혀야 한다
    assert run(proj, searched_turn("인용 없음"))[0] == 2


def test_09_broken_json_blocks(proj):
    assert run(proj, searched_turn(GOOD, payload="{not json"))[0] == 2


def test_10_retry_still_checked_then_released(proj):
    lines = searched_turn("인용 없음")
    assert run(proj, lines, hook_extra={"stop_hook_active": True})[0] == 2
    assert run(proj, lines, hook_extra={"stop_hook_active": True})[0] == 2
    assert run(proj, lines, hook_extra={"stop_hook_active": True})[0] == 0
    assert "인용 강제 실패" in (proj / ".claude" / "hook.log").read_text(encoding="utf-8")


def test_11_new_turn_resets_counter(proj):
    for _ in range(3):
        run(proj, searched_turn("인용 없음", uuid="u1"))
    assert run(proj, searched_turn("인용 없음", uuid="u2"))[0] == 2


def test_12_feedback_line_keeps_same_turn(proj):
    lines = searched_turn("[ai-01 40:00](u)") + [
        user("Stop hook feedback: 검색 결과에 있는 영상·시각으로만 인용해야 끝낼 수 있습니다", uuid="fb"),
        asst(text(GOOD))]
    assert run(proj, lines)[0] == 0          # 고친 답만 본다
    lines_meta = searched_turn("[ai-01 40:00](u)") + [user("피드백", uuid="fb2", isMeta=True), asst(text("여전히 없음"))]
    assert run(proj, lines_meta)[0] == 2     # 같은 턴의 검색이 계속 적용된다


def test_13_error_result_skipped(proj):
    lines = [user("질문"), asst(tool_use("t0"), tool_use("t1")),
             result("t0", "지식베이스 검색 실패", is_error=True), result("t1", search_payload()), asst(text(GOOD))]
    assert run(proj, lines)[0] == 0


def test_14_video_notes_turn(proj):
    lines = [user("/video-notes ai-01")]
    for k in range(5):
        lines += [asst(tool_use(f"t{k}")), result(f"t{k}", search_payload(k * 240, k * 240 + 60))]
    lines.append(asst(text("요약 [ai-01 0:30](u) [ai-01 4:10](u) [ai-01 16:20](u)")))
    assert run(proj, lines)[0] == 0


def test_15_presence_mode(proj):
    assert run(proj, searched_turn("[ai-01 50:00](u)"), env_extra={"CITE_HOOK_MODE": "presence"})[0] == 0


def test_16_runs_from_other_cwd(proj, tmp_path_factory):
    other = tmp_path_factory.mktemp("elsewhere")
    assert run(proj, searched_turn(GOOD), cwd=other)[0] == 0


def test_17_all_search_errors_pass(proj):
    lines = [user("질문"), asst(tool_use("t1")), result("t1", "오류", is_error=True), asst(text("검색이 안 됩니다"))]
    assert run(proj, lines)[0] == 0
    assert "모두 오류" in (proj / ".claude" / "hook.log").read_text(encoding="utf-8")


def test_last_assistant_message_field_preferred(proj):
    assert run(proj, searched_turn("인용 없음"), hook_extra={"last_assistant_message": GOOD})[0] == 0


@pytest.mark.parametrize("cmd,code", [
    ("aws s3 rm s3://b/x", 2), ("aws s3 rb s3://b", 2), ("aws s3 sync data s3://b/ --delete", 2),
    ("aws s3 sync --delete data s3://b/", 2), ("aws s3api delete-object --bucket b --key k", 2),
    ("aws s3api delete-objects --bucket b", 2), ("aws s3vectors delete-index --index-name i", 2),
    ("aws s3vectors delete-vectors --index-name i", 2), ("aws s3vectors delete-vector-bucket --x", 2),
    ("aws bedrock-agent delete-knowledge-base --knowledge-base-id K", 2),
    ("aws bedrock-agent delete-data-source --x", 2), ("cd x && aws ec2 terminate-instances --x", 2),
    ("aws s3 sync data/windows s3://b/windows/", 0), ("aws s3 ls s3://b/", 0),
    ("aws bedrock-agent start-ingestion-job --x", 0),
])
def test_guard(proj, cmd, code):
    hook = {"tool_name": "Bash", "tool_input": {"command": cmd}}
    p = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(hook), capture_output=True, text=True,
                       encoding="utf-8")
    assert p.returncode == code
