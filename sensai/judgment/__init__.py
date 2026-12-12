"""판단의 출력 형식과 근거 검증."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from sensai.workspace import Workspace

MIN_QUOTE_CHARS = 8


class Evidence(BaseModel):
    path: str = Field(description="근거로 읽은 파일의 경로")
    quote: str = Field(description="그 파일에서 한 글자도 바꾸지 않고 옮긴 한 문장")


class Decision(BaseModel):
    """이벤트에 대한 판단."""

    action: Literal["act", "hold"] = Field(description="개입하면 act, 그대로 두면 hold")
    reason: str = Field(description="판단 이유 한두 문장")
    explanation_level: Literal["ELI5", "입문", "전공자", "전문가"] = Field(
        description="이번에 쓸 설명 수준"
    )
    evidence: list[Evidence] = Field(description="판단의 근거. 하나 이상")


@dataclass
class Verification:
    ok: bool
    problems: list[str] = field(default_factory=list)
    verified: list[dict[str, str]] = field(default_factory=list)  # 원문에서 확인된 근거


def _squash(text: str) -> str:
    """비교용으로 고른다: 공백을 하나로, 마크다운의 강조·인용 표시는 뺀다."""
    text = re.sub(r"^\s*>\s?", "", text, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", re.sub(r"[*`]", "", text)).strip()


def _found(quote: str, text: str) -> bool:
    """인용이 원문에 있는가. 말줄임표로 이은 인용은 조각마다 원문에 있어야 한다."""
    parts = [p.strip() for p in re.split(r"\.{3,}|…", quote) if p.strip()]
    return bool(parts) and all(p in text for p in parts) and sum(map(len, parts)) >= MIN_QUOTE_CHARS


def _nearest(quote: str, text: str) -> str | None:
    """파일의 문장 가운데 인용과 가장 비슷한 것. 충분히 비슷한 것이 없으면 None."""
    sentences = [x.strip(" -*>#") for x in re.split(r"(?<=[.!?。])\s+|\n+", text)]
    sentences = [x for x in sentences if len(x) >= MIN_QUOTE_CHARS]
    found = difflib.get_close_matches(quote, sentences, n=1, cutoff=0.5)
    return found[0] if found else None


def verify(decision: Decision, ws: Workspace, read_paths: set[str], required: list[str]) -> Verification:
    """모델의 판단을 코드가 확인한다. 어느 모델이든 같은 검사를 거친다.

    - 읽으라고 한 파일을 실제로 읽었는가
    - 근거의 파일이 이번 판단에서 읽은 파일인가(판단 단계는 쓰기가 막혀 있어 전부 실행 전에 있던 파일이다)
    - 인용 문구가 그 파일에 글자 그대로 있는가
    """
    result = Verification(ok=True)
    read = {p.rstrip("/") for p in read_paths if p}
    missing = [p for p in required if p not in read]
    if missing:
        result.problems.append(f"읽지 않은 파일이 있다: {', '.join(missing)}")
    if not decision.evidence:
        result.problems.append("근거가 없다.")
    for ev in decision.evidence:
        path = "/" + ev.path.strip().lstrip("/")
        real = ws.resolve(path)
        quote = _squash(ev.quote).strip("\"'“”")
        if real is None or not real.is_file():
            result.problems.append(f"근거 파일이 없다: {ev.path}")
        elif path not in read:
            result.problems.append(f"읽지 않은 파일을 근거로 들었다: {path}")
        elif len(quote) < MIN_QUOTE_CHARS:
            result.problems.append(f"인용이 너무 짧다: {ev.quote!r}")
        elif not _found(quote, _squash(real.read_text(encoding="utf-8"))):
            # 문구는 실제로 읽은 다른 파일에 있고 파일 이름만 잘못 적은 경우: 코드가 찾은 파일로 고쳐 적는다.
            other = next((p for p in sorted(read) if p != path and (f := ws.resolve(p)) and f.is_file()
                          and _found(quote, _squash(f.read_text(encoding="utf-8")))), None)
            if other:
                result.verified.append({"path": other, "quote": quote, "cited_as": path})
                continue
            near = _nearest(quote, real.read_text(encoding="utf-8"))  # 다시 물을 때 보여 줄 실제 문장. 검증을 느슨하게 하지는 않는다
            result.problems.append(
                f"인용 문구가 {path} 에 그대로 있지 않다: {ev.quote!r}. 파일의 한 줄을 글자 그대로 옮긴다."
                + (f" 파일에 실제로 있는 문장은 이것이다: {near!r}. 낱말을 바꾸지 말고 이 문장을 그대로 인용한다." if near else "")
            )
        else:
            result.verified.append({"path": path, "quote": quote})
    result.ok = not result.problems
    return result
