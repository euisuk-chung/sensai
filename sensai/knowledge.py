"""지식 체계: 도메인 › 주제 › 개념 › 리서치 항목.

    knowledge/<도메인>/<주제>/_topic.md
                            concepts/<개념>.md     개념 노트(머리말에 학습 상태)
                            research/<날짜>-<이벤트>.md   질의응답과 설명
                            practice/<개념>-<이벤트>.md   확인 문제
    knowledge/_plans/<날짜>-<이벤트>.md            오늘의 수업

파일은 마크다운이고 맨 위의 머리말(YAML)에 코드가 읽는 값이 있다. 사용자도 같은 파일을 고친다.
이해도처럼 기록으로 정해지는 값은 코드가 갱신하고, 본문은 에이전트가 쓴다.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from sensai.workspace import Workspace

LEVELS = ["ELI5", "입문", "전공자", "전문가"]  # 쉬운 것부터
MASTERED = "익힘"  # 이해도: 처음 | 익히는 중 | 익힘
VALID = "유효"  # 오개념 상태: 유효 | 정정됨


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            meta = yaml.safe_load(text[4:end]) or {}
            if isinstance(meta, dict):
                return meta, text[end + 4 :].lstrip("\n")
    return {}, text


def join_front_matter(meta: dict[str, Any], body: str) -> str:
    head = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{head}\n---\n\n{body.lstrip()}"


def read_note(path: Path) -> tuple[dict[str, Any], str]:
    return split_front_matter(path.read_text(encoding="utf-8"))


def stamp(path: Path, meta: dict[str, Any], drop: tuple[str, ...] = ()) -> None:
    """에이전트가 쓴 파일에 머리말을 붙인다. 이미 있으면 코드의 값으로 덮어쓴다. drop의 값은 지운다."""
    old, body = read_note(path)
    merged = {**old, **{k: v for k, v in meta.items() if v is not None}}
    for key in drop:
        merged.pop(key, None)
    path.write_text(join_front_matter(merged, body), encoding="utf-8")


@dataclass
class Concept:
    path: Path
    meta: dict[str, Any] = field(default_factory=dict)
    body: str = ""

    @property
    def id(self) -> str:
        return self.meta.get("id") or self.path.stem

    @property
    def topic_dir(self) -> Path:
        return self.path.parent.parent

    @property
    def mastered(self) -> bool:
        return self.meta.get("mastery") == MASTERED

    @property
    def valid_misconceptions(self) -> list[dict[str, Any]]:
        return [m for m in self.meta.get("misconceptions") or [] if m.get("status", VALID) == VALID]

    def save(self) -> None:
        self.path.write_text(join_front_matter(self.meta, self.body), encoding="utf-8")


def finalize(path: Path, meta: dict[str, Any], record: str = "", body_filter=None) -> str:
    """에이전트가 쓴 파일을 마무리한다: 머리말을 붙이고, 코드가 적는 기록 블록을 본문 맨 위에 둔다.

    여러 번 불러도 기록 블록은 하나만 남는다. 본문(기록 블록을 뺀 것)을 돌려준다.
    """
    from sensai.contracts import strip_record

    old, body = read_note(path)
    body = strip_record(body)
    if body_filter:
        body = body_filter(body).strip()
    merged = {**old, **{k: v for k, v in meta.items() if v is not None}}
    full = f"{record}\n\n{body}" if record else body
    path.write_text(join_front_matter(merged, full) + "\n", encoding="utf-8")
    return body


def topic_for(ws: Workspace, concept_id: str) -> tuple[Path | None, str]:
    """이 개념을 개념 목록에 올려 둔 주제와, 거기 적힌 개념의 이름. 없으면 (None, 식별자)."""
    for path in sorted(ws.knowledge.glob("*/*/_topic.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            words = line.lstrip("-* \t").split()
            if words and words[0] == concept_id:  # "- 식별자 (이름) …" 줄
                start, end = line.find("("), line.find(")")
                title = line[start + 1 : end].strip() if 0 <= start < end else concept_id
                return path, title
    return None, concept_id


def sources_for(ws: Workspace, concept_id: str, title: str, limit: int = 2) -> list[str]:
    """이 개념을 다루는 자료의 가상 경로. 파일 이름에 식별자가 있거나 본문에 이름이 있는 것."""
    found, seen = [], set()
    for path in sorted(ws.sources.glob("*")):
        if not path.is_file() or (digest := hashlib.sha256(path.read_bytes()).hexdigest()) in seen:
            continue
        seen.add(digest)
        if concept_id in path.stem or (title != concept_id and title in path.read_text(encoding="utf-8", errors="ignore")):
            found.append(ws.virtual(path))
    return found[:limit]


MAX_BASIS = 50  # 한 개념의 근거로 고를 수 있는 자료의 수. 많으면 코드가 대목을 골라 건넨다(sensai/index.py)


def sources_of(ws: Workspace, concept: "Concept", limit: int = MAX_BASIS) -> list[str]:
    """노트가 있는 개념의 설명이 읽을 자료: 개념 노트의 sources 가운데 실제로 있는 것. 화면도 같은 목록을 보여 준다."""
    return [s for s in concept.meta.get("sources") or [] if (r := ws.resolve(s)) and r.is_file()][:limit]


CANCELLED = "취소됨"


def find_concept(ws: Workspace, concept_id: str) -> Concept | None:
    """개념 노트. 사용자가 취소한 노트는 없는 것으로 본다."""
    for path in sorted(ws.knowledge.glob(f"*/*/concepts/{concept_id}.md")):
        meta, body = read_note(path)
        if meta.get("status") != CANCELLED:
            return Concept(path=path, meta=meta, body=body)
    return None


def all_concepts(ws: Workspace) -> list[Concept]:
    found = [Concept(p, *read_note(p)) for p in sorted(ws.knowledge.glob("*/*/concepts/*.md"))]
    return [c for c in found if c.meta.get("status") != CANCELLED]


def research_items(concept: Concept, limit: int = 2) -> list[Path]:
    """이 개념의 리서치 항목. 최근 것부터 limit개."""
    found = []
    for path in sorted((concept.topic_dir / "research").glob("*.md"), reverse=True):
        meta, _ = read_note(path)
        if meta.get("concept") == concept.id:
            found.append(path)
    return found[:limit]


def load_profile(ws: Workspace) -> dict[str, Any]:
    return yaml.safe_load(ws.profile_file.read_text(encoding="utf-8")) or {}


def save_profile(ws: Workspace, profile: dict[str, Any]) -> None:
    ws.profile_file.write_text(
        yaml.safe_dump(profile, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
