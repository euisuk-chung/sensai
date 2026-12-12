"""근거 검증: 모델의 판단은 원문으로 확인한다."""

from sensai.judgment import Decision, Evidence, verify

NOTE = "/knowledge/ai-engineering/agentic-ai/concepts/tool-calling.md"
PROFILE = "/profile/profile.yaml"


def decision(path: str, quote: str) -> Decision:
    return Decision(action="act", reason="이유", explanation_level="입문", evidence=[Evidence(path=path, quote=quote)])


def test_verbatim_quote_from_read_file_passes(ws):
    check = verify(decision(NOTE, "last_level: 전공자"), ws, {NOTE, PROFILE}, [PROFILE, NOTE])
    assert check.ok and check.verified[0]["path"] == NOTE


def test_fabricated_quote_fails(ws):
    check = verify(decision(NOTE, "사용자는 이 개념을 완전히 이해했다"), ws, {NOTE, PROFILE}, [PROFILE, NOTE])
    assert not check.ok


def test_unread_file_cannot_be_evidence(ws):
    check = verify(decision(NOTE, "last_level: 전공자"), ws, {PROFILE}, [PROFILE])
    assert not check.ok and "읽지 않은 파일" in check.problems[0]


def test_required_file_must_be_read(ws):
    check = verify(decision(NOTE, "last_level: 전공자"), ws, {NOTE}, [PROFILE, NOTE])
    assert not check.ok


def test_ellipsis_joined_quote_needs_every_fragment(ws):
    ok = verify(decision(NOTE, "mastery: 익히는 중 ... last_level: 전공자"), ws, {NOTE}, [NOTE])
    bad = verify(decision(NOTE, "mastery: 익히는 중 ... last_level: 전문가"), ws, {NOTE}, [NOTE])
    assert ok.ok and not bad.ok


def test_markdown_marks_do_not_break_a_quote(ws):
    note = ws.resolve(NOTE)
    note.write_text(note.read_text(encoding="utf-8") + '\n> **판단 근거**: "원문의 한 줄이다" — 경로\n', encoding="utf-8")
    assert verify(decision(NOTE, '판단 근거: "원문의 한 줄이다" — 경로'), ws, {NOTE}, [NOTE]).ok


def test_real_quote_cited_under_the_wrong_read_file_is_reattributed(ws):
    check = verify(decision(PROFILE, "last_level: 전공자"), ws, {NOTE, PROFILE}, [PROFILE, NOTE])
    assert check.ok and check.verified[0]["path"] == NOTE and check.verified[0]["cited_as"] == PROFILE
    unread = verify(decision(PROFILE, "last_level: 전공자"), ws, {PROFILE}, [PROFILE])
    assert not unread.ok  # 읽지 않은 파일에서 찾아 주지는 않는다
