"""실행 기록. 이벤트 하나에 JSONL 한 줄.

입력, 사전 필터 결과, 읽은 근거, 도구 호출, 판단과 검증, 승인, 결과물, 모델, 토큰을 남긴다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage


def tool_calls(messages: list) -> list[dict[str, Any]]:
    """메시지에서 도구 호출과 그 결과 상태를 뽑는다. 인자는 길면 줄인다."""
    status = {m.tool_call_id: getattr(m, "status", "success") for m in messages if isinstance(m, ToolMessage)}
    calls = []
    for m in messages:
        if not isinstance(m, AIMessage):
            continue
        for c in m.tool_calls or []:
            args = {k: (v if len(str(v)) <= 200 else str(v)[:200] + "…") for k, v in c["args"].items()}
            calls.append({"tool": c["name"], "args": args, "status": status.get(c["id"], "pending"),
                          **({"by": "code"} if m.response_metadata.get("sensai_planned") else {})})
    return calls


def ai_count(messages: list) -> int:
    """이 스레드에서 모델이 답한 횟수(서브에이전트 안의 호출은 빼고)."""
    return sum(isinstance(m, AIMessage) and not m.response_metadata.get("sensai_planned") for m in messages)


def read_paths(messages: list) -> set[str]:
    """성공한 read_file 호출의 경로."""
    ok = {m.tool_call_id for m in messages if isinstance(m, ToolMessage) and getattr(m, "status", "") != "error"}
    paths = set()
    for m in messages:
        if isinstance(m, AIMessage):
            for c in m.tool_calls or []:
                if c["name"] == "read_file" and c["id"] in ok and c["args"].get("file_path"):
                    paths.add(c["args"]["file_path"])
    return paths


def final_text(messages: list) -> str:
    for m in reversed(messages):
        if isinstance(m, AIMessage) and isinstance(m.content, str) and m.content.strip():
            return m.content.strip()
        if isinstance(m, AIMessage) and isinstance(m.content, list):
            text = "".join(b.get("text", "") for b in m.content if isinstance(b, dict))
            if text.strip():
                return text.strip()
    return ""


def usage_totals(usage: dict[str, dict]) -> dict[str, dict[str, int]]:
    """모델별 토큰 합계(서브에이전트 호출 포함)."""
    return {
        model: {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0)}
        for model, u in usage.items()
    }


def append(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
