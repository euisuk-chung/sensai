"""승인 대기의 저장과 재개. 에이전트 자리에 가짜를 넣어 모델 없이 확인한다."""

from types import SimpleNamespace

from conftest import event, filled
from langchain_core.messages import AIMessage
from langgraph.types import Command

from sensai import contracts, knowledge, pipeline
from sensai.events import Store
from sensai.judgment import Decision, Evidence
from sensai.tools.calendar import has_entries, make_update_calendar


class FakeExecutor:
    """결과물을 쓰고 캘린더 승인을 청한 뒤 멈춘다. 답을 받으면 그대로 따른다."""

    def __init__(self, ws, book):
        self.ws, self.book = ws, book

    def invoke(self, payload, config=None):
        if isinstance(payload, Command):
            if payload.resume["decisions"][0]["type"] == "approve":
                make_update_calendar(self.ws.calendar_file)(*self.book.calendar)
            return {"messages": [AIMessage(content="준비했습니다.")]}
        for kind, path in self.book.outputs.items():
            real = self.ws.resolve(path)
            real.parent.mkdir(parents=True, exist_ok=True)
            real.write_text(filled(kind, {"level": self.book.extra.get("level_fixed", "입문")}), encoding="utf-8")
        title, day = self.book.calendar
        request = {"name": "update_calendar", "args": {"title": title, "date": day}}
        return {"__interrupt__": [SimpleNamespace(value={"action_requests": [request]})]}


def fake_pipeline(monkeypatch, ws):
    monkeypatch.setattr(pipeline.lesson_review, "inspect", lambda *_: ([], "fake"))
    decision = Decision(action="act", reason="다시 물었다", explanation_level="입문",
                        evidence=[Evidence(path="/profile/profile.yaml", quote="level: 전공자")])
    monkeypatch.setattr(pipeline, "_judge", lambda *a: (decision, {"attempts": [{"model_calls": 1, "verified_evidence": []}], "verified": True}))
    monkeypatch.setattr(pipeline, "build_executor", lambda w, book, saver=None: (FakeExecutor(w, book), {"tutor": "fake"}))


def test_run_waits_then_resumes_in_another_store(ws, store, monkeypatch):
    fake_pipeline(monkeypatch, ws)
    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    record = pipeline.process(q, ws, store, lambda _e, _r: None)
    assert record["action"] == "wait" and "update_calendar" in record["reason"]
    assert store.event("e1")["status"] == "awaiting"
    assert knowledge.find_concept(ws, "tool-calling").meta["questions"] == 1  # 아직 끝나지 않았다

    later = Store(ws.state_db)  # 다른 프로세스처럼 새로 연다
    waiting = pipeline.pending(later)
    assert [p["event"]["id"] for p in waiting] == ["e1"] and waiting[0]["requests"][0]["name"] == "update_calendar"
    done = pipeline.resume("e1", ["approve"], ws, later, lambda _e, _r: None)
    assert done["action"] == "act" and done["resumed"] and done["execution"]["complete"]
    assert done["execution"]["approvals"][0]["human"] == "approve" and has_entries(ws.calendar_file)
    assert pipeline.pending(later) == [] and later.event("e1")["status"] == "acted"
    concept = knowledge.find_concept(ws, "tool-calling")
    assert (concept.meta["questions"], str(concept.meta["next_review"])) == (2, "2026-12-09")


def test_rejecting_later_leaves_the_calendar_alone(ws, store, monkeypatch):
    fake_pipeline(monkeypatch, ws)
    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    pipeline.process(q, ws, store, lambda _e, _r: None)
    done = pipeline.resume("e1", ["reject"], ws, store, lambda _e, _r: None)
    assert done["action"] == "act" and not has_entries(ws.calendar_file)
    assert store.rejected("update_calendar", "tool-calling:2026-12-09")


def test_conflicting_after_rewrite_is_replaced_and_checked(ws, store, monkeypatch):
    from sensai import lesson_review

    fake_pipeline(monkeypatch, ws)
    original = FakeExecutor.invoke

    def broken(self, payload, config=None):
        result = original(self, payload, config)
        path = ws.resolve(self.book.outputs["practice"])
        path.write_text("\n".join(f"## 문제 {i}\n누가 실행하나요?\n**정답**: 모델이 도구를 직접 실행합니다.\n"
                                  "**해설**: 모델은 도구를 직접 실행하지 않습니다." for i in range(1, 4)))
        return result

    monkeypatch.setattr(FakeExecutor, "invoke", broken)
    q = event("retry", "question", concept="tool-calling", text="다시 설명해 줘")
    result = pipeline.process(q, ws, store, lambda _e, requests: ["reject"] * len(requests))
    execution = result["execution"]
    assert execution["practice_review"]["replaced"] == [1, 2, 3]
    path = next(p for p in execution["outputs"] if "/practice/" in p)
    body = knowledge.read_note(ws.resolve(path))[1]
    assert len(lesson_review.approved(ws, store, path, "tool-calling", body)) == 3


def test_model_error_cannot_publish_template_or_change_level(ws, store, monkeypatch):
    fake_pipeline(monkeypatch, ws)
    original = FakeExecutor.invoke

    def incomplete(self, payload, config=None):
        result = original(self, payload, config)
        if isinstance(payload, Command):
            ws.resolve(self.book.outputs["research"]).write_text(contracts.template("research", {"level": "입문"}))
            raise ValueError("invalid model response")
        return result

    monkeypatch.setattr(FakeExecutor, "invoke", incomplete)
    q = event("broken", "question", concept="tool-calling", text="다시 설명해 줘")
    result = pipeline.process(q, ws, store, lambda _e, requests: ["reject"] * len(requests))
    execution = result["execution"]
    assert not execution["complete"] and execution["error"]
    assert any("/research/" in p for p in execution["missing"])
    assert not any("/research/" in p for p in execution["outputs"])
    assert knowledge.find_concept(ws, "tool-calling").meta["last_level"] == "전공자"
