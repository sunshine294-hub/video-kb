import pytest

from vkb_common import CITE_RE, HEADER_RE, fmt_ts, parse_ts


def test_parse_fmt_roundtrip():
    assert parse_ts("1:02:15") == 3735
    assert fmt_ts(3735) == "1:02:15"
    assert parse_ts("12:34") == 754
    assert fmt_ts(754) == "12:34"
    assert fmt_ts(5) == "0:05"


@pytest.mark.parametrize("bad", ["", "1234", "12:3", "1:61", "a:bc"])
def test_parse_bad(bad):
    with pytest.raises(ValueError):
        parse_ts(bad)


def test_header_re():
    assert HEADER_RE.match("[ai-01 12:00–13:00] 제목").groups() == ("ai-01", "12:00", "13:00")
    assert HEADER_RE.match("[econ-03 1:02:00–1:03:00] t").groups() == ("econ-03", "1:02:00", "1:03:00")
    assert not HEADER_RE.match("[ai-1 12:00–13:00]")


def test_cite_re():
    text = "근거 [ai-01 12:34](https://youtu.be/x?t=754) 그리고 [study-02 1:02:15](u)"
    assert CITE_RE.findall(text) == [("ai-01", "12:34"), ("study-02", "1:02:15")]
