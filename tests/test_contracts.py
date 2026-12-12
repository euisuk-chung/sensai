"""결과물 계약: 구성만 본다."""

import pytest
from conftest import filled

from sensai import contracts, knowledge

AIDS = "\n## 도식\n- 요청 -> 실행\n- 실행 -> 결과\n## 한 장 요약\n- 핵심: 한 문장이다\n- 예: 한 문장이다\n- 흔한 오해: 한 문장이다"


@pytest.mark.parametrize("kind,ctx", [
    ("research", {"level": "입문"}), ("research", {"level": "ELI5"}), ("practice", {}),
    ("summary", {}), ("concept", {}),
])
def test_filled_template_passes_its_own_check(kind, ctx):
    body = filled(kind, ctx) + "\n" + "내용 " * 20
    assert contracts.check(kind, body, ctx) == []


def test_eli5_needs_where_the_analogy_breaks():
    body = "## 설명\n" + "쉬운 비유로 설명한다. " * 5 + "\n## 스스로 확인\n무엇이 달라지는가?" + AIDS
    assert contracts.check("research", body, {"level": "입문"}) == []
    assert any("비유가 맞지 않는 지점" in m for m in contracts.check("research", body, {"level": "ELI5"}))


def test_practice_needs_three_questions_with_answer_and_explanation():
    two = "## 문제 1\n질문\n**정답**: 가\n**해설**: 나\n## 문제 2\n질문\n**정답**: 가\n"
    missing = contracts.check("practice", two, {})
    assert any("문항이 2개" in m for m in missing) and any("해설" in m for m in missing)


def test_plan_must_fit_minutes_and_agenda():
    agenda = [{"id": "tool-calling", "title": "도구 사용과 함수 호출"}]
    ok = "## 순서\n- [6분] tool-calling — 설명 다시 읽기\n- [4분] 도구 사용과 함수 호출 — 확인 문제"
    assert contracts.check("plan", ok, {"minutes": 10, "agenda": agenda}) == []
    assert contracts.plan_minutes(ok) == 10
    over = contracts.check("plan", ok, {"minutes": 8, "agenda": agenda})
    assert any("넘는다" in m for m in over)
    stray = contracts.check("plan", "## 순서\n- [5분] react-loop — 복습", {"minutes": 10, "agenda": agenda})
    assert any("목록에 없는" in m for m in stray)


def test_summary_counts_key_points():
    body = "## 핵심\n1. 가\n2. 나\n## 내 목표와 이어지는 점\n이어진다\n## 확인 질문\n- 무엇인가?"
    assert any("핵심이 2개" in m for m in contracts.check("summary", body, {}))


def test_finalize_puts_one_record_block_on_top(tmp_path):
    path = tmp_path / "note.md"
    path.write_text("## 설명\n본문", encoding="utf-8")
    block = contracts.record_block(["**질문** (e1): 원문 그대로"])
    knowledge.finalize(path, {"kind": "research", "concept": None}, block)
    knowledge.finalize(path, {"contract": "통과"}, block)
    meta, body = knowledge.read_note(path)
    assert meta == {"kind": "research", "contract": "통과"}
    assert body.count(contracts.RECORD_OPEN) == 1 and body.startswith(contracts.RECORD_OPEN)
    assert "원문 그대로" in body and body.rstrip().endswith("본문")


def test_unfilled_template_fails_but_leftover_hint_lines_are_dropped():
    raw = contracts.template("practice", {})
    assert any("채우지 않고" in m for m in contracts.check("practice", raw, {}))
    body = "## 설명\n(입문 수준의 설명)\n" + "설명하는 문장이다. " * 5 + "\n## 스스로 확인\n무엇이 다른가?" + AIDS
    assert contracts.check("research", body, {"level": "입문"}) == []
    assert "(입문 수준의 설명)" not in contracts.clean("research", body, {"level": "입문"})


def test_plan_rejects_repeated_items():
    agenda = [{"id": "tool-calling", "title": "도구 사용과 함수 호출"}]
    twice = "## 순서\n- [5분] tool-calling — 익히기\n- [5분] tool-calling — 익히기"
    assert any("두 번" in m for m in contracts.check("plan", twice, {"minutes": 10, "agenda": agenda}))


