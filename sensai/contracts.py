"""결과물 계약: 종류마다 있어야 하는 구성과, 코드가 써넣는 기록 블록.

제목·문항 수·시간·중복과 직접적인 서술 충돌을 검사한다. 근거 검수는 lesson_review에서 한다.
틀과 검사를 한곳에 두어 서로 어긋나지 않게 한다. 분야의 지식은 없다.
"""

from __future__ import annotations

import re
from typing import Any

RECORD_OPEN, RECORD_CLOSE = "<!-- sensai:record -->", "<!-- /sensai:record -->"
MIN_EXPLANATION_CHARS = 40
MIN_QUESTIONS = 3

_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*$", re.MULTILINE)
_LIST_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+\S", re.MULTILINE)
_PLAN_ITEM = re.compile(r"^\s*[-*]\s*\[\s*(\d+)\s*분\s*\]\s*(.+)$", re.MULTILINE)
_QUESTION_HEADING = re.compile(r"문제\s*\d+")


def template(kind: str, ctx: dict[str, Any]) -> str:
    """에이전트에게 주는 틀. 제목은 검사가 찾는 글자 그대로다."""
    if kind == "research":
        hint = "일상에서 흔히 보는 것 하나에 빗대어 설명한다" if ctx.get("level") == "ELI5" else f"{ctx.get('level', '')} 수준의 설명"
        lines = ["## 설명", f"({hint})"]
        if ctx.get("level") == "ELI5":
            lines += ["## 비유가 맞지 않는 지점", "(이 비유가 실제와 다른 점 한두 문장)"]
        lines += [
            "## 도식", "- (첫 단계) -> (다음 단계)", "- (다음 단계) -> (그다음 단계)",
            "## 한 장 요약", "- 핵심: (가장 중요한 한 문장)", "- 예: (예 하나)", "- 흔한 오해: (틀리기 쉬운 생각 하나)",
            "## 스스로 확인", "(설명을 이해했는지 스스로 답해 볼 질문 하나)",
        ]
        return "\n".join(lines)
    if kind == "practice":
        return "\n".join(
            f"## 문제 {i}\n(질문)\n**정답**: (정답)\n**해설**: (왜 그런지 한두 문장)" for i in range(1, MIN_QUESTIONS + 1)
        )
    if kind == "summary":
        return "\n".join([
            "## 핵심", "1. (핵심)", "2. (핵심)", "3. (핵심)",
            "## 내 목표와 이어지는 점", "(한두 문장)",
            "## 확인 질문", "- (질문)", "- (질문)",
        ])
    if kind == "plan":
        return "\n".join([
            "## 순서",
            "- [N분] 개념 식별자 — (무엇을 읽거나 풀지)",
            "- [N분] 개념 식별자 — (앞 항목과 다른 할 일)",
            "## 오늘 하지 않는 것",
            "(시간이 모자라 미룬 것. 없으면 '없음')",
        ])
    if kind == "concept":
        return "## 정의\n(이 개념이 무엇인지 한 문단)"
    raise ValueError(kind)


MIN_EDGES, MAX_NODE_CHARS = 2, 40
MIN_LABELLED_CHARS = 8  # 안내 문구 뒤에 이만큼은 있어야 실제 내용으로 본다
CARD_LABELS = ("핵심", "예", "흔한 오해")
_EDGE = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*(.+?)\s*(?:->|→|=>)\s*(.+?)\s*$", re.MULTILINE)


def _bare(text: str) -> str:
    """괄호나 굵은 글씨 표시를 벗긴 항목 이름."""
    return text.strip().strip("*`").strip().removeprefix("(").removesuffix(")").strip()


def diagram_edges(text: str) -> list[tuple[str, str]]:
    """도식의 화살표 목록. 'A -> B -> C'는 두 개로 나눈다. 화살표 없는 목록 줄은 앞 줄의 다음 단계다. 그림은 화면의 코드가 그린다."""
    edges, last, loose = [], None, False
    for line in text.splitlines():
        listed = bool(re.match(r"^\s*(?:[-*]|\d+[.)])\s", line))
        parts = [_bare(p) for p in re.split(r"->|→|=>", re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line))]
        parts = [_bare(re.sub(r"^(?:앞|뒤)\s*[:：]\s*", "", p)) for p in parts]  # 틀의 '앞', '뒤'를 이름표로 옮겨 적은 경우
        parts = [p for p in parts if p]
        alone = len(parts) == 1 and listed
        if listed and last and (alone or loose):
            parts = [last, *parts]  # 화살표를 빼먹거나 줄 끝에 붙인 목록 줄은 앞 줄에 이어지는 다음 단계로 본다
        if parts and (listed or len(parts) > 1):
            last, loose = parts[-1], alone and len(parts) == 1  # loose: 아직 어디에도 이어지지 않은 첫 줄
        edges += list(zip(parts, parts[1:]))
    return edges


def summary_card(text: str) -> dict[str, str]:
    """한 장 요약의 '이름: 내용' 줄."""
    card = {}
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).replace("**", "")
        for label in CARD_LABELS:
            if line.startswith(label) and ":" in line[: len(label) + 3]:
                card[label] = _bare(line.split(":", 1)[1])
    return card


