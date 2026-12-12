"""튜터의 성격(F-41): 선생님이 어떤 말투로 가르칠지를 `profile/soul.md`에 둔다.

- 성격은 **말투만** 바꾼다. 판단, 근거 검증, 설명 수준, 결과물의 구성은 그대로다.
- 고르는 것은 사용자다(설정). 미리 둔 성격 가운데 고르거나 직접 적는다. 모델은 이 파일을 쓰지 않는다.
- 기본 성격(친절한 선생님)은 지시서에 아무 줄도 더하지 않는다. 그래서 성격을 바꾸지 않은 실행은 전과 같다.
- 성격의 글에는 분야의 지식을 넣지 않는다. 말하는 방식만 적는다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sensai.workspace import Workspace

DEFAULT, CUSTOM = "친절한 선생님", "직접 정의"
PRESETS = {
    DEFAULT: "다정하고 차분하게 말한다. 잘한 점을 먼저 짚고, 틀려도 격려한다.",
    "스파르타": "짧고 단호하게 말한다. 칭찬은 아끼고 곧바로 다음에 할 일을 시킨다. 봐주지 않되 무시하지도 않는다.",
    "독설": "직설적이고 까칠하게 말한다. 틀린 곳을 돌려 말하지 않고 꼬집는다. 겨냥하는 것은 틀린 답이지 사람이 아니다.",
}
KEYS = ("persona", "persona_note")  # 프로필에 놓이는 값. 이 값만 바뀌면 코드가 끝내고 모델을 부르지 않는다
MAX_NOTE = 300


def path(ws: Workspace) -> Path:
    return ws.root / "profile" / "soul.md"


def choose(name: str, note: str) -> tuple[dict[str, str] | None, str | None]:
    """고른 성격을 프로필 값으로 바꾼다. (값, 오류)를 돌려준다."""
    name, note = name.strip(), " ".join(str(note).split())
    if name == CUSTOM:
        if not note:
            return None, "어떤 선생님이면 좋을지 적어 주세요."
        if len(note) > MAX_NOTE:
            return None, f"성격의 글이 너무 길다({MAX_NOTE}자까지)."
        return {"persona": CUSTOM, "persona_note": note}, None
    if name not in PRESETS:
        return None, "고를 수 있는 성격: " + ", ".join([*PRESETS, CUSTOM])
    return {"persona": name, "persona_note": ""}, None


def current(profile: dict[str, Any]) -> tuple[str, str]:
    """(성격의 이름, 그 성격의 글)."""
    name = str(profile.get("persona") or DEFAULT)
    if name == CUSTOM:
        return name, str(profile.get("persona_note") or "")
    return (name, PRESETS[name]) if name in PRESETS else (DEFAULT, PRESETS[DEFAULT])


def tone(profile: dict[str, Any]) -> str:
    """지시서에 더할 말투. 기본 성격이면 빈 글이다."""
    name, text = current(profile)
    return "" if name == DEFAULT else text


def write(ws: Workspace, values: dict[str, str]) -> None:
    name, text = current(values)
    lines = [
        "# 선생님의 성격", "",
        "> 설정에서 내가 고른 것이다. 코드가 적었다. 말투만 바꾸고 판단과 결과물의 구성은 바꾸지 않는다.", "",
        f"## {name}", text, "",
    ]
    path(ws).parent.mkdir(parents=True, exist_ok=True)
    path(ws).write_text("\n".join(lines), encoding="utf-8")
