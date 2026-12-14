"""이벤트 종류별 작업 지시서.

코드가 읽을 파일과 쓸 경로를 미리 정해서, 작은 모델이 경로를 추측하지 않게 한다.
지시서에는 분야의 지식이 없다. 무엇을 가르칠지는 모델이 파일을 읽고 정한다.
해결된 것(정정된 오개념, 익힌 개념)은 코드가 걸러서 지시서에 올리지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sensai import contracts, index, knowledge, skills, soul
from sensai.events.ingest import Verdict
from sensai.events.schema import Event
from sensai.events.store import Store
from sensai.judgment import Decision
from sensai.tools.calendar import has_entry
from sensai.workspace import Workspace

LEVEL_GUIDE = {
    "ELI5": "전문 용어 없이 일상의 비유 하나로 설명한다.",
    "입문": "용어가 나올 때마다 한 줄로 풀어 주고 짧은 예를 든다.",
    "전공자": "정확한 용어와 동작 원리를 설명한다.",
    "전문가": "원리에 더해 한계와 선택의 득실까지 다룬다.",
}
UNSORTED = "/knowledge/_unsorted/general"  # 속할 주제가 없는 개념
LEVEL_RULE_FIRST = "- 설명 수준은 프로필의 수준을 쓴다."


def _fenced(text: str) -> str:
    return "\n".join("    " + line for line in text.splitlines())


@dataclass
class Playbook:
    kind: str
    read: list[str]  # 판단 전에 반드시 읽을 파일
    criteria: str  # 판단 기준
    outputs: dict[str, str] = field(default_factory=dict)  # 결과물 종류 → 쓸 경로
    concept: str | None = None
    examiner_prompt: str | None = None
    calendar: tuple[str, str] | None = None  # (제목, 날짜)
    calendar_skipped: str = ""
    supersedes: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def context(self, decision: Decision, profile: dict) -> dict[str, Any]:
        """결과물 계약이 쓰는 값."""
        return {
            "level": decision.explanation_level,
            "minutes": profile.get("daily_minutes"),
            "agenda": self.extra.get("agenda", []),
            "answered_question": self.extra.get("answered_question", ""),
            "previous": self.extra.get("previous", []),  # 이 개념의 지난 설명. 같은 글을 다시 내면 계약에서 떨어진다
        }

    def judge_brief(self, event: Event, verdict: Verdict, feedback: str = "") -> str:
        lines = [
            "이벤트:",
            event.model_dump_json(exclude_defaults=True, indent=2),
            "",
            "코드가 확인한 사실:",
            *[f"- {f}" for f in verdict.facts],
            "",
            "읽을 파일(전부 읽는다):",
            *[f"- {p}" for p in self.read],
            "",
            "판단 기준:",
            self.criteria,
        ]
        if feedback:
            lines += ["", "이전 판단은 검증에서 떨어졌다. 고쳐서 다시 판단한다:", feedback]
        return "\n".join(lines)

    def _write_step(self, kind: str, what: str, ctx: dict[str, Any]) -> str:
        return (
            f"write_file로 {self.outputs[kind]} 에 {what}을 쓴다. 아래 틀의 제목을 그대로 쓰고 괄호 안을 채운다. "
            "질문, 날짜, 근거 경로는 코드가 따로 적으니 쓰지 않는다.\n" + _fenced(contracts.template(kind, ctx))
        )

    def execute_brief(self, event: Event, decision: Decision, profile: dict) -> str:
        level = decision.explanation_level
        ctx = self.context(decision, profile)
        name = str(profile.get("honorific") or "").strip()  # 학생을 부르는 이름. 없으면 부르지 않는다
        style = profile.get("explanation_style")
        head = [
            f"작업 지시서 (이벤트 {event.id})",
            f"판단: {decision.reason}",
            (f"학생을 부르는 이름: {name}" if name else "학생을 부르는 이름: 없음(이름을 부르지 않는다)") + (f" / 선호하는 설명 방식: {style}" if style else ""),
            f"설명 수준: {level} — {LEVEL_GUIDE[level]}",
            *([f"선생님의 말투: {tone} 말투만 이렇게 하고, 사실과 설명 수준과 파일의 틀은 그대로 둔다."] if (tone := soul.tone(profile)) else []),
            "",
            "아래 단계를 순서대로 전부 수행한다.",
        ]
        steps: list[str] = []
        skill = skills.for_writer(self.kind, level, bool(self.extra.get("targets")))
        self.extra["skill"] = skill
        how = (
            f"read_file로 {skills.path(skill)} 를 읽는다. 글을 쓰는 방법이다. 다음에 쓰는 글은 이 절차를 따른다"
            "(절차의 문장은 파일에 옮기지 않는다)." if skill else None
        )
        if how and self.kind in ("summarize_source", "revise_summary", "replan", "new_concept"):
            steps.append(how)
        if self.kind == "reteach":
            # 지난 설명 노트는 판단 단계만 읽는다. 쓰는 쪽이 읽으면 작은 모델은 그 글을 통째로 옮겨 적는다(12/11 리허설).
            steps.append("read_file로 읽는다: " + ", ".join(p for p in self.read[1:] if "/research/" not in p))
            focus = self.extra.get("targets")
            if how:
                steps.append(how)
            if focus:
                steps.append("다음 단계의 설명은 이 오개념을 바로잡는 데 초점을 둔다(이 문장은 파일에 옮기지 않는다): " + " / ".join(focus))
            if ctx["previous"]:  # 틀 뒤에 붙이면 작은 모델이 이 문장을 파일에 옮겨 적는다. 쓰기 단계 앞에 따로 둔다
                steps.append("이 개념은 전에 설명한 적이 있고 그 설명은 통하지 않았다. 다음 단계의 설명은 개념 노트의 문장을 옮겨 적지 않고 "
                             "새 문장과 새 예로 쓴다(이 문장은 파일에 옮기지 않는다).")
            steps.append(self._write_step("research", "새 설명", ctx))
            steps.append("task 도구로 examiner에게 맡긴다. description은 '확인 문제를 만들어 달라'로 충분하다.")
        elif self.kind == "new_concept":
            if self.read[1:]:
                steps.append("read_file로 읽는다: " + ", ".join(self.read[1:]))
            if not self.extra.get("sources"):
                steps.append("이 개념을 다루는 자료가 자료함에 없다. 설명의 첫 줄에 '자료 밖 지식'이라고 적는다.")
            steps.append(self._write_step("concept", "개념 노트", ctx))
            steps.append(self._write_step("research", "질문에 대한 설명", ctx))
        elif self.kind == "review":
            steps.append("read_file로 읽는다: " + ", ".join(self.read[1:]))
            steps.append("task 도구로 examiner에게 맡긴다. description은 '복습 문제를 만들어 달라'로 충분하다.")
        elif self.kind == "fix_practice":
            steps.append("read_file로 읽는다: " + ", ".join(self.read[1:]))
            steps.append("task 도구로 examiner에게 맡긴다. description은 '정정된 기록에 맞춰 연습을 다시 만들어 달라'로 충분하다.")
        elif self.kind == "summarize_source":
            steps.append(f"read_file로 읽는다: {self.extra['source']}")
            steps.append(self._write_step("summary", "요약 수업", ctx))
        elif self.kind == "revise_summary":
            steps.append(f"read_file로 읽는다: {self.extra['source']}, {self.extra['old']}")
            steps.append(
                "자료에서 바뀐 줄은 다음과 같다(이 목록은 파일에 옮기지 않는다). 새 요약 수업은 지금의 자료를 따른다:\n"
                + "\n".join(f"    - {c}" for c in self.extra["changed"])
            )
            steps.append(self._write_step("summary", "고친 요약 수업", ctx))
        elif self.kind == "replan":
            steps.append("read_file로 읽는다: " + ", ".join(self.read))
            agenda = self.extra.get("agenda", [])
            listing = "\n".join(
                f"    - {a['id']} ({a['title']}): 이해도 {a['mastery']}"
                + (f", 바로잡을 오개념: {' / '.join(a['misconceptions'])}" if a["misconceptions"]
                   else ", 바로잡을 것: 없음(노트에 '정정됨'으로 적힌 기록은 끝난 일이라 수업에 넣지 않는다)")
                for a in agenda
            )
            steps.append(
                self._write_step("plan", "오늘의 수업", ctx)
                + f"\n    가능한 시간은 {ctx['minutes']}분이다. N분의 합이 {ctx['minutes']}분을 넘지 않게 한다. 오답 기록은 복사하지 말고 학습자가 수행할 행동과 완료 조건을 적는다."
                + "\n    다룰 수 있는 개념은 아래가 전부다. 여기 없는 것은 넣지 않는다.\n" + listing
            )
        if self.calendar:
            title, day = self.calendar
            steps.append(
                f'update_calendar 도구를 한 번만 호출한다: title="{title}", date="{day}". '
                "거절되면 다시 호출하지 않고 다음 단계로 간다."
            )
        voice = "위에 적힌 '선생님의 말투' 그대로" if soul.tone(profile) else "다정한 해요체로"
        steps.append(
            f"마지막으로 학생에게 건넬 말을 {voice} 두세 문장 쓴다: 무엇을 준비했고 무엇부터 보면 좋은지. "
            "머리말 없이 바로 말한다. 파일 경로는 적지 않는다."
        )
        return "\n".join(head + [f"{i}. {s}" for i, s in enumerate(steps, 1)])

    def rewrite_brief(self, problems: dict[str, list[str]], decision: Decision, profile: dict) -> str:
        """결과물 검사에서 떨어진 파일을 다시 쓰게 하는 지시."""
        ctx = self.context(decision, profile)
        kinds = {path: kind for kind, path in self.outputs.items()}
        lines = [
            "결과물 검사에서 빠진 것이 있다. 아래 파일 하나만 write_file로 처음부터 다시 쓴다.",
            "file_path는 아래의 경로를 글자 그대로 쓴다. 틀의 제목도 글자 그대로 쓰고, 괄호로 된 안내 문구는 실제 내용으로 바꾼다.",
            "다른 도구는 부르지 않는다.",
        ]
        for path, missing in problems.items():
            lines += ["", f"파일: {path}", "빠진 것: " + "; ".join(missing), "틀:", _fenced(contracts.template(kinds[path], ctx))]
            if any("지난 설명" in m for m in missing):  # 무엇과 같으면 안 되는지 글자로 보여 준다
                lines += ["아래는 지난 설명이다. 통하지 않은 글이다. 이 문장을 하나도 그대로 쓰지 않는다. 첫 문장부터 다르게 시작하고 다른 예를 든다:",
                          *[_fenced(old) for old in ctx["previous"]]]
        return "\n".join(lines)


def _examiner(cpath: str, practice: str, targets: list[str], corrected: bool = False) -> str:
    """출제관의 지시. 겨냥할 오개념은 코드가 골라서 넘긴다(정정된 것은 빠져 있다)."""
    if targets:
        aim = "다음 오개념을 바로잡는 문제를 낸다: " + " / ".join(targets)
    elif corrected:
        aim = "기록이 정정되어 바로잡을 오개념이 없다. 본문의 설명에서 핵심을 묻는다. 오개념을 전제로 한 문제는 내지 않는다."
    else:
        aim = "본문의 설명에서 핵심을 묻는다."
    return (
        "당신은 출제관이다. 개념 노트를 읽고 확인 문제를 만든다.\n"
        f"1. read_file로 {cpath} 를 읽는다.\n"
        f"2. read_file로 {skills.path(skills.for_examiner(bool(targets)))} 를 읽는다. 문제를 내는 방법이다. 이 절차를 따른다.\n"
        f"3. {aim}\n"
        "첫 질문은 구체적인 사례에서 실제로 누가 무엇을 하는지 묻는다. 오해를 가정한 질문, 틀린 생각을 답으로 쓰는 문항, 같은 질문의 단순 변형은 금지한다. 정답과 해설의 주체와 사실이 개념 노트와 일치해야 한다. 잘못된 답을 질문에 넣고 어떤 오개념인지 맞히게 하지 않는다. 학생이 한 행동이나 원리를 직접 설명하도록 묻는다. "
        "답을 쓰기 전에 정답이 질문 자체에 드러나지 않는지, 묻는 내용에 정답이 직접 답하는지 확인한다.\n"
        f"4. write_file로 {practice} 에 아래 틀 그대로 문제 {contracts.MIN_QUESTIONS}개를 쓴다. "
        "문제마다 정답과 해설이 있어야 한다. 질문과 해설은 선생님이 학생에게 말하듯 해요체로 쓴다(~일까요?, ~이에요).\n"
        + _fenced(contracts.template("practice", {}))
        + "\n5. 쓴 파일 경로를 한 줄로 보고한다."
    )


def _calendar(book: Playbook, store: Store, concept_id: str, title: str, event: Event, ws: Workspace) -> None:
    """복습 일정 제안. 같은 제안을 사용자가 거절했거나 같은 일정이 이미 있으면 지시서에서 뺀다."""
    review_day = (date.fromisoformat(event.date) + timedelta(days=1)).isoformat()
    key = f"{concept_id}:{review_day}"
    if store.rejected("update_calendar", key):
        book.calendar_skipped = f"같은 복습 제안({key})을 사용자가 이미 거절해서 다시 올리지 않는다."
    elif has_entry(ws.calendar_file, f"복습: {title}", review_day):
        book.calendar_skipped = f"같은 복습 일정({key})이 이미 캘린더에 있어서 다시 묻지 않는다."
    else:
        book.calendar = (f"복습: {title}", review_day)
        book.extra["calendar_key"] = key


def _explanations(concept) -> list[str]:
    """이 개념의 지난 설명 글(지시서가 읽게 하는 것과 같은 노트). 새 설명이 이것과 같으면 안 된다."""
    texts = [contracts.explanation(knowledge.read_note(p)[1]) for p in knowledge.research_items(concept)]
    return [t for t in texts if t]


def build(event: Event, verdict: Verdict, ws: Workspace, store: Store) -> Playbook | str:
    """작업 지시서를 만든다. 만들 수 없으면 보류 사유(문자열)를 돌려준다."""
    profile = "/profile/profile.yaml"

    if event.type in ("question", "quiz_result"):
        concept = knowledge.find_concept(ws, event.concept or "")
        if concept is None:
            return _new_concept(event, ws, store, profile)
        cpath = ws.virtual(concept.path)
        topic = ws.virtual(concept.topic_dir)
        research = [ws.virtual(p) for p in knowledge.research_items(concept)]
        sources = knowledge.sources_of(ws, concept)
        practice = f"{topic}/practice/{concept.id}-{event.id}.md"
        targets = [m["text"] for m in concept.valid_misconceptions]
        # 고른 자료가 많거나 길면 코드가 전부 살펴보고 질문과 가까운 대목만 모아 건넨다. 적고 짧으면 통째로 읽힌다
        query = " ".join([str(concept.meta.get("title", "")), concept.id, event.text or "", *targets])
        basis = index.digest(ws, concept.id, str(concept.meta.get("title", concept.id)), sources, query)
        reading = [basis.path] if basis else sources
        if basis:
            verdict.facts.append(
                f"근거 자료 {len(basis.sources)}개에서 코드가 질문과 가까운 대목을 골라 {basis.path} 에 글자 그대로 모았다. "
                "자료의 내용은 이 파일에서 읽고, 인용도 이 파일의 문장을 그대로 옮긴다.")
        # 다시 물었거나 틀렸으면 마지막 설명 수준이 통하지 않은 것이다. 상한은 코드가 정한다.
        last = concept.meta.get("last_level")
        ceiling = knowledge.LEVELS[max(knowledge.LEVELS.index(last) - 1, 0)] if last in knowledge.LEVELS else None
        fixed = None
        if event.changes.get("level_shift") == 1 and last in knowledge.LEVELS:  # 사용자가 더 깊게 설명해 달라고 했다
            fixed = knowledge.LEVELS[min(knowledge.LEVELS.index(last) + 1, len(knowledge.LEVELS) - 1)]
            ceiling = None
            verdict.facts.append(f"사용자가 더 깊은 설명을 청했다. 마지막 설명 수준은 {last}였고 이번에는 {fixed} 수준을 쓴다.")
        if ceiling:
            verdict.facts.append(f"마지막 설명 수준은 {last}였다. 이번 설명 수준은 {ceiling} 이하여야 한다.")
        book = Playbook(
            kind="reteach",
            concept=concept.id,
            read=[profile, cpath, *research, *reading],
            criteria=(
                "- 개념 노트의 이해도가 '익힘'이고 유효한 오개념이 없으면 hold다. 이미 익힌 개념이라 "
                "설명 노트와 연습을 늘릴 이유가 없다.\n"
                "- 그렇지 않으면 act다. 새 설명과 확인 문제를 준비한다.\n"
                "- 설명 수준: 같은 개념을 다시 물었거나 오답이면 마지막 설명 수준이 통하지 않은 것이다. "
                + (f"이번에는 {fixed or ceiling} 수준을 쓴다." if (fixed or ceiling) else "프로필의 수준을 쓴다.")
                + (" 사용자가 설명 수준을 바꿔 달라고 직접 청했으면 익힌 개념이어도 act다." if event.changes.get("level_shift") else "")
            ),
            outputs={"research": f"{topic}/research/{event.date}-{event.id}.md", "practice": practice},
            examiner_prompt=_examiner(cpath, practice, targets),
            extra={"targets": targets, "level_ceiling": ceiling, "level_fixed": fixed, "previous": _explanations(concept),
                   **({"basis": {"path": basis.path, "sources": basis.sources, "picked": basis.picked, "total": basis.total, "chars": basis.chars}} if basis else {})},
        )
        if event.type == "quiz_result" and event.changes.get("practice"):
            # 오답을 복사해 재출제하면 방금 본 해설로 풀 수 있다. 제출한 문항을 검사 기준으로 남긴다.
            path, n = event.changes["practice"], event.changes.get("n")
            row = store.output(path)
            real = ws.resolve(path) if row and row["kind"] == "practice" and row["concept"] == concept.id else None
            items = contracts.questions(knowledge.read_note(real)[1]) if real and real.is_file() else []
            if isinstance(n, int) and 1 <= n <= len(items):
                question = items[n - 1]["question"]
                book.extra["answered_question"] = question
                book.examiner_prompt += "\n방금 푼 다음 질문과 다른 상황에서 같은 원리를 묻는다. 그대로 다시 내지 않는다.\n" + _fenced(question)
        _calendar(book, store, concept.id, concept.meta.get("title", concept.id), event, ws)
        return book

    if event.type == "review_due":
        concept = knowledge.find_concept(ws, event.concept or "")
        cpath, topic = ws.virtual(concept.path), ws.virtual(concept.topic_dir)
        research = [ws.virtual(p) for p in knowledge.research_items(concept, limit=1)]
        practice = f"{topic}/practice/{concept.id}-{event.id}.md"
        targets = [m["text"] for m in concept.valid_misconceptions]
        return Playbook(
            kind="review",
            concept=concept.id,
            read=[profile, cpath, *research],
            criteria=(
                "- 복습일이 됐고 개념 노트의 이해도가 '익힘'이 아니면 act다. 복습 문제를 준비한다.\n"
                "- 개념 노트에 복습할 설명이 없으면 hold다.\n"
                "- 설명 수준은 개념 노트의 마지막 설명 수준을 쓴다."
            ),
            outputs={"practice": practice},
            examiner_prompt=_examiner(cpath, practice, targets),
            extra={"targets": targets},
        )

    if event.type == "source_added":
        topic_files = [ws.virtual(p) for p in sorted(ws.knowledge.glob("*/*/_topic.md"))][:2]
        name = (event.path or "").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        topic = topic_files[0].rsplit("/", 1)[0] if topic_files else UNSORTED
        old = verdict.context.get("summaries") or []
        if old:  # 수정된 자료: 이전 요약 수업을 읽고 바뀐 줄을 반영해 다시 쓴다
            changed = [f"추가: {x}" for x in verdict.context["added"]] + [f"빠짐: {x}" for x in verdict.context["removed"]]
            return Playbook(
                kind="revise_summary",
                read=[profile, event.path, *old[:1]],
                criteria=(
                    "- 바뀐 줄 때문에 이전 요약 수업의 내용이 틀려졌거나 빠진 것이 생겼으면 act다. 요약 수업을 다시 쓴다.\n"
                    "- 바뀐 줄이 이전 요약 수업의 내용과 무관하면 hold다.\n" + LEVEL_RULE_FIRST
                ),
                outputs={"summary": f"{topic}/research/{event.date}-{event.id}-{name}.md"},
                supersedes=old,
                extra={"source": event.path, "changed": changed, "old": old[0]},
            )
        return Playbook(
            kind="summarize_source",
            read=[profile, event.path, *topic_files],
            criteria=(
                "- 자료의 내용이 프로필의 목표나 공부 중인 주제와 이어지면 act다. 요약 수업을 준비한다.\n"
                "- 이어지지 않으면 hold다. 자료함에만 두고 수업은 만들지 않는다.\n" + LEVEL_RULE_FIRST
            ),
            outputs={"summary": f"{topic}/research/{event.date}-{event.id}-{name}.md"},
            extra={"source": event.path},
        )

    if event.type == "correction":
        concept = knowledge.find_concept(ws, event.concept or "")
        if concept is None:
            return f"정정된 기록의 개념 노트가 없다: {event.concept}"
        cpath, topic = ws.virtual(concept.path), ws.virtual(concept.topic_dir)
        old = verdict.context["practices"]
        practice = f"{topic}/practice/{concept.id}-{event.id}.md"
        targets = [m["text"] for m in concept.valid_misconceptions]
        return Playbook(
            kind="fix_practice",
            concept=concept.id,
            read=[profile, cpath, *old[:2]],
            criteria=(
                "- 준비해 둔 연습이 정정 전의 기록(이제는 '정정됨'인 오개념)을 겨냥하고 있으면 act다. 연습을 다시 만든다.\n"
                "- 연습이 그 기록과 관계없으면 hold다.\n"
                "- 설명 수준은 개념 노트의 마지막 설명 수준을 쓴다."
            ),
            outputs={"practice": practice},
            supersedes=old,
            examiner_prompt=_examiner(cpath, practice, targets, corrected=True),
        )

    if event.type == "profile_changed":
        due = [c for c in knowledge.all_concepts(ws) if not c.mastered][:3]
        plans = [r["path"] for r in store.active_outputs("plan")][-1:]
        # 다룰 것의 목록은 코드가 만든다. 익힌 개념과 정정된 오개념은 여기서 빠진다.
        agenda = [
            {
                "id": c.id,
                "title": c.meta.get("title", c.id),
                "mastery": c.meta.get("mastery", "처음"),
                "misconceptions": [m["text"] for m in c.valid_misconceptions],
            }
            for c in due
        ]
        if not agenda:
            return "익히지 못한 개념이 없어 오늘의 수업에 넣을 것이 없다."
        return Playbook(
            kind="replan",
            read=[profile, *[ws.virtual(c.path) for c in due], *plans],
            criteria=(
                "- 바뀐 값이 하루 학습 시간, 수준, 목표처럼 오늘 수업의 분량이나 구성을 바꾸면 act다. 오늘의 수업을 다시 짠다.\n"
                "- 호칭처럼 수업과 무관한 값만 바뀌었으면 hold다.\n" + LEVEL_RULE_FIRST
            ),
            outputs={"plan": f"/knowledge/_plans/{event.date}-{event.id}.md"},
            supersedes=plans,
            extra={"agenda": agenda},
        )

    raise ValueError(event.type)


def _new_concept(event: Event, ws: Workspace, store: Store, profile: str) -> Playbook | str:
    """노트가 없는 개념의 질문: 개념 노트를 만들고 설명한다."""
    if not event.concept:
        return "어느 개념에 대한 질문인지 정해지지 않았다. 개념 분류는 대화에서 한다."
    if event.type != "question":
        return f"개념 노트가 없는 개념의 기록이다: {event.concept}"
    topic_file, title = knowledge.topic_for(ws, event.concept)
    topic = ws.virtual(topic_file.parent) if topic_file else UNSORTED
    sources = knowledge.sources_for(ws, event.concept, title)
    read = [profile, *([ws.virtual(topic_file)] if topic_file else []), *sources]
    level = knowledge.load_profile(ws).get("level")
    book = Playbook(
        kind="new_concept",
        concept=event.concept,
        read=read,
        criteria=(
            "- 질문이 프로필의 목표나 주제의 개념 목록과 이어지면 act다. 개념 노트를 만들고 설명한다.\n"
            "- 학습과 무관한 질문이면 hold다.\n" + LEVEL_RULE_FIRST
        ),
        outputs={
            "concept": f"{topic}/concepts/{event.concept}.md",
            "research": f"{topic}/research/{event.date}-{event.id}.md",
        },
        extra={"title": event.changes.get("title") or title, "sources": sources, "unsorted": topic_file is None,
               # 처음 설명은 프로필의 수준을 넘지 않는다. 모델이 더 높게 고르면 코드가 내린다(pipeline)
               "level_ceiling": level if level in knowledge.LEVELS else None},
    )
    _calendar(book, store, event.concept, title, event, ws)
    return book
