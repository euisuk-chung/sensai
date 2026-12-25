"""과목·난이도 선택과 오답 후 개입의 경계를 실제 작업 공간에서 확인한다."""
import re

import pytest

from conftest import event, with_practice
from sensai import classify, contracts, grading, knowledge, lesson_review, pipeline
from sensai.agents import playbooks
from sensai.events import ingest
from sensai.events.ingest import Verdict, is_chatter
from sensai.judgment import Decision, Evidence
from sensai.server import App


@pytest.mark.parametrize("title,question,level", [
    ("분수의 크기 비교", "그림으로 비교해 줘", "ELI5"),
    ("시의 화자", "어떤 표현이 단서야?", "입문"),
    ("공전과 자전", "관찰 결과를 어떻게 해석해?", "전공자"),
    ("영어 가정법", "조건이 바뀔 때 두 문장의 차이를 설명해 줘", "전문가"),
])
def test_topic_choice_passes_through_pipeline(ws, store, monkeypatch, title, question, level):
    from test_pending import fake_pipeline
    fake_pipeline(monkeypatch, ws)
    profile = knowledge.load_profile(ws)
    (ws.sources / "lesson.md").write_text(f"# {title}\n학생이 준비한 읽기 자료입니다.")
    topic = classify.named_topic(ws, title)
    assert re.fullmatch(r"topic-[a-f0-9]+", topic.concept)
    q = event("first", "question", concept=topic.concept, text=question, changes={"title": title, "requested_level": level})
    book = playbooks.build(q, Verdict(True), ws, store)
    assert book.extra["sources"] == ["/sources/lesson.md"]
    assert book.calendar[0] == "복습: " + title
    d = Decision(action="act", reason="학생의 요청", explanation_level=level, evidence=[Evidence(path="/p", quote="q")])
    brief = book.execute_brief(q, d, profile)
    assert question in brief and title in brief and playbooks.LEVEL_GUIDE[level] in brief
    check = lesson_review.AnalogyCheck(mapping="검수용 대응", stable_roles=True, agrees_with_source=True, clear_limit=True)
    monkeypatch.setattr(lesson_review, "check_analogy", lambda *_: (check, "fake"))
    record = pipeline.process(q, ws, store, lambda *_: ["reject"])
    assert record["execution"]["complete"], record["execution"]
    c = knowledge.find_concept(ws, topic.concept)
    assert (c.meta["title"], c.meta["last_level"]) == (title, level)
    assert classify.named_topic(ws, "  " + title.replace(" ", "  ") + " ").concept == c.id
    assert knowledge.load_profile(ws) == profile
    for kind, text, changes in [("question", "다른 예도 보여 줘", {}), ("quiz_result", "답", {"result": "오답"})]:
        follow = event(kind, kind, text=text, concept=c.id, changes=changes)
        again = playbooks.build(follow, ingest(follow, ws, store), ws, store)
        assert again.extra["level_fixed"] == level
        assert playbooks.LEVEL_GUIDE[level] in again.examiner_prompt


def test_direct_requests_override_profile_and_mastery(ws, store):
    assert not is_chatter("안녕, 삼각형 넓이를 알려 줘")
    assert not is_chatter("history를 배우고 싶어")
    assert classify.named_topic(ws, "에이전트의 기억").concept == "agent-memory"
    assert classify.named_topic(ws, "도구 사용과 함수 호출").concept == "tool-calling"
    assert not any(ch in classify.named_topic(ws, "../이름/주제").concept for ch in "./")
    q = event("ask", "question", text="더 쉽게", concept="react-loop", changes={"requested_level": "전문가"})
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert book.extra["level_fixed"] == "전문가" and "익힌 개념이어도" in book.criteria
    easier = event("easier", "question", concept="tool-calling", text="지난번 수업에서 들은 설명이 잘 이해가 안 됐어. 다시 알려 줘.")
    assert playbooks.build(easier, ingest(easier, ws, store), ws, store).extra["level_fixed"] == "입문"


