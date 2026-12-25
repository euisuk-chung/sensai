"""화면 서버: 모델 없이 끝나는 경로. 화면의 일도 같은 파이프라인을 지난다."""

import shutil
import time

from conftest import EXAMPLE, register_fixture, with_practice

from sensai.server import App


def wait_idle(app: App, seconds: float = 5.0) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline and (app.queued or app.current):
        time.sleep(0.02)
    assert not app.queued and not app.current


def test_chat_and_source_go_through_the_pipeline(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    app.chat_message("고마워, 오늘도 잘 부탁해")
    wait_idle(app)
    state = app.state()
    assert [m["role"] for m in state["chat"]] == ["user", "assistant"]
    assert state["records"][-1]["by"] == "code:chatter" and state["chat"][-1]["action"] == "hold"
    assert "보류" in app.record(0)
    message_id = state["chat"][-1]["event"]
    assert "보류" in app.event_record(message_id)["text"]
    assert "error" in app.explanation_record(message_id)

    assert app.add_source("../../evil.sh", "x") is not None      # 이름 검사
    assert app.add_source("none.exe", "x") is not None
    assert app.file("/../../etc/passwd") is None and app.file("/profile/profile.yaml")

    assert len(App(tmp_path / "ws").chat) == 2                    # 대화는 파일에 남는다


def test_board_shows_aids_and_hides_answers_until_solved(tmp_path):
    app, practice = with_practice(tmp_path)
    board = app.board()
    assert board["concept"]["id"] == "tool-calling" and board["explanation"]["skill"] == "worked-example"
    assert board["diagram"] == [["요청", "실행"], ["실행", "결과"]] and board["card"]["흔한 오해"] == "한 번에 한다"
    assert board["sources"] == ["/sources/tool-calling-notes.md"] and board["read"] == []   # 읽을 자료는 코드가 정한 그대로다
    listed = {s["name"]: s for s in app.state()["sources"]}
    assert listed["tool-calling-notes.md"]["concepts"] == ["tool-calling"] and listed["tool-calling-notes.md"]["chars"] > 0
    first = board["practice"]["questions"][0]
    assert first["question"] == "누가 실행하는가?" and "answer" not in first and first["attempt"] is None

    assert app.solve(practice, 9, "x") and app.solve("/profile/profile.yaml", 1, "x")   # 없는 문제, 문제 파일이 아닌 것
    assert app.solve(practice, 1, " 애플리케이션. ") is None                              # 글자 그대로 같으면 코드가 채점한다
    wait_idle(app)
    first = app.board()["practice"]["questions"][0]
    assert first["attempt"]["result"] == "정답" and first["attempt"]["by"] == "code" and first["answer"] == "애플리케이션"
    record = app.state()["records"][-1]
    assert (record["type"], record["by"]) == ("quiz_result", "code:not_wrong")
    assert app.solve(practice, 1, "다시") == "이미 답한 문제예요."
    assert len(App(tmp_path / "ws").attempts) == 1                                        # 답은 파일에 남는다


def test_user_can_correct_a_grade(tmp_path):
    from sensai import knowledge

    app, practice = with_practice(tmp_path)
    app.solve(practice, 1, "애플리케이션")
    wait_idle(app)
    before = len(knowledge.find_concept(app.ws, "tool-calling").valid_misconceptions)
    assert app.mark(practice, 1, "정답") == "채점 결과가 그대로예요."
    assert app.mark(practice, 2, "오답") == "아직 답하지 않은 문제예요."
    app._process = lambda event: {"event": event.model_dump(), "action": "hold", "reason": "", "decided_by": "code:test"}
    seen = []
    app.simple = lambda label, event: seen.append(event)
    assert app.mark(practice, 1, "오답") is None
    assert seen[0].type == "correction" and seen[0].changes == {"result": "오답"} and seen[0].corrects.startswith("evt-")
    tried = app.board()["practice"]["questions"][0]["attempt"]
    assert (tried["result"], tried["by"], tried["corrected"]) == ("오답", "user", seen[0].corrects)

    # 정답 → 오답으로 바로잡으면 그 답이 오개념으로 올라간다(코드가 정한다)
    from sensai.events.ingest import ingest
    verdict = ingest(seen[0], app.ws, app.store())
    assert verdict.passed and len(knowledge.find_concept(app.ws, "tool-calling").valid_misconceptions) == before + 1


def test_reply_never_carries_the_answers_of_a_practice_file(tmp_path):
    app, practice = with_practice(tmp_path)
    record = {"action": "act", "reason": "r", "decided_by": "model", "event": {"id": "e", "concept": "tool-calling"},
              "execution": {"message": "문제를 준비했어요.", "outputs": [practice], "complete": True}}
    said = app._reply(record)
    assert "애플리케이션" not in said and "정답" in said and "칠판" in said      # 정답의 내용은 없고, 칠판으로 안내한다


def _pdf(text: str) -> bytes:
    """글자 한 줄이 든 한 쪽짜리 PDF. 글자가 없으면 빈 쪽이다."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode() if text else b""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for n, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


def test_attached_files_become_sources(tmp_path):
    import base64

    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    seen = []
    app._process = lambda event: seen.append(event) and None            # 자료 이벤트의 판단은 모델의 일이라 여기서는 받기만 한다
    line = "An attached file becomes a source only after code extracts its text."
    assert app.add_source("lecture (1).pdf", "", base64.b64encode(_pdf(line)).decode()) is None
    saved = (tmp_path / "ws" / "sources" / "lecture -1-.md").read_text(encoding="utf-8")
    assert line in saved and saved.startswith("> 원본 파일: lecture -1-.pdf · 1쪽")
    assert "글자를 뽑지 못했다" in app.add_source("scan.pdf", "", base64.b64encode(_pdf("")).decode())   # 스캔한 PDF
    assert "읽지 못했다" in app.add_source("broken.pdf", "", "not-a-pdf")
    assert app.add_source("empty.md", "  ") is not None
    wait_idle(app)
    assert [e.path for e in seen] == ["/sources/lecture -1-.md"] and seen[0].type == "source_added"
    assert not (tmp_path / "ws" / "sources" / "scan.md").exists()


def test_first_user_answers_become_memory_and_profile(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    assert app.state()["memory"] is False                                   # 없으면 화면이 세 질문을 묻는다
    assert app.set_memory("", "무엇이든", "입문", "") is not None
    assert app.set_memory("의석", "새 분야를 남에게 설명할 만큼", "대학원생", "") is not None   # 없는 수준
    before = app.state()["profile"]
    assert app.set_memory(before["honorific"].removesuffix(" 님"), before["goal"], before["level"], before["explanation_style"]) is None
    wait_idle(app)                                                         # 값이 그대로면 코드가 보류한다(모델을 부르지 않는다)
    state = app.state()
    assert state["memory"] is True and state["records"][-1]["by"] == "code:no_change"
    text = app.file("/profile/memory.md")
    assert before["honorific"] in text and before["goal"] in text and f"수준: {before['level']}" in text


def test_reply_says_what_a_rejection_applied_to(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    record = {"action": "act", "reason": "다시 물었다", "decided_by": "model", "execution": {
        "message": "준비했어요.", "outputs": [], "complete": True,
        "approvals": [{"tool": "update_calendar", "args": {}, "human": "reject"}]}}
    said = app._reply(record)
    assert "캘린더에 넣지 않았어요" in said and "문제" not in said
    record["execution"]["approvals"][0]["human"] = "approve"
    assert "캘린더에 넣었어요" in app._reply(record)


def test_tutor_persona_changes_only_the_tone(tmp_path):
    from sensai import knowledge, soul
    from sensai.agents import playbooks
    from sensai.events import Event
    from sensai.events.ingest import Verdict
    from sensai.judgment import Decision

    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    assert app.state()["persona"]["name"] == soul.DEFAULT and soul.tone(knowledge.load_profile(app.ws)) == ""   # 기본은 지시서에 아무것도 더하지 않는다
    assert app.set_persona("없는 성격", "") is not None and app.set_persona(soul.CUSTOM, "  ") is not None
    assert app.set_persona("스파르타", "") is None
    wait_idle(app)                                                         # 성격만 바뀌면 코드가 끝낸다. 수업을 다시 짜지 않는다
    state = app.state()
    assert state["records"][-1]["by"] == "code:persona" and state["records"][-1]["action"] == "act" and state["records"][-1]["calls"] == 0
    assert state["persona"]["name"] == "스파르타" and "## 스파르타" in app.file("/profile/soul.md")

    profile = knowledge.load_profile(app.ws)
    event = Event(id="evt-t1", type="question", at="2026-12-12T10:00:00+09:00", text="다시 설명해 줘", concept="tool-calling")
    book = playbooks.build(event, Verdict(True), app.ws, app.store())
    decision = Decision(action="act", reason="다시 물었다", evidence=[], explanation_level="입문")
    brief = book.execute_brief(event, decision, profile)
    assert "선생님의 말투: " + soul.PRESETS["스파르타"] in brief and "파일의 틀은 그대로" in brief
    assert "선생님의 말투" not in book.execute_brief(event, decision, {**profile, "persona": soul.DEFAULT})

    assert app.set_persona(soul.CUSTOM, "말은 짧게,   질문으로 되묻는다") is None
    wait_idle(app)
    assert soul.tone(knowledge.load_profile(app.ws)) == "말은 짧게, 질문으로 되묻는다"


def test_clearing_the_chat_keeps_everything_else(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    assert app.clear_chat() is not None                                   # 비울 것이 없다
    app.chat_message("고마워, 오늘도 잘 부탁해")
    wait_idle(app)
    records, concepts = len(app.state()["records"]), len(app.state()["concepts"])
    assert app.clear_chat() is None
    state = app.state()
    assert state["chat"] == [] and len(state["records"]) == records and len(state["concepts"]) == concepts
    kept = list((tmp_path / "ws").glob("chat-*.jsonl"))
    assert len(kept) == 1 and "고마워" in kept[0].read_text(encoding="utf-8")   # 지운 대화는 보관한다
    assert App(tmp_path / "ws").chat == []


def test_a_quote_from_the_board_goes_to_that_concept_without_classifying(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    seen = []
    app._process = lambda event: seen.append(event) or {"action": "hold", "reason": "테스트", "decided_by": "code:test", "event": {"id": event.id}}
    app.chat_message("이게 무슨 뜻이에요?", "tool-calling", "모델은 함수를   직접 실행하지 않는다 " + "가" * 400)
    wait_idle(app)
    assert len(seen) == 1 and seen[0].type == "question" and seen[0].concept == "tool-calling"      # 분류 모델을 부르지 않는다
    assert '"모델은 함수를 직접 실행하지 않는다' in seen[0].text and seen[0].text.endswith("이게 무슨 뜻이에요?")
    said = app.state()["chat"][0]
    assert said["text"] == "이게 무슨 뜻이에요?" and len(said["quote"]) == 300
    app.chat_message("고마워, 오늘도 잘 부탁해", "없는-개념", "인용")                      # 개념이 없으면 인용을 쓰지 않는다
    wait_idle(app)
    assert "quote" not in app.state()["chat"][-2]


def test_teacher_calls_the_student_by_the_remembered_name(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    name = app.state()["profile"]["honorific"]
    wait = {"action": "wait", "reason": "", "decided_by": "model"}
    assert app._reply(wait).startswith(name + ", ")
    app.chat_message("고마워, 오늘도 잘 부탁해")
    wait_idle(app)
    assert app.state()["chat"][-1]["text"].startswith(name + ", ")


def test_setup_helper_understands_fixed_phrases_without_a_model():
    from sensai import commands, soul

    def changes(text):
        return commands.parse(text).changes

    assert changes("스파르타로 바꿔 줘") == {"persona": "스파르타", "persona_note": ""}
    assert changes("친절한 선생님으로") == {"persona": soul.DEFAULT, "persona_note": ""}
    assert changes("성격: 말은 짧게 하는 선생님") == {"persona": soul.CUSTOM, "persona_note": "말은 짧게 하는 선생님"}
    assert changes("하루 20분으로 줄여 줘") == {"daily_minutes": 20}
    assert changes("수준을 입문으로") == {"level": "입문"} and changes("난이도 eli5") == {"level": "ELI5"}
    assert changes("서쿠라고 불러 줘") == {"honorific": "서쿠 님"} and changes("나를 하늘이라고 불러") == {"honorific": "하늘 님"}
    assert changes("목표: 남에게 설명할 수 있을 만큼") == {"goal": "남에게 설명할 수 있을 만큼"}
    assert [commands.parse(t).kind for t in ("방금 만든 것 취소해 줘", "지금 설정 보여 줘", "클라우드 허용해 줘", "오늘 날씨 어때")] == ["cancel", "show", "open", "unknown"]
    assert commands.parse("sk-" + "a1B2" * 8).kind == "secret" and commands.parse("키는 a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6 야").kind == "secret"
    assert commands.clean({"daily_minutes": 2})[1] and commands.clean({"level": "박사"})[1] and commands.clean({"role": "admin"})[1]   # 정해진 값만 받는다
    assert commands.clean({"daily_minutes": "20"})[0] == {"daily_minutes": 20}


def test_setup_helper_changes_settings_apart_from_the_lesson_chat(tmp_path):
    from sensai import knowledge, soul

    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    before = knowledge.load_profile(app.ws)["honorific"]
    app.setup_message("스파르타로 바꿔 줘")
    wait_idle(app)
    state = app.state()
    assert state["chat"] == [] and [m["role"] for m in state["setup"]["chat"]] == ["user", "assistant"]   # 수업 대화에는 적히지 않는다
    said = state["setup"]["chat"][-1]
    assert state["records"][-1]["by"] == "code:persona" and state["persona"]["name"] == "스파르타"
    assert said["text"].startswith("바꿨어요: 선생님의 성격") and said["undo"]["persona"] == soul.DEFAULT

    assert app.undo(said["id"]) is None and app.undo(said["id"]) is not None            # 되돌리기는 한 번
    wait_idle(app)
    assert app.state()["persona"]["name"] == soul.DEFAULT and "## " + soul.DEFAULT in app.file("/profile/soul.md")

    app.setup_message("서쿠라고 불러 줘")                                                # 호칭만 바뀌면 코드가 끝낸다
    wait_idle(app)
    state = app.state()
    assert state["records"][-1]["by"] == "code:honorific" and state["records"][-1]["calls"] == 0 and state["profile"]["honorific"] == "서쿠 님"
    assert state["setup"]["chat"][-1]["undo"] == {"honorific": before}

    key = "sk-" + "a1B2" * 8                                                             # 키는 받지 않고 남기지 않는다
    app.setup_message(f"내 키는 {key} 야")
    assert key not in (tmp_path / "ws" / "chat.jsonl").read_text(encoding="utf-8") and app.state()["setup"]["chat"][-1]["open"] == "llm"
    records = len(app.state()["records"])
    app.setup_message("오늘 날씨 어때")
    app.setup_message("지금 설정 보여 줘")
    lines = app.state()["setup"]["chat"]
    assert "알아듣지 못했어요" in lines[-3]["text"] and "서쿠 님" in lines[-1]["text"] and len(app.state()["records"]) == records
    app.setup_message("방금 만든 것 취소해 줘")                                          # 취소는 무엇을 취소할지 보여 주고 확인을 받는다
    asked = app.state()["setup"]["chat"][-1]
    assert (asked.get("cancel") or "취소할 결과물이 없어요" in asked["text"]) and len(app.state()["records"]) == records
    assert app.apply_profile({"role": "admin"}, "x") is not None


def test_chat_and_records_carry_their_concept(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    app._process = lambda event: {"action": "hold", "reason": "테스트", "decided_by": "code:test", "event": {"id": event.id, "concept": event.concept}}
    app.chat_message("이게 무슨 뜻이에요?", "tool-calling", "모델은 함수를 직접 실행하지 않는다")
    app.chat_message("고마워, 오늘도 잘 부탁해")                                        # 자유 질문 방의 인사
    wait_idle(app)
    chat = app.state()["chat"]
    assert [m.get("concept") for m in chat] == ["tool-calling", None, "tool-calling", None]   # 내 말 둘이 먼저 적히고 답이 차례로 온다
    assert app.clear_chat("react-loop") is not None                                     # 그 개념의 대화가 없다
    assert app.clear_chat("tool-calling") is None
    left = app.state()["chat"]
    assert len(left) == 2 and all("concept" not in m for m in left)                     # 다른 대화는 남는다
    app.setup_message("오늘 날씨 어때")
    assert app.clear_chat() is None and len(app.state()["setup"]["chat"]) == 2          # 수업 대화를 비워도 설정 도우미의 기록은 남는다
    assert app.clear_chat(channel="setup") is None and app.state()["setup"]["chat"] == []


def test_a_question_in_a_concept_room_is_not_classified(tmp_path, monkeypatch):
    from sensai import classify

    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    seen = []
    app._process = lambda event: seen.append(event) or {"action": "hold", "reason": "테스트", "decided_by": "code:test", "event": {"id": event.id, "concept": event.concept}}
    monkeypatch.setattr(classify, "route", lambda *a, **k: (_ for _ in ()).throw(AssertionError("분류를 불렀다")))
    app.chat_message("그런데 결과는 누가 다시 읽어요?", "tool-calling")
    app.chat_message("더 쉽게 설명해 줘", "tool-calling")
    app.chat_message("고마워, 오늘도 잘 부탁해", "tool-calling")                        # 인사는 개념의 질문이 아니지만 답은 그 방에 적힌다
    wait_idle(app)
    assert [e.concept for e in seen] == ["tool-calling", "tool-calling", None] and seen[1].changes == {"level_shift": -1}
    assert all(m.get("concept") == "tool-calling" for m in app.state()["chat"]) and len(app.state()["chat"]) == 6


def test_a_free_room_question_stays_in_the_free_room_and_shows_in_its_concept(tmp_path, monkeypatch):
    from sensai import classify

    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    app._process = lambda event: {"action": "hold", "reason": "테스트", "decided_by": "code:test", "event": {"id": event.id, "concept": event.concept}}
    monkeypatch.setattr(classify, "route", lambda *a, **k: classify.Routed("tool-calling", note="테스트"))
    app.chat_message("함수 호출이 뭐였지?")                                          # 자유 질문 방에서 물었고 분류가 개념을 찾았다
    app.chat_message("이 방에서 한 말", "tool-calling")
    wait_idle(app)
    chat = app.state()["chat"]
    free = [m for m in chat if not m.get("concept") or m.get("asked_in") == "free"]   # 화면의 자유 질문 방이 쓰는 식
    assert len(chat) == 4 and len(free) == 2 and all(m["concept"] == "tool-calling" for m in chat)
    assert app.clear_chat("free") is None                                             # 자유 질문 방만 비운다
    assert [m["text"] for m in app.state()["chat"] if m["role"] == "user"] == ["이 방에서 한 말"]


def test_board_only_shows_current_mistakes_for_the_selected_concept(tmp_path):
    from sensai import knowledge

    app, _ = with_practice(tmp_path)
    concept = knowledge.find_concept(app.ws, "tool-calling")
    concept.meta["misconceptions"] = [
        {"at": "2026-12-01", "text": "첫 답"},
        {"at": "2026-12-02", "text": "잘못 채점한 답", "status": "정정됨"},
        {"at": "2026-12-03", "text": "최근 답", "status": "유효"},
    ]
    concept.save()
    assert app.board("tool-calling")["mistakes"] == [
        {"date": "2026-12-03", "text": "최근 답"}, {"date": "2026-12-01", "text": "첫 답"},
    ]
    assert app.board("react-loop")["mistakes"] == []


def test_explanation_uses_completed_record_after_calendar_decision(tmp_path):
    import json

    app, _ = with_practice(tmp_path)
    assert "error" in app.explanation_record("evt-x")
    event = {"id": "evt-x", "type": "question", "text": "다시 설명해 줘"}
    evidence = [{"path": "/sources/source.md", "quote": "확인한 문장"}]
    wait = {"event": event, "action": "wait", "reason": "승인 대기"}
    done = {"event": event, "action": "act", "reason": "쉬운 설명이 필요합니다.", "decided_by": "model",
            "model_calls": 1, "seconds": 1, "judgment": {"attempts": [{"verified_evidence": evidence}]}}
    other = dict(done, event=dict(event, id="evt-y"), reason="다른 설명")
    app.ws.runlog_file.write_text("\n".join(json.dumps(r) for r in [wait, done] + [other] * 151), encoding="utf-8")
    record = app.explanation_record("evt-x")
    assert record["reason"] == done["reason"] and record["evidence"] == evidence
    assert "승인 대기" not in record["text"] and "확인한 문장" in record["text"]


def test_plan_shows_allocated_minutes_not_daily_limit(tmp_path):
    app, _ = with_practice(tmp_path)
    path = "/knowledge/_plans/review.md"
    note = app.ws.resolve(path)
    note.parent.mkdir(exist_ok=True)
    note.write_text("---\ndate: 2026-12-12\n---\n## 순서\n- [3분] 읽기\n- [4분] 풀기\n", encoding="utf-8")
    app.store().add_output(path, "evt-plan", "plan", None)
    assert app.state()["plan"]["minutes"] == 7


def test_previous_answers_are_scoped_and_unsolved_answers_stay_hidden(tmp_path):
    app, path = with_practice(tmp_path)
    assert "애플리케이션" not in app.file(path)
    assert app.solve(path, 1, "애플리케이션") is None
    wait_idle(app)
    assert "애플리케이션" in app.file(path) and "이름과 인자" not in app.file(path)
    new = path.replace("p.md", "new.md")
    shutil.copyfile(app.ws.resolve(path), app.ws.resolve(new))
    store = app.store()
    store.add_output(new, "evt-y", "practice", "tool-calling")
    register_fixture(app, new)
    store.supersede(path, new)
    board = app.board("tool-calling")
    assert board["practice"]["path"] == new
    assert "answer" not in board["practice"]["questions"][0]
    assert [q["n"] for q in board["previous_answers"]] == [1]
    assert board["previous_answers"][0]["explanation"] == "실행은 애플리케이션이 맡는다."
    assert app.board("react-loop")["previous_answers"] == []
    store.set_output_status(path, "cancelled")
    assert not app.board("tool-calling")["previous_answers"]
    assert app.solve(path, 2, "답") and app.mark(path, 1, "오답")


def test_double_submit_is_ignored_while_grading_and_incomplete_problems_are_not_graded(tmp_path, monkeypatch):
    import threading
    from sensai import grading

    app, path = with_practice(tmp_path)
    assert app.solve(path, 1, "  ") and app.solve(path, 1, "가" * 1001)
    start, release = threading.Event(), threading.Event()

    def delayed(*_):
        start.set()
        release.wait(3)
        return grading.Grade(grading.RIGHT, "code")

    monkeypatch.setattr(grading, "grade", delayed)
    assert app.solve(path, 1, "애플리케이션") is None
    try:
        assert start.wait(2)
        assert app.board()["practice"]["questions"][0]["grading"]
        assert app.solve(path, 1, "애플리케이션")
    finally:
        release.set()
    wait_idle(app)
    assert len(app.attempts) == 1 and len(app.state()["records"]) == 1
    app.ws.resolve(path).write_text("## 문제 1\n질문\n## 문제 2\n다른 질문\n**정답**: 답\n", encoding="utf-8")
    assert app.board()["practice"] is None and app.solve(path, 2, "답")


def test_today_review_only_offers_actionable_concepts(tmp_path):
    from sensai import knowledge

    app, _ = with_practice(tmp_path)
    for c in knowledge.all_concepts(app.ws):
        c.meta["next_review"] = "2000-01-01"
        c.save()
    assert [c["id"] for c in app.state()["concepts"] if c["reviewable"]] == ["tool-calling"]
    pending = []
    app.submit = lambda label, job, **kw: pending.append(job)
    assert app.due() == 1 and app.due() == 0 and len(pending) == 1
    assert not any(c["reviewable"] for c in app.state()["concepts"])


def test_similar_practice_is_optional_without_renumbering_or_leaking_answers(tmp_path):
    app, path = with_practice(tmp_path)
    file = app.ws.resolve(path)
    stem = "학생이 '모델이 내놓는 것은 함수를 실행한 결과'라고 말했을 때, 그 학생이 "
    questions = [stem + "잘못 이해하고 있는 부분은 무엇인가요?", stem + "잘못 이해하고 있는 점은 무엇인가요?",
                 "실제 함수 실행의 책임은 누구에게 있나요?"]
    file.write_text("".join(f"## 문제 {i}\n{q}\n**정답**: 앱\n**해설**: 앱이 실행합니다.\n"
                            for i, q in enumerate(questions, 1)))
    register_fixture(app, path)
    items = app.board()["practice"]["questions"]
    assert [q["n"] for q in items if not q.get("optional")] == [1, 3]
    assert all("answer" not in q and "explanation" not in q for q in items)
    assert app._question(path, 2)[1]["question"] == questions[1]


def test_source_changed_during_grading(tmp_path, monkeypatch):
    from sensai import grading

    app, path = with_practice(tmp_path)

    def replace_source(*args):
        app.ws.resolve("/sources/tool-calling-notes.md").write_text("근거가 바뀌었습니다.")
        return grading.Grade(grading.RIGHT, "code")

    monkeypatch.setattr(grading, "grade", replace_source)
    assert app.solve(path, 1, "애플리케이션") is None
    wait_idle(app)
    assert not app.attempts and not app.state()["records"]


def test_false_positive_model_cannot_override_source_negation(tmp_path, monkeypatch):
    from sensai import grading

    app, path = with_practice(tmp_path)
    monkeypatch.setattr(grading, "grade", lambda *_: grading.Grade(grading.RIGHT, "model", "같은 뜻"))
    assert app.solve(path, 1, "모델이 함수를 직접 실행해서 결과를 가져와요.") is None
    wait_idle(app)
    assert app.attempts[-1]["result"] == grading.UNGRADED and not app.state()["records"]


def test_first_free_question_waits_for_approval_before_publication(ws, monkeypatch):
    from sensai import classify
    from sensai.agents import playbooks
    from sensai.events.ingest import Verdict
    from conftest import event
    from test_pending import fake_pipeline

    fake_pipeline(monkeypatch, ws)
    topic = classify.named_topic(ws, "분수 덧셈")
    monkeypatch.setattr(classify, "route", lambda *_: topic)
    app = App(ws.root)
    question = "분수 두 개를 어떻게 더해?"
    assert app.chat_message(question) is None
    wait_idle(app)
    state = app.state()
    request, = state["pending"]
    assert request["title"] == "분수 덧셈"
    assert state["board"] is None and topic.concept not in [c["id"] for c in state["concepts"]]
    reopened = App(ws.root)
    assert reopened.board(topic.concept) is None
    reopened.answer(request["event"], "reject")
    wait_idle(reopened)
    state = reopened.state()
    assert state["board"]["explanation"] and not state["calendar"]
    assert state["chat"][-1]["asked_in"] == "free"
    assert not any(request["event"] in m["text"] for m in state["chat"])
    check = event("p", "practice_requested", concept=topic.concept)
    book = playbooks.build(check, Verdict(True), ws, reopened.store())
    assert question == book.extra["practice_focus"] and question in book.examiner_prompt


def test_fallback_lesson_only_advertises_published_material(tmp_path):
    from sensai import knowledge

    app, _ = with_practice(tmp_path)
    note = app.board()["explanation"]["path"]
    knowledge.stamp(app.ws.resolve(note), {"hide_diagram": True})
    board = app.board()
    assert not board["diagram"] and not board["explanation"]["skill"] and board["explanation"]["excerpt"]
    said = app._reply({"action": "act", "reason": "", "decided_by": "model", "execution": {
        "message": "기차 비유를 준비했어요.", "outputs": [note], "analogy_source": "원문"}})
    assert "기차" not in said and "개념 노트" in said
