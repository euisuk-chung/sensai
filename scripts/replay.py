"""예제 이벤트 재생기.

예제 작업 공간을 복사하고 이벤트를 차례로 넣는다. 필수 기대 판단 파일을 읽어 결과와 비교한다.

  uv run python scripts/replay.py                         # examples/demo, evals/demo.yaml
  uv run python scripts/replay.py --only evt-0001         # 일부만(앞의 이벤트에 기대는 장면은 달라진다)
  SENSAI_PRESET=api SENSAI_ALLOW_CLOUD=true uv run python scripts/replay.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sensai import knowledge, report  # noqa: E402
from sensai.events import Event, Store  # noqa: E402
from sensai.models import load_settings  # noqa: E402
from sensai.pipeline import process  # noqa: E402
from sensai.workspace import Workspace  # noqa: E402


def load_events(path: Path) -> list[tuple[Event, dict]]:
    items = []
    for raw in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
        replay = raw.pop("replay", {}) or {}
        if not isinstance(raw.get("at"), str):
            raw["at"] = raw["at"].isoformat()
        items.append((Event(**raw), replay))
    return items


def check(expect: dict, record: dict, ws: Workspace, store: Store) -> list[str]:
    """기대와 다른 점을 돌려준다. 비어 있으면 통과."""
    failed = []
    execution = record.get("execution", {})
    decision = (record.get("judgment", {}).get("attempts") or [{}])[-1].get("decision") or {}
    outputs = execution.get("outputs", [])

    def want(name: str, actual, expected) -> None:
        if actual != expected:
            failed.append(f"{name}: 기대 {expected!r}, 실제 {actual!r}")

    for key, expected in expect.items():
        if key == "event":
            want(key, record["event"]["id"], expected)
        elif key == "reviewed":
            from sensai import lesson_review
            practice = next((p for p in outputs if "/practice/" in p), None)
            row = store.output(practice) if practice else None
            file = ws.resolve(practice) if row else None
            checked = file and file.is_file() and lesson_review.approved(
                ws, store, practice, row["concept"], knowledge.read_note(file)[1])
            want(key, bool(checked and execution.get("practice_review", {}).get("passed")), expected)
        elif key == "recall":
            item = record.get("recall", {})
            source = ws.resolve(item["path"]) if item.get("path") else None
            want(key, bool(source and source.is_file() and item.get("quote") and item["quote"] in source.read_text()), expected)
        elif key == "plan_minutes":
            steps = execution.get("steps", [])
            want(key, sum(t["minutes"] for t in steps), expected)
            if not steps or not all(t.get("task") and t.get("concept") and t["minutes"] > 0 for t in steps):
                failed.append("실행 가능한 학습 과제가 없다")
        elif key in ("action", "decided_by", "model_calls"):
            want(key, record.get(key), expected)
        elif key in ("level", "level_not"):
            level = record["judgment"].get("level_adjusted", {}).get("used") or decision.get("explanation_level")
            if key == "level":
                want(key, level, expected)
            elif not level or level == expected:
                failed.append(f"설명 수준이 그대로다: {expected}")
        elif key == "outputs":
            want("outputs", len(outputs), expected)
        elif key == "complete":
            want("complete", execution.get("complete"), expected)
        elif key == "approvals":
            want("approvals", [a["human"] for a in execution.get("approvals", [])], expected)
        elif key == "calendar_exists":
            want("calendar_exists", ws.calendar_file.exists(), expected)
        elif key == "calendar_entries":
            text = ws.calendar_file.read_text(encoding="utf-8") if ws.calendar_file.exists() else ""
            want("calendar_entries", text.count("BEGIN:VEVENT"), expected)
        elif key == "output_mentions":
            text = "".join(ws.resolve(p).read_text(encoding="utf-8") for p in outputs)
            for word in expected:
                if word not in text:
                    failed.append(f"결과물에 {word!r}가 없다")
        elif key == "output_lacks":
            text = "".join(ws.resolve(p).read_text(encoding="utf-8") for p in outputs)
            for word in expected:
                if word in text:
                    failed.append(f"결과물에 {word!r}가 있다")
        elif key == "superseded":
            n = store.db.execute("SELECT COUNT(*) FROM outputs WHERE status = 'superseded'").fetchone()[0]
            want("superseded", n, expected)
        else:
            failed.append(f"모르는 기대 항목: {key}")
    return failed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1, help="같은 재생을 여러 번 돌려 이벤트별 일치 횟수를 낸다")
    parser.add_argument("example", nargs="?", default=str(ROOT / "examples" / "demo"))
    parser.add_argument("--expect", default=str(ROOT / "evals" / "demo.yaml"))
    parser.add_argument("--only", nargs="*", help="이 ID의 이벤트만 재생한다")
    parser.add_argument("--profile", help="예제 프로필에 덮어쓸 값이 든 YAML. 같은 이벤트를 다른 사용자로 재생한다")
    args = parser.parse_args()

    if args.runs < 1:
        parser.error("반복 횟수는 1 이상이어야 합니다")
    try:
        totals = [run_once(args) for _ in range(args.runs)]
    except (ValueError, FileNotFoundError, yaml.YAMLError) as error:
        parser.error(str(error))
    if args.runs > 1:
        print(f"\n반복 {args.runs}회 · 전부 일치한 재생 {sum(t['passed'] == t['events'] for t in totals)}회")
        print("| # | 이벤트 | 일치 | 평균 시간 |\n| --- | --- | --- | ---: |")
        for i, first in enumerate(totals[0]["results"]):
            rows = [t["results"][i] for t in totals]
            ok = sum(not r["failed"] for r in rows)
            print(f"| {i + 1} | {first['event']} | {ok}/{len(rows)} | {sum(r['seconds'] for r in rows) / len(rows):.0f}초 |")
        t_in, t_out = (sum(t["tokens"][k] for t in totals) // len(totals) for k in ("input", "output"))
        print(f"\n재생 한 번 평균: {sum(t['seconds'] for t in totals) / len(totals):.0f}초 · 토큰 입력 {t_in} / 출력 {t_out}")
        out = ROOT / "runs" / "replay" / f"{datetime.now():%Y%m%d-%H%M%S}-stability.json"
        out.write_text(json.dumps(totals, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"반복 결과: {out}", flush=True)
    sys.exit(0 if all(t["passed"] == t["events"] for t in totals) else 1)


def validated_events(example, expect, only):
    events = load_events(example / "events.yaml")
    expects = yaml.safe_load(Path(expect).read_text(encoding="utf-8"))
    if not events or not isinstance(expects, list) or len(expects) != len(events):
        raise ValueError("이벤트와 기대값이 비었거나 개수가 다릅니다")
    for i, ((event, _), row) in enumerate(zip(events, expects), 1):
        if not isinstance(row, dict) or row.get("event") != event.id or row.get("action") not in {"act", "hold", "wait"}:
            raise ValueError(f"{i}번의 기대값 ID, 순서 또는 행동이 잘못되었습니다")
    if only is not None:
        if not only or set(only) - {e.id for e, _ in events}:
            raise ValueError("--only에 유효한 이벤트 ID를 지정하세요")
        keep = [i for i, (e, _) in enumerate(events) if e.id in only]
        return [events[i] for i in keep], [expects[i] for i in keep]
    return events, expects


def run_once(args) -> dict:
    example = Path(args.example)
    events, expects = validated_events(example, args.expect, args.only)
    settings = load_settings()
    out = ROOT / "runs" / "replay" / f"{datetime.now():%Y%m%d-%H%M%S}-{settings.preset}"
    shutil.copytree(example, out / "workspace", ignore=shutil.ignore_patterns("events.yaml", "history.yaml", "README.md", "revisions", "profiles"))
    ws = Workspace(out / "workspace")
    if args.profile:
        overlay = yaml.safe_load(Path(args.profile).read_text(encoding="utf-8")) or {}
        knowledge.save_profile(ws, {**knowledge.load_profile(ws), **overlay})
    store = Store(ws.state_db)
    store.set_meta("profile", knowledge.load_profile(ws))
    for past, _ in load_events(example / "history.yaml") if (example / "history.yaml").exists() else []:
        store.add_event(past, None, "acted", "재생 전에 처리된 기록")

    print(f"프리셋 {settings.preset} · 작업 공간 {ws.root}", flush=True)
    passed = 0
    summary = []
    for i, (event, replay) in enumerate(events):
        if replay.get("copy"):  # 이벤트 직전에 사용자가 파일을 바꿔 놓은 상황
            shutil.copyfile(example / replay["copy"]["from"], ws.root / replay["copy"]["to"])
        answer = replay.get("approval", "reject")  # 답이 적혀 있지 않으면 거절한다
        expected = dict(expects[i])
        if expected.get("level") == "previous":
            concept = knowledge.find_concept(ws, event.concept or "")
            expected["level"] = concept.meta.get("last_level") if concept else None
        record = process(event, ws, store, approver=lambda _e, reqs, a=answer: [a] * len(reqs))
        failed = check(expected, record, ws, store)
        passed += not failed
        tokens = record.get("tokens", {})
        t_in, t_out = (sum(u[k] for u in tokens.values()) for k in ("input", "output"))
        print(
            f"{i + 1}. {event.id} {event.type:15} → {record['action']:4} [{record['decided_by']}] "
            f"{record['seconds']:6.1f}s  모델 호출 {record['model_calls']:2}  토큰 {t_in}/{t_out}  "
            f"{'통과' if not failed else '실패'}",
            flush=True,
        )
        print(f"   이유: {record['reason']}", flush=True)
        for path in record.get("execution", {}).get("outputs", []):
            print(f"   결과물: {path}", flush=True)
        contract = record.get("execution", {}).get("contract", {})
        if contract.get("rewrites") or contract.get("missing"):
            print(f"   계약: 다시 쓰기 {contract.get('rewrites', 0)}회, 빠진 것 {json.dumps(contract.get('missing'), ensure_ascii=False)}", flush=True)
        for a in record.get("execution", {}).get("approvals", []):
            print(f"   승인 요청: {a['tool']} {json.dumps(a['args'], ensure_ascii=False)} → {a['human']}", flush=True)
        for f in failed:
            print(f"   ✗ {f}", flush=True)
        decision = (record.get("judgment", {}).get("attempts") or [{}])[-1].get("decision") or {}
        adjusted = record.get("judgment", {}).get("level_adjusted", {})
        summary.append({"event": event.id, "action": record["action"], "decided_by": record["decided_by"],
                        "level": adjusted.get("used") or decision.get("explanation_level"),
                        "outputs": record.get("execution", {}).get("outputs", []),
                        "rewrites": record.get("execution", {}).get("contract", {}).get("rewrites", 0),
                        "seconds": record["seconds"], "model_calls": record["model_calls"],
                        "tokens": {"input": t_in, "output": t_out}, "failed": failed})

    total = {
        "preset": settings.preset,
        "run": out.name,
        "profile": args.profile,
        "events": len(events),
        "passed": passed,
        "seconds": round(sum(s["seconds"] for s in summary), 1),
        "tokens": {k: sum(s["tokens"][k] for s in summary) for k in ("input", "output")},
        "results": summary,
    }
    (out / "summary.json").write_text(json.dumps(total, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n기대와 일치 {passed}/{len(events)} · {total['seconds']}초 · 토큰 입력 {total['tokens']['input']} / 출력 {total['tokens']['output']}")
    (out / "report.md").write_text(report.render(report.load(ws.runlog_file), title=f"실행 기록 · {example.name} · {settings.preset}"), encoding="utf-8")
    print(f"실행 기록: {ws.runlog_file}")
    print(f"보고서: {out / 'report.md'}", flush=True)
    return total


if __name__ == "__main__":
    main()
