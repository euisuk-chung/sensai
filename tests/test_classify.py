"""대화 한 마디의 분류: 코드가 정할 수 있는 것은 모델을 부르지 않는다."""

from conftest import event

from sensai import classify
from sensai.agents import playbooks
from sensai.events import ingest


def test_named_concept_and_level_shift_are_routed_by_code(ws, monkeypatch):
    monkeypatch.setattr(classify, "_ask_model", lambda *a: (_ for _ in ()).throw(AssertionError("모델을 불렀다")))
    assert classify.route(ws, "도구 사용과 함수 호출을 다시 알려 줘").concept == "tool-calling"
    assert classify.route(ws, "에이전트의 기억이 뭐야?").concept == "agent-memory"  # 주제 목록에만 있는 개념
    easier = classify.route(ws, "더 쉽게 설명해 줘", last_concept="tool-calling")
    assert (easier.concept, easier.changes) == ("tool-calling", {"level_shift": -1})
    assert classify.route(ws, "더 깊게", last_concept="tool-calling").changes == {"level_shift": 1}


def test_model_choice_is_checked_against_the_list(ws, monkeypatch):
    pick = lambda **kw: (lambda *a: classify.Classification(**kw))
    monkeypatch.setattr(classify, "_ask_model", pick(concept="react-loop"))
    assert classify.route(ws, "관찰 다음에는 뭘 하지?").concept == "react-loop"
    monkeypatch.setattr(classify, "_ask_model", pick(concept="made-up"))
    assert classify.route(ws, "관찰 다음에는 뭘 하지?").concept is None
    monkeypatch.setattr(classify, "_ask_model", pick(concept="new", new_id="prompt-injection", new_title="프롬프트 인젝션"))
    routed = classify.route(ws, "자료 속 지시문을 따르게 만드는 공격이 뭐지?")
    assert (routed.concept, routed.title, routed.by) == ("prompt-injection", "프롬프트 인젝션", "model")
    monkeypatch.setattr(classify, "_ask_model", pick(concept="new", new_id="Not A Slug", new_title="x"))
    assert classify.route(ws, "이건 뭐지?").concept is None


def test_deeper_request_fixes_the_level_one_step_up(ws, store):
    q = event("e1", "question", concept="tool-calling", text="더 깊게", changes={"level_shift": 1})
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert book.extra["level_fixed"] == "전문가" and book.extra["level_ceiling"] is None