def test_chat_room_quote_and_topic(ws, monkeypatch):
    app, seen = App(ws.root), []
    monkeypatch.setattr(app, "submit", lambda label, job: job())
    monkeypatch.setattr(app, "_process", lambda q: seen.append(q) or {})
    assert app.chat_message("질문", level="invalid") and not seen
    assert app.chat_message("", topic="   ") and not seen
    app.chat_message("", topic="고전 소설", level="입문")
    assert seen[-1].changes == {"title": "고전 소설", "requested_level": "입문"}
    app.chat_message("왜 그런가요?", "react-loop", "이해가 안 되는 부분")
    assert seen[-1].changes["level_shift"] == 0
    app.chat_message("자세히", "react-loop", "표현", level="전공자")
    assert seen[-1].changes["requested_level"] == "전공자"
    app.chat_message("더 쉽게", "react-loop", level="ELI5")
    assert seen[-1].changes["requested_level"] == "ELI5"


@pytest.mark.parametrize("grade", [grading.WRONG, grading.UNGRADED, grading.RIGHT])
def test_feedback_only_survives_manual_grading_and_correction(tmp_path, monkeypatch, grade):
    from test_server import wait_idle
    app, path = with_practice(tmp_path)
    before = app.board()["mistakes"]
    monkeypatch.setattr(grading, "grade", lambda *_: grading.Grade(grade, "code", "검사"))
    assert app.solve(path, 1, "답", followup="false")
    assert app.solve(path, 1, "답", followup=False) is None
    wait_idle(app)
    if grade != grading.WRONG:
        assert app.mark(path, 1, grading.WRONG) is None
        wait_idle(app)
    assert app.state()["records"][-1]["by"] == "code:feedback_only"
    assert app.state()["records"][-1]["calls"] == 0
    assert app.board()["mistakes"] == before
    assert app.mark(path, 1, grading.RIGHT) is None
    wait_idle(app)
    assert app.board()["mistakes"] == before
    assert app.board()["practice"]["questions"][0]["attempt"]["followup"] is False


def test_manual_practice_independent_of_review_schedule(ws, store, tmp_path):
    q = event("practice", "practice_requested", concept="react-loop")
    verdict = ingest(q, ws, store)
    assert verdict.passed
    book = playbooks.build(q, verdict, ws, store)
    assert list(book.outputs) == ["practice"] and not book.calendar
    assert book.extra["level_fixed"] == "전공자"
    c = knowledge.find_concept(ws, "react-loop")
    before = c.meta["next_review"]
    pipeline._update_state(q, None, book, ws, store, {"outputs": list(book.outputs.values()), "approvals": [], "complete": True})
    assert knowledge.find_concept(ws, c.id).meta["next_review"] == before
    app, _ = with_practice(tmp_path)
    record = app._process(event("dup", "practice_requested", concept="tool-calling"))
    assert record["decided_by"] == "code:practice_ready" and record["model_calls"] == 0


def test_replacement_prioritizes_related_source_and_preserves_proof(ws, monkeypatch):
    sources = [("/a", "이야기의 배경은 사건이 일어나는 시간과 장소를 함께 가리키는 말입니다."),
               ("/b", "화자의 마음은 시에 나타난 표현에서 짐작할 수 있어요."),
               ("/c", "운율은 말의 소리가 반복될 때 생기는 리듬이에요.")]
    monkeypatch.setattr(lesson_review, "passages", lambda *_: sources)
    out = {}
    result = lesson_review.review(ws, None, "", {"practice_focus": "화자가 느낀 마음을 어떻게 알아?"}, out)
    first = contracts.questions(result)[0]
    assert first["explanation"] == sources[1][1]
    assert out["practice_review"]["items"][0]["path"] == "/b"
    assert out["practice_review"]["digest"] == lesson_review.digest(contracts.questions(result), sources)


