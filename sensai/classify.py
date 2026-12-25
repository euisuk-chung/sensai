"""대화의 한 마디를 이벤트로 바꾼다: 어느 개념의 질문인가, 수준을 바꿔 달라는 말인가.

이름이 그대로 들어 있으면 코드가 정한다. 아니면 모델이 고르고, 코드가 그 개념이 실제로 있는지 확인한다.
모델이 고른 것이 목록에 없거나 새 식별자의 형식이 틀리면 분류하지 않은 것으로 둔다(파이프라인이 보류한다).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from deepagents import create_deep_agent
from pydantic import BaseModel, Field

from sensai import knowledge, memory
from sensai.agents.butler import DATA_RULE, PERSONA, READ_ONLY
from sensai.models import get_model
from sensai.workspace import Workspace

EASIER = re.compile(r"(더\s*쉽게|쉽게\s*(다시|설명)|다섯\s*살|ELI5|어려워|어려웠어|이해가?\s*안)", re.IGNORECASE)
DEEPER = re.compile(r"(더\s*깊게|더\s*자세히|더\s*어렵게|전문가\s*수준)")
SLUG = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+){0,4}$")
SHIFT_MAX_CHARS = 30  # 이보다 길면 수준 변경이 아니라 새 질문으로 본다


class Classification(BaseModel):
    """질문이 속한 개념."""

    concept: str = Field(description="목록에 있는 개념의 식별자. 목록에 맞는 것이 없으면 'new'. 학습과 무관하면 'none'")
    new_id: str = Field(default="", description="concept가 new일 때: 새 개념의 영어 소문자 식별자. 예: prompt-injection")
    new_title: str = Field(default="", description="concept가 new일 때: 새 개념의 이름")


@dataclass
class Routed:
    concept: str | None
    changes: dict[str, Any] = field(default_factory=dict)
    by: str = "code"  # 누가 정했나
    note: str = ""
    title: str | None = None  # 새 개념의 이름


PROMPT = f"""{PERSONA}
사용자의 질문이 어느 개념에 속하는지만 정한다. 설명하지 않는다. 도구를 쓰지 않는다.
- 개념 목록에 맞는 것이 있으면 그 식별자를 그대로 답한다.
- 목록에 없지만 배우려는 내용이면 concept를 new로 하고 new_id(영어 소문자와 하이픈)와 new_title을 정한다.
- 인사, 잡담처럼 학습과 무관하면 none이다.

{DATA_RULE}"""


def named_level(text: str) -> str | None:
    """일반적인 내용어와 구별되도록 난이도를 직접 요청하는 표현에 한정한다."""
    matches = [key for key, label in memory.LEVEL_LABELS.items()
               if re.search(rf"(?:^|\s)(?:{label}|{key})(?:\s*(?:수준|난이도|단계)(?:으로|로|에서)?|부터|으로|로)(?:\s|[.?!]|$)", text, re.I)]
    return matches[0] if len(matches) == 1 else None


def level_shift(text: str) -> int:
    easier, deeper = bool(EASIER.search(text)), bool(DEEPER.search(text))
    return int(deeper) - int(easier)


def named_topic(ws: Workspace, name: str) -> Routed:
    """직접 고른 이름은 분류 모델 없이 연결한다. 파일 경로에는 원문을 사용하지 않는다."""
    def key(s):
        return " ".join(unicodedata.normalize("NFC", s).casefold().split())

    normalized = key(name)
    known = {c.id: str(c.meta.get("title", c.id)) for c in knowledge.all_concepts(ws)}
    for cid, title in {**known, **_listed(ws)}.items():
        if normalized in (key(title), cid):
            return Routed(cid, note="직접 선택한 개념")
    cid = "topic-" + hashlib.sha256(normalized.encode()).hexdigest()[:20]
    return Routed(cid, note="직접 입력한 새 주제", title=name)


def in_room(text: str, concept: str) -> Routed:
    """개념의 대화방에서 한 질문(F-43): 그 개념의 질문이다. 코드가 정하고 모델을 부르지 않는다."""
    if level := named_level(text):
        return Routed(concept, {"requested_level": level}, note="학생이 지정한 난이도")
    shift = level_shift(text)
    if shift:
        return Routed(concept, {"level_shift": shift}, note="학생이 요청한 설명 수준 변경")
    return Routed(concept, note="대화방의 개념")


def route(ws: Workspace, text: str, last_concept: str | None = None) -> Routed:
    concepts = knowledge.all_concepts(ws)
    known = {c.id: str(c.meta.get("title", c.id)) for c in concepts}
    listed = {**_listed(ws), **known}  # 주제의 개념 목록에만 있고 아직 노트가 없는 것도 고를 수 있다

    # 수준을 바꿔 달라는 짧은 말은 직전 개념에 대한 것이다
    if last_concept and len(text.strip()) <= SHIFT_MAX_CHARS:
        if level_shift(text) or named_level(text):
            return in_room(text, last_concept)

    hits = [cid for cid, title in listed.items() if cid in text or title in text]
    if len(hits) == 1:
        return Routed(hits[0], note="질문에 개념의 이름이 있다")

    try:
        picked = _ask_model(ws, text, listed)
    except Exception as exc:  # 분류에 실패하면 분류하지 않은 것으로 둔다
        return Routed(None, by="model", note=f"분류 실패: {type(exc).__name__}")
    if picked.concept in listed:
        return Routed(picked.concept, by="model", note="모델이 고르고 코드가 목록에서 확인했다")
    if picked.concept == "new" and SLUG.match(picked.new_id) and picked.new_id not in listed and picked.new_title.strip():
        return Routed(picked.new_id, by="model", note="목록에 없는 새 개념", title=picked.new_title.strip())
    return Routed(None, by="model", note=f"모델의 분류({picked.concept!r})를 확인하지 못했다")


def _listed(ws: Workspace) -> dict[str, str]:
    """주제 파일의 개념 목록: '- 식별자 (이름) …' 줄."""
    found: dict[str, str] = {}
    for path in sorted(ws.knowledge.glob("*/*/_topic.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*[-*]\s+([a-z][a-z0-9-]*)\s+\(([^)]+)\)", line)
            if m:
                found[m.group(1)] = m.group(2).strip()
    return found


def _ask_model(ws: Workspace, text: str, listed: dict[str, str]) -> Classification:
    model, _ = get_model("tutor")
    agent = create_deep_agent(
        model=model, system_prompt=PROMPT, permissions=READ_ONLY, backend=ws.backend(),
        response_format=Classification, name="sensai-butler-router",
    )
    listing = "\n".join(f"- {cid}: {title}" for cid, title in listed.items()) or "(아직 없음)"
    brief = f"개념 목록:\n{listing}\n\n사용자의 질문:\n{text}"
    result = agent.invoke({"messages": [{"role": "user", "content": brief}]}, config={"recursion_limit": 12})
    picked = result.get("structured_response")
    if picked is None:  # 글로만 답하면 형식을 강제해 한 번 더 받는다
        picked = model.with_structured_output(Classification).invoke(
            [{"role": "system", "content": PROMPT}, {"role": "user", "content": brief}]
        )
    return picked
