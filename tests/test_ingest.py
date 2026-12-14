"""사전 필터: 정답이 있는 판정은 코드가 끝낸다."""

from conftest import event

from sensai import knowledge
from sensai.events import ingest


def test_same_event_id_is_held(ws, store):
    q = event("e1", "question", concept="tool-calling", text="함수 호출이 뭐야?")
    assert ingest(q, ws, store).passed
    again = ingest(q, ws, store)
    assert (again.passed, again.rule) == (False, "duplicate_event")
    assert store.event("e1")["deliveries"] == 2


def test_chatter_is_held_but_question_passes(ws, store):
    assert ingest(event("e1", "question", text="고마워, 오늘도 잘 부탁해"), ws, store).rule == "chatter"
    assert ingest(event("e2", "question", concept="tool-calling", text="고마워. 그런데 인자는 누가 정해?"), ws, store).passed


def test_same_source_content_under_another_name(ws, store):
    assert ingest(event("e1", "source_added", path="/sources/agent-memory-notes.md"), ws, store).passed
    copy = ingest(event("e2", "source_added", path="/sources/inbox-agent-memory-copy.md"), ws, store)
    assert copy.rule == "duplicate_source"
    assert ingest(event("e3", "source_added", path="/sources/none.md"), ws, store).rule == "missing_source"


def test_new_wrong_answer_becomes_misconception_and_repeat_is_held(ws, store):
    wrong = dict(concept="tool-calling", text="'함수를 실행한 결과'라고 답함", changes={"result": "오답"})
    first = ingest(event("e1", "quiz_result", **wrong), ws, store)
    assert first.passed
    assert len(knowledge.find_concept(ws, "tool-calling").valid_misconceptions) == 2
    repeat = ingest(event("e2", "quiz_result", **wrong), ws, store)
    assert repeat.rule == "duplicate_record"
    assert len(knowledge.find_concept(ws, "tool-calling").valid_misconceptions) == 2


def test_correct_answer_is_held(ws, store):
    right = event("e1", "quiz_result", concept="tool-calling", text="'애플리케이션'이라고 답함", changes={"result": "정답"})
    assert ingest(right, ws, store).rule == "not_wrong"


def test_correction_marks_misconception_and_holds_when_nothing_derived(ws, store):
    fix = event("e1", "correction", corrects="evt-h001", text="채점 오류", changes={"result": "정답"})
    verdict = ingest(fix, ws, store)
    assert verdict.rule == "nothing_derived"
    concept = knowledge.find_concept(ws, "tool-calling")
    assert concept.valid_misconceptions == []
    assert concept.meta["misconceptions"][0]["corrected_by"] == "e1"


def test_correction_passes_when_practice_exists(ws, store):
    store.add_output("/knowledge/ai-engineering/agentic-ai/practice/tool-calling-x.md", "x", "practice", "tool-calling")
    fix = event("e1", "correction", corrects="evt-h001", text="채점 오류", changes={"result": "정답"})
    verdict = ingest(fix, ws, store)
    assert verdict.passed and verdict.context["practices"]


def test_correction_without_change_or_target(ws, store):
    same = event("e1", "correction", corrects="evt-h001", text="다시 봐도 오답", changes={"result": "오답"})
    assert ingest(same, ws, store).rule == "no_change"
    assert ingest(event("e2", "correction", corrects="nope", changes={"result": "정답"}), ws, store).rule == "missing_target"


def test_profile_change_only_when_value_differs(ws, store):
    assert ingest(event("e1", "profile_changed", changes={"daily_minutes": 30}), ws, store).rule == "no_change"
    changed = ingest(event("e2", "profile_changed", changes={"daily_minutes": 10}), ws, store)
    assert changed.passed and changed.context["diff"] == {"daily_minutes": [30, 10]}
    assert knowledge.load_profile(ws)["daily_minutes"] == 10


