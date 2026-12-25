"""설정 도우미의 말(F-42): 화면 아래에 적은 말을 코드가 정해진 표현으로 알아듣는다.

- 모델을 부르지 않는다. 알아듣지 못하면 할 수 있는 말을 알려 준다.
- 알아들은 말은 지금 있는 이벤트가 된다(`profile_changed`, `cancel`). 여기서는 무엇을 바꿀지만 정한다.
- 키는 받지 않는다. 키로 보이는 글은 기록하기 전에 걸러 낸다.
- 클라우드 허용, 웹 검색 허용, 모델 프리셋, 키는 설정 창에서만 바꾼다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sensai import memory, soul

LABELS = {
    "honorific": "호칭", "goal": "목표", "level": "설명 수준", "explanation_style": "설명 방식",
    "daily_minutes": "하루 학습 시간(분)", "persona": "선생님의 성격", "persona_note": "성격의 글",
}
MEMORY_KEYS = ("honorific", "goal", "level", "explanation_style")
MINUTES = (5, 600)
EXAMPLES = ["스파르타로 바꿔 줘", "친절한 선생님으로", "하루 20분으로", "수준을 입문으로", "지금 설정 보여 줘", "방금 만든 것 취소해 줘"]
HELP = (
    "이렇게 말하면 알아들어요:\n"
    "- 선생님의 성격: \"스파르타로 바꿔 줘\", \"독설로\", \"친절한 선생님으로\", \"성격: (직접 적은 글)\"\n"
    "- 학습 시간: \"하루 20분으로\"\n"
    "- 기본 난이도: \"난이도를 기초로\" (" + ", ".join(memory.LEVEL_LABELS.values()) + ")\n"
    "- 호칭: \"○○라고 불러 줘\"\n"
    "- 목표와 설명 방식: \"목표: …\", \"설명 방식: …\"\n"
    "- \"지금 설정 보여 줘\", \"방금 만든 것 취소해 줘\"\n"
    "키, 클라우드 허용, 웹 검색 허용, 모델은 오른쪽 위의 설정 창에서 바꿔요."
)
# 키로 보이는 글: 알려진 머리말이 붙었거나, 글자와 숫자가 섞인 긴 한 덩어리
SECRET = re.compile(r"\b(?:sk|tvly|pk|rk|ghp|gho|xox[abp])[-_][\w-]{12,}|\bAIza[\w-]{20,}|\b(?=[\w-]*[A-Za-z])(?=[\w-]*\d)[\w-]{32,}\b")
PERSONA_WORDS = {"스파르타": "스파르타", "독설": "독설", "친절": soul.DEFAULT, "다정": soul.DEFAULT}


@dataclass(frozen=True)
class Command:
    kind: str                                   # profile | cancel | show | open | secret | unknown
    changes: dict[str, Any] = field(default_factory=dict)
    label: str = ""                             # 대화에 적을 한 줄
    say: str = ""                               # 코드가 바로 하는 답


def looks_secret(text: str) -> bool:
    return bool(SECRET.search(text))


def clean(changes: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """프로필에 넣을 값을 확인한다. 정해진 값만 받는다. (값, 오류)를 돌려준다."""
    out: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in LABELS:
            return None, f"바꿀 수 없는 값이다: {key}"
        if key == "daily_minutes":
            try:
                value = int(value)
            except (TypeError, ValueError):
                return None, "학습 시간은 분으로 적는다."
            if not MINUTES[0] <= value <= MINUTES[1]:
                return None, f"하루 학습 시간은 {MINUTES[0]}분에서 {MINUTES[1]}분 사이다."
        elif key == "level":
            if value not in memory.LEVELS:
                return None, "수준은 " + ", ".join(memory.LEVELS) + " 가운데 하나다."
        elif key == "persona":
            if value not in (*soul.PRESETS, soul.CUSTOM):
                return None, "고를 수 있는 성격: " + ", ".join([*soul.PRESETS, soul.CUSTOM])
        else:
            value = " ".join(str(value).split())
            limit = {"honorific": 24, "goal": 300, "explanation_style": 100, "persona_note": soul.MAX_NOTE}[key]
            if len(value) > limit:
                return None, f"{LABELS[key]}이(가) 너무 길다({limit}자까지)."
            if not value and key != "persona_note":
                return None, f"{LABELS[key]}이(가) 비었다."
        out[key] = value
    if out.get("persona") == soul.CUSTOM and not out.get("persona_note"):
        return None, "어떤 선생님이면 좋을지 적어 주세요."
    return (out, None) if out else (None, "바꿀 값이 없다.")


def parse(text: str) -> Command:
    """말 하나를 명령으로 바꾼다. 위에서부터 먼저 맞는 것을 쓴다."""
    text = " ".join(text.split())
    if looks_secret(text):
        return Command("secret", say="키로 보이는 글이라 기록하지 않았어요. 키는 여기에 적지 않고 오른쪽 위의 설정 창에만 넣어요.")
    if m := re.match(r"^(?:성격|말투)\s*[:：]\s*(.+)$", text):
        return Command("profile", {"persona": soul.CUSTOM, "persona_note": m.group(1)}, f"선생님의 성격: {soul.CUSTOM}")
    if m := re.match(r"^목표\s*[:：]\s*(.+)$", text):
        return Command("profile", {"goal": m.group(1)}, "목표 바꾸기")
    if m := re.match(r"^설명\s*방식\s*[:：]\s*(.+)$", text):
        return Command("profile", {"explanation_style": m.group(1)}, "설명 방식 바꾸기")
    if re.search(r"(키|클라우드|웹\s*검색|모델|프리셋|API)", text, re.I):
        return Command("open", say="그건 설정 창에서 바꿔요. 키와 바깥으로 나가는 설정은 말로 바꾸지 않아요.")
    if re.search(r"(방금|마지막|직전).*(취소|되돌)", text):
        return Command("cancel")
    if m := re.search(r"하루\s*(\d{1,4})\s*분", text):
        return Command("profile", {"daily_minutes": int(m.group(1))}, f"하루 {m.group(1)}분으로")
    if m := re.match(r"^(?:나를|저를|날)?\s*[\"'“‘]?(.{1,20}?)[\"'”’]?\s*(?:이)?라고\s*불러", text):
        name = m.group(1).strip()
        return Command("profile", {"honorific": name if name.endswith("님") else f"{name} 님"}, f"호칭: {name}")
    for word, name in PERSONA_WORDS.items():
        if word in text:
            return Command("profile", {"persona": name, "persona_note": ""}, f"선생님의 성격: {name}")
    if re.search(r"(수준|레벨|난이도|눈높이)", text):
        for level, label in memory.LEVEL_LABELS.items():
            if level.lower() in text.lower() or label in text:
                return Command("profile", {"level": level}, f"기본 난이도: {label}")
    if re.search(r"(설정|상태).*(보여|알려|뭐|어때|확인)|^(지금\s*)?설정$", text):
        return Command("show")
    return Command("unknown", say="무슨 설정을 바꾸려는지 알아듣지 못했어요.\n\n" + HELP)


def _was(before: dict[str, Any], key: str) -> Any:
    """전의 값. 성격을 고른 적이 없으면 기본 성격이다."""
    return before.get(key) or {"persona": soul.DEFAULT, "persona_note": ""}.get(key)


def changed(before: dict[str, Any], changes: dict[str, Any]) -> str:
    """무엇을 무엇에서 무엇으로 바꿨는지 한 줄. 달라지지 않은 값은 적지 않는다."""
    return ", ".join(f"{LABELS[k]} {_was(before, k) or '없음'} → {v or '없음'}" for k, v in changes.items() if (_was(before, k) or "") != (v or ""))


def undo_of(before: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """되돌리기에 쓸 값: 바뀐 것만, 전의 값으로. 성격은 이름과 글을 함께 돌린다."""
    back = {k: _was(before, k) for k, v in changes.items() if (_was(before, k) or "") != (v or "")}
    if back and ("persona" in changes or "persona_note" in changes):
        back["persona"], back["persona_note"] = _was(before, "persona"), _was(before, "persona_note")
    return {k: v for k, v in back.items() if v is not None}
