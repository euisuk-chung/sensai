"""명령줄. 모든 명령은 이벤트를 만들어 같은 파이프라인에 넣는다.

  uv run sensai init                      # 빈 작업 공간(data/)을 만든다
  uv run sensai ask "질문" --concept 식별자
  uv run sensai add 파일                   # 자료를 넣는다(같은 경로로 다시 넣으면 수정으로 본다)
  uv run sensai quiz 식별자 --wrong "기록"   # 확인 문제의 채점 결과
  uv run sensai correct 이벤트ID --result 정답 "사유"
  uv run sensai profile daily_minutes=10
  uv run sensai inbox                     # inbox/ 폴더에 넣어 둔 글을 자료로 받는다
  uv run sensai due                       # 복습일이 된 개념의 복습을 준비한다
  uv run sensai cancel 이벤트ID            # 만든 결과물을 취소한다
  uv run sensai pending | approve 이벤트ID | reject 이벤트ID
  uv run sensai serve                     # 화면(대화, 승인 카드, 실행 기록)
  uv run sensai today | status | log

작업 공간은 SENSAI_HOME(기본 data/)이다. 승인 요청은 터미널에서 묻는다(--yes / --no로 미리 답할 수 있다).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from sensai import contracts, knowledge, report
from sensai.events import Event, Store
from sensai.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
PROFILE_TEMPLATE = """\
# 사용자의 목표와 선호. 사용자만 고친다(에이전트는 읽기 전용).
honorific: ""          # 선생님(SensAI)이 나를 부르는 이름. 예: 하늘 님. 비워 두면 부르지 않는다
goal: (무엇을, 어느 정도까지 배우고 싶은지 한 문장)
level: 입문            # ELI5 | 입문 | 전공자 | 전문가
explanation_style: 예시 위주
daily_minutes: 30
"""


def home() -> Path:
    return Path(os.environ.get("SENSAI_HOME", ROOT / "data"))


def open_workspace() -> tuple[Workspace, Store]:
    ws = Workspace(home())
    if not ws.profile_file.exists():
        sys.exit(f"작업 공간이 없다: {ws.root}\n먼저 `uv run sensai init`을 실행한다.")
    store = Store(ws.state_db)
    if store.get_meta("profile") is None:
        store.set_meta("profile", knowledge.load_profile(ws))
    return ws, store


def new_event(type_: str, **fields: Any) -> Event:
    now = datetime.now().astimezone()
    return Event(id=f"evt-{now:%Y%m%d-%H%M%S}-{now.microsecond // 1000:03d}", type=type_, at=now.isoformat(timespec="seconds"), **fields)


def guess_concept(ws: Workspace, text: str) -> str | None:
    """질문에 개념의 식별자나 이름이 그대로 들어 있고 그런 개념이 하나뿐이면 그 개념이다."""
    hits = [c.id for c in knowledge.all_concepts(ws) if c.id in text or str(c.meta.get("title", c.id)) in text]
    return hits[0] if len(hits) == 1 else None


def make_approver(preset: str | None):
    """preset: approve | reject | later | None(터미널에서 묻는다)."""

    def approver(_event: Event, requests: list[dict[str, Any]]) -> list[str] | None:
        if preset == "later" or (preset is None and not sys.stdin.isatty()):
            return None  # 지금 답할 사람이 없다. 실행을 멈춰 두고 `sensai approve`로 잇는다
        answers = []
        for request in requests:
            print(f"\n[승인 요청] {request['name']} {json.dumps(request['args'], ensure_ascii=False)}")
            if preset:
                answer = preset
            else:
                answer = "approve" if input("승인할까요? [y/N] ").strip().lower() in ("y", "yes", "네", "예") else "reject"
            print("→ 승인" if answer == "approve" else "→ 거절(반영하지 않는다)")
            answers.append(answer)
        return answers

    return approver


def _preset(args) -> str | None:
    for name, value in (("yes", "approve"), ("no", "reject"), ("later", "later")):
        if getattr(args, name, False):
            return value
    return None


def run(event: Event, args) -> None:
    from sensai.pipeline import process  # 모델 관련 모듈은 필요할 때만 올린다

    ws, store = open_workspace()
    show(process(event, ws, store, make_approver(_preset(args))), ws)


def show(record: dict[str, Any], ws: Workspace) -> None:
    if recap := record.get("recall"):
        print(recap["quote"], "·", recap["path"])
    event_id = record["event"]["id"]
    who = "모델" if record["decided_by"] == "model" else f"코드({record['decided_by'].split(':', 1)[1]})"
    print(f"\n{event_id} · {report.ACTION[record['action']]} · {who} · {record['seconds']}초")
    print(f"이유: {record['reason']}")
    if record["action"] == "wait":
        print(f"승인: uv run sensai approve {event_id}   거절: uv run sensai reject {event_id}")
        return
    execution = record.get("execution", {})
    for path in execution.get("outputs", []):
        print(f"결과물: {ws.resolve(path)}")
    contract = execution.get("contract", {})
    for path, missing in contract.get("missing", {}).items():
        print(f"미완: {path} — {'; '.join(missing)}")
    if execution.get("message"):
        print(f"\n{execution['message']}")
    shown = next((p for p in execution.get("outputs", []) if "/research/" in p or "/_plans/" in p), None)
    if shown:
        _, body = knowledge.read_note(ws.resolve(shown))
        print(f"\n──── {shown}\n{contracts.strip_record(body)}")


def cmd_init(args) -> None:
    root = home()
    if (root / "profile" / "profile.yaml").exists():
        sys.exit(f"이미 작업 공간이 있다: {root}")
    if args.source:
        shutil.copytree(args.source, root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("events.yaml", "history.yaml", "README.md", "revisions", "profiles"))
    for name in ("profile", "knowledge", "sources"):
        (root / name).mkdir(parents=True, exist_ok=True)
    if not (root / "profile" / "profile.yaml").exists():
        (root / "profile" / "profile.yaml").write_text(PROFILE_TEMPLATE, encoding="utf-8")
    history = Path(args.source) / "history.yaml" if args.source else None
    if history and history.exists():  # 예제에 딸린 '이미 처리된 기록'. 있어야 그 기록을 정정할 수 있다
        store = Store(Workspace(root).state_db)
        for raw in yaml.safe_load(history.read_text(encoding="utf-8")) or []:
            raw["at"] = raw["at"] if isinstance(raw.get("at"), str) else raw["at"].isoformat()
            store.add_event(Event(**raw), None, "acted", "작업 공간을 만들기 전에 처리된 기록")
    print(f"작업 공간을 만들었다: {root}\n프로필을 고친다: {root / 'profile' / 'profile.yaml'}")


def cmd_ask(args) -> None:
    ws, _ = open_workspace()
    changes = {"requested_level": args.level} if args.level else {}
    concept = args.concept or guess_concept(ws, args.text)
    if args.topic:
        from sensai.classify import named_topic
        if not args.topic.strip():
            sys.exit("배우고 싶은 주제를 적어 주세요.")
        routed = named_topic(ws, args.topic.strip())
        concept = routed.concept
        if routed.title:
            changes["title"] = routed.title
    run(new_event("question", text=args.text, concept=concept, changes=changes), args)


def cmd_add(args) -> None:
    ws, _ = open_workspace()
    src = Path(args.file)
    if not src.is_file():
        sys.exit(f"파일이 없다: {src}")
    dest = ws.sources / src.name
    if src.resolve() != dest.resolve():
        shutil.copyfile(src, dest)
    run(new_event("source_added", path=f"/sources/{src.name}"), args)


INBOX_SUFFIXES = (".md", ".txt")


def take_inbox(ws) -> list[str]:
    """inbox/에 넣어 둔 글을 자료함으로 옮기고 그 이름을 돌려준다. 다른 형식은 그대로 둔다."""
    inbox = ws.root / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    ws.sources.mkdir(parents=True, exist_ok=True)
    taken = []
    for src in sorted(p for p in inbox.iterdir() if p.is_file() and p.suffix.lower() in INBOX_SUFFIXES):
        shutil.move(str(src), ws.sources / src.name)  # 같은 이름이면 고쳐진 자료로 본다
        taken.append(src.name)
    return taken


def cmd_inbox(args) -> None:
    ws, _ = open_workspace()
    names = take_inbox(ws)
    if not names:
        print(f"{ws.root / 'inbox'}에 새 글이 없다(.md, .txt).")
    for name in names:
        run(new_event("source_added", path=f"/sources/{name}"), args)


def cmd_quiz(args) -> None:
    run(new_event("quiz_result", concept=args.concept, text=args.text,
                  changes={"result": "오답" if args.wrong else "정답"}), args)


def cmd_correct(args) -> None:
    run(new_event("correction", corrects=args.event, text=args.text, changes={"result": args.result}), args)


def cmd_profile(args) -> None:
    changes = {}
    for pair in args.pairs:
        key, _, value = pair.partition("=")
        changes[key] = yaml.safe_load(value)
    run(new_event("profile_changed", changes=changes), args)


def cmd_cancel(args) -> None:
    target = {"path": args.target} if args.target.startswith("/") else {"corrects": args.target}
    run(new_event("cancel", **target), args)


def cmd_due(args) -> None:
    """복습일이 된 개념마다 복습 이벤트를 넣는다. 같은 날 다시 돌려도 같은 이벤트라 한 번만 처리된다."""
    ws, _ = open_workspace()
    day = args.date or datetime.now().date().isoformat()
    due = [c for c in knowledge.all_concepts(ws) if str(c.meta.get("next_review") or "9999") <= day]
    if not due:
        print(f"{day}까지 복습일이 된 개념이 없다.")
    for c in due:
        run(Event(id=f"review-{c.id}-{day}", type="review_due", at=f"{day}T09:00:00+09:00", concept=c.id), args)


def cmd_pending(_args) -> None:
    from sensai.pipeline import pending

    _, store = open_workspace()
    waiting = pending(store)
    if not waiting:
        print("승인을 기다리는 것이 없다.")
    for item in waiting:
        for request in item["requests"]:
            print(f"{item['event']['id']}: {request['name']} {json.dumps(request['args'], ensure_ascii=False)}")
            print(f"  이유: {item['decision']['reason']}")


def cmd_answer(args) -> None:
    from sensai.pipeline import pending, resume

    ws, store = open_workspace()
    item = next((p for p in pending(store) if p["event"]["id"] == args.event), None)
    if item is None:
        sys.exit(f"승인을 기다리는 실행이 없다: {args.event}")
    answers = [args.answer] * len(item["requests"])
    show(resume(args.event, answers, ws, store, make_approver("later")), ws)


def cmd_serve(args) -> None:
    from sensai.server import serve

    open_workspace()
    serve(home(), args.port)


def cmd_today(_args) -> None:
    ws, store = open_workspace()
    plans = store.active_outputs("plan")
    if not plans:
        print("오늘의 수업이 아직 없다. 프로필의 시간이나 목표가 바뀌면 만들어진다.")
        return
    meta, body = knowledge.read_note(ws.resolve(plans[-1]["path"]))
    print(f"오늘의 수업 ({meta.get('date')}, {plans[-1]['path']})\n\n{body}")


def cmd_status(_args) -> None:
    ws, store = open_workspace()
    print("| 개념 | 이해도 | 마지막 설명 수준 | 질문 | 유효한 오개념 | 다음 복습 |\n| --- | --- | --- | ---: | ---: | --- |")
    for c in knowledge.all_concepts(ws):
        m = c.meta
        print(f"| {c.id} ({m.get('title', '')}) | {m.get('mastery', '')} | {m.get('last_level', '')} | "
              f"{m.get('questions', 0)} | {len(c.valid_misconceptions)} | {m.get('next_review', '')} |")
    for kind, label in (("research", "설명 노트"), ("practice", "확인 문제"), ("summary", "자료 요약"), ("plan", "오늘의 수업")):
        print(f"{label}: {len(store.active_outputs(kind))}건")


def cmd_log(args) -> None:
    ws, _ = open_workspace()
    if not ws.runlog_file.exists():
        print("실행 기록이 아직 없다.")
        return
    print(report.render(report.load(ws.runlog_file)[-args.n:]))


def main() -> None:
    parser = argparse.ArgumentParser(prog="sensai", description="SensAI 명령줄")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, func, help_: str, approval: bool = False) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_)
        p.set_defaults(func=func)
        if approval:
            p.add_argument("--yes", action="store_true", help="승인 요청에 전부 승인한다")
            p.add_argument("--no", action="store_true", help="승인 요청에 전부 거절한다")
            p.add_argument("--later", action="store_true", help="승인 요청을 대기로 두고 끝낸다")
        return p

    p = add("init", cmd_init, "작업 공간을 만든다")
    p.add_argument("--from", dest="source", help="이 폴더(예: examples/demo)를 복사해서 시작한다")
    p = add("ask", cmd_ask, "질문한다", approval=True)
    p.add_argument("text")
    p.add_argument("--level", choices=knowledge.LEVELS, help="이번 수업의 난이도")
    topic = p.add_mutually_exclusive_group()
    topic.add_argument("--topic", help="배우고 싶은 주제 이름")
    topic.add_argument("--concept", help="개념 식별자. 생략하면 질문에 이름이 들어 있는 개념을 찾는다")
    p = add("add", cmd_add, "자료를 넣는다", approval=True)
    p.add_argument("file")
    p = add("quiz", cmd_quiz, "확인 문제의 채점 결과를 남긴다", approval=True)
    p.add_argument("concept")
    p.add_argument("text")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--wrong", action="store_true")
    group.add_argument("--right", action="store_true")
    p = add("correct", cmd_correct, "앞선 기록을 바로잡는다", approval=True)
    p.add_argument("event")
    p.add_argument("text")
    p.add_argument("--result", required=True)
    p = add("profile", cmd_profile, "프로필 값을 바꾼다(키=값)", approval=True)
    p.add_argument("pairs", nargs="+")
    p = add("cancel", cmd_cancel, "만든 결과물을 취소한다(이벤트 ID 또는 /knowledge/… 경로)")
    p.add_argument("target")
    p = add("due", cmd_due, "복습일이 된 개념의 복습을 준비한다", approval=True)
    p.add_argument("--date", help="기준 날짜(YYYY-MM-DD). 기본은 오늘")
    add("pending", cmd_pending, "승인을 기다리는 요청을 본다")
    for name, answer, text in (("approve", "approve", "대기 중인 요청을 승인하고 실행을 잇는다"),
                               ("reject", "reject", "대기 중인 요청을 거절하고 실행을 잇는다")):
        p = add(name, cmd_answer, text)
        p.add_argument("event")
        p.set_defaults(answer=answer)
    add("inbox", cmd_inbox, "inbox/에 넣어 둔 글을 자료로 받는다", approval=True)
    p = add("serve", cmd_serve, "화면을 띄운다(http://127.0.0.1:8765)")
    p.add_argument("--port", type=int, default=8765)
    add("today", cmd_today, "오늘의 수업을 본다")
    add("status", cmd_status, "개념별 학습 상태를 본다")
    p = add("log", cmd_log, "실행 기록을 본다")
    p.add_argument("-n", type=int, default=5)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
