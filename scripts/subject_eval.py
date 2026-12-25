"""과목과 난이도를 교차해 별도 작업 공간에서 수업과 연습을 검증한다."""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sensai import classify, contracts, knowledge, lesson_review, models, pipeline
from sensai.cli import PROFILE_TEMPLATE
from sensai.events import Event, Store
from sensai.workspace import Workspace


def scenarios(subject=None, level=None):
    cases = yaml.safe_load((ROOT / "evals/subjects.yaml").read_text(encoding="utf-8"))
    return [(case, lv) for case in cases for lv in knowledge.LEVELS
            if (not subject or subject == case["subject"]) and (not level or level == lv)]


def evaluate(home, case, level, practice):
    for folder in ("profile", "sources", "knowledge"):
        (home / folder).mkdir(parents=True)
    ws = Workspace(home)
    ws.profile_file.write_text(PROFILE_TEMPLATE, encoding="utf-8")
    title = case["title"]
    (ws.sources / "reading.md").write_text(f"# {title}\n\n{case['reading']}\n", encoding="utf-8")
    store = Store(ws.state_db)
    store.set_meta("profile", knowledge.load_profile(ws))
    profile = ws.profile_file.read_bytes()
    cid = classify.named_topic(ws, title).concept
    events = [("question", "first", case["question"], {"title": title, "requested_level": level})]
    if practice:
        events.append(("practice_requested", "practice", "확인 문제를 만들어 줘.", {}))
    result = {"subject": case["subject"], "level": level, "events": [], "passed": False}
    for kind, name, text, changes in events:
        event = Event(id=f"evt-{name}", type=kind, at=datetime.now().astimezone().isoformat(),
                      text=text, concept=cid, changes=changes)
        record = pipeline.process(event, ws, store, lambda _, requests: ["reject"] * len(requests))
        execution = record.get("execution", {})
        step = {"kind": kind, "seconds": record["seconds"], "action": record["action"]}
        result["events"].append(step)
        if not (execution.get("complete") and record.get("judgment", {}).get("verified")):
            return result
        artifact = "research" if kind == "question" else "practice"
        outputs = store.active_outputs(artifact, cid)
        if not outputs:
            return result
        path = outputs[-1]["path"]
        meta, body = knowledge.read_note(ws.resolve(path))
        c = knowledge.find_concept(ws, cid)
        if not c or c.meta["last_level"] != level or meta.get("level") != level:
            return result
        if kind == "question":
            if "/sources/reading.md" not in execution["read"] or not execution["skills"]["writer"]["read"]:
                return result
            step["analogy_fallback"] = bool(execution.get("analogy_review", {}).get("fallback"))
        else:
            items = lesson_review.approved(ws, store, path, cid, body)
            if len(items) < contracts.MIN_QUESTIONS:
                return result
            step.update(questions=len(items), cloze=sum(lesson_review.is_cloze(i["question"]) for i in items))
    result["passed"] = ws.profile_file.read_bytes() == profile and not ws.calendar_file.exists()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subject", choices=sorted({c["subject"] for c, _ in scenarios()}))
    parser.add_argument("--level", choices=knowledge.LEVELS)
    parser.add_argument("--run", action="store_true", help="실제 모델 호출. API 프리셋에서는 과금될 수 있습니다.")
    args = parser.parse_args()
    cases = scenarios(args.subject, args.level)
    if not args.run:
        for case, level in cases:
            print(case["subject"], level, case["title"], "연습 포함" if level == case["practice_level"] else "")
        return
    settings = models.load_settings()
    print("모델", *(models.candidates(role, settings)[0].id for role in ("tutor", "grade")))
    base = ROOT / "runs" / "subjects" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    base.mkdir(parents=True)
    print(base, flush=True)
    results = []
    for i, (case, level) in enumerate(cases):
        result = evaluate(base / str(i), case, level, level == case["practice_level"])
        results.append(result)
        print(result, flush=True)
        (base / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return int(not all(r["passed"] for r in results))


if __name__ == "__main__":
    sys.exit(main())
