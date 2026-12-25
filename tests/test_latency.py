"""실제 API를 쓰지 않고 읽기, 승인, 병렬 집필과 게시 사이의 경계를 검사한다."""
from threading import Barrier
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from conftest import event, filled
from sensai import pipeline, runlog
from sensai.agents import butler, playbooks
from sensai.events.ingest import Verdict
from sensai.judgment import Decision, Evidence, verify


def test_planned_reads_need_real_tool_success(ws):
    inputs = ["/profile/profile.yaml"]
    request = SimpleNamespace(messages=[HumanMessage("read")])
    middleware = butler.planned_reads(inputs * 2)
    plan = middleware.wrap_model_call(request, lambda _: pytest.fail("unexpected model call"))
    assert len(plan.tool_calls) == 1 and runlog.ai_count([plan]) == 0
    assert runlog.tool_calls([plan])[0]["by"] == "code"
    decision = Decision(action="act", reason="수업", explanation_level="입문",
                        evidence=[Evidence(path=inputs[0], quote="level: 전공자")])
    for status in ("error", "success"):
        tool = ToolMessage("level: 전공자", name="read_file", tool_call_id=plan.tool_calls[0]["id"], status=status)
        request.messages = [HumanMessage("read"), plan, tool]
        assert middleware.wrap_model_call(request, lambda _: "model") == "model"
        assert verify(decision, ws, runlog.read_paths(request.messages), inputs).ok == (status == "success")
    decision.evidence[0].quote = "없는 프로필 인용문입니다"
    assert not verify(decision, ws, runlog.read_paths(request.messages), inputs).ok


def test_finish_requires_actual_writes_and_calendar_result():
    book = playbooks.Playbook("new_concept", [], "", outputs={"concept": "/c", "research": "/r"},
                              calendar=("복습", "2026-12-09"))
    middleware = butler.finish_writes(book)
    messages = [HumanMessage("수업")]
    def step():
        return middleware.before_model({"messages": messages}, None)
    for path in book.outputs.values():
        messages.extend([AIMessage("", tool_calls=[{"name": "write_file", "id": path, "args": {"file_path": path}}]),
                         ToolMessage("ok", name="write_file", tool_call_id=path)])
        assert step() is None
    messages.append(ToolMessage("거절", name="update_calendar", tool_call_id="calendar", status="error"))
    assert step() == {"jump_to": "end"}
    messages.extend([HumanMessage("재작성"), ToolMessage("failed", name="write_file", tool_call_id="fix", status="error")])
    assert step() is None
    messages.append(HumanMessage("다시 쓰기", additional_kwargs={"sensai_rewrite": "/r"}))
    messages.extend([AIMessage("", tool_calls=[{"name": "write_file", "id": "r2", "args": {"file_path": "/r"}}]),
                     ToolMessage("ok", name="write_file", tool_call_id="r2")])
    assert step() == {"jump_to": "end"}


@pytest.mark.parametrize("valid", [False, True])
def test_parallel_practice_requires_independent_review(ws, store, monkeypatch, valid):
    from test_pending import fake_pipeline

    fake_pipeline(monkeypatch, ws)
    store.add_rejection("update_calendar", "tool-calling:2026-12-09", "prior")
    monkeypatch.setattr(pipeline, "candidates", lambda _: [SimpleNamespace(local=False)])
    barrier = Barrier(2, timeout=4)
    calls = {}

    def executor(workspace, book, saver):
        def invoke(payload, config):
            kind, = book.outputs
            assert butler.write_scope(book)[0].paths == list(book.outputs.values())
            calls[kind] = payload["messages"][0]["content"]
            barrier.wait()
            target = workspace.resolve(book.outputs[kind])
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_text(filled(kind, {"level": "입문"}))
            return {"messages": [AIMessage("완료")]}
        return SimpleNamespace(invoke=invoke), {book.kind: "test"}

    monkeypatch.setattr(pipeline, "build_executor", executor)
    if not valid:
        monkeypatch.setattr(pipeline.lesson_review, "passages", lambda *_: [])
    q = event("parallel", "question", concept="tool-calling", text="다른 예로 설명해 줘")
    result = pipeline.process(q, ws, store, lambda *_: pytest.fail("unexpected approval"))
    run = result["execution"]
    assert set(calls) == {"research", "practice"} and "task 도구" not in calls["research"]
    assert q.text in calls["practice"] and set(run["timings"]) == {"examiner", "reteach"}
    assert store.outputs_of(q.id, "research")
    assert run["practice_review"]["passed"] == valid
    assert bool(store.outputs_of(q.id, "practice")) == valid
    assert run["complete"] == valid


@pytest.mark.parametrize("local,calendar", [(True, False), (False, True)])
def test_local_or_calendar_keeps_single_execution(ws, store, monkeypatch, local, calendar):
    q = event("serial", "question", concept="tool-calling", text="다시 설명해 줘")
    if not calendar:
        store.add_rejection("update_calendar", "tool-calling:2026-12-09", "prior")
    book = playbooks.build(q, Verdict(True), ws, store)
    seen = []
    def prepare(event, decision, plan, *args):
        seen.append(plan)
        return {p: ["파일이 없다"] for p in plan.outputs.values()}, 0
    monkeypatch.setattr(pipeline, "_prepare", prepare)
    monkeypatch.setattr(pipeline, "candidates", lambda _: [SimpleNamespace(local=local)])
    pipeline._execute(q, SimpleNamespace(explanation_level="입문"), [], book, ws, store, None, {})
    assert seen == [book] and bool(book.calendar) == calendar


def test_analogy_fallback_keeps_intact_examples_without_clipping(ws):
    from sensai import knowledge, lesson_review

    concept = knowledge.find_concept(ws, "tool-calling")
    paragraph = " ".join(f"{i}번 예에서 모델은 도구의 이름과 인자를 제시하고 실행은 앱이 맡는다." for i in range(10))
    assert 320 < len(paragraph) <= 640
    concept.body = "## 정의\n" + paragraph
    original = "## 설명\n검수할 비유\n## 비유가 맞지 않는 지점\n같을까요?"
    out = {}
    body, quote = lesson_review.anchor_analogy(original, concept, {"level": "ELI5"}, out)
    assert quote == paragraph and paragraph in body and not out["analogy_review"]["passed"]
    concept.body = "한" * 321 + "."
    assert lesson_review.anchor_analogy(original, concept, {"level": "ELI5"}, {}) is None
