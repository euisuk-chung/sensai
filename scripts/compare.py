"""두 재생을 나란히 놓는다: 같은 이벤트, 다른 프로필에서 무엇이 달라졌는가.

  uv run python scripts/compare.py runs/replay/<기준 실행> runs/replay/<대조 실행>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sensai import contracts, knowledge, report  # noqa: E402

ACTION = {"act": "개입", "hold": "보류", "wait": "승인 대기"}


def load(run: Path) -> dict:
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    records = report.load(run / "workspace" / "runlog.jsonl")
    overlay = yaml.safe_load(Path(summary["profile"]).read_text(encoding="utf-8")) if summary.get("profile") else {}
    return {"run": run, "summary": summary, "records": records, "overlay": overlay or {}}


def cell(side: dict, i: int) -> dict:
    result, record = side["summary"]["results"][i], side["records"][i]
    chars, minutes = 0, None
    for path in result.get("outputs", []):
        real = side["run"] / "workspace" / path.lstrip("/")
        _, body = knowledge.read_note(real)
        body = contracts.strip_record(body)
        chars += len(body)
        if "/_plans/" in path:
            minutes = contracts.plan_minutes(body)
    return {
        "action": ACTION[result["action"]] + ("" if result["decided_by"] == "model" else "(코드)"),
        "level": result.get("level") if result["action"] == "act" else None,
        "chars": chars or None,
        "minutes": minutes,
        "message": record.get("execution", {}).get("message", ""),
    }


def render(a: dict, b: dict) -> str:
    keys = sorted(set(b["overlay"]) | set(a["overlay"]))
    lines = ["# 대조 재생: 같은 이벤트, 다른 프로필", "", "| 프로필 값 | 기준 | 대조 |", "| --- | --- | --- |"]
    example = yaml.safe_load((ROOT / "examples" / "demo" / "profile" / "profile.yaml").read_text(encoding="utf-8"))
    for k in keys:
        lines.append(f"| {k} | {a['overlay'].get(k, example.get(k))} | {b['overlay'].get(k, example.get(k))} |")
    names = [(side["overlay"].get("honorific") or example.get("honorific")) for side in (a, b)]
    lines += ["", "| # | 이벤트 | 결정 | 설명 수준 | 본문 글자 수 | 수업 배정(분) | 호칭 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    changed = 0
    for i, result in enumerate(a["summary"]["results"]):
        x, y = cell(a, i), cell(b, i)

        def pair(key: str) -> str:
            if x[key] is None and y[key] is None:
                return ""
            return str(x[key]) if x[key] == y[key] else f"**{x[key]} → {y[key]}**"

        called = ["O" if n and n in s["message"] else "" for n, s in zip(names, (x, y))]
        honor = f"{names[0]} {called[0]} / {names[1]} {called[1]}" if x["message"] or y["message"] else ""
        changed += x["action"] != y["action"] or x["level"] != y["level"]
        lines.append(f"| {i + 1} | {result['event']} | {pair('action')} | {pair('level')} | {pair('chars')} | {pair('minutes')} | {honor} |")
    lines += ["", f"결정이나 설명 수준이 달라진 이벤트: {changed}건. 굵은 글씨가 달라진 값이다.",
              "코드가 끝낸 판정(중복, 인사, 공백만 바뀐 저장)은 프로필과 무관하게 같아야 한다.",
              "본문 글자 수는 같은 프로필로 다시 돌려도 달라지므로 참고만 한다."]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("other")
    parser.add_argument("-o", "--out")
    args = parser.parse_args()
    text = render(load(Path(args.base)), load(Path(args.other)))
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
