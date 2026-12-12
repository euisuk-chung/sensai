"""이벤트와 결과물의 상태 저장소(SQLite).

중복·정정·거절처럼 정답이 있는 판정은 전부 이 저장소의 기록으로 한다.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from sensai.events.schema import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, type TEXT, at TEXT, concept TEXT, content_hash TEXT,
    status TEXT, reason TEXT, payload TEXT, corrected_by TEXT, deliveries INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sources (
    content_hash TEXT PRIMARY KEY, path TEXT, event_id TEXT
);
CREATE TABLE IF NOT EXISTS revisions (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT, content_hash TEXT, event_id TEXT, text TEXT
);
CREATE TABLE IF NOT EXISTS outputs (
    path TEXT PRIMARY KEY, event_id TEXT, kind TEXT, concept TEXT,
    status TEXT DEFAULT 'active', superseded_by TEXT
);
CREATE TABLE IF NOT EXISTS rejections (
    tool TEXT, key TEXT, event_id TEXT, PRIMARY KEY (tool, key)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # 이벤트
    def event(self, event_id: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()

    def event_by_hash(self, type_: str, content_hash: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM events WHERE type = ? AND content_hash = ?", (type_, content_hash)
        ).fetchone()

    def add_event(self, event: Event, content_hash: str | None, status: str, reason: str = "") -> None:
        self.db.execute(
            "INSERT INTO events (id, type, at, concept, content_hash, status, reason, payload) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (event.id, event.type, event.at, event.concept, content_hash, status, reason,
             event.model_dump_json()),
        )
        self.db.commit()

    def finish_event(self, event_id: str, status: str, reason: str) -> None:
        self.db.execute("UPDATE events SET status = ?, reason = ? WHERE id = ?", (status, reason, event_id))
        self.db.commit()

    def count_delivery(self, event_id: str) -> int:
        self.db.execute("UPDATE events SET deliveries = deliveries + 1 WHERE id = ?", (event_id,))
        self.db.commit()
        return self.event(event_id)["deliveries"]

    def mark_corrected(self, event_id: str, by: str) -> None:
        self.db.execute("UPDATE events SET corrected_by = ? WHERE id = ?", (by, event_id))
        self.db.commit()

    # 자료
    def source(self, content_hash: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM sources WHERE content_hash = ?", (content_hash,)).fetchone()

    def add_source(self, content_hash: str, path: str, event_id: str, text: str = "") -> None:
        """자료의 해시와, 다음에 바뀐 줄을 찾을 수 있게 그때의 원문을 남긴다."""
        self.db.execute("INSERT OR IGNORE INTO sources VALUES (?, ?, ?)", (content_hash, path, event_id))
        self.db.execute(
            "INSERT INTO revisions (path, content_hash, event_id, text) VALUES (?, ?, ?, ?)",
            (path, content_hash, event_id, text),
        )
        self.db.commit()

    def latest_revision(self, path: str) -> sqlite3.Row | None:
        """이 경로로 마지막에 받은 자료. 내용이 요약에 반영된 것만(공백만 바뀐 판은 건너뛴다)."""
        return self.db.execute(
            "SELECT * FROM revisions WHERE path = ? ORDER BY seq DESC LIMIT 1", (path,)
        ).fetchone()

    def outputs_of(self, event_id: str, kind: str) -> list[str]:
        rows = self.db.execute(
            "SELECT path FROM outputs WHERE status = 'active' AND event_id = ? AND kind = ?", (event_id, kind)
        ).fetchall()
        return [r["path"] for r in rows]

    # 결과물
    def add_output(self, path: str, event_id: str, kind: str, concept: str | None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO outputs (path, event_id, kind, concept) VALUES (?, ?, ?, ?)",
            (path, event_id, kind, concept),
        )
        self.db.commit()

    def active_outputs(self, kind: str, concept: str | None = None) -> list[sqlite3.Row]:
        sql, args = "SELECT * FROM outputs WHERE status = 'active' AND kind = ?", [kind]
        if concept is not None:
            sql += " AND concept = ?"
            args.append(concept)
        return self.db.execute(sql + " ORDER BY rowid", args).fetchall()

    def supersede(self, path: str, by: str) -> None:
        self.db.execute(
            "UPDATE outputs SET status = 'superseded', superseded_by = ? WHERE path = ?", (by, path)
        )
        self.db.commit()

    def outputs_of_event(self, event_id: str) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM outputs WHERE event_id = ? ORDER BY rowid", (event_id,)).fetchall()

    def output(self, path: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM outputs WHERE path = ?", (path,)).fetchone()

    def superseded_by(self, path: str) -> list[str]:
        rows = self.db.execute("SELECT path FROM outputs WHERE status = 'superseded' AND superseded_by = ?", (path,))
        return [r["path"] for r in rows.fetchall()]

    def set_output_status(self, path: str, status: str) -> None:
        self.db.execute(
            "UPDATE outputs SET status = ?, superseded_by = CASE WHEN ? = 'active' THEN NULL ELSE superseded_by END "
            "WHERE path = ?", (status, status, path),
        )
        self.db.commit()

    def outputs_on(self, concept: str, day: str) -> list[str]:
        """그날의 이벤트로 이 개념에 만든 결과물(취소된 것은 빼고)."""
        rows = self.db.execute(
            "SELECT o.path FROM outputs o JOIN events e ON e.id = o.event_id "
            "WHERE o.concept = ? AND o.status != 'cancelled' AND substr(e.at, 1, 10) = ?", (concept, day),
        )
        return [r["path"] for r in rows.fetchall()]

    # 거절된 제안
    def rejected(self, tool: str, key: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM rejections WHERE tool = ? AND key = ?", (tool, key)
        ).fetchone() is not None

    def add_rejection(self, tool: str, key: str, event_id: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO rejections VALUES (?, ?, ?)", (tool, key, event_id))
        self.db.commit()

    # 그 밖
    def get_meta(self, key: str) -> Any:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    def set_meta(self, key: str, value: Any) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(value, ensure_ascii=False, default=str))
        )
        self.db.commit()
