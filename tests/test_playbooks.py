"""작업 지시서: 해결된 것은 올리지 않는다."""

from conftest import event

from sensai import knowledge
from sensai.agents import playbooks
from sensai.events import ingest


def test_rejected_calendar_proposal_is_not_offered_again(ws, store):
    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert book.calendar and book.extra["targets"]
    store.add_rejection("update_calendar", book.extra["calendar_key"], "e1")
    q2 = event("e2", "question", concept="tool-calling", text="또 설명해 줘")
    book2 = playbooks.build(q2, ingest(q2, ws, store), ws, store)
    assert book2.calendar is None and "거절" in book2.calendar_skipped


def test_corrected_misconception_leaves_the_agenda(ws, store):
    fix = event("e1", "correction", corrects="evt-h001", text="채점 오류", changes={"result": "정답"})
    ingest(fix, ws, store)
    change = event("e2", "profile_changed", changes={"daily_minutes": 10})
    book = playbooks.build(change, ingest(change, ws, store), ws, store)
    assert [a["id"] for a in book.extra["agenda"]] == ["tool-calling"]  # 익힌 react-loop은 없다
    assert book.extra["agenda"][0]["misconceptions"] == []
    assert "오개념" not in book.execute_brief(change, _decision(), knowledge.load_profile(ws))


def test_unknown_concept_gets_a_new_note_in_its_topic(ws, store):
    q = event("e1", "question", concept="agent-memory", text="장기 기억이 뭐야?")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert book.kind == "new_concept" and book.extra["title"] == "에이전트의 기억"
    assert book.outputs["concept"] == "/knowledge/ai-engineering/agentic-ai/concepts/agent-memory.md"
    assert "/sources/agent-memory-notes.md" in book.read
    stray = event("e2", "question", concept="quantum-foo", text="이건 뭐야?")
    assert playbooks.build(stray, ingest(stray, ws, store), ws, store).outputs["concept"].startswith(playbooks.UNSORTED)
    unknown = event("e3", "question", text="이건 뭐야?")
    assert isinstance(playbooks.build(unknown, ingest(unknown, ws, store), ws, store), str)


def test_first_explanation_is_capped_at_the_profile_level(ws, store):
    q = event("e1", "question", concept="agent-memory", text="장기 기억이 뭐야?")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert book.kind == "new_concept" and book.extra["level_ceiling"] == "전공자"  # 예제 프로필의 수준


def _decision():
    from sensai.judgment import Decision, Evidence

    return Decision(action="act", reason="이유", explanation_level="전공자", evidence=[Evidence(path="/p", quote="q")])


def test_repeat_question_gets_a_lower_level_ceiling_from_code(ws, store):
    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    verdict = ingest(q, ws, store)
    book = playbooks.build(q, verdict, ws, store)
    assert book.extra["level_ceiling"] == "입문"  # 마지막 설명 수준은 전공자
    assert any("입문 이하" in f for f in verdict.facts)


def test_revised_source_supersedes_the_old_summary(ws, store):
    path = "/sources/agent-memory-notes.md"
    first = event("e1", "source_added", path=path)
    assert playbooks.build(first, ingest(first, ws, store), ws, store).kind == "summarize_source"
    store.add_output("/knowledge/ai-engineering/agentic-ai/research/old.md", "e1", "summary", None)
    real = ws.resolve(path)
    real.write_text(real.read_text(encoding="utf-8") + "\n새로 덧붙인 줄이다.\n", encoding="utf-8")
    second = event("e2", "source_added", path=path)
    book = playbooks.build(second, ingest(second, ws, store), ws, store)
    assert book.kind == "revise_summary" and book.supersedes == ["/knowledge/ai-engineering/agentic-ai/research/old.md"]
    assert book.extra["changed"] == ["추가: 새로 덧붙인 줄이다."]


def test_executor_may_write_only_the_planned_outputs(ws, store):
    from sensai.agents.butler import write_scope

    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    allow, deny = write_scope(book)
    assert (allow.mode, sorted(allow.paths)) == ("allow", sorted(book.outputs.values()))
    assert deny.mode == "deny" and "/knowledge/**" in deny.paths


def test_calendar_is_not_proposed_twice(ws, store):
    from sensai.tools.calendar import make_update_calendar

    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    first = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert first.calendar
    make_update_calendar(ws.calendar_file)(*first.calendar)
    q2 = event("e2", "question", concept="tool-calling", text="한 번 더 설명해 줘")
    again = playbooks.build(q2, ingest(q2, ws, store), ws, store)
    assert again.calendar is None and "이미 캘린더에" in again.calendar_skipped


def test_follow_up_practice_checks_against_the_question_just_answered(ws, store):
    from sensai import contracts

    path = "/knowledge/ai-engineering/agentic-ai/practice/last.md"
    real = ws.resolve(path)
    real.parent.mkdir(exist_ok=True)
    real.write_text("## 문제 1\n누가 실행하나요?\n**정답**: 앱\n**해설**: 앱이 실행한다.", encoding="utf-8")
    store.add_output(path, "e1", "practice", "tool-calling")
    wrong = event("e2", "quiz_result", concept="tool-calling", text="모델이 실행한다고 답함",
                  changes={"practice": path, "n": 1, "result": "오답"})
    book = playbooks.build(wrong, ingest(wrong, ws, store), ws, store)
    ctx = book.context(_decision(), {})
    assert ctx["answered_question"] == "누가 실행하나요?"
    assert any("방금 푼 문제" in m for m in contracts.check("practice", real.read_text(), ctx))