def test_named_level_and_cli_share_display_choices(monkeypatch, tmp_path):
    from sensai import commands, cli
    from test_cli import sensai
    assert commands.parse("난이도를 심화로 바꿔 줘").changes == {"level": "전공자"}
    assert classify.in_room("기초부터 알려 줘", "a").changes == {"requested_level": "입문"}
    assert classify.in_room("응용 단계로 해 보자", "a").changes == {"requested_level": "전문가"}
    assert not classify.in_room("응용 문제에서 쓰이는 식이 궁금해", "a").changes
    home = tmp_path / "blank"
    sensai(monkeypatch, home, "init")
    seen = []
    monkeypatch.setattr(cli, "run", lambda q, _: seen.append(q))
    sensai(monkeypatch, home, "ask", "처음부터 알려 줘", "--topic", "문장 구조", "--level", "입문")
    assert seen[0].changes == {"requested_level": "입문", "title": "문장 구조"}


def test_previous_answer_guides_cloze_without_repeating_question():
    sources = [("/a", "미술관에서는 작품마다 서로 다른 재료와 표현 방법을 비교할 수 있습니다."),
               ("/b", "이 작품의 그림자는 빛의 방향을 짐작하는 단서입니다.")]
    q, index = lesson_review._replacement(sources, set(), [], lesson_review._terms("그림자"))
    assert index == 2 and q["answer"] == "그림자"
    assert q["question"].split(". ", 1)[1].replace("〔빈칸〕", q["answer"]) == sources[1][1]


def test_demo_wrong_answer_targets_the_output_not_a_side_term(ws, store):
    from conftest import EXAMPLE
    from scripts import replay
    rows, _ = replay.validated_events(EXAMPLE, EXAMPLE.parents[1] / "evals/demo.yaml", ["evt-0008"])
    q = rows[0][0]
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    c = knowledge.find_concept(ws, q.concept)
    result = lesson_review.review(ws, c, "", book.extra, {})
    first = contracts.questions(result)[0]
    assert first["answer"] in ("요청", "이름과 인자")
    assert first["question"].split(". ", 1)[1].replace("〔빈칸〕", first["answer"]) == first["explanation"]


def test_subject_evaluation_is_explicit_and_covers_matrix():
    from scripts import subject_eval
    rows = subject_eval.scenarios()
    assert len(rows) == len({(case["subject"], level) for case, level in rows}) == 16
    assert {level for case, level in rows if case["practice_level"] == level} == set(knowledge.LEVELS)
    for case, level in rows:
        assert case["title"] and case["reading"] and case["question"]


def test_examiner_sees_selected_source_and_student_level(ws, store):
    q = event("manual-practice", "practice_requested", concept="tool-calling")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    assert "/sources/tool-calling-notes.md" in book.examiner_prompt
    assert playbooks.LEVEL_GUIDE["전공자"] in book.examiner_prompt


def test_definition_in_question_must_not_reveal_answer():
    assert lesson_review.reveals_definition(
        "시의 화자가 무엇인지 적어 볼까요? 화자는 쉽게 말해 시 속에서 말하는 목소리예요. 시인과 같을까요?",
        "시의 화자는 시 속에서 말하는 목소리이다. 화자와 시인이 반드시 같은 사람은 아니다.")
    assert not lesson_review.reveals_definition("시의 화자란 무엇인가요? 한 문장으로 적어 보세요.", "시 속에서 말하는 목소리예요.")


def test_conditional_claim_cannot_become_absolute():
    from conftest import filled
    sources = [("/a", "달의 절반은 보통 햇빛을 받는다.")]
    item = {"answer": "달은 빛을 반사해요.", "explanation": "스스로 빛나는 게 아니라 햇빛 받는 면이 항상 절반이라는 점이 중요해요."}
    assert lesson_review.strengthens_claim(item, sources)
    item["explanation"] = "항상 달의 절반이 햇빛을 받는 것은 아니에요."
    assert not lesson_review.strengthens_claim(item, sources)
    ctx = {"level": "입문"}
    body = filled("research", ctx) + "\n보통 늘 햇빛을 받아요."
    assert any("조건" in message for message in contracts.check("research", body, ctx))


