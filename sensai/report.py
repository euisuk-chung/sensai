"""실행 기록(JSONL)을 사람이 읽는 마크다운으로 바꾼다.

이벤트마다 입력, 읽은 근거, 도구 호출, 행동 또는 보류 이유, 모델, 토큰을 보여 준다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ACTION = {"act": "개입", "hold": "보류", "wait": "승인 대기"}


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _tokens(record: dict[str, Any]) -> tuple[int, int]:
    tokens = record.get("tokens", {})
    return sum(u["input"] for u in tokens.values()), sum(u["output"] for u in tokens.values())


def _who(decided_by: str) -> str:
    return "모델" if decided_by == "model" else f"코드({decided_by.split(':', 1)[1]})"


def _calls(calls: list[dict[str, Any]]) -> str:
    parts = []
    for c in calls:
        arg = c["args"].get("file_path") or c["args"].get("subagent_type") or c["args"].get("title") or ""
        mark = "" if c["status"] == "success" else f" [{c['status']}]"
        parts.append(f"`{c['tool']}`({arg}){mark}" if arg else f"`{c['tool']}`{mark}")
    return " → ".join(parts) if parts else "없음"


def render(records: list[dict[str, Any]], title: str = "실행 기록") -> str:
    t_in = sum(_tokens(r)[0] for r in records)
    t_out = sum(_tokens(r)[1] for r in records)
    lines = [
        f"# {title}",
        "",
        f"이벤트 {len(records)}건 · 개입 {sum(r['action'] == 'act' for r in records)}건 · "
        f"보류 {sum(r['action'] == 'hold' for r in records)}건 · "
        f"모델을 부르지 않은 것 {sum(r['model_calls'] == 0 for r in records)}건 · "
        f"토큰 입력 {t_in:,} / 출력 {t_out:,}",
        "",
        "| # | 이벤트 | 종류 | 결정 | 누가 | 모델 호출 | 시간 |",
        "| --- | --- | --- | --- | --- | ---: | ---: |",
    ]
    for i, r in enumerate(records, 1):
        e = r["event"]
        lines.append(
            f"| {i} | {e['id']} | {e['type']} | {ACTION[r['action']]} | {_who(r['decided_by'])} | "
            f"{r['model_calls']} | {r['seconds']}초 |"
        )
    for i, r in enumerate(records, 1):
        e = r["event"]
        lines += ["", f"## {i}. {e['id']} · {e['type']} → {ACTION[r['action']]}", ""]
        said = e.get("text") or e.get("path") or (f"대상 {e['corrects']}" if e.get("corrects") else "") or json.dumps(e.get("changes", {}), ensure_ascii=False)
        lines.append(f"- **입력**: {said}" + (f" (개념 `{e['concept']}`)" if e.get("concept") else ""))
        lines.append(f"- **결정**: {ACTION[r['action']]} · {_who(r['decided_by'])}")
        lines.append(f"- **이유**: {r['reason']}")
        for fact in r.get("prefilter", {}).get("facts", []):
            lines.append(f"- **코드가 확인한 사실**: {fact}")
        for n, a in enumerate(r.get("judgment", {}).get("attempts", []), 1):
            lines.append(f"- **판단 {n}차** ({a.get('model')}): 읽은 파일 {', '.join(a.get('read', [])) or '없음'}")
            lines.append(f"  - 도구 호출: {_calls(a.get('tool_calls', []))}")
            if a.get("structured_by"):
                lines.append("  - 판단을 형식에 맞춰 내지 않아 같은 대화를 형식을 강제해 다시 받았다")
            for v in a.get("verified_evidence", []):
                lines.append(f"  - 확인된 근거: \"{v['quote']}\" — {v['path']}")
            if a.get("decision"):
                lines.append(f"  - 판단: {a['decision']['action']} · 설명 수준 {a['decision']['explanation_level']}")
            for p in a.get("problems", []):
                lines.append(f"  - 검증 실패: {p}")
            if a.get("error"):
                lines.append(f"  - 오류: {a['error']}")
        adjusted = r.get("judgment", {}).get("level_adjusted")
        if adjusted:
            lines.append(f"- **설명 수준 조정(코드)**: 모델은 {adjusted['model']}을 골랐지만 기록과 사용자의 요청으로 정해지는 수준이 {adjusted['used']}라서 {adjusted['used']}로 바꿨다")
        if recap := r.get("recall"):
            lines.append(f"- **기존 노트에서 답변** {recap['quote']} (근거 `{recap['path']}`)")
        x = r.get("execution")
        if review := (x or {}).get("practice_review"):
            status = "통과" if review["passed"] else "게시 보류"
            lines.append(f"- **문항 검수** {status} · 원문 빈칸으로 다시 낸 문항 {review['replaced'] or '없음'}")
            for item in review["items"]:
                if item.get("quote"):
                    lines.append(f"  - {item['number']}번 근거 `{item['path']}` · {item['quote']}")
        if x:
            lines.append(f"- **실행** ({', '.join(f'{k}: {v}' for k, v in x['models'].items())})")
            lines.append(f"  - 도구 호출: {_calls(x.get('tool_calls', []))}")
            for a in x.get("approvals", []):
                answer = "승인" if a["human"] == "approve" else "거절"
                lines.append(f"  - 승인 요청: `{a['tool']}` {json.dumps(a['args'], ensure_ascii=False)} → 사용자 **{answer}**")
            if x.get("recovered_error"):
                lines.append("  - 출제 중 오류가 있어 원문으로 연습 전체를 복원했습니다. 중단된 호출은 집계에서 누락될 수 있습니다.")
            if x.get("skipped"):
                lines.append(f"  - 올리지 않은 제안: {x['skipped']}")
            for path in x.get("outputs", []):
                lines.append(f"  - 결과물: {path}")
            for path in x.get("missing", []):
                lines.append(f"  - 만들지 못한 것: {path}")
            contract = x.get("contract", {})
            if contract:
                state = "통과" if contract["passed"] else "미완"
                lines.append(f"  - 결과물 계약: {state}" + (f" (다시 쓰기 {contract['rewrites']}회)" if contract.get("rewrites") else ""))
                for path, missing in contract.get("missing", {}).items():
                    lines.append(f"    - {path}: {'; '.join(missing)}")
            if x.get("error"):
                lines.append(f"  - 오류: {x['error']}")
            if x.get("message"):
                lines.append(f"  - 사용자에게: {' '.join(x['message'].split())[:300]}")
        t = _tokens(r)
        lines.append(f"- **모델 호출** {r['model_calls']}회 · **토큰** 입력 {t[0]:,} / 출력 {t[1]:,} · {r['seconds']}초")
    return "\n".join(lines) + "\n"
