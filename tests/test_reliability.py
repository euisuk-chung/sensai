"""잘못된 답지, 미검수 파일, 직접 질문, 재생 평가의 회귀 사례."""
import pytest
import yaml

from conftest import EXAMPLE, event, with_practice
from scripts import replay
from sensai import contracts, grading, knowledge, lesson_review, pipeline
from sensai.judgment import Decision
from sensai.server import App

BAD = [
    ("모델이 도구를 직접 실행해서 결과를 가져와요.", "모델은 도구를 직접 실행하지 않아요. 애플리케이션이 실제로 실행하고 결과를 돌려줍니다."),
    ("주방 직원은 요리를 직접 하지 않아요. 요청을 받고 실행해서 결과를 돌려줍니다.",
     "실제 요리하는 사람은 주방 직원이고, 요청만 보내는 건 모델이에요."),
]


@pytest.mark.parametrize("answer,explanation", BAD)
def test_contradictory_key_cannot_pass_by_exact_match(ws, answer, explanation):
    body = f"## 문제 1\n누가 실행하나요?\n**정답**: {answer}\n**해설**: {explanation}"
    assert any("모순" in msg for msg in contracts.check("practice", body, {}))
    result = grading.grade(ws, "누가 실행하나요?", answer, explanation, answer, ask=lambda *_: pytest.fail())
    assert result.result == grading.UNGRADED


def test_reissue_copied_mistake_and_reworded_prompt(ws, monkeypatch):
    concept = knowledge.find_concept(ws, "tool-calling")
    def optimistic(*args):
        return [lesson_review.Check(number=i, source=i, supported=True, consistent=True, distinct=True, clear=True,
                                    reason="통과") for i in range(1, 4)], "fake"
    monkeypatch.setattr(lesson_review, "inspect", optimistic)
    ctx = {"answered_question": "날씨를 조회할 때 누가 요청을 실행하나요?"}
    body = """## 문제 1
누가 함수를 실행할까요?
**정답**: 모델이 함수를 직접 실행한다고 답함
**해설**: 잘못된 해설
## 문제 2
날씨를 조회할 때 누가 요청을 실행할까요?
**정답**: 앱
**해설**: 앱이 요청을 실행합니다.
## 문제 3
모델의 출력은 무엇인가요?
**정답**: 함수의 이름과 인자
**해설**: 구조화된 요청입니다."""
    out = {}
    result = lesson_review.review(ws, concept, body, ctx, out)
    audit = out["practice_review"]
    assert audit["passed"] and len(audit["replaced"]) == 2
    assert {audit["items"][i-1]["draft_number"] for i in audit["replaced"]} == {1, 2}
    for i in audit["replaced"]:
        q = contracts.questions(result)[i-1]
        assert q["explanation"] == audit["items"][i-1]["quote"]
        assert q["question"].split(". ", 1)[1].replace("〔빈칸〕", q["answer"]) == q["explanation"]
        assert q["explanation"] in [s for _, s in lesson_review.passages(ws, concept)]
    closed = body.replace("모델이 함수를 직접 실행한다고 답함", "아니요, 모델은 함수를 직접 실행하지 않습니다.")
    assert lesson_review.review(ws, concept, closed, ctx, out)
    audit = out["practice_review"]
    assert 1 in {audit["items"][i-1]["draft_number"] for i in audit["replaced"]}
    monkeypatch.setattr(lesson_review, "passages", lambda *_: [("/one", "독립적인 원문 한 문장만 있는 경우입니다.")])
    assert lesson_review.review(ws, concept, body, ctx, out) is None
    assert not out["practice_review"]["passed"]


@pytest.mark.parametrize("change", ["legacy", "question", "source"])
def test_unverified_practice_is_inaccessible(tmp_path, change):
    app, path = with_practice(tmp_path)
    if change == "legacy":
        app.store().set_meta("review:v1:" + path, None)
    elif change == "question":
        file = app.ws.resolve(path)
        file.write_text(file.read_text().replace("애플리케이션", "모델"))
    else:
        app.ws.resolve("/sources/tool-calling-notes.md").write_text("원문이 다른 내용으로 교체되었습니다.")
    assert not app.board()["practice"] and "검수" in app.file(path)
    assert app.solve(path, 1, "모델") and app.mark(path, 1, "정답")
    assert not app.attempts


