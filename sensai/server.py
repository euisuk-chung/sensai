"""한 장짜리 화면을 내주는 로컬 서버. 표준 라이브러리만 쓴다.

  uv run sensai serve            # http://127.0.0.1:8765

화면에서 하는 모든 일(대화, 자료 넣기, 승인·거절, 취소, 프로필 변경, 칠판에서 푼 문제)은 이벤트가 되어
명령줄과 같은 파이프라인을 지난다. 모델 호출은 한 번에 하나씩 차례로 처리한다.
"""

from __future__ import annotations

import base64
from difflib import SequenceMatcher
import io
import json
import queue
import re
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from sensai import commands, contracts, grading, knowledge, lesson_review, llm_settings, memory, report, soul, websearch
from sensai.events import Event, Store
from sensai.models import load_settings
from sensai.workspace import Workspace

PAGE = Path(__file__).parent / "web" / "index.html"
SOURCE_NAME = re.compile(r"^[\w.\- ]{1,80}\.(md|txt)$")
MAX_SOURCE_CHARS = 200_000
FREE = "free"                  # 개념이 없는 말을 하는 '자유 질문' 방(F-43)
SETUP = "setup"                # 설정 도우미의 대화 채널(F-42). 수업 대화와 따로 보인다
MAX_QUOTE_CHARS = 300          # 칠판에서 끌어 온 인용의 길이
MAX_BODY_BYTES = 40_000_000   # 첨부 파일(PDF)까지 받는 요청의 크기
MIN_PDF_CHARS = 50
ASKS_WEB = re.compile(r"(웹|인터넷)에서\s*(.*?)\s*(?:을|를|에 대해|에 대한 자료를?)?\s*(찾아|검색해|조사해)")  # "웹에서 X 찾아 줘"
# 코드가 정한 일을 대화에서 전하는 말(규칙 → 말). 없는 규칙은 기록의 이유를 덧붙여 말한다
SAID_BY_RULE = {
    "chatter": "네, 같이 해 봐요. 궁금한 게 생기면 편하게 물어보세요.",
    "not_wrong": "이 부분은 잘 알고 있네요. 연습을 더 늘리지 않아도 되겠어요.",
    "duplicate_event": "방금 받은 것과 같은 요청이라 한 번만 처리할게요.",
    "duplicate_record": "이 답은 이미 기록해 뒀어요. 같은 연습을 또 만들지는 않을게요.",
    "duplicate_source": "이 자료는 이미 읽어 둔 것과 내용이 같아요. 새로 정리하지 않을게요.",
    "no_change": "달라진 내용이 없어서 그대로 둘게요.",
    "already_mastered": "이 개념은 이미 잘 알고 있어요. 복습 문제는 건너뛸게요.",
    "web_search": "웹에서 자료 후보를 찾아왔어요. 뜨는 창에서 넣을 것만 골라 주세요. 고르기 전에는 자료함에 넣지 않아요.",
    "web_off": "지금은 웹 검색을 할 수 없어요. 설정에서 '웹 검색 허용'을 켜고 Tavily 키를 넣어 주세요.",
    "no_new_candidates": "새로 찾은 자료가 없어요. 전에 보여 드린 주소는 다시 가져오지 않아요.",
    "search_failed": "미안해요, 검색하지 못했어요. 키와 연결을 확인해 주세요.",
    "basis": "알겠어요. 다음 설명부터는 고른 자료를 읽고 가르칠게요.",
    "too_many": "근거 자료가 너무 많아요. 몇 개를 빼고 다시 골라 주세요.",
    "persona": "알겠어요. 다음 설명부터 그 말투로 가르칠게요. 판단과 결과물의 구성은 그대로예요.",
    "honorific": "네, 앞으로 그렇게 부를게요.",
    "cancel": "알겠어요, 취소했어요. 파일은 남겨 두고 '취소됨'으로 표시했어요.",
}


def pdf_text(data: bytes) -> tuple[str, int]:
    """PDF에서 글자만 뽑는다. (글, 쪽수). 그림과 표의 모양은 버린다."""
    from pypdf import PdfReader

    pages = [(page.extract_text() or "").strip() for page in PdfReader(io.BytesIO(data)).pages]
    return "\n\n".join(p for p in pages if p), len(pages)


def _now() -> datetime:
    return datetime.now().astimezone()


def _event(type_: str, **fields: Any) -> Event:
    now = _now()
    return Event(id=f"evt-{now:%Y%m%d-%H%M%S}-{now.microsecond:06d}", type=type_,
                 at=now.isoformat(timespec="seconds"), **fields)


