"""사용자에 대한 기억(F-39): 첫 사용자가 세 질문에 답한 것을 `profile/memory.md`에 글자 그대로 적는다.

- 글은 코드가 적는다. 모델은 이 파일을 쓰지 않는다.
- 답에서 나온 값(호칭, 목표, 수준, 설명 방식)은 프로필 변경 이벤트가 되어 `profile.yaml`에 들어간다.
- 이 파일이 없으면 화면이 세 질문을 먼저 묻는다.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sensai.workspace import Workspace

LEVEL_LABELS = {"ELI5": "아주 쉽게", "입문": "기초", "전공자": "심화", "전문가": "응용"}
LEVELS = tuple(LEVEL_LABELS)
LIMITS = {"name": 20, "goal": 300, "style": 100}


def path(ws: Workspace) -> Path:
    return ws.root / "profile" / "memory.md"


def answers(name: str, goal: str, level: str, style: str) -> tuple[dict[str, str] | None, str | None]:
    """세 질문의 답을 프로필 값으로 바꾼다. (값, 오류)를 돌려준다."""
    name, goal, style = (" ".join(str(x).split()) for x in (name, goal, style))
    if not name or not goal:
        return None, "부를 이름과 배우려는 것을 적어 주세요."
    if level not in LEVELS:
        return None, "수준은 " + ", ".join(LEVELS) + " 가운데 하나다."
    for key, value in (("name", name), ("goal", goal), ("style", style)):
        if len(value) > LIMITS[key]:
            return None, f"답이 너무 길다({LIMITS[key]}자까지)."
    honorific = name if name.endswith("님") else f"{name} 님"
    return {"honorific": honorific, "goal": goal, "level": level, "explanation_style": style or "예시 위주"}, None


def write(ws: Workspace, values: dict[str, str]) -> None:
    lines = [
        "# 나에 대한 기억", "",
        "> 처음의 세 질문에 내가 답한 글이다. 코드가 글자 그대로 적었다. 화면 머리말의 이름표를 누르면 다시 정한다.",
        f"> 정한 날: {datetime.now().astimezone():%Y-%m-%d}", "",
        "## 뭐라고 부를까", values["honorific"], "",
        "## 무엇을 어디까지 배우려는가", values["goal"], "",
        "## 지금의 수준과 편한 설명", f"- 수준: {values['level']}", f"- 설명 방식: {values['explanation_style']}", "",
    ]
    path(ws).parent.mkdir(parents=True, exist_ok=True)
    path(ws).write_text("\n".join(lines), encoding="utf-8")
