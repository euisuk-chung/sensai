"""이벤트: 학습 상태를 바꿀 수 있는 일 하나."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

EventType = Literal[
    "question", "quiz_result", "source_added", "correction", "profile_changed", "review_due", "practice_requested", "cancel",
    "basis_changed", "web_search",
]


class Event(BaseModel):
    id: str
    type: EventType
    at: str = Field(description="ISO 8601 시각")
    text: str = ""
    concept: str | None = Field(default=None, description="관련 개념 식별자")
    path: str | None = Field(default=None, description="source_added: 자료의 가상 경로")
    corrects: str | None = Field(default=None, description="correction: 바로잡을 이벤트 ID / cancel: 취소할 이벤트 ID")
    changes: dict[str, Any] = Field(
        default_factory=dict,
        description="profile_changed: 바뀐 프로필 값 / quiz_result·correction: 채점 결과 / basis_changed: sources(근거 자료의 경로 목록)",
    )

    @property
    def date(self) -> str:
        return self.at[:10]