def test_explanation_needs_a_diagram_and_a_summary_card():
    base = "## 설명\n" + "설명하는 문장이다. " * 5 + "\n## 스스로 확인\n무엇이 다른가?"
    missing = contracts.check("research", base, {"level": "입문"})
    assert any("도식" in m for m in missing) and any("한 장 요약" in m for m in missing)
    one_arrow = base + "\n## 도식\n- 요청 -> 실행\n## 한 장 요약\n- 핵심: 가\n- 예: 나"
    missing = contracts.check("research", one_arrow, {"level": "입문"})
    assert any("화살표가 1개" in m for m in missing) and any("흔한 오해" in m for m in missing)
    assert contracts.check("research", base + AIDS, {"level": "입문"}) == []
    assert contracts.diagram_edges("- (가) -> **나** → 다") == [("가", "나"), ("나", "다")]
    assert contracts.diagram_edges("- 앞: 요청 -> 뒤: 실행") == [("요청", "실행")]
    twice = base + "\n## 도식\n- 요청 -> 실행\n- 요청 -> 실행\n## 한 장 요약\n- 핵심: 가\n- 예: 나\n- 흔한 오해: 다"
    assert any("같은 줄" in m for m in contracts.check("research", twice, {"level": "입문"}))
    raw = base + "\n## 도식\n- (첫 단계) -> (다음 단계)\n- (다음 단계) -> (그다음 단계)\n## 한 장 요약\n- 핵심: 가\n- 예: 나\n- 흔한 오해: 다"
    assert any("안내 문구" in m for m in contracts.check("research", raw, {"level": "입문"}))


def test_explanation_must_not_repeat_the_previous_one():
    text = "설명하는 문장이다. " * 5
    body = "## 설명\n" + text + AIDS + "\n## 스스로 확인\n무엇이 다른가?"
    assert contracts.check("research", body, {"level": "입문"}) == []
    assert contracts.explanation(body) == text.strip()
    # 공백만 다른 것은 같은 글이다. 문장이 다르면 통과한다.
    assert any("지난 설명" in m for m in contracts.check("research", body, {"level": "입문", "previous": ["설명하는  문장이다.\n" * 5]}))
    assert contracts.check("research", body, {"level": "입문", "previous": ["다른 문장으로 쓴 설명이다."]}) == []


def test_practice_file_is_parsed_into_questions():
    body = "## 문제 1\n무엇인가?\n**정답**: 이것이다\n**해설**: 그래서다\n## 문제 2\n왜인가?\n정답: 저것\n해설: 이유"
    first, second = contracts.questions(body)
    assert first == {"title": "문제 1", "question": "무엇인가?", "answer": "이것이다", "explanation": "그래서다"}
    assert (second["answer"], second["explanation"]) == ("저것", "이유")


def test_practice_needs_the_question_itself():
    body = "\n".join(f"## 문제 {i}\n**정답**: 가\n**해설**: 나" for i in (1, 2, 3))
    assert sum("질문이 없다" in m for m in contracts.check("practice", body, {})) == 3


def test_diagram_line_without_arrow_continues_the_previous_step():
    """화살표를 빼먹은 목록 줄은 앞 줄에 이어지는 단계로 읽는다. 화살표를 줄 끝에 붙인 것도 같다."""
    assert contracts.diagram_edges("- 가 -> 나\n- 다") == [("가", "나"), ("나", "다")]
    assert contracts.diagram_edges("- 가\n- 나 -> 다") == [("가", "나"), ("나", "다")]
    assert contracts.diagram_edges("- 가 ->\n- 나 ->\n- 다.") == [("가", "나"), ("나", "다.")]
    assert contracts.diagram_edges("- 가 -> 나\n\n설명 문장이다") == [("가", "나")]


def test_placeholder_left_as_a_label_is_stripped():
    """'(질문) 실제 질문'처럼 안내 문구를 이름표로 남긴 줄은 내용이 있는 줄이다. 안내 문구만 있으면 여전히 빈자리다."""
    raw = contracts.template("practice", {})
    mark = next(p for p in contracts.placeholders("practice", {}) if p.startswith("("))
    labelled = raw.replace(mark, mark + " 누가 함수를 실제로 실행하는가?")
    assert mark not in contracts.clean("practice", labelled, {})
    assert mark in contracts.clean("practice", raw.replace(mark, mark + " 짧다"), {})


def test_practice_requires_actual_values_after_labels():
    body = "## 문제 1\n정답과 해설은 무엇인가요?\n**정답**:  \n**해설**:\n"
    missing = contracts.check("practice", body, {})
    assert any("정답 내용" in m for m in missing)
    assert any("해설 내용" in m for m in missing)
