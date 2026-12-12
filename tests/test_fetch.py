from fetch_subs import choose_track, next_alias


def test_language_with_orig():
    info = {"language": "ko", "automatic_captions": {"ko": [], "ko-orig": [], "en": []}}
    assert choose_track(info) == ("ko-orig", "auto", "ko")


def test_language_region_code_uses_base_orig():
    info = {"language": "en-US", "automatic_captions": {"en-orig": [], "en": [], "ko": []}}
    assert choose_track(info) == ("en-orig", "auto", "en")


def test_manual_preferred():
    info = {"language": "en-US", "subtitles": {"en-US": []}, "automatic_captions": {"en-orig": []}}
    assert choose_track(info) == ("en-US", "manual", "en")


def test_multiple_orig_uses_language():
    info = {"language": "ko", "automatic_captions": {"en-orig": [], "id-orig": [], "ko-orig": [], "ja-orig": []}}
    assert choose_track(info) == ("ko-orig", "auto", "ko")


def test_multiple_orig_without_language_refused():
    info = {"automatic_captions": {"en-orig": [], "ko-orig": []}}
    assert choose_track(info) is None


def test_single_orig_without_language():
    info = {"automatic_captions": {"ko-orig": [], "en": []}}
    assert choose_track(info) == ("ko-orig", "auto", "ko")


def test_never_translated_track():
    info = {"language": "ko", "automatic_captions": {"en": [], "ja": []}}
    assert choose_track(info) is None


def test_next_alias():
    assert next_alias({}, "ai") == "ai-01"
    assert next_alias({"ai-01": {}, "ai-02": {}, "study-01": {}}, "ai") == "ai-03"
