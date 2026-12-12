"""취소: 사용자가 이미 만든 결과물을 물린다. 모델을 부르지 않는다.

결과물을 지우지 않고 '취소됨'으로 표시하고, 그 이벤트 때문에 코드가 바꾼 상태를 되돌린다.
- 그 결과물이 대체했던 이전 결과물을 다시 유효하게 한다.
- 개념 노트의 값(질문 횟수, 마지막 설명 수준, 다음 복습일)을 그 이벤트 전으로 돌린다.
  그 뒤에 다른 이벤트가 값을 또 바꿨으면 건드리지 않는다.
- 그 이벤트에서 승인되어 들어간 캘린더 일정을 뺀다.
"""

from __future__ import annotations

from sensai import knowledge
from sensai.events.schema import Event
from sensai.events.store import Store
from sensai.tools.calendar import remove_entry
from sensai.workspace import Workspace


def cancel(event: Event, ws: Workspace, store: Store, hold):
    from sensai.events.ingest import Verdict

    if event.path:
        row = store.output(event.path)
        rows = [row] if row else []
    else:
        rows = store.outputs_of_event(event.corrects or "")
    if not rows:
        return hold(f"취소할 결과물을 찾을 수 없다: {event.path or event.corrects}", "missing_target")
    targets = [r for r in rows if r["status"] != "cancelled"]
    if not targets:
        return hold("이미 취소된 결과물이다. 더 바꿀 것이 없다.", "already_cancelled")

    done: list[str] = []
    for row in targets:
        path = row["path"]
        store.set_output_status(path, "cancelled")
        real = ws.resolve(path)
        if real and real.is_file():
            knowledge.stamp(real, {"status": knowledge.CANCELLED, "cancelled_by": event.id})
        done.append(f"취소됨으로 표시: {path}")
        for old in store.superseded_by(path):  # 이 결과물이 대체했던 것을 되살린다
            store.set_output_status(old, "active")
            old_real = ws.resolve(old)
            if old_real and old_real.is_file():
                knowledge.stamp(old_real, {"status": "유효"}, drop=("superseded_by",))
            done.append(f"다시 유효: {old}")

    # 그 이벤트의 결과물이 하나도 남지 않았으면 코드가 바꾼 상태도 되돌린다
    source_event = targets[0]["event_id"]
    if all(r["status"] == "cancelled" for r in store.outputs_of_event(source_event)):
        undo = store.get_meta(f"undo:{source_event}") or {}
        concept = knowledge.find_concept(ws, undo.get("concept") or "")
        if concept:
            for key, (before, after) in (undo.get("fields") or {}).items():
                if concept.meta.get(key) == after:  # 그 뒤로 다른 이벤트가 바꾸지 않았을 때만
                    if before is None:
                        concept.meta.pop(key, None)
                    else:
                        concept.meta[key] = before
                    done.append(f"개념 노트의 {key}: {after} → {before}")
            concept.save()
        entry = undo.get("calendar")
        if entry and remove_entry(ws.calendar_file, *entry):
            done.append(f"캘린더에서 뺌: {entry[1]} '{entry[0]}'")

    store.add_event(event, None, "acted", "취소")
    return Verdict(False, "사용자의 취소를 반영했다. " + " / ".join(done), "cancel", facts=done, done=True)
