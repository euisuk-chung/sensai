"""작업 공간: 한 사람의 데이터가 놓이는 폴더.

실사용은 `data/`, 재생은 예제를 복사한 폴더를 가리킨다. 에이전트는 가상 경로
(`/knowledge/…`, `/sources/…`, `/profile/…`)로만 파일을 본다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend

ROUTES = ("knowledge", "sources", "profile")
SKILLS_ROOT = Path(__file__).resolve().parent.parent / "skills"
SKILLS_ROUTE = "/skills/"


@dataclass(frozen=True)
class Workspace:
    root: Path

    @property
    def knowledge(self) -> Path:
        return self.root / "knowledge"

    @property
    def sources(self) -> Path:
        return self.root / "sources"

    @property
    def profile_file(self) -> Path:
        return self.root / "profile" / "profile.yaml"

    @property
    def calendar_file(self) -> Path:
        return self.root / "calendar.ics"

    @property
    def state_db(self) -> Path:
        return self.root / "state.db"

    @property
    def checkpoint_db(self) -> Path:
        """승인 대기로 멈춘 실행의 중간 상태."""
        return self.root / "checkpoints.db"

    @property
    def runlog_file(self) -> Path:
        return self.root / "runlog.jsonl"

    def backend(self) -> CompositeBackend:
        """경로별 파일 백엔드. 세 폴더 밖은 실행이 끝나면 사라지는 임시 공간이다."""
        return CompositeBackend(
            default=StateBackend(),
            routes={
                **{f"/{name}/": FilesystemBackend(root_dir=self.root / name, virtual_mode=True) for name in ROUTES},
                SKILLS_ROUTE: FilesystemBackend(root_dir=SKILLS_ROOT, virtual_mode=True),  # 가르치는 방법(읽기 전용)
            },
        )

    def resolve(self, virtual: str) -> Path | None:
        """가상 경로를 실제 경로로 바꾼다. 세 폴더 밖이면 None."""
        parts = [p for p in virtual.strip().split("/") if p]
        if not parts or parts[0] not in ROUTES or ".." in parts:
            return None
        return self.root.joinpath(*parts)

    def virtual(self, real: Path) -> str:
        return "/" + real.relative_to(self.root).as_posix()
