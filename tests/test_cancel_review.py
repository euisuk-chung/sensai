"""취소와 복습 예정 시각: 모델 없이 코드가 정하는 부분."""

from conftest import event

from sensai import knowledge
from sensai.agents import playbooks
from sensai.events import ingest
from sensai.judgment import Decision, Evidence
from sensai.pipeline import _update_state
from sensai.tools.calendar import has_entries, make_update_calendar

TOPIC = "/knowledge/ai-engineering/agentic-ai"


def _acted(ws, store, q, approvals):
    """모델 대신 결과물을 써 두고, 실행이 끝난 뒤 코드가 하는 일을 돌린다."""
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    for kind, path in book.outputs.items():
        real = ws.resolve(path)
        real.parent.mkdir(parents=True, exist_ok=True)
        real.write_text("## 설명\n본문", encoding="utf-8")
        store.add_output(path, q.id, kind, book.concept)
    decision = Decision(action="act", reason="이유", explanation_level="입문", evidence=[Evidence(path="/p", quote="q")])
    execution = {"outputs": list(book.outputs.values()), "approvals": approvals, "complete": True}
    _update_state(q, decision, book, ws, store, execution)
    return book


def test_cancel_restores_state_calendar_and_marks_outputs(ws, store):
    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    book = _acted(ws, store, q, [{"human": "approve"}])
    make_update_calendar(ws.calendar_file)(*book.calendar)
    concept = knowledge.find_concept(ws, "tool-calling")
    assert (concept.meta["questions"], concept.meta["last_level"], concept.meta["next_review"]) == (2, "입문", "2026-12-09")
    assert has_entries(ws.calendar_file)

    verdict = ingest(event("c1", "cancel", corrects="e1"), ws, store)
    assert verdict.done and verdict.rule == "cancel"
    concept = knowledge.find_concept(ws, "tool-calling")
    assert (concept.meta["questions"], concept.meta["last_level"]) == (1, "전공자")
    assert not has_entries(ws.calendar_file)
    assert store.active_outputs("research") == [] and store.active_outputs("practice") == []
    meta, _ = knowledge.read_note(ws.resolve(book.outputs["research"]))
    assert meta["status"] == "취소됨"

    assert ingest(event("c2", "cancel", corrects="e1"), ws, store).rule == "already_cancelled"
    assert ingest(event("c3", "cancel", corrects="nope"), ws, store).rule == "missing_target"


def test_cancel_keeps_values_a_later_event_changed(ws, store):
    _acted(ws, store, event("e1", "question", concept="tool-calling", text="다시"), [])
    _acted(ws, store, event("e2", "question", concept="tool-calling", text="또 다시"), [])
    ingest(event("c1", "cancel", corrects="e1"), ws, store)
    assert knowledge.find_concept(ws, "tool-calling").meta["questions"] == 3  # e2가 바꾼 값은 그대로


def test_cancel_revives_what_the_output_superseded(ws, store):
    old, new = f"{TOPIC}/practice/old.md", f"{TOPIC}/practice/new.md"
    for path, ev in ((old, "a"), (new, "b")):
        ws.resolve(path).parent.mkdir(parents=True, exist_ok=True)
        ws.resolve(path).write_text("## 문제 1", encoding="utf-8")
        store.add_output(path, ev, "practice", "tool-calling")
    store.supersede(old, new)
    knowledge.stamp(ws.resolve(old), {"status": "대체됨", "superseded_by": new})
    assert ingest(event("c1", "cancel", path=new), ws, store).done
    assert [r["path"] for r in store.active_outputs("practice")] == [old]
    assert knowledge.read_note(ws.resolve(old))[0] == {"status": "유효"}


def test_review_due_rules(ws, store):
    day = "2026-12-09T09:00:00+09:00"
    assert ingest(event("r1", "review_due", concept="react-loop", at=day), ws, store).rule == "already_mastered"
    early = event("r2", "review_due", concept="tool-calling", at="2026-12-08T09:00:00+09:00")
    assert ingest(early, ws, store).rule == "not_due"
    due = event("r3", "review_due", concept="tool-calling", at=day)
    verdict = ingest(due, ws, store)
    assert verdict.passed
    book = playbooks.build(due, verdict, ws, store)
    assert book.kind == "review" and list(book.outputs) == ["practice"] and book.extra["targets"]
    store.add_output(book.outputs["practice"], "r3", "practice", "tool-calling")
    again = event("r4", "review_due", concept="tool-calling", at="2026-12-09T18:00:00+09:00")
    assert ingest(again, ws, store).rule == "covered_today"