def questions(body: str) -> list[dict[str, str]]:
    """확인 문제 파일의 문항: 질문, 정답, 해설."""
    found = []
    for title, text in sections(strip_record(body)):
        if not _QUESTION_HEADING.search(title):
            continue
        parts = re.split(r"\*{0,2}(정답|해설)\*{0,2}\s*[:：]", text)
        item = {"title": title, "question": parts[0].strip(), "answer": "", "explanation": ""}
        for label, value in zip(parts[1::2], parts[2::2]):
            item["answer" if label == "정답" else "explanation"] = value.strip()
        found.append(item)
    return found


_PLACEHOLDER = re.compile(r"\([^()\n]*\)")


def placeholders(kind: str, ctx: dict[str, Any]) -> list[str]:
    """틀에서 채워야 하는 자리. 결과물에 그대로 남아 있으면 안 된다."""
    found = _PLACEHOLDER.findall(template(kind, ctx))
    return list(dict.fromkeys(found + (["[N분]"] if kind == "plan" else [])))


def clean(kind: str, body: str, ctx: dict[str, Any]) -> str:
    """안내 문구만 있는 줄을 지우고, 줄 앞에 이름표처럼 남긴 안내 문구는 뗀다('(질문) 실제 질문…')."""
    marks = set(placeholders(kind, ctx))
    lines = []
    for line in body.splitlines():
        if line.strip() in marks:
            continue
        for mark in marks:
            rest = line.strip().removeprefix(mark).strip()
            if mark.startswith("(") and line.strip().startswith(mark) and len(rest) >= MIN_LABELLED_CHARS:
                line = rest
        lines.append(line)
    return "\n".join(lines)


def sections(body: str) -> list[tuple[str, str]]:
    """제목과 그 아래 내용의 목록."""
    found = list(_HEADING.finditer(body))
    return [
        (m.group(1).strip(), body[m.end() : (found[i + 1].start() if i + 1 < len(found) else len(body))].strip())
        for i, m in enumerate(found)
    ]


def _section(body: str, keyword: str) -> str | None:
    for title, text in sections(body):
        if keyword in title:
            return text
    return None


def explanation(body: str) -> str:
    """설명 노트의 '설명' 아래 글. 없으면 빈 문자열."""
    return _section(body, "설명") or ""


def _same_text(a: str, b: str) -> bool:
    """공백의 차이만 빼고 글자 그대로 같은가."""
    return bool(a.strip()) and "".join(a.split()) == "".join(b.split())