def test_hold_answers_direct_question_only(ws, store, monkeypatch):
    path = ws.virtual(knowledge.find_concept(ws, "react-loop").path)
    decision = Decision(action="hold", reason="이미 익힌 개념", explanation_level="전공자", evidence=[])
    monkeypatch.setattr(pipeline, "_judge", lambda *a: (decision, {"attempts": [{"model_calls": 1, "read": [path]}], "verified": True}))
    def no_calendar(*_):
        pytest.fail("일정을 제안하면 안 된다")
    r = pipeline.process(event("e", "question", concept="react-loop", text="관찰 다음에 뭘 하더라?"), ws, store, no_calendar)
    assert r["action"] == "hold" and not r.get("execution") and not ws.calendar_file.exists()
    reply = App(ws.root)._reply(r)
    assert "관찰한 뒤 다시 생각" in reply and path in reply
    alarm = pipeline.process(event("f", "review_due", concept="react-loop"), ws, store, no_calendar)
    assert alarm["decided_by"] == "code:already_mastered" and "recall" not in alarm


def test_executable_plan():
    steps = contracts.study_steps("- [5분] 파동 — 도식\n- [5분] 파동 — 이전 오답", [{"id": "wave", "title": "파동"}],
                                  lambda _: {"practice", "diagram"})
    assert [(s["minutes"], s["scene"]) for s in steps] == [(5, 1), (5, 3)]
    assert "이전 오답" not in str(steps) and "해설" in steps[1]["task"]


def test_preflight_before_filter_and_applied_level(tmp_path):
    target = tmp_path / "expect.yaml"
    original = EXAMPLE.parents[1] / "evals/demo.yaml"
    rows = yaml.safe_load(original.read_text())
    only = ["evt-0001"]
    with pytest.raises(FileNotFoundError):
        replay.validated_events(EXAMPLE, target, only)
    for invalid in [[], rows[:-1], rows + rows[:1], rows[:4] + rows[4:][::-1], [*rows[:1], {}, *rows[2:]]]:
        target.write_text(yaml.safe_dump(invalid))
        with pytest.raises(ValueError):
            replay.validated_events(EXAMPLE, target, only)
    events, expectations = replay.validated_events(EXAMPLE, original, only)
    assert len(events) == 2 and [r["action"] for r in expectations] == ["act", "hold"]
    with pytest.raises(ValueError):
        replay.validated_events(EXAMPLE, original, ["missing"])
    r = {"judgment": {"attempts": [{"decision": {"explanation_level": "전공자"}}], "level_adjusted": {"used": "입문"}}}
    assert replay.check({"level_not": "전공자"}, r, None, None) == []
    assert replay.check({"level_not": "입문"}, r, None, None)


def test_recover_only_explicit_phrases_and_validate_entire_lesson():
    from conftest import filled

    ctx = {"level": "입문"}
    body = filled("research", ctx).replace("- 요청 -> 실행\n- 실행 -> 결과", "- (첫 단계) -> (다음 단계)")
    source = "학생이 답을 제출하고, 교사가 답을 검토한 뒤 학생에게 의견을 보낸다."
    assert contracts.check("research", body, ctx)
    updated, evidence = lesson_review.recover_diagram(body, [("/note", source)], ctx)
    assert evidence["quote"] == source
    assert "교사가 답을 검토한 뒤 -> 학생에게 의견을 보낸다." in updated
    assert contracts.check("research", updated, ctx) == []
    assert not lesson_review.recover_diagram(body, [("/note", "순서가 없는 문장이다.")], ctx)
    assert not lesson_review.recover_diagram(body.replace("## 설명", "## 없음"), [("/note", source)], ctx)


def test_missing_draft_can_only_recover_from_independent_sources(ws, monkeypatch):
    monkeypatch.setattr(lesson_review, "inspect", lambda *_: pytest.fail())
    concept = knowledge.find_concept(ws, "tool-calling")
    out = {}
    body = lesson_review.review(ws, concept, "", {}, out)
    assert out["practice_review"]["replaced"] == [1, 2, 3]
    assert len(contracts.questions(body)) == 3
    assert not contracts.check("practice", body, {})
    monkeypatch.setattr(lesson_review, "passages", lambda *_: [])
    assert lesson_review.review(ws, concept, "", {}, out) is None
    assert not out["practice_review"]["passed"]