def test_revised_source_reports_changed_lines_and_whitespace_only_is_held(ws, store):
    path = "/sources/agent-memory-notes.md"
    real = ws.resolve(path)
    assert ingest(event("e1", "source_added", path=path), ws, store).passed
    store.add_output("/knowledge/x/summary.md", "e1", "summary", None)

    real.write_text(real.read_text(encoding="utf-8").replace("직접 고친다", "승인한다"), encoding="utf-8")
    revised = ingest(event("e2", "source_added", path=path), ws, store)
    assert revised.passed and revised.context["summaries"] == ["/knowledge/x/summary.md"]
    assert len(revised.context["added"]) == 1 and "승인한다" in revised.context["added"][0]
    assert len(revised.context["removed"]) == 1

    real.write_text(real.read_text(encoding="utf-8").replace("\n", "  \n\n"), encoding="utf-8")
    assert ingest(event("e3", "source_added", path=path), ws, store).rule == "no_change"
    assert ingest(event("e4", "source_added", path=path), ws, store).rule == "duplicate_source"


def test_basis_change_is_decided_by_code_and_feeds_the_next_brief(ws, store):
    from sensai.agents import playbooks

    def change(i, sources):
        return ingest(event(f"b{i}", "basis_changed", concept="tool-calling", changes={"sources": sources}), ws, store)

    assert change(1, ["/sources/tool-calling-notes.md"]).rule == "no_change"
    assert change(2, ["/sources/none.md"]).rule == "missing_source" and change(3, ["/profile/profile.yaml"]).rule == "missing_source"
    three = ["/sources/tool-calling-notes.md", "/sources/react-loop-notes.md", "/sources/agent-memory-notes.md"]
    many = change(4, three)                                               # 세 개도 고를 수 있다. 많으면 코드가 대목을 골라 건넨다
    assert many.done and many.rule == "basis"
    q = event("q8", "question", concept="tool-calling", text="도구 호출을 다시 설명해 줘")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    digest = book.extra["basis"]
    assert digest["path"] in book.read and not any(p.startswith("/sources/") for p in book.read)
    assert digest["sources"] == three and all(n >= 1 for n in digest["picked"].values())   # 고른 자료마다 대목이 하나는 들어간다
    text = ws.resolve(digest["path"]).read_text(encoding="utf-8")
    for s in three:                                                        # 대목은 원문에 글자 그대로 있다
        original = ws.resolve(s).read_text(encoding="utf-8")
        assert f"## {s}" in text
    body = text.split("## /sources/", 1)[1]
    assert any(line.strip() and line.strip() in ws.resolve(three[0]).read_text(encoding="utf-8") for line in body.splitlines()[1:])
    done = change(5, ["/sources/react-loop-notes.md"])
    assert done.done and done.rule == "basis"
    assert knowledge.find_concept(ws, "tool-calling").meta["sources"] == ["/sources/react-loop-notes.md"]
    q = event("q9", "question", concept="tool-calling", text="다시 설명해 줘")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert "/sources/react-loop-notes.md" in book.read and "/sources/tool-calling-notes.md" not in book.read


def test_index_picks_the_passages_closest_to_the_question():
    from sensai import index

    long = "\n\n".join(f"문단 {i}: 날씨와 점심 이야기만 적은 글이다." for i in range(40))
    text = long + "\n\n## 핵심\n\n모델은 함수 이름과 인자를 내놓고 실행은 애플리케이션이 한다.\n\n" + long
    parts = index.passages(text)
    assert all(len(p) <= index.PASSAGE for p in parts) and any(p.startswith("## 핵심\n모델은") for p in parts)   # 제목은 다음 문단에 붙는다
    scores = index.rank("함수 호출에서 실행은 누가 하나", [("a", p) for p in parts])
    assert parts[scores.index(max(scores))].startswith("## 핵심")
    assert index.passages("가" * 2000) and all(len(p) <= index.PASSAGE for p in index.passages("가" * 2000))


def test_correction_targets_only_the_derived_exercise(ws, store):
    for index in (1, 2):
        path = f"/knowledge/p{index}.md"
        store.add_output(path, "evt-h001", "practice", "tool-calling")
        store.set_meta("targets:v1:" + path, ["evt-h001"] if index == 1 else ["other"])
    verdict = ingest(event("fixed", "correction", corrects="evt-h001", changes={"result": "정답"}), ws, store)
    assert verdict.context["practices"] == verdict.context["affected_practices"] == ["/knowledge/p1.md"]
