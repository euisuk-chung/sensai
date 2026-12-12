"""근거 자료의 색인과 발췌(F-38): 고른 자료가 많아도 전부 살펴보고, 질문과 가까운 대목만 모델에게 건넨다.

- 고르는 것은 코드다. 모델을 부르지 않는다. 자료를 대목으로 나누고, 질문·개념과 글자가 겹치는 정도로 순위를 매긴다.
- 고른 자료마다 대목이 적어도 하나는 들어간다. 나머지는 순위대로, 글자 수의 한도까지 채운다.
- 대목은 **글자 그대로** 옮긴다. 요약하지 않는다. 그래서 근거 인용의 검증(원문에 글자 그대로 있는가)이 그대로 통한다.
- 맨 위에 자료 목록(색인)을 둔다: 자료마다 길이, 고른 대목의 수, 첫 줄. 어느 자료에서 무엇을 가져왔는지 보인다.
- 고른 자료가 적고 짧으면 발췌를 만들지 않고 전처럼 통째로 읽힌다.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from sensai.workspace import Workspace

WHOLE_FILES = 2      # 이 수 이하이고 한도 안이면 통째로 읽힌다
BUDGET = 6000        # 발췌 모음에 담는 대목의 글자 수. 작은 모델의 입력에 맞춘다
PASSAGE = 600        # 대목 하나의 길이
FOLDER = "_basis"    # /knowledge/_basis/<개념>.md


@dataclass(frozen=True)
class Digest:
    path: str                    # 발췌 모음의 가상 경로
    sources: list[str]           # 살펴본 자료(전부)
    picked: dict[str, int]       # 자료 → 담은 대목의 수
    total: dict[str, int]        # 자료 → 대목의 수
    chars: int                   # 담은 글자 수


def passages(text: str) -> list[str]:
    """글을 대목으로 나눈다: 빈 줄이 경계이고, 제목 줄은 다음 문단에 붙이고, 긴 문단은 문장에서 자른다."""
    out: list[str] = []
    head = ""
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if re.fullmatch(r"#{1,6}\s+.*", block):  # 제목만 있는 문단
            head = block
            continue
        block, head = (f"{head}\n{block}" if head else block), ""
        while len(block) > PASSAGE:
            cut = max(block.rfind(mark, 0, PASSAGE) for mark in (". ", ".\n", "다.", "요.", "\n"))
            cut = cut + 2 if cut > PASSAGE // 3 else PASSAGE
            out.append(block[:cut].strip())
            block = block[cut:].strip()
        if block:
            out.append(block)
    if head:
        out.append(head)
    return out


def _grams(text: str) -> set[str]:
    """글자 두 개씩의 묶음. 띄어쓰기와 조사가 달라도 겹침을 잡는다(형태소 분석기를 쓰지 않는다)."""
    words = re.findall(r"[0-9A-Za-z가-힣]+", text.lower())
    return {w[i:i + 2] for w in words for i in range(max(len(w) - 1, 1))}


def rank(query: str, pool: list[tuple[str, str]]) -> list[float]:
    """대목마다의 점수: 질문의 글자 묶음 가운데 그 대목에 있는 것. 드문 묶음일수록 무겁다."""
    wanted, grams = _grams(query), [_grams(text) for _, text in pool]
    seen = {g: sum(g in each for each in grams) for g in wanted}
    weight = {g: math.log(1 + len(pool) / n) for g, n in seen.items() if n}
    return [sum(weight.get(g, 0.0) for g in wanted & each) for each in grams]


def digest(ws: Workspace, concept_id: str, title: str, sources: list[str], query: str) -> Digest | None:
    """고른 자료에서 질문과 가까운 대목을 모아 파일로 쓴다. 통째로 읽혀도 되면 None."""
    texts = {s: real.read_text(encoding="utf-8", errors="ignore") for s in sources if (real := ws.resolve(s)) and real.is_file()}
    if len(texts) <= WHOLE_FILES and sum(map(len, texts.values())) <= BUDGET:
        return None
    pool = [(s, p) for s, text in texts.items() for p in passages(text)]
    if not pool:
        return None
    scores = rank(query, pool)
    order = sorted(range(len(pool)), key=lambda i: -scores[i])
    chosen: list[int] = []
    for s in texts:  # 자료마다 가장 가까운 대목 하나는 넣는다
        best = next((i for i in order if pool[i][0] == s), None)
        if best is not None:
            chosen.append(best)
    used = sum(len(pool[i][1]) for i in chosen)
    for i in order:
        if i in chosen or scores[i] <= 0:
            continue
        if used + len(pool[i][1]) > BUDGET:
            continue
        chosen.append(i)
        used += len(pool[i][1])
    chosen.sort()  # 자료 안에서는 원문의 순서대로
    picked = {s: sum(pool[i][0] == s for i in chosen) for s in texts}
    total = {s: sum(src == s for src, _ in pool) for s in texts}

    lines = [
        f"# 근거 발췌: {title}", "",
        f"> 코드가 고른 대목이다. 고른 자료 {len(texts)}개({sum(map(len, texts.values())):,}자)에서 질문과 가까운 대목 {len(chosen)}개({used:,}자)를 "
        "글자 그대로 옮겼다. 요약이 아니다. 인용할 때는 이 파일의 문장을 그대로 옮긴다.", "",
        "## 자료 목록",
    ]
    for s, text in texts.items():
        first = next((line.strip().lstrip("#> ").strip() for line in text.splitlines() if line.strip()), "")
        lines.append(f"- {s} · {len(text):,}자 · 대목 {picked[s]}/{total[s]} · {first[:60]}")
    for s in texts:
        lines += ["", f"## {s}"]
        for i in chosen:
            if pool[i][0] == s:
                lines += ["", pool[i][1]]
    folder: Path = ws.knowledge / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{concept_id}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return Digest(f"/knowledge/{FOLDER}/{concept_id}.md", list(texts), picked, total, used)