class App:
    """작업 공간 하나와, 일을 차례로 처리하는 일꾼 하나."""

    def __init__(self, root: Path):
        self.ws = Workspace(root)
        self.chat_file = root / "chat.jsonl"
        self.chat: list[dict[str, Any]] = (
            [json.loads(x) for x in self.chat_file.read_text(encoding="utf-8").splitlines() if x.strip()]
            if self.chat_file.exists() else []
        )
        # 칠판에서 푼 문제의 답과 채점. 화면에 다시 보여 주기 위한 기록이고, 판단의 재료는 채점 이벤트다
        self.attempts_file = root / "attempts.jsonl"
        self.attempts: list[dict[str, Any]] = (
            [json.loads(x) for x in self.attempts_file.read_text(encoding="utf-8").splitlines() if x.strip()]
            if self.attempts_file.exists() else []
        )
        self._grading: set[tuple[str, int]] = set()
        self._study_lock = threading.RLock()
        self._reviews: set[str] = set()
        self._answering: set[str] = set()
        self._backfill()
        self.jobs: queue.Queue = queue.Queue()
        self.current: dict[str, Any] | None = None
        self.queued = 0
        self.last_concept: str | None = None
        # 작성 도구가 먼저 만든 파일은 승인 재개와 검수가 끝날 때까지 수업으로 내보내지 않는다.
        from sensai.pipeline import pending
        self._drafts = {item["event"]["concept"] for item in pending(self.store())
                        if item["book"]["kind"] == "new_concept"}
        threading.Thread(target=self._work, daemon=True).start()

    def _backfill(self) -> None:
        """개념 표시가 없던 때의 대화에 개념을 붙인다(화면용. 파일에는 다음에 대화를 고쳐 적을 때 함께 적힌다).

        답에는 그 이벤트의 개념을 실행 기록에서 찾아 붙이고, 바로 앞의 내 말에는 그 답의 개념을 붙인다.
        """
        old = [m for m in self.chat if "id" not in m]
        if not old or not self.ws.runlog_file.exists():
            return
        concept_of = {r["event"]["id"]: r["event"].get("concept") for r in report.load(self.ws.runlog_file)}
        for i, m in enumerate(self.chat):
            if "id" in m or m.get("concept") or not concept_of.get(m.get("event")):
                continue
            m["concept"] = concept_of[m["event"]]
            before = self.chat[i - 1] if i else None
            if before and before["role"] == "user" and "id" not in before and not before.get("concept"):
                before["concept"] = m["concept"]

    def store(self) -> Store:
        store = Store(self.ws.state_db)  # SQLite 연결은 스레드마다 따로 만든다
        if store.get_meta("profile") is None:
            store.set_meta("profile", knowledge.load_profile(self.ws))
        return store

    # 대화 기록
    def say(self, role: str, text: str, **extra: Any) -> dict[str, Any]:
        """대화 한 줄. concept은 그 말이 속한 개념, channel="setup"은 설정 도우미의 말이다(F-42)."""
        line = {"id": f"{time.time_ns():x}", "role": role, "text": text, "at": _now().isoformat(timespec="seconds"),
                **{k: v for k, v in extra.items() if v not in (None, "")}}
        self.chat.append(line)
        with self.chat_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        return line

    def _save_chat(self) -> None:
        self.chat_file.write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in self.chat), encoding="utf-8")

    def clear_chat(self, concept: str = "", channel: str = "") -> str | None:
        """대화 창을 비운다: 보고 있던 범위만(한 개념, 수업 대화 전체, 설정 도우미). 지운 대화는 옆에 보관 파일로 남긴다.

        배운 것, 실행 기록, 자료는 건드리지 않는다.
        """
        def shown(m: dict[str, Any]) -> bool:
            if channel == SETUP or m.get("channel") == SETUP:
                return m.get("channel") == channel
            if concept == FREE:
                return not m.get("concept") or m.get("asked_in") == FREE
            return not concept or concept in (m.get("concept"), m.get("asked_in"))

        gone = [m for m in self.chat if shown(m)]
        if not gone:
            return "비울 대화가 없다."
        with self.chat_file.with_name(f"chat-{_now():%Y%m%d-%H%M%S}.jsonl").open("a", encoding="utf-8") as f:
            f.writelines(json.dumps(m, ensure_ascii=False) + "\n" for m in gone)
        self.chat = [m for m in self.chat if not shown(m)]
        self._save_chat()
        return None

    # 일꾼
    def submit(self, label: str, job, channel: str = "", **extra: Any) -> None:
        """일을 줄에 세운다. channel과 extra는 그 일의 답을 대화에 적을 때 붙는다."""
        self.queued += 1
        self.jobs.put((label, job, channel, extra))

    def _work(self) -> None:
        while True:
            label, job, channel, extra = self.jobs.get()
            self.current = {"label": label, "since": time.time(), "channel": channel}
            self.queued -= 1
            try:
                record = job()
                if record:
                    on_board = record["action"] == "act" and any("/research/" in p or "/practice/" in p for p in record.get("execution", {}).get("outputs", []))
                    extra = {"concept": record["event"].get("concept"), **extra, **record.pop("say", {})}
                    text, same = self._reply(record), record["decided_by"] == "code:no_change"
                    prefix = extra.pop("prefix", "")
                    if same:
                        extra.pop("undo", None)
                    elif prefix:   # 설정 도우미: 무엇을 무엇으로 바꿨는지 먼저 적는다
                        text = f"{prefix}\n\n{text}"
                    self.say("assistant", text, event=record["event"]["id"], action=record["action"], channel=channel,
                             **({"board": record["event"].get("concept"),
                                 "practice": record["event"]["type"] == "practice_requested"} if on_board else {}), **extra)
            except Exception as exc:  # 화면에는 무슨 일이 있었는지 그대로 보여 준다
                self.say("assistant", f"미안해요, 이번 일은 처리하지 못했어요. ({type(exc).__name__}: {exc})"[:400], action="error", channel=channel)
            self.current = None

    def _reply(self, record: dict[str, Any]) -> str:
        """대화에 내보내는 말. 선생님이 학생에게 하는 말투다. 실행 기록의 이유는 그대로 두고 여기서만 풀어 말한다."""
        reason = record["reason"]
        name = str(knowledge.load_profile(self.ws).get("honorific") or "").strip()   # 기억(memory.md)에 적힌 호칭으로 부른다
        call = f"{name}, " if name else ""
        if record["action"] == "wait":
            return f"{call}하나 정해 줄 게 있어요. 뜨는 창에서 골라 주세요."
        if recap := record.get("recall"):
            return f"{call}{recap['quote']}\n\n근거 · {recap['path']}\n새 수업이나 일정은 추가하지 않았어요."
        by = record["decided_by"]
        if by == "code:no_playbook" and record["event"]["type"] == "profile_changed":
            return "자유 질문에 배우고 싶은 내용을 적으면 첫 수업을 시작할 수 있어요."
        if by.startswith("code:"):
            if by in ("code:feedback_only", "code:practice_ready"):
                return reason
            said = SAID_BY_RULE.get(by.split(":", 1)[1])
            if said and by == "code:chatter":
                said = call + said
            return said or (f"이번에는 그대로 둘게요. ({reason})" if record["action"] == "hold" else f"반영했어요. ({reason})")
        if record["action"] == "hold":
            return f"이번에는 새로 만들지 않을게요. {reason}"
        execution = record.get("execution", {})
        if execution.get("practice_review", {}).get("passed") is False or any("/practice/" in p for p in execution.get("missing", [])):
            return "문제와 정답의 근거를 확인할 수 없어 새 문제는 게시하지 않았어요. 원문을 확인하고 다시 요청해 주세요."
        if execution.get("error") and not execution.get("outputs"):
            return "수업을 준비하지 못했어요. 설정에서 모델 연결을 확인하고 다시 시도해 주세요. 자세한 이유는 기록에 남겼어요."
        if any("/research/" in p for p in execution.get("missing", [])):
            note = "새 설명을 완성하지 못해 게시하지 않았어요."
            if any("/practice/" in p for p in execution.get("outputs", [])):
                note += " 검수를 마친 새 문제는 칠판에서 풀 수 있어요."
            return note + " 설명은 잠시 후 다시 요청해 주세요."
        parts = [execution.get("message") or ("준비했어요." if execution.get("outputs") else "결과물을 만들지 못했어요.")]
        shown = next((p for p in execution.get("outputs", []) if "/research/" in p or "/_plans/" in p), None)
        if shown is None:
            shown = next(iter(execution.get("outputs", [])), None)
        real = self.ws.resolve(shown) if shown else None
        if shown and "/research/" in shown:  # 설명은 칠판에 놓는다. 대화에는 짧은 말만 남긴다
            if execution.get("analogy_source"):
                parts = ["비유를 검수한 뒤 개념 노트에서 핵심 내용을 골랐어요. 칠판의 설명을 읽고 요약과 비교해 보세요."]
                if any("/practice/" in path for path in execution["outputs"]):
                    parts.append("확인 문제도 함께 준비했어요.")
            elif any("/practice/" in path for path in execution["outputs"]):
                parts = ["새 설명과 확인 문제가 준비됐어요. 설명을 읽고 같은 원리를 다른 예에 적용해 보세요."]
            elif not execution.get("message"):
                parts = ["칠판에서 설명을 확인해 보세요."]
        elif shown and "/practice/" in shown:  # 문제 파일에는 정답이 있다. 대화에 싣지 않고 칠판에서 풀게 한다
            parts = ["칠판에 확인 문제가 준비됐어요. 한 문제씩 답을 제출하면 정답과 해설을 볼 수 있어요."]
        elif real and real.is_file():
            parts.append(contracts.strip_record(knowledge.read_note(real)[1]))
        for a in execution.get("approvals", []):  # 승인 카드의 답이 무엇에 걸렸는지 말한다. 설명은 답과 상관없이 만든다
            if a["tool"] == "update_calendar":
                parts.append("복습 일정은 캘린더에 넣었어요." if a["human"] == "approve"
                             else "복습 일정은 캘린더에 넣지 않았어요.")
        if not execution.get("complete", True):
            parts.append("(다만 빠진 부분이 있어서 기록에는 '미완'으로 남겼어요.)")
        return "\n\n".join(parts)

    def _process(self, event: Event):
        from sensai.pipeline import process

        new = event.type == "question" and event.concept and not knowledge.find_concept(self.ws, event.concept)
        if new:
            self._drafts.add(event.concept)
        store = self.store()
        try:
            return process(event, self.ws, store, lambda _e, _r: None)
        finally:
            if new and not store.get_meta(f"pending:{event.id}"):
                self._drafts.discard(event.concept)

    # 화면에서 오는 일
    def chat_message(self, text: str, concept: str = "", quote: str = "", *, level: str = "", topic: str = "") -> str | None:
        """대화 한 마디. concept은 그때 칠판에 올라 있던 개념이다("더 쉽게" 같은 짧은 말이 가리키는 것).

        quote는 칠판에서 끌어 온 문장이다. 인용이 있으면 그 칠판의 개념에 대한 질문이라 분류하지 않는다(코드가 정한다).
        """
        if level != "" and level not in knowledge.LEVELS:
            return "난이도를 목록에서 골라 주세요."
        requested = {"requested_level": level} if level else {}
        if topic:
            if not isinstance(topic, str) or not topic.strip() or len(topic) > 60 or concept or quote:
                return "새 주제 이름을 60자 이내로 적어 주세요."
            topic = " ".join(topic.split())
            text = f"{topic}에 대해 설명해 줘"
        known = bool(concept and knowledge.find_concept(self.ws, concept))
        quote = " ".join(quote.split())[:MAX_QUOTE_CHARS]
        if quote and known:
            asked = f'칠판의 이 부분을 물었다: "{quote}" — {text}'
            self.say("user", text, quote=quote, concept=concept)
            self.last_concept = concept

            def about_board():
                from sensai.classify import in_room
                # 인용된 문장 속 난이도 표현은 학습자의 요청이 아니다.
                changes = {"level_shift": 0, **in_room(text, concept).changes, **requested}
                record = self._process(_event("question", text=asked, concept=concept, changes=changes))
                record["routing"] = {"concept": concept, "by": "code", "note": "칠판의 인용에 대한 질문"}
                return record

            return self.submit(f"질문(칠판 인용): {text[:24]}", about_board)
        here = concept if known else ""
        line = self.say("user", text, concept=here)   # 분류가 끝나면 간 곳의 개념으로 고쳐 적는다
        if known:
            self.last_concept = concept

        asked = None if topic else ASKS_WEB.search(text)
        if asked and asked.group(2).strip():  # 웹에서 찾아 달라는 말은 검색 이벤트다
            return self.submit(f"웹 검색: {asked.group(2)[:30]}", lambda: self._process(_event("web_search", text=asked.group(2).strip())))

        def job():
            from sensai import classify
            from sensai.events.ingest import is_chatter

            if not topic and is_chatter(text):   # 인사는 어느 개념의 질문도 아니다. 답은 말한 방에 적는다
                record = self._process(_event("question", text=text))
                record["say"] = {"concept": here}
                return record
            # 개념의 대화방에서 한 질문은 그 개념의 질문이다(코드). 자유 질문 방에서만 분류한다
            if topic:
                routed = classify.named_topic(self.ws, topic)
            else:
                routed = classify.in_room(text, here) if here else classify.route(self.ws, text, None)
            if routed.concept in self._drafts:
                self.say("assistant", "이 주제는 아직 수업을 준비하고 있어요. 승인 대기에서 먼저 선택해 주세요.", asked_in=here or FREE)
                return None
            changes = {**routed.changes, **requested}
            if routed.title:
                changes["title"] = routed.title
            if routed.concept:
                self.last_concept = routed.concept
            self._retag(line, routed.concept or "", here or FREE)
            record = self._process(_event("question", text=text, concept=routed.concept, changes=changes))
            record["routing"] = {"concept": routed.concept, "by": routed.by, "note": routed.note}
            if (routed.concept or "") != here:   # 물은 방의 대화에도 답이 보이게 한다
                record["say"] = {"asked_in": here or FREE}
            return record

        self.submit("질문에 맞는 수업 준비 중", job)

    def _retag(self, line: dict[str, Any], concept: str, asked_in: str = "") -> None:
        """대화 줄의 개념을 고쳐 적는다. 물은 자리와 간 곳이 다르면 물은 자리도 남긴다."""
        if line.get("concept", "") == concept:
            return
        line.pop("concept", None)
        if concept:
            line["concept"] = concept
        if asked_in:
            line["asked_in"] = asked_in
        self._save_chat()

    def add_source(self, name: str, text: str, data: str = "") -> str | None:
        """자료를 넣는다. 붙여 넣은 글이나 첨부한 글 파일은 text로, PDF는 base64인 data로 온다."""
        name = re.sub(r"[^\w.\- ]+", "-", Path(name).name).strip()
        if name.lower().endswith(".pdf"):
            try:
                text, pages = pdf_text(base64.b64decode(data, validate=True))
            except Exception as exc:
                return f"PDF를 읽지 못했다: {type(exc).__name__}"
            if len(text.strip()) < MIN_PDF_CHARS:
                return "이 PDF에서는 글자를 뽑지 못했다. 스캔한 그림이면 글자가 없다."
            text = f"> 원본 파일: {name} · {pages}쪽 · 코드가 글자만 뽑았다(그림과 표의 모양은 빠졌다)\n\n{text}\n"
            name = name[:-4] + ".md"
        if not SOURCE_NAME.match(name):
            return "넣을 수 있는 파일은 .md, .txt, .pdf다."
        if not text.strip():
            return "빈 자료다."
        if len(text) > MAX_SOURCE_CHARS:
            return f"자료가 너무 길다({len(text):,}자). {MAX_SOURCE_CHARS:,}자까지 넣을 수 있다. 나눠서 넣는다."
        self.ws.sources.mkdir(parents=True, exist_ok=True)
        (self.ws.sources / name).write_text(text, encoding="utf-8")
        self.say("user", f"[자료] {name}")
        self.submit(f"자료: {name}", lambda: self._process(_event("source_added", path=f"/sources/{name}")))
        return None

    def set_memory(self, name: str, goal: str, level: str, style: str) -> str | None:
        """첫 사용자의 세 질문에 대한 답. 글은 memory.md에 적고, 값은 프로필 변경 이벤트로 넣는다."""
        values, error = memory.answers(name, goal, level, style)
        if error:
            return error
        memory.write(self.ws, values)
        return self.apply_profile(values, f"나를 알려 줌: {values['honorific']}")

    def set_persona(self, name: str, note: str) -> str | None:
        """튜터의 성격을 고른다. 글은 soul.md에 적고, 값은 프로필 변경 이벤트로 넣는다(코드가 끝낸다)."""
        values, error = soul.choose(name, note)
        if error:
            return error
        return self.apply_profile(values, f"선생님의 성격: {values['persona']}")

    def apply_profile(self, changes: dict[str, Any], label: str, echo: bool = True) -> str | None:
        """프로필 값을 바꾼다. 정해진 값만 받고, 성격과 기억의 글을 맞춰 적은 뒤 프로필 변경 이벤트로 넣는다.

        대화에는 설정 도우미 쪽에 적히고, 답에는 무엇을 바꿨는지와 되돌릴 값이 붙는다.
        """
        changes, error = commands.clean(changes)
        if error:
            return error
        before = knowledge.load_profile(self.ws)
        merged = {**before, **changes}
        if set(changes) & set(soul.KEYS):
            soul.write(self.ws, merged)
        if memory.path(self.ws).exists() and set(changes) & set(commands.MEMORY_KEYS):
            memory.write(self.ws, {k: str(merged.get(k) or "") for k in commands.MEMORY_KEYS})
        if echo:
            self.say("user", f"[{label}]", channel=SETUP)
        said, undo = commands.changed(before, changes), commands.undo_of(before, changes)
        self.submit(label, lambda: self._process(_event("profile_changed", changes=changes)), channel=SETUP,
                    **({"prefix": f"바꿨어요: {said}", "undo": undo} if said else {}))
        return None

    def setup_message(self, text: str) -> None:
        """설정 도우미에 적은 말. 코드가 알아듣고 지금 있는 이벤트로 보낸다. 모델을 부르지 않는다."""
        command = commands.parse(text)
        if command.kind == "secret":   # 키로 보이는 글은 대화에 남기지 않는다
            self.say("user", "[키로 보이는 글 — 기록하지 않음]", channel=SETUP)
            self.say("assistant", command.say, channel=SETUP, action="hold", open="llm")
            return
        self.say("user", text, channel=SETUP)
        if command.kind == "profile":
            error = self.apply_profile(command.changes, command.label, echo=False)
            if error:
                self.say("assistant", error, channel=SETUP, action="hold")
        elif command.kind == "cancel":
            last = self._last_output()
            if last is None:
                self.say("assistant", "취소할 결과물이 없어요.", channel=SETUP, action="hold")
            else:
                files = ", ".join(o.split("/")[-1] for o in last["outputs"])
                self.say("assistant", f"가장 최근에 만든 것은 이거예요: {files} ({last['event']}). 파일은 '취소됨'으로 남고 이때 추가한 캘린더 일정도 빠져요. 이 기록의 결과물을 모두 취소할까요?",
                         channel=SETUP, action="wait", cancel=last["event"])
        elif command.kind == "show":
            self.say("assistant", self._settings_said(), channel=SETUP, open="llm")
        else:
            self.say("assistant", command.say, channel=SETUP, action="hold", **({"open": "llm"} if command.kind == "open" else {}))

    def undo(self, line_id: str) -> str | None:
        """설정 도우미에서 바꾼 것을 되돌린다. 전의 값을 넣는 프로필 변경 이벤트다."""
        line = next((m for m in self.chat if m.get("id") == line_id and m.get("undo") and not m.get("undone")), None)
        if line is None:
            return "되돌릴 수 있는 변경이 아니다."
        error = self.apply_profile(line["undo"], "되돌리기")
        if error is None:
            line["undone"] = True
            self._save_chat()
        return error

    def cancel(self, event_id: str, channel: str = "") -> None:
        """결과물을 취소한다. 설정 도우미에서 확인한 취소면 그쪽 대화에 적는다."""
        records = report.load(self.ws.runlog_file) if self.ws.runlog_file.exists() else []
        concept = next((r["event"].get("concept") for r in reversed(records) if r["event"]["id"] == event_id), None)
        for m in self.chat:   # 한 번 누른 확인 단추는 다시 뜨지 않는다
            if m.get("cancel") == event_id:
                m["cancel_done"] = True
        self._save_chat()
        self.simple(f"취소: {event_id}", _event("cancel", corrects=event_id), channel=channel, concept=concept)

    def _last_output(self) -> dict[str, Any] | None:
        """가장 최근에 결과물을 만든 실행(취소되지 않은 것)."""
        store = self.store()
        records = report.load(self.ws.runlog_file) if self.ws.runlog_file.exists() else []
        for r in reversed(records):
            outputs = [o for o in r.get("execution", {}).get("outputs", []) if (row := store.output(o)) and row["status"] != "cancelled"]
            if r["action"] == "act" and outputs:
                return {"event": r["event"]["id"], "outputs": outputs}
        return None

    def _settings_said(self) -> str:
        """지금의 설정을 글로. 키 값은 싣지 않는다."""
        p, settings = knowledge.load_profile(self.ws), load_settings()
        web = websearch.availability()
        return "\n".join([
            "지금 설정이에요.",
            f"- 호칭: {p.get('honorific') or '없음'}",
            f"- 설명 수준: {p.get('level') or '없음'} · 설명 방식: {p.get('explanation_style') or '없음'}",
            f"- 하루 학습 시간: {p.get('daily_minutes') or '?'}분",
            f"- 목표: {p.get('goal') or '없음'}",
            f"- 선생님의 성격: {soul.current(p)[0]}",
            f"- 모델 프리셋: {settings.preset} · 클라우드 모델 {'허용' if getattr(settings, 'allow_cloud', False) else '막음'}",
            f"- 웹 검색: {'쓸 수 있음' if web[0] else '꺼짐'}",
        ])

    def search(self, query: str) -> None:
        self.say("user", f"[웹에서 찾기] {query}")
        self.submit(f"웹 검색: {query[:30]}", lambda: self._process(_event("web_search", text=query)))

    def candidate(self, candidate_id: str, accept: bool, concept: str = "") -> str | None:
        """웹 후보 하나를 자료함에 넣거나 버린다. 넣으면 자료 이벤트가 되어 요약 수업으로 이어진다.

        concept을 주면(그 개념을 위해 찾은 자료) 넣은 자료를 그 개념의 근거로도 넣는다(근거 변경 이벤트, 코드가 끝낸다).
        """
        store = self.store()
        item = next((c for c in websearch.candidates(store) if c["id"] == candidate_id), None)
        path, error = websearch.decide(self.ws, store, candidate_id, accept)
        if error:
            return error
        self.say("user", f"[웹 자료 {'넣기' if accept else '버리기'}] {item['title']}")
        if path:
            self.submit(f"자료: {path.split('/')[-1]}", lambda: self._process(
                _event("source_added", path=path, text=f"웹 후보를 승인해 넣음: {item['url']} (검색 {item['event']})")))
            if concept and knowledge.find_concept(self.ws, concept):
                def add_basis():   # 차례가 왔을 때의 근거 목록에 더한다(여러 개를 잇달아 넣어도 빠지지 않게)
                    now = knowledge.sources_of(self.ws, knowledge.find_concept(self.ws, concept))
                    return self._process(_event("basis_changed", concept=concept, changes={"sources": list(dict.fromkeys([*now, path]))}))

                self.say("user", f"[근거에 넣기: {path.split('/')[-1]}]", concept=concept)
                self.submit(f"근거에 넣기: {path.split('/')[-1]}", add_basis)
        return None

    def answer(self, event_id: str, answer: str) -> None:
        from sensai.pipeline import resume

        with self._study_lock:
            request = self.store().get_meta(f"pending:{event_id}")
            if not request or event_id in self._answering:
                return
            self._answering.add(event_id)

        def job():
            try:
                result = resume(event_id, [answer] * len(request["requests"]), self.ws, self.store(), lambda _e, _r: None)
                if request["book"]["kind"] == "new_concept" and result["action"] != "wait":
                    self._drafts.discard(concept)
                return result
            finally:
                self._answering.discard(event_id)

        label = "승인" if answer == "approve" else "거절"
        concept = request["event"].get("concept")
        if all(r["name"] == "update_calendar" for r in request["requests"]):
            label = "복습 일정 추가" if answer == "approve" else "일정 없이 계속"
        origin = next((m.get("asked_in") for m in reversed(self.chat) if m.get("event") == event_id), None)
        self.say("user", f"[{label}]", concept=concept, asked_in=origin)
        self.submit("선택을 반영하는 중", job, asked_in=origin)

    def simple(self, label: str, event: Event, channel: str = "", concept: str | None = None) -> None:
        self.say("user", f"[{label}]", channel=channel, concept=concept or event.concept)
        self.submit(label, lambda: self._process(event), channel=channel)

    def _reviewable(self, store: Store, concept: knowledge.Concept, day: str) -> bool:
        due = str(concept.meta.get("next_review") or "")
        key = f"review-{concept.id}-{day}"
        return bool(due and due <= day and (not concept.mastered or concept.valid_misconceptions)
                    and key not in self._reviews and not store.event(key) and not store.outputs_on(concept.id, day))

    def due(self) -> int:
        day, store = _now().date().isoformat(), self.store()
        with self._study_lock:
            due = [c for c in knowledge.all_concepts(self.ws) if self._reviewable(store, c, day)]
            for c in due:
                event = Event(id=f"review-{c.id}-{day}", type="review_due", at=f"{day}T09:00:00+09:00", concept=c.id)
                self._reviews.add(event.id)
                self.say("user", f"[복습 준비: {c.meta.get('title', c.id)}]", concept=c.id)

                def prepare(review=event):
                    try:
                        return self._process(review)
                    finally:
                        self._reviews.discard(review.id)

                self.submit("복습 문제 준비", prepare, concept=c.id)
        return len(due)

    # 칠판
    def _save_attempts(self) -> None:
        text = "".join(json.dumps(a, ensure_ascii=False) + "\n" for a in self.attempts)
        tmp = self.attempts_file.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.attempts_file)

    def _attempt(self, practice: str, n: int) -> dict[str, Any] | None:
        return next((a for a in self.attempts if a["practice"] == practice and a["n"] == n), None)

    def board(self, concept_id: str | None = None, practice: str = "") -> dict[str, Any] | None:
        """칠판에 놓을 것: 한 개념의 가장 최근 설명·도식·요약과 확인 문제. 풀기 전에는 정답을 싣지 않는다."""
        store = self.store()
        if not concept_id:
            latest = store.active_outputs("research")
            concept_id = (latest[-1]["concept"] if latest else None) or self.last_concept
        if concept_id in self._drafts:
            return None
        concept = knowledge.find_concept(self.ws, concept_id or "")
        if concept is None:
            return None
        out: dict[str, Any] = {
            "concept": {"id": concept.id, "title": concept.meta.get("title", concept.id),
                        "mastery": concept.meta.get("mastery", ""), "level": concept.meta.get("last_level", "")},
            "sources": knowledge.sources_of(self.ws, concept),   # 다음 설명이 읽을 자료(코드가 정한다)
            "previous_answers": [],
            "mistakes": [{"date": str(m.get("at") or ""), "text": m.get("text", "")}
                         for m in reversed(concept.valid_misconceptions)],
            "read": [], "note": concept.body.strip(), "explanation": None, "diagram": [], "card": {}, "practice": None,
        }
        notes = store.active_outputs("research", concept.id)
        real = self.ws.resolve(notes[-1]["path"]) if notes else None
        if real and real.is_file() and knowledge.read_note(real)[0].get("contract") != "미완":
            meta, raw = knowledge.read_note(real)
            parts = dict(contracts.sections(contracts.strip_record(raw)))
            find = lambda key: next((text for title, text in parts.items() if key in title), "")  # noqa: E731
            excerpt = bool(meta.get("analogy_fallback") or meta.get("hide_diagram"))
            skill = re.search(r"\*\*가르치는 방법\*\*: ([\w-]+)", raw)
            out["explanation"] = {
                "path": notes[-1]["path"], "event": notes[-1]["event_id"], "level": str(meta.get("level", "")),
                "date": str(meta.get("date", "")), "skill": skill.group(1) if skill and not excerpt else "", "excerpt": excerpt,
                "text": find("설명"), "limit": find("비유가 맞지 않는"), "check": find("스스로 확인"),
            }
            read = re.search(r"\*\*읽은 자료\*\*: (.+)", raw)   # 이 설명이 실제로 읽은 자료(코드가 적은 기록)
            out["read"] = re.findall(r"/sources/[^\s,]+", read.group(1)) if read else []
            if not meta.get("hide_diagram"):
                out["diagram"] = [list(edge) for edge in contracts.diagram_edges(find("도식"))]
            out["card"] = contracts.summary_card(find("한 장 요약"))
        sets = store.active_outputs("practice", concept.id)
        # 열어 둔 연습과 최신 연습이 다를 때도 같은 개념의 유효한 결과물만 선택한다.
        selected = next((row for row in sets if row["event_id"] == practice), None) if practice else None
        selected = selected or (sets[-1] if sets else None)
        real = self.ws.resolve(selected["path"]) if selected else None
        if real and real.is_file():
            path, questions = selected["path"], []
            meta, body = knowledge.read_note(real)
            items = lesson_review.approved(self.ws, store, path, concept.id, body)
            out["practice_incomplete"] = not items or meta.get("contract") == "미완"
            seen_feedback: dict[tuple[str, str], list[str]] = {}
            for n, q in enumerate(items, 1):
                tried = self._attempt(path, n)
                if not all(q[k] for k in ("question", "answer", "explanation")):
                    out["practice_incomplete"] = True
                    continue
                item = {"n": n, "question": q["question"], "attempt": tried, "cloze": lesson_review.is_cloze(q["question"]),
                        "grading": (path, n) in self._grading and not tried}
                # 같은 해설을 사실상 같은 말로 다시 묻는 경우만 선택 연습으로 남긴다.
                # 번호는 파일 기준으로 유지해야 이전 채점 및 정정 기록과 일치한다.
                peers = seen_feedback.setdefault((q["answer"], q["explanation"]), [])
                prompt = " ".join(q["question"].split())
                if any(old == prompt or (max(len(old), len(prompt)) <= 500 and
                       SequenceMatcher(None, old, prompt).ratio() >= 0.8) for old in peers):
                    item["optional"] = True
                else:
                    peers.append(prompt)
                if tried:  # 답을 낸 뒤에만 정답과 해설을 보여 준다
                    item.update(answer=q["answer"], explanation=q["explanation"])
                questions.append(item)
            if questions:
                out["practice"] = {"path": path, "event": selected["event_id"], "questions": questions}
                if selected["event_id"] != sets[-1]["event_id"]:
                    out["new_practice"] = sets[-1]["event_id"]

        # 새 연습이 올라온 뒤에도 이미 제출한 문항의 피드백을 다시 읽고 정정할 수 있다.
        current = (out["practice"] or {}).get("path")
        previous = {}
        for tried in reversed(self.attempts):
            path, n = tried["practice"], tried["n"]
            if path == current:
                continue
            if path not in previous:
                row = store.output(path)
                if not row or row["kind"] != "practice" or row["concept"] != concept.id or row["status"] == "cancelled":
                    continue
                file = self.ws.resolve(path)
                previous[path] = lesson_review.approved(self.ws, store, path, concept.id, knowledge.read_note(file)[1]) if file and file.is_file() else []
            if 1 <= n <= len(previous[path]):
                out["previous_answers"].append({**previous[path][n - 1], "n": n, "attempt": tried})
            if len(out["previous_answers"]) >= 20:
                break
        return out

    def _question(self, practice: str, n: int) -> tuple[str, dict[str, str]] | None:
        """문제 파일의 n번 문항과 그 개념. 등록된 결과물만 읽는다."""
        row = self.store().output(practice)
        real = self.ws.resolve(practice) if row and row["kind"] == "practice" and row["status"] != "cancelled" else None
        questions = lesson_review.approved(self.ws, self.store(), practice, row["concept"], knowledge.read_note(real)[1]) if real and real.is_file() else []
        return (row["concept"], questions[n - 1]) if 1 <= n <= len(questions) else None

    def _quiz_event(self, concept: str, practice: str, n: int, q: dict[str, str], answer: str, grade: grading.Grade) -> Event:
        return _event("quiz_result", concept=concept, text=f"확인 문제 '{q['question']}'에 '{answer}'라고 답함",
                      changes={"result": grade.result, "practice": practice, "n": n, "grading": grade.as_dict(),
                               "student_answer": answer})

    def solve(self, practice: str, n: int, answer: str, *, followup: bool = True) -> str | None:
        """칠판에서 낸 답을 채점하고 채점 이벤트로 넣는다."""
        if not isinstance(followup, bool):
            return "추가 연습 여부를 선택해 주세요."
        found = self._question(practice, n)
        if found is None:
            return "없는 문제예요."
        concept, q = found
        if not all(q[k] for k in ("question", "answer", "explanation")):
            return "문제, 정답 또는 해설이 비어 있어 채점할 수 없어요."
        answer = answer.strip()
        if not answer or len(answer) > 1000:
            return "답을 1자에서 1,000자 사이로 적어 주세요."
        with self._study_lock:
            if self._attempt(practice, n):
                return "이미 답한 문제예요."
            if (practice, n) in self._grading:
                return "이 답을 이미 채점하고 있어요."
            self._grading.add((practice, n))
        self.say("user", f"[문제 {n}의 답] {answer}", concept=concept)

        def job():
            try:
                return evaluate()
            finally:
                self._grading.discard((practice, n))

        def evaluate():
            if self._question(practice, n) != found:
                self.say("assistant", "문제가 변경되거나 취소되어 채점하지 않았어요.", concept=concept)
                return None
            grade = grading.grade(self.ws, q["question"], q["answer"], q["explanation"], answer)
            if grade.result == grading.RIGHT and grade.by == "model":
                sources = lesson_review.passages(self.ws, knowledge.find_concept(self.ws, concept))
                if any(lesson_review.conflict(answer, sentence) for _, sentence in sources):
                    grade = grading.Grade(grading.UNGRADED, "code", "답이 원문의 부정문과 충돌할 수 있어요. 해설을 보고 직접 확인해 주세요.")
            if self._question(practice, n) != found:
                self.say("assistant", "채점 중 문제나 근거가 바뀌어 기록하지 않았어요.", concept=concept)
                return None
            tried = {"practice": practice, "n": n, "answer": answer, "at": _now().isoformat(timespec="seconds"), **grade.as_dict()}
            event = None if grade.result == grading.UNGRADED else self._quiz_event(concept, practice, n, q, answer, grade)
            if not followup:
                tried["followup"] = False
                if event:
                    event.changes["followup"] = False
            if event:
                tried["event"] = event.id
            with self._study_lock:
                self.attempts.append(tried)
                self._save_attempts()
            if grade.result == grading.UNGRADED:  # 근거를 확인하지 못한 채점은 기록하지 않는다
                self.say("assistant", f"문제 {n}: {grade.reason}", action="hold", concept=concept)
                return None
            if grade.result == grading.WRONG and followup and self.current:
                self.current["label"] = "오답에 맞춘 설명과 연습 준비 중"
            said = "맞았어요!" if grade.result == grading.RIGHT else "내 답과 해설을 비교해 보세요."
            self.say("assistant", f"문제 {n}: {said} {grade.reason}", action="act" if grade.result == grading.RIGHT else "hold", concept=concept)
            return self._process(event)

        self.submit(f"채점: 문제 {n}", job, concept=concept)
        return None

    def mark(self, practice: str, n: int, result: str) -> str | None:
        """사용자가 채점을 정한다: 채점하지 못한 답은 직접 표시하고, 채점이 틀렸으면 바로잡는다(정정 이벤트)."""
        with self._study_lock:
            return self._mark(practice, n, result)

    def _mark(self, practice: str, n: int, result: str) -> str | None:
        if result not in (grading.RIGHT, grading.WRONG):
            return "정답 또는 오답을 선택해 주세요."
        found, tried = self._question(practice, n), self._attempt(practice, n)
        if found is None or tried is None:
            return "아직 답하지 않은 문제예요."
        if tried["result"] == result:
            return "채점 결과가 그대로예요."
        concept, q = found
        before = tried.get("event")
        if before:
            event = _event("correction", concept=concept, corrects=before, text=f"문제 {n}의 채점을 사용자가 바로잡음: {tried['result']} → {result}",
                           changes={"result": result})
        else:
            event = self._quiz_event(concept, practice, n, q, tried["answer"], grading.Grade(result, "user", "사용자가 직접 표시했다."))
        if tried.get("followup") is False:
            event.changes["followup"] = False
        tried.update(result=result, by="user", reason="사용자가 직접 표시했다.", event=event.id, **({"corrected": before} if before else {}))
        tried.pop("quote", None)
        self._save_attempts()
        self.simple(f"문제 {n} 채점 {'정정' if before else '표시'}: {result}", event)
        return None

    # 화면에 보여 줄 상태
    def state(self, board: str | None = None, practice: str = "") -> dict[str, Any]:
        from sensai.pipeline import pending

        store = self.store()
        settings = load_settings()
        records = report.load(self.ws.runlog_file) if self.ws.runlog_file.exists() else []
        day = _now().date().isoformat()
        plans = store.active_outputs("plan")
        plan = None
        if plans:
            meta, body = knowledge.read_note(self.ws.resolve(plans[-1]["path"]))
            agenda = contracts.strip_record(body)
            plan = {"path": plans[-1]["path"], "date": str(meta.get("date")), "body": agenda,
                    "minutes": contracts.plan_minutes(agenda), "steps": meta.get("steps", [])}
        calendar = []
        if self.ws.calendar_file.exists():
            text = self.ws.calendar_file.read_text(encoding="utf-8")
            calendar = [{"date": d, "title": t} for d, t in re.findall(r"DTSTART;VALUE=DATE:(\d+)\nSUMMARY:(.*)", text)]
        return {
            "preset": settings.preset,
            "cloud": bool(getattr(settings, "allow_cloud", False)),
            "profile": knowledge.load_profile(self.ws),
            "memory": memory.path(self.ws).exists(), "levels": list(memory.LEVELS), "level_names": memory.LEVEL_LABELS,
            "persona": dict(zip(("name", "text"), soul.current(knowledge.load_profile(self.ws))))
            | {"presets": soul.PRESETS, "custom": soul.CUSTOM, "max": soul.MAX_NOTE},
            "busy": self.current and {"label": self.current["label"], "seconds": round(time.time() - self.current["since"]),
                                      "channel": self.current.get("channel", "")},
            "queued": self.queued,
            "chat": [m for m in self.chat if m.get("channel") != SETUP][-200:],
            "setup": {"chat": [m for m in self.chat if m.get("channel") == SETUP][-40:], "examples": commands.EXAMPLES},
            "concepts": [
                {"id": c.id, "title": c.meta.get("title", c.id), "mastery": c.meta.get("mastery", ""),
                 "level": c.meta.get("last_level", ""), "questions": c.meta.get("questions", 0),
                 "reviewable": self._reviewable(store, c, day),
                 "misconceptions": len(c.valid_misconceptions), "next_review": str(c.meta.get("next_review") or "")}
                for c in knowledge.all_concepts(self.ws) if c.id not in self._drafts
            ],
            "plan": plan,
            "board": self.board(board, practice),
            "sources": [
                {"name": p.name, "path": f"/sources/{p.name}", "chars": len(p.read_text(encoding="utf-8", errors="ignore")),
                 "concepts": [c.id for c in knowledge.all_concepts(self.ws) if f"/sources/{p.name}" in (c.meta.get("sources") or [])]}
                for p in sorted(self.ws.sources.glob("*")) if p.is_file()
            ] if self.ws.sources.exists() else [],
            "calendar": calendar,
            "schedule": self.schedule(store, calendar), "today": day,
            "web": dict(zip(("ok", "why"), websearch.availability())),
            "candidates": [{k: c[k] for k in ("id", "title", "url", "snippet", "query", "cut")} | {"chars": len(c.get("content", ""))}
                           for c in websearch.candidates(store)],
            "pending": [
                {"event": p["event"]["id"], "concept": p["event"].get("concept") or "", "title": p["book"]["extra"].get("title"),
                 "reason": p["decision"]["reason"], "requests": p["requests"]}
                for p in pending(store) if p["event"]["id"] not in self._answering
            ],
            # 계측값은 기록 전체에서 센다. 아래의 목록은 최근 것만 보낸다
            "totals": {"act": sum(r["action"] == "act" for r in records), "hold": sum(r["action"] == "hold" for r in records),
                       "code": sum(r["action"] != "wait" and r["decided_by"] != "model" for r in records),
                       "calls": sum(r.get("model_calls") or 0 for r in records)},
            "records": [
                {"n": i, "event": r["event"]["id"], "type": r["event"]["type"], "concept": r["event"].get("concept") or "", "action": r["action"],
                 "by": r["decided_by"], "reason": r["reason"], "seconds": r["seconds"], "calls": r["model_calls"],
                 "outputs": [o for o in r.get("execution", {}).get("outputs", [])
                             if (row := store.output(o)) and row["status"] != "cancelled"]}
                for i, r in enumerate(records)
            ][-150:],
        }

    def schedule(self, store: Store, calendar: list[dict[str, str]]) -> list[dict[str, str]]:
        """학습 일정과 이력을 날짜순으로: 배운 것(설명·문제), 오늘의 수업, 승인한 복습 일정, 복습 예정일. 전부 기록에서 읽는다."""
        titles = {c.id: str(c.meta.get("title", c.id)) for c in knowledge.all_concepts(self.ws)}
        rows = []
        for kind, label in (("research", "배운 것"), ("practice", "확인 문제"), ("plan", "오늘의 수업")):
            for r in store.active_outputs(kind):
                real = self.ws.resolve(r["path"])
                date = str(knowledge.read_note(real)[0].get("date") or "") if real and real.is_file() else ""
                rows.append({"date": date, "kind": label, "title": titles.get(r["concept"] or "", r["concept"] or ""), "path": r["path"]})
        rows += [{"date": re.sub(r"(\d{4})(\d{2})(\d{2})", r"\1-\2-\3", c["date"]), "kind": "캘린더(승인한 일정)", "title": c["title"], "path": ""} for c in calendar]
        rows += [{"date": str(c.meta["next_review"]), "kind": "복습 예정", "title": titles[c.id], "path": ""}
                 for c in knowledge.all_concepts(self.ws) if c.meta.get("next_review")]
        return sorted(rows, key=lambda r: r["date"])

    def record(self, n: int) -> str:
        records = report.load(self.ws.runlog_file)
        return report.render([records[n]], title=f"실행 기록 {n + 1}")

    def explanation_record(self, event: str) -> dict[str, Any]:
        """승인 전후의 이벤트 ID는 같다. 설명에는 완료된 실행만 연결한다."""
        return self.event_record(event, explanation_only=True)

    def event_record(self, event: str, *, explanation_only: bool = False) -> dict[str, Any]:
        """대화에서는 보류와 승인 대기도 포함해 이 이벤트의 마지막 기록을 연다."""
        records = report.load(self.ws.runlog_file) if self.ws.runlog_file.exists() else []
        for i in reversed(range(len(records))):
            r = records[i]
            if r["event"]["id"] != event or (explanation_only and r["action"] != "act"):
                continue
            if not explanation_only:
                return {"text": report.render([r], title=f"실행 기록 {i + 1}")}
            attempts = r.get("judgment", {}).get("attempts", [])
            evidence = attempts[-1].get("verified_evidence", []) if attempts else []
            return {"reason": r["reason"], "evidence": evidence,
                    "text": report.render([r], title=f"실행 기록 {i + 1}")}
        return {"error": "실행 기록을 찾을 수 없습니다."}

    def file(self, path: str) -> str | None:
        real = self.ws.resolve(path)
        if not real or not real.is_file():
            return None
        if real.is_relative_to(self.ws.knowledge) and "practice" in real.relative_to(self.ws.knowledge).parts:
            lines = []
            ref = self.ws.virtual(real)
            store = self.store()
            row = store.output(ref)
            if not row or row["status"] == "cancelled" or row["kind"] != "practice":
                return None
            items = lesson_review.approved(self.ws, store, ref, row["concept"], knowledge.read_note(real)[1])
            if not items:
                return "검수가 필요해 이 문제는 열 수 없어요. 새 문제를 요청해 주세요."
            for n, q in enumerate(items, 1):
                lines.append(f"문제 {n}  {q['question']}")
                if self._attempt(self.ws.virtual(real), n):
                    lines.extend([f"정답  {q['answer']}", f"해설  {q['explanation']}"])
                else:
                    lines.append("칠판에서 답을 제출하면 정답과 해설이 보입니다.")
            return "\n".join(lines)
        return real.read_text(encoding="utf-8")


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:  # 요청마다 찍지 않는다
            pass

        def _send(self, body: Any, status: int = 200, kind: str = "application/json") -> None:
            data = body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
                return self._send({"error": "이 컴퓨터에서 온 요청만 받는다"}, 403)
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path == "/":
                self._send(PAGE.read_text(encoding="utf-8"), kind="text/html")
            elif url.path == "/api/state":
                self._send(app.state(query.get("board", [""])[0] or None, query.get("practice", [""])[0]))
            elif url.path == "/api/llm":
                self._send(llm_settings.status())
            elif url.path == "/api/record" and "message" in query:
                self._send(app.event_record(query["message"][0]))
            elif url.path == "/api/record" and "event" in query:
                self._send(app.explanation_record(query["event"][0]))
            elif url.path == "/api/record":
                self._send({"text": app.record(int(query["n"][0]))})
            elif url.path == "/api/file":
                text = app.file(query.get("path", [""])[0])
                self._send({"text": text} if text is not None else {"error": "없는 파일"}, 200 if text is not None else 404)
            else:
                self._send({"error": "없는 주소"}, 404)

        def do_POST(self) -> None:
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
                return self._send({"error": "이 컴퓨터에서 온 요청만 받는다"}, 403)
            if self.headers.get("Origin") and urlparse(self.headers["Origin"]).hostname not in ("127.0.0.1", "localhost"):
                return self._send({"error": "다른 출처의 요청은 받지 않는다"}, 403)
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY_BYTES:
                return self._send({"error": "파일이 너무 크다"}, 413)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return self._send({"error": "JSON이 아니다"}, 400)
            path, error = urlparse(self.path).path, None
            if path == "/api/chat" and str(body.get("text", "")).strip():
                error = app.chat_message(str(body["text"]).strip()[:2000], str(body.get("concept") or ""),
                                         str(body.get("quote") or ""), level=body.get("level", ""))
            elif path == "/api/topic" and body.get("topic"):
                error = app.chat_message("", topic=body["topic"], level=body.get("level", ""))
            elif path == "/api/chat/clear":
                error = app.clear_chat(str(body.get("concept") or ""), str(body.get("channel") or ""))
            elif path == "/api/setup" and str(body.get("text", "")).strip():
                app.setup_message(str(body["text"]).strip()[:500])
            elif path == "/api/setup/undo":
                error = app.undo(str(body.get("id") or ""))
            elif path == "/api/source":
                error = app.add_source(str(body.get("name", "")), str(body.get("text", "")), str(body.get("data", "")))
            elif path == "/api/memory":
                error = app.set_memory(*(str(body.get(k, "")) for k in ("name", "goal", "level", "style")))
            elif path == "/api/persona":
                error = app.set_persona(str(body.get("name", "")), str(body.get("note", "")))
            elif path == "/api/answer" and body.get("answer") in ("approve", "reject"):
                app.answer(str(body.get("event")), body["answer"])
            elif path == "/api/cancel":
                app.cancel(str(body.get("event")), SETUP if body.get("channel") == SETUP else "")
            elif path == "/api/profile" and isinstance(body.get("changes"), dict):
                error = app.apply_profile(body["changes"], "프로필 변경")
            elif path == "/api/quiz" and body.get("concept"):
                app.simple("채점 기록", _event("quiz_result", concept=str(body["concept"]), text=str(body.get("text", "")),
                                             changes={"result": "오답" if body.get("wrong") else "정답"}))
            elif path == "/api/search" and str(body.get("query", "")).strip():
                app.search(" ".join(str(body["query"]).split())[:200])
            elif path == "/api/candidate" and body.get("id"):
                error = app.candidate(str(body["id"]), bool(body.get("accept")), str(body.get("concept") or ""))
            elif path == "/api/basis" and body.get("concept") and isinstance(body.get("sources"), list):
                app.simple("근거 자료 바꾸기", _event("basis_changed", concept=str(body["concept"]),
                                                changes={"sources": [str(s) for s in body["sources"]][:knowledge.MAX_BASIS]}))
            elif path == "/api/practice" and body.get("concept"):
                if str(body["concept"]) in app._drafts:
                    return self._send({"error": "첫 수업이 끝나면 문제를 만들 수 있어요."})
                app.simple("확인 문제 만들기", _event("practice_requested", concept=str(body["concept"]), text="이 수업의 확인 문제를 만들어 줘."))
            elif path == "/api/solve" and str(body.get("answer", "")).strip():
                error = app.solve(str(body.get("practice", "")), int(body.get("n") or 0), str(body["answer"]).strip(),
                                  followup=body.get("followup", True))
            elif path == "/api/mark" and body.get("result") in (grading.RIGHT, grading.WRONG):
                error = app.mark(str(body.get("practice", "")), int(body.get("n") or 0), body["result"])
            elif path == "/api/llm":  # 키 값은 받기만 하고 돌려주지 않는다
                keys = body.get("keys") if isinstance(body.get("keys"), dict) else {}
                clear = body.get("clear") if isinstance(body.get("clear"), list) else []
                error = llm_settings.apply(
                    preset=body.get("preset") if isinstance(body.get("preset"), str) else None,
                    allow_cloud=body.get("allow_cloud") if isinstance(body.get("allow_cloud"), bool) else None,
                    allow_web=body.get("allow_web") if isinstance(body.get("allow_web"), bool) else None,
                    keys={str(k): str(v) for k, v in keys.items()}, clear=[str(c) for c in clear])
                return self._send({"error": error} if error else {"ok": True, **llm_settings.status()}, 400 if error else 200)
            elif path == "/api/llm/test":
                if app.current or app.queued:
                    return self._send({"error": "처리 중인 일이 끝난 뒤에 확인한다"}, 409)
                return self._send(llm_settings.test())
            elif path == "/api/due":
                return self._send({"queued": app.due()})
            else:
                return self._send({"error": "모르는 요청"}, 400)
            self._send({"error": error} if error else {"ok": True}, 400 if error else 200)

    return Handler


def serve(root: Path, port: int = 8765) -> None:
    app = App(root)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))  # 이 컴퓨터에서만 접속한다
    print(f"SensAI: http://127.0.0.1:{port}  (작업 공간 {root}, 끝내려면 Ctrl+C)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
