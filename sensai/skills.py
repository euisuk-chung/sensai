"""가르치는 방법(스킬). 과목과 상관없는 절차만 담는다.

스킬은 `skills/<이름>/SKILL.md`에 있고 Deep Agents의 스킬로 등록된다. 어느 스킬을 쓸지는
모델이 고르지 않는다. 이벤트의 종류, 설명 수준, 기록된 오개념이 정하는 일이라 코드가 고른다.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent / "skills"
SOURCE = "/skills/"  # 에이전트가 보는 경로

# 설명 수준 → 설명을 쓰는 방법
BY_LEVEL = {"ELI5": "explain-by-analogy", "입문": "worked-example", "전공자": "deepen-with-tradeoffs", "전문가": "deepen-with-tradeoffs"}


def path(name: str) -> str:
    return f"{SOURCE}{name}/SKILL.md"


def catalog() -> dict[str, str]:
    """이름 → 한 줄 설명."""
    found = {}
    for file in sorted(ROOT.glob("*/SKILL.md")):
        meta = yaml.safe_load(file.read_text(encoding="utf-8").split("---")[1])
        found[meta["name"]] = meta["description"]
    return found


def for_writer(kind: str, level: str, has_targets: bool) -> str | None:
    """결과물을 쓰는 집사가 따를 방법."""
    if kind in ("summarize_source", "revise_summary"):
        return "summarize-for-goal"
    if kind == "replan":
        return "time-boxed-plan"
    if kind in ("reteach", "new_concept"):
        # 가장 쉬운 수준에서는 비유가 먼저다. 그 밖에는 바로잡을 오개념이 있으면 그것이 먼저다.
        if has_targets and level != "ELI5":
            return "misconception-repair"
        return BY_LEVEL.get(level)
    return None


def for_examiner(has_targets: bool) -> str:
    """문제를 내는 출제관이 따를 방법."""
    return "distractor-from-misconception" if has_targets else "retrieval-practice"
