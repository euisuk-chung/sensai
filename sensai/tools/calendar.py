"""캘린더 반영. 바깥에 닿는 일이라 승인 중단을 거친다. 기본은 로컬 ICS 파일이다."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

HEADER = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//SensAI//KO\n"
FOOTER = "END:VCALENDAR\n"


def _entry(title: str, date: str) -> str:
    day = date.replace("-", "")
    return (
        f"BEGIN:VEVENT\nUID:sensai-{day}-{hashlib.sha1(title.encode()).hexdigest()[:8]}\n"
        f"DTSTART;VALUE=DATE:{day}\nSUMMARY:{title}\nEND:VEVENT\n"
    )


def remove_entry(calendar_file: Path, title: str, date: str) -> bool:
    """사용자가 취소한 일정을 캘린더에서 뺀다. 뺀 것이 있으면 True."""
    if not calendar_file.exists():
        return False
    body = calendar_file.read_text(encoding="utf-8")
    entry = _entry(title, date)
    if entry not in body:
        return False
    calendar_file.write_text(body.replace(entry, ""), encoding="utf-8")
    return True


def has_entry(calendar_file: Path, title: str, date: str) -> bool:
    """같은 날 같은 제목의 일정이 이미 있는가."""
    return calendar_file.exists() and _entry(title, date) in calendar_file.read_text(encoding="utf-8")


def has_entries(calendar_file: Path) -> bool:
    return calendar_file.exists() and "BEGIN:VEVENT" in calendar_file.read_text(encoding="utf-8")


def make_update_calendar(calendar_file: Path):
    def update_calendar(title: str, date: str) -> str:
        """복습 일정을 사용자의 캘린더에 넣는다. 외부에 영향을 주므로 사용자 승인이 필요하다.

        Args:
            title: 일정 제목
            date: 날짜. YYYY-MM-DD
        """
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            return f"날짜 형식이 틀렸다: {date}. YYYY-MM-DD로 다시 호출한다."
        body = calendar_file.read_text(encoding="utf-8") if calendar_file.exists() else HEADER + FOOTER
        calendar_file.write_text(body.replace(FOOTER, _entry(title, date) + FOOTER), encoding="utf-8")
        return f"캘린더에 {date} '{title}' 일정을 넣었다."

    return update_calendar