@pytest.mark.parametrize("issue", ["비유에서는 모델이 직접 요리하죠?", "이 비유는 역할이 다릅니다."])
def test_confusing_analogy_is_anchored_in_concept(ws, issue):
    concept = knowledge.find_concept(ws, "tool-calling")
    text = "모델은 요청을 보냅니다."
    if "?" not in issue:
        text += " 실제 요리는 직원이 아니라 주인이 합니다. 직원(앱)이 실행합니다."
    original = f"## 설명\n{text}\n## 비유가 맞지 않는 지점\n{issue}\n## 도식\n- 가 -> 나"
    body, quote = lesson_review.anchor_analogy(original, concept, {"level": "ELI5"}, {})
    assert quote in concept.body and quote in body and issue not in body and "직원이 아니라" not in body
    assert body.endswith("- 가 -> 나")
    assert lesson_review.anchor_analogy(original, concept, {"level": "입문"}, {}) is None


def test_blank_only_accepts_source_word_even_if_model_would_agree(ws):
    sentence = "학생이 답을 제출하면 교사가 채점한 뒤 결과를 학생에게 돌려준다."
    question = lesson_review.CLOZE + sentence.replace("교사", "〔빈칸〕")
    def grade(answer, source=sentence):
        return grading.grade(ws, question, "교사", source, answer, ask=lambda *_: pytest.fail("빈칸에는 모델을 부르지 않는다"))
    assert grade("교사").result == grading.RIGHT
    assert grade("학생이 직접 채점해서 결과를 가져와요.").result == grading.WRONG
    assert grade("교사", "다른 근거").result == grading.UNGRADED
    old = "원문에서 빠진 말을 채워 보세요. 실행은 〔빈칸〕이 맡은 뒤 결과를 돌려준다."
    assert grading.grade(ws, old, "애플리케이션", "실행은 애플리케이션이 맡은 뒤 결과를 돌려준다.",
                         "모델이 함수를 직접 실행해서 결과를 가져와요.").result == grading.WRONG


@pytest.mark.parametrize("stable", [True, False])
def test_analogy_verifier_falls_back_to_original_text(ws, monkeypatch, stable):
    concept = knowledge.find_concept(ws, "tool-calling")
    check = lesson_review.AnalogyCheck(mapping="두 역할", stable_roles=stable, agrees_with_source=True, clear_limit=True)
    monkeypatch.setattr(lesson_review, "check_analogy", lambda *_: (check, "fake"))
    body = "## 설명\n비유 예시\n## 비유가 맞지 않는 지점\n한계"
    out = {}
    result = lesson_review.anchor_analogy(body, concept, {"level": "ELI5"}, out)
    assert out["analogy_review"]["passed"] == stable
    assert (result is None) == stable
    if not stable:
        assert result[1] in concept.body and "비유 예시" not in result[0]
    collision = body.replace("비유 예시", "요리사는 직접 조리하지 않아요. 요리사가 재료를 조리해서 돌려줍니다.")
    assert lesson_review.anchor_analogy(collision, concept, {"level": "ELI5"}, {}) is not None


def test_off_topic_violent_example_is_reissued_even_with_positive_verdict(ws, monkeypatch):
    concept = knowledge.find_concept(ws, "tool-calling")
    def approve(*_):
        return [lesson_review.Check(number=i, source=i, supported=True, consistent=True, distinct=True, clear=True,
                                    reason="통과") for i in range(1, 4)], "fake"
    monkeypatch.setattr(lesson_review, "inspect", approve)
    question = "영화에서 상대를 죽이려고 할 때 함수의 역할은?"
    body = "\n".join(f"## 문제 {i}\n{question}\n**정답**: 이름과 인자\n**해설**: 앱이 실행합니다." for i in range(1, 4))
    out = {}
    revised = lesson_review.review(ws, concept, body, {}, out)
    assert revised and "죽이" not in revised
    assert out["practice_review"]["replaced"] == [1, 2, 3]


def test_rejected_analogy_must_not_leave_its_diagram(ws):
    from conftest import filled
    ctx = {"level": "ELI5"}
    body = filled("research", ctx).replace("## 비유가 맞지 않는 지점", "## 비유가 맞지 않는 지점\n반대로 설명하죠?")
    body = body.replace("요청 -> 실행", "왕 -> 신하")
    out = {}
    result, quote = lesson_review.anchor_analogy(body, knowledge.find_concept(ws, "tool-calling"), ctx, out)
    assert "왕 -> 신하" not in result
    assert out["analogy_review"]["diagram_quote"] in quote
