"""모델 없이 도는 테스트. 예제 작업 공간을 임시 폴더에 복사해서 쓴다."""

import shutil
from pathlib import Path

import pytest

from sensai import knowledge
from sensai.events import Event, Store
from sensai.workspace import Workspace

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "demo"


@pytest.fixture
def ws(tmp_path) -> Workspace:
    shutil.copytree(EXAMPLE, tmp_path / "workspace")
    return Workspace(tmp_path / "workspace")


@pytest.fixture
def store(ws) -> Store:
    store = Store(ws.state_db)
    store.set_meta("profile", knowledge.load_profile(ws))
    store.add_event(
        Event(id="evt-h001", type="quiz_result", at="2026-12-05T21:10:00+09:00", concept="tool-calling",
              text="확인 질문에 '모델'이라고 답함", changes={"result": "오답"}),
        None, "acted",
    )
    return store


def event(id: str, type: str, **kw) -> Event:
    return Event(id=id, type=type, at=kw.pop("at", "2026-12-08T09:00:00+09:00"), **kw)


def filled(kind: str, ctx: dict) -> str:
    """틀의 자리를 채운 본문: 괄호를 벗기고 설명·정의·도식에 실제 내용을 넣는다."""
    from sensai import contracts

    body = contracts.template(kind, ctx).replace("(", "").replace(")", "")
    body = body.replace("## 설명\n", "## 설명\n" + "설명하는 문장이다. " * 5 + "\n")
    body = body.replace("## 정의\n", "## 정의\n" + "정의하는 문장이다. " * 3 + "\n")
    return body.replace("- 첫 단계 -> 다음 단계\n- 다음 단계 -> 그다음 단계", "- 요청 -> 실행\n- 실행 -> 결과")


def with_practice(tmp_path):
    """예제 작업 공간에 설명 노트와 확인 문제를 등록해 둔다."""
    from sensai.server import App

    shutil.copytree(EXAMPLE, tmp_path / "ws")
    app = App(tmp_path / "ws")
    concept = knowledge.find_concept(app.ws, "tool-calling")
    folder = concept.topic_dir
    (folder / "research").mkdir(exist_ok=True)
    (folder / "practice").mkdir(exist_ok=True)
    (folder / "research" / "r.md").write_text(
        "---\nlevel: 입문\n---\n<!-- sensai:record -->\n> **가르치는 방법**: worked-example\n<!-- /sensai:record -->\n"
        "## 설명\n요청과 실행은 나뉜다.\n## 도식\n- 요청 -> 실행\n- 실행 -> 결과\n"
        "## 한 장 요약\n- 핵심: 나뉜다\n- 예: 주문\n- 흔한 오해: 한 번에 한다\n## 스스로 확인\n누가 실행하는가?", encoding="utf-8")
    (folder / "practice" / "p.md").write_text(
        "## 문제 1\n누가 실행하는가?\n**정답**: 애플리케이션\n**해설**: 실행은 애플리케이션이 맡는다.\n"
        "## 문제 2\n무엇을 내놓는가?\n**정답**: 이름과 인자\n**해설**: 구조화된 요청이다.\n", encoding="utf-8")
    base = "/knowledge/" + str(folder.relative_to(app.ws.knowledge))
    store = app.store()
    store.add_output(f"{base}/research/r.md", "evt-x", "research", "tool-calling")
    store.add_output(f"{base}/practice/p.md", "evt-x", "practice", "tool-calling")
    register_fixture(app, f"{base}/practice/p.md")
    return app, f"{base}/practice/p.md"


def register_fixture(app, path):
    """고정 정답을 확인한 테스트 문항에만 검수 기록을 만든다."""
    from sensai import contracts, lesson_review
    rows = contracts.questions(knowledge.read_note(app.ws.resolve(path))[1])
    sources = lesson_review.passages(app.ws, knowledge.find_concept(app.ws, "tool-calling"))
    app.store().set_meta("review:v1:" + path, lesson_review.digest(rows, sources))