def check(kind: str, body: str, ctx: dict[str, Any]) -> list[str]:
    """빠진 것의 목록. 비어 있으면 통과."""
    body = clean(kind, body, ctx)
    left = [p for p in placeholders(kind, ctx) if p in body]
    missing: list[str] = [f"틀의 {', '.join(left)} 자리를 채우지 않고 그대로 두었다"] if left else []

    def need(keyword: str, min_chars: int = 1) -> str:
        text = _section(body, keyword)
        if text is None:
            missing.append(f"'## {keyword}' 제목이 없다")
        elif len(text) < min_chars:
            missing.append(f"'## {keyword}' 아래 내용이 비었거나 너무 짧다")
        return text or ""

    if kind == "research":
        text = need("설명", MIN_EXPLANATION_CHARS)
        if re.search(r"(?:보통|대개|일반적으로)\s+(?:늘|항상|언제나)(?!\w)", body):
            missing.append("조건이 있는 표현과 항상 성립한다는 표현이 겹친다. 자료의 조건을 유지해 설명과 확인 질문을 고친다")
        if any(_same_text(text, old) for old in ctx.get("previous") or []):
            missing.append("'## 설명'의 글이 지난 설명과 글자 그대로 같다. 같은 내용을 다른 문장과 다른 예로 새로 쓴다")
        if ctx.get("level") == "ELI5":
            need("비유가 맞지 않는 지점")
        need("스스로 확인")
        edges = diagram_edges(need("도식"))
        if len(edges) < MIN_EDGES:
            missing.append(f"도식의 화살표가 {len(edges)}개다. '- 앞 -> 뒤' 형식의 줄이 {MIN_EDGES}개 이상 있어야 한다. 풀이의 순서나 개념 사이의 관계를 한 줄에 하나씩 적는다")
        if len(set(edges)) < len(edges):
            missing.append("도식에 같은 줄이 두 번 있다. 줄마다 다른 단계를 적는다")
        if any(node in ("첫 단계", "다음 단계", "그다음 단계") for edge in edges for node in edge):
            missing.append("도식에 틀의 안내 문구가 그대로 남았다. 괄호 자리에 설명에 나온 짧은 말을 적는다")
        if any(len(node) > MAX_NODE_CHARS for edge in edges for node in edge):
            missing.append(f"도식의 항목이 너무 길다. 항목 하나는 {MAX_NODE_CHARS}자 안의 짧은 말이어야 한다")
        card = summary_card(need("한 장 요약"))
        for label in CARD_LABELS:
            if not card.get(label):
                missing.append(f"한 장 요약에 '- {label}: …' 줄이 없다")
    elif kind == "practice":
        items = questions(body)
        if len(items) < MIN_QUESTIONS:
            missing.append(f"문항이 {len(items)}개다. '## 문제 1'처럼 제목을 단 문항이 {MIN_QUESTIONS}개 이상 있어야 한다")
        from sensai.lesson_review import conflict
        for item in items:
            title = item["title"]
            if conflict(item["answer"], item["explanation"]):
                missing.append(f"'{title}'의 정답이 해설과 모순된다. 원문을 다시 읽고 바로잡는다")
            if not item["question"]:
                missing.append(f"'{title}'에 질문이 없다. 제목 아래에 묻는 문장을 먼저 적는다")
            if _same_text(item["question"], ctx.get("answered_question") or ""):
                missing.append(f"'{title}'이 방금 푼 문제와 같다. 같은 원리를 다른 상황에 적용하는 새 질문을 쓴다")
            for key, word in (("answer", "정답"), ("explanation", "해설")):
                if not item[key]:
                    missing.append(f"'{title}'의 {word} 내용이 없다. '**{word}**: ' 뒤에 내용을 쓴다")
    elif kind == "summary":
        points = len(_LIST_ITEM.findall(need("핵심")))
        if not 3 <= points <= 5:
            missing.append(f"핵심이 {points}개다. 목록으로 3~5개여야 한다")
        need("내 목표와 이어지는 점")
        checks = need("확인 질문")
        if checks and not _LIST_ITEM.search(checks) and "?" not in checks:
            missing.append("확인 질문이 없다")
    elif kind == "plan":
        items = _PLAN_ITEM.findall(body)
        minutes, agenda = ctx.get("minutes"), ctx.get("agenda") or []
        if not items:
            missing.append("'- [N분] 개념 — 할 일' 형식의 항목이 없다")
        total = sum(int(n) for n, _ in items)
        if any(int(n) < 1 for n, _ in items):
            missing.append("각 활동에 최소 1분을 배정한다")
        if minutes is not None and total > int(minutes):
            missing.append(f"배정한 시간의 합이 {total}분으로 가능한 시간 {minutes}분을 넘는다")
        tasks = [" ".join(rest.split()) for _, rest in items]
        if len(set(tasks)) < len(tasks):
            missing.append("같은 문장의 항목이 두 번 있다. 항목마다 할 일이 달라야 한다")
        names = [n for a in agenda for n in (a.get("id"), a.get("title")) if n]
        for n, rest in items:
            if names and not any(name in rest for name in names):
                missing.append(f"'[{n}분] {rest[:30]}' 항목이 다룰 개념 목록에 없는 것을 다룬다")
    elif kind == "concept":
        need("정의", 20)
    else:
        raise ValueError(kind)
    return missing


def plan_minutes(body: str) -> int:
    return sum(int(n) for n, _ in _PLAN_ITEM.findall(body))


def record_block(lines: list[str]) -> str:
    """코드가 결과물 맨 위에 써넣는 기록. 모델이 옮겨 적지 않는 사실만 담는다."""
    quoted = "\n".join(f"> {line}" for line in lines)
    return f"{RECORD_OPEN}\n{quoted}\n{RECORD_CLOSE}"


def strip_record(body: str) -> str:
    start, end = body.find(RECORD_OPEN), body.find(RECORD_CLOSE)
    if start != -1 and end != -1:
        body = body[:start] + body[end + len(RECORD_CLOSE) :]
    return body.strip()


def study_steps(body, agenda, available):
    """선택된 개념과 시간을 유지하며 같은 개념의 블록을 복습과 적용으로 나눈다."""
    totals = {}
    for minutes, row in _PLAN_ITEM.findall(body):
        topic = next((a for a in agenda if a["title"] in row or a["id"] in row), None)
        if not topic:
            return []
        cid = topic["id"]
        totals[cid] = totals.get(cid, 0) + int(minutes)
    steps = []
    for cid, n in totals.items():
        title = next(a["title"] for a in agenda if a["id"] == cid)
        scenes = available(cid)
        actions = []
        if "practice" in scenes and n == 1:
            actions.append((1, 3, "문제 하나에 답하고 해설과 차이 한 가지 찾기"))
        else:
            first = n // 2 if n > 1 else n
            if "diagram" in scenes:
                actions.append((first, 1, "도식에서 두 단계를 골라 앞뒤 관계를 한 문장으로 설명하기"))
            else:
                actions.append((first, 0, "개념 노트를 읽고 핵심을 내 말로 한 문장으로 요약하기"))
            if n > first:
                if "practice" in scenes:
                    actions.append((n-first, 3, "문제 하나를 풀고 해설을 보며 답의 근거 한 가지 짚기"))
                else:
                    actions.append((n-first, 0, "새로운 예를 하나 들고 원문에서 맞는 근거 한 줄 찾기"))
        for duration, scene, task in actions:
            steps.append(dict(concept=cid, title=title, minutes=duration, scene=scene, task=task))
    return steps