@pytest.mark.parametrize("sentence,bad", [
    ("분모가 같아서, 두 값을 바로 비교할 수 있어요.", "같아서"),
    ("두 물체 사이로 들어가는 현상을 관찰해요.", "들어가"),
    ("밝은 부분의 비율이 달라지는 현상이에요.", "달라지"),
    ("표준 영어에서는 과거시제를 사용합니다.", "영어에서"),
    ("여기에서 10/15와 9/15를 비교합니다.", "10"),
    ("이 시에서 이야기를 건네는 사람을 찾아보세요.", "시인"),
])
def test_cloze_rejects_fragments_and_missing_terms(sentence, bad):
    assert lesson_review._cloze(sentence, bad, []) is None


def test_validated_cloze_suggestion_and_numeric_fallback():
    line = "3/5는 9/15와 같고 2/3은 10/15와 같아서, 3/5보다 2/3이 더 커요."
    suggestion = lesson_review.Check(number=1, source=0, reason="검사", supported=False,
                                     consistent=False, clear=False, distinct=False, fallback_source=1, fallback_answer="10/15")
    for hint in ["10/15", "원문에 없는 말"]:
        suggestion.fallback_answer = hint
        item, _ = lesson_review._replacement([("/a", line)], set(), [], suggestion=suggestion)
        assert item["answer"] == ("10/15" if hint == "10/15" else "9/15")
        assert item["question"].split(". ", 1)[1].replace(lesson_review.BLANK, item["answer"]) == line


def test_mistaken_link_is_prioritized_only_after_source_review(ws, monkeypatch):
    sources = [("/a", "달은 태양 빛을 반사해서 보인다."),
               ("/b", "달의 절반은 보통 햇빛을 받는다."),
               ("/c", "달이 지구의 그림자 속으로 들어가는 현상은 월식이며 평소 달의 위상 변화와 구별한다.")]
    rows = [("달이 밝게 보이는 까닭은?", "태양 빛의 반사"), ("달에서 보통 햇빛을 받는 면은?", "절반"),
            ("지구의 그림자 속에 달이 들어가는 현상은?", "월식")]
    body = "\n".join(f"## 문제 {i}\n{q}\n**정답**: {a}\n**해설**: {sources[i-1][1]}" for i, (q,a) in enumerate(rows,1))
    checks = [lesson_review.Check(number=i, source=i, supported=True, consistent=True, clear=True,
                                  distinct=True, reason="ok") for i in range(1, 4)]
    monkeypatch.setattr(lesson_review, "passages", lambda *_: sources)
    monkeypatch.setattr(lesson_review, "inspect", lambda *_: (checks, "fake"))
    ctx = {"practice_focus": "달의 위상은 태양 빛의 반사와 보이는 면의 비율에 의해 달라진다.",
           "student_answer": "지구 그림자가 날마다 달을 가려서 모양이 변해요."}
    log = {}
    result = lesson_review.review(ws, None, body, ctx, log)
    assert contracts.questions(result)[0]["answer"] == "월식"
    assert log["practice_review"]["items"][0]["draft_number"] == 3
    assert log["practice_review"]["items"][0]["quote"] == sources[2][1]
    assert ctx["student_answer"] not in result


def test_english_blank_leaves_particle_visible_and_accepts_legacy_answers(ws):
    line = "since와 for는 둘 다 지금까지 이어지는 일을 말할 때 쓰는 영어 표현이에요."
    question = lesson_review._cloze(line, "for는", [])
    assert question["answer"] == "for" and "〔빈칸〕는" in question["question"]
    old = lesson_review.CLOZE + line.replace("for는", lesson_review.BLANK)
    for answer in ("for", "for는"):
        assert grading.grade(ws, old, "for는", line, answer).result == grading.RIGHT
    assert grading.grade(ws, old, "for는", line, "since").result == grading.WRONG
