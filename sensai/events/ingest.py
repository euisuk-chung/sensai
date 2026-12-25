"""수집과 사전 필터. 여기서는 모델을 부르지 않는다.

정답이 있는 판정(같은 이벤트, 같은 자료, 같은 기록, 인사말, 바뀐 것이 없는 변경)을 코드가 끝내고,
기록으로 정해지는 상태(프로필, 오개념의 정정 여부)를 판단 전에 갱신한다.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from sensai import knowledge, soul
from sensai.events.schema import Event
from sensai.events.store import Store
from sensai.workspace import Workspace

# 인사·감사처럼 학습 상태와 무관한 짧은 말. 분야와 무관한 표현만 둔다.
CHATTER = re.compile(
    r"^(안녕|안녕하세요|좋은 ?아침|고마워|고맙습니다|감사합니다|감사해요|수고했어|잘 ?부탁해|"
    r"hi|hello|thanks|thank you|good morning)[\s,.!~]*(?:(?:오늘도? ?)?잘 ?부탁해[요!~. ]*)?$",
    re.IGNORECASE,
)
CHATTER_MAX_CHARS = 30
WRONG = "오답"
MAX_DIFF_LINES = 5


@dataclass
class Verdict:
    """사전 필터의 결과. passed가 False면 held_reason이 실행 기록에 남는다."""

    passed: bool
    held_reason: str = ""
    rule: str = ""
    facts: list[str] = field(default_factory=list)  # 코드가 확인한 사실. 판단 지시서에 들어간다
    context: dict[str, Any] = field(default_factory=dict)
    done: bool = False  # 코드가 판단 없이 일을 끝냈다(취소). held_reason이 한 일의 설명이다


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _record_hash(event: Event) -> str:
    body = {"concept": event.concept, "text": event.text.strip(), "changes": event.changes}
    return _hash(json.dumps(body, ensure_ascii=False, sort_keys=True).encode())


def _lines(text: str) -> list[str]:
    """비교용: 줄마다 공백을 하나로 줄이고 빈 줄은 뺀다."""
    return [s for line in text.splitlines() if (s := " ".join(line.split()))]


def is_chatter(text: str) -> bool:
    text = text.strip()
    return len(text) <= CHATTER_MAX_CHARS and "?" not in text and bool(CHATTER.match(text))


def ingest(event: Event, ws: Workspace, store: Store) -> Verdict:
    # 같은 이벤트가 다시 옴
    if store.event(event.id):
        n = store.count_delivery(event.id)
        return Verdict(False, f"이미 처리한 이벤트다({n}번째 수신). 아무것도 새로 만들지 않는다.", "duplicate_event")

    def hold(reason: str, rule: str, content_hash: str | None = None) -> Verdict:
        store.add_event(event, content_hash, "held_by_code", reason)
        return Verdict(False, reason, rule)

    if event.type == "question":
        if is_chatter(event.text):
            return hold("인사·감사 같은 말이라 학습 계획을 바꿀 이유가 없다.", "chatter")
        concept = knowledge.find_concept(ws, event.concept or "")
        store.add_event(event, None, "pending")
        facts = []
        if concept:
            asked = int(concept.meta.get("questions") or 0)
            facts.append(f"이 개념을 물은 횟수(이번 질문 제외): {asked}")
            facts.append(f"개념 노트의 이해도: {concept.meta.get('mastery')}, 마지막 설명 수준: {concept.meta.get('last_level')}")
            facts.append(f"유효한 오개념 기록: {len(concept.valid_misconceptions)}건")
        else:
            facts.append("이 개념의 노트가 아직 없다.")
        return Verdict(True, facts=facts)

    if event.type == "quiz_result":
        content_hash = _record_hash(event)
        if store.event_by_hash("quiz_result", content_hash):
            return hold("같은 채점 기록이 다시 수집됐다. 연습을 늘리지 않는다.", "duplicate_record", content_hash)
        concept = knowledge.find_concept(ws, event.concept or "")
        if concept is None:
            return hold(f"채점 기록의 개념 노트가 없다: {event.concept}", "missing_target", content_hash)
        result = event.changes.get("result")
        if result != WRONG:
            return hold(f"채점 결과가 {result}이다. 틀린 것이 없어 설명과 연습을 늘리지 않는다.", "not_wrong", content_hash)
        if event.changes.get("followup") is False:
            return hold("해설만 보기로 선택해 답과 채점만 남겼어요. 추가 연습은 만들지 않아요.", "feedback_only", content_hash)
        # 기록으로 정해지는 상태는 코드가 고친다: 새 오답을 개념 노트의 오개념으로 올린다
        concept.meta.setdefault("misconceptions", []).append(
            {"event": event.id, "at": event.date, "text": event.text.strip(), "status": knowledge.VALID}
        )
        concept.save()
        store.add_event(event, content_hash, "pending")
        return Verdict(
            True,
            facts=[
                f"채점 결과: {result}. 처음 들어온 기록이다.",
                f"개념 노트의 이해도: {concept.meta.get('mastery')}, 마지막 설명 수준: {concept.meta.get('last_level')}",
                f"유효한 오개념 기록(이번 것 포함): {len(concept.valid_misconceptions)}건",
            ],
        )

    if event.type == "source_added":
        real = ws.resolve(event.path or "")
        if real is None or not real.is_file():
            return hold(f"자료를 찾을 수 없다: {event.path}", "missing_source")
        content_hash = _hash(real.read_bytes())
        seen = store.source(content_hash)
        if seen:
            return hold(
                f"같은 내용의 자료가 이미 있다({seen['path']}, {seen['event_id']}). 수업을 새로 만들지 않는다.",
                "duplicate_source", content_hash,
            )
        text = real.read_text(encoding="utf-8", errors="replace")
        prev = store.latest_revision(event.path)
        if prev is None:
            store.add_source(content_hash, event.path, event.id, text)
            store.add_event(event, content_hash, "pending")
            return Verdict(True, facts=[f"처음 들어온 자료다(내용 해시 {content_hash[:12]})."])
        # 같은 경로의 자료가 바뀌어 왔다. 바뀐 줄은 코드가 찾는다.
        before, after = _lines(prev["text"]), _lines(text)
        added = [line for line in after if line not in before]
        removed = [line for line in before if line not in after]
        if not added and not removed:
            store.db.execute("INSERT OR IGNORE INTO sources VALUES (?, ?, ?)", (content_hash, event.path, prev["event_id"]))
            return hold("자료가 다시 저장됐지만 공백과 빈 줄만 달라졌다. 요약 수업을 고칠 이유가 없다.", "no_change", content_hash)
        summaries = store.outputs_of(prev["event_id"], "summary")
        store.add_source(content_hash, event.path, event.id, text)
        store.add_event(event, content_hash, "pending")
        return Verdict(
            True,
            facts=[
                f"이미 받은 자료가 수정되어 다시 왔다(이전 판: {prev['event_id']}).",
                *[f"추가된 줄: {line}" for line in added[:MAX_DIFF_LINES]],
                *[f"빠진 줄: {line}" for line in removed[:MAX_DIFF_LINES]],
                "이전 판으로 만든 요약 수업: " + (", ".join(summaries) or "없음"),
            ],
            context={"revision": True, "added": added, "removed": removed, "summaries": summaries},
        )

    if event.type == "correction":
        target = store.event(event.corrects or "")
        if target is None:
            return hold(f"정정할 기록을 찾을 수 없다: {event.corrects}", "missing_target")
        old = json.loads(target["payload"])
        old_result, new_result = old.get("changes", {}).get("result"), event.changes.get("result")
        if old_result == new_result:
            return hold(f"정정했지만 결과가 그대로다({old_result}). 바꿀 것이 없다.", "no_change")
        concept_id = old.get("concept")
        event.concept = concept_id
        store.mark_corrected(target["id"], event.id)
        if old.get("changes", {}).get("followup") is False:
            return hold("채점 기록만 바로잡았어요. 해설만 선택한 문제예요.", "feedback_only")
        # 기록으로 정해지는 상태는 코드가 고친다: 그 기록에서 나온 오개념을 '정정됨'으로
        concept = knowledge.find_concept(ws, concept_id or "")
        fixed = added = 0
        if concept:
            for m in concept.meta.get("misconceptions") or []:
                if m.get("event") == target["id"] and m.get("status", knowledge.VALID) == knowledge.VALID:
                    m["status"], m["corrected_by"] = "정정됨", event.id
                    fixed += 1
            if new_result == WRONG and not any(m.get("event") == event.id for m in concept.meta.get("misconceptions") or []):
                # 맞았다고 적혔던 기록이 틀린 것으로 바로잡혔다: 그 답을 오개념으로 올린다
                concept.meta.setdefault("misconceptions", []).append(
                    {"event": event.id, "at": event.date, "text": str(old.get("text", "")).strip(), "status": knowledge.VALID}
                )
                added = 1
            if fixed or added:
                concept.save()
        practices = [r["path"] for r in store.active_outputs("practice", concept_id)]
        affected = [p for p in practices if target["id"] in (store.get_meta("targets:v1:" + p) or [])]
        if affected:
            practices = affected
        if not practices:
            return hold(
                f"기록을 정정했다({old_result} → {new_result}, 오개념 {fixed}건 정정됨, {added}건 새로 기록). "
                "이 기록으로 만든 연습이 없어 더 바로잡을 것이 없다.",
                "nothing_derived",
            )
        store.add_event(event, None, "pending")
        return Verdict(
            True,
            facts=[
                f"정정 대상 {target['id']}: {old_result} → {new_result}",
                f"개념 노트의 오개념 {fixed}건을 '정정됨'으로 바꿨다. 새로 기록한 오개념: {added}건.",
                f"검토할 연습: {', '.join(practices)}",
                *(["정정 대상 ID가 이 연습의 출제 근거에 포함되어 있다. 해설 자체가 맞더라도 다시 출제한다."] if affected else []),
            ],
            context={"practices": practices, "affected_practices": affected},
        )

    if event.type == "profile_changed":
        profile = knowledge.load_profile(ws)
        before = store.get_meta("profile") or profile
        # 재생에서는 이벤트가 바뀐 값을 싣고 온다. 실사용에서는 사용자가 파일을 이미 고친 뒤다.
        if event.changes:
            profile.update(event.changes)
            knowledge.save_profile(ws, profile)
        diff = {k: (before.get(k), v) for k, v in profile.items() if before.get(k) != v}
        store.set_meta("profile", profile)
        if not diff:
            return hold("프로필에 바뀐 값이 없다.", "no_change")
        if set(diff) <= set(soul.KEYS):  # 튜터의 성격은 말투다. 수업을 다시 짤 이유가 아니어서 모델을 부르지 않는다
            store.add_event(event, None, "acted", "튜터의 성격 변경")
            said = f"튜터의 성격을 '{soul.current(profile)[0]}'(으)로 바꿨다. 다음 설명부터 말투에 적용한다. 판단과 결과물의 구성은 그대로다."
            return Verdict(False, said, "persona", facts=[f"프로필 변경: {k} {a!r} → {b!r}" for k, (a, b) in diff.items()], done=True)
        if set(diff) <= {"honorific", *soul.KEYS}:  # 부르는 이름은 수업의 내용이 아니다. 수업을 다시 짜지 않는다
            store.add_event(event, None, "acted", "호칭 변경")
            said = f"호칭을 '{profile.get('honorific')}'(으)로 바꿨다. 수업 계획은 그대로다."
            return Verdict(False, said, "honorific", facts=[f"프로필 변경: {k} {a!r} → {b!r}" for k, (a, b) in diff.items()], done=True)
        store.add_event(event, None, "pending")
        return Verdict(
            True,
            facts=[f"프로필 변경: {k} {a!r} → {b!r}" for k, (a, b) in diff.items()],
            context={"diff": {k: list(v) for k, v in diff.items()}},
        )

    if event.type == "practice_requested":
        from sensai import lesson_review

        concept = knowledge.find_concept(ws, event.concept or "")
        if not concept:
            return hold("먼저 개념 노트를 만들어 주세요.", "missing_target")
        active = store.active_outputs("practice", concept.id)
        file = ws.resolve(active[-1]["path"]) if active else None
        if file and file.is_file() and lesson_review.approved(
                ws, store, active[-1]["path"], concept.id, knowledge.read_note(file)[1]):
            return hold("검수를 마친 문제가 이미 있어요. 문제 탭에서 풀어 보세요.", "practice_ready")
        store.add_event(event, None, "pending")
        return Verdict(True, facts=["학생이 직접 확인 문제를 요청했다. 현재 풀 수 있는 검수된 문제가 없다."])

    if event.type == "review_due":
        concept = knowledge.find_concept(ws, event.concept or "")
        if concept is None:
            return hold(f"복습할 개념의 노트가 없다: {event.concept}", "missing_target")
        if concept.mastered and not concept.valid_misconceptions:
            return hold("그 사이에 익힌 개념이다. 복습 문제를 만들지 않는다.", "already_mastered")
        due = str(concept.meta.get("next_review") or "")
        if due and due > event.date:
            return hold(f"복습일({due})이 아직 오지 않았다.", "not_due")
        today = store.outputs_on(concept.id, event.date)
        if today:
            return hold(f"오늘 이미 이 개념을 다뤘다({today[-1]}). 복습 문제를 더 만들지 않는다.", "covered_today")
        store.add_event(event, None, "pending")
        return Verdict(
            True,
            facts=[
                f"복습일: {due or '정해지지 않음'}, 오늘: {event.date}",
                f"개념 노트의 이해도: {concept.meta.get('mastery')}, 마지막 설명 수준: {concept.meta.get('last_level')}",
                f"유효한 오개념 기록: {len(concept.valid_misconceptions)}건",
                "오늘 이 개념으로 만든 결과물은 없다.",
            ],
        )

    if event.type == "basis_changed":
        # 사용자가 이 개념의 설명이 읽을 자료를 골랐다. 정답이 있는 일이라 코드가 끝낸다
        concept = knowledge.find_concept(ws, event.concept or "")
        if concept is None:
            return hold(f"개념 노트가 없다: {event.concept}", "missing_target")
        wanted = list(dict.fromkeys(str(s) for s in event.changes.get("sources") or []))
        missing = [s for s in wanted if not (s.startswith("/sources/") and (r := ws.resolve(s)) and r.is_file())]
        if missing:
            return hold(f"자료함에 없는 자료다: {', '.join(missing)}", "missing_source")
        if len(wanted) > knowledge.MAX_BASIS:
            return hold(f"근거 자료는 {knowledge.MAX_BASIS}개까지 고를 수 있다.", "too_many")
        before = knowledge.sources_of(ws, concept)
        if sorted(before) == sorted(wanted):
            return hold("근거 자료가 그대로다.", "no_change")
        concept.meta["sources"] = wanted
        concept.save()
        store.add_event(event, None, "acted", "근거 자료 변경")
        said = f"{concept.id}의 근거 자료를 바꿨다: {', '.join(before) or '없음'} → {', '.join(wanted) or '없음'}. 다음 설명부터 적용된다."
        return Verdict(False, said, "basis", facts=[said], done=True)

    if event.type == "web_search":
        from sensai import websearch

        return websearch.collect(event, store, hold)

    if event.type == "cancel":
        from sensai.events.cancel import cancel

        return cancel(event, ws, store, hold)

    raise ValueError(f"알 수 없는 이벤트 종류: {event.type}")
