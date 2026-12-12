"""가르치는 방법: 코드가 고른다. 스킬 파일은 Deep Agents가 읽을 수 있는 모양이어야 한다."""

import re

from conftest import event

from sensai import skills
from sensai.agents import playbooks
from sensai.agents.butler import write_scope
from sensai.events.ingest import ingest
from sensai.judgment import Decision, Evidence


def decision(level):
    return Decision(action="act", reason="이유", explanation_level=level, evidence=[Evidence(path="/a", quote="b")])


def test_every_skill_file_is_well_formed():
    names = skills.catalog()
    assert len(names) >= 8
    for name, description in names.items():
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and (skills.ROOT / name / "SKILL.md").is_file()
        assert 10 <= len(description) <= 200
        assert len((skills.ROOT / name / "SKILL.md").read_text(encoding="utf-8")) < 1500  # 작은 모델이 읽을 길이


def test_selection_is_decided_by_code():
    known = set(skills.catalog())
    assert skills.for_writer("reteach", "ELI5", True) == "explain-by-analogy"
    assert skills.for_writer("reteach", "입문", True) == "misconception-repair"
    assert skills.for_writer("reteach", "입문", False) == "worked-example"
    assert skills.for_writer("new_concept", "전공자", False) == "deepen-with-tradeoffs"
    assert skills.for_writer("summarize_source", "입문", False) == "summarize-for-goal"
    assert skills.for_writer("replan", "입문", False) == "time-boxed-plan"
    assert skills.for_writer("review", "입문", False) is None
    assert {skills.for_examiner(True), skills.for_examiner(False)} <= known
    assert {skills.for_writer(k, lv, t) for k in ("reteach", "new_concept", "summarize_source", "replan")
            for lv in skills.BY_LEVEL for t in (True, False)} <= known


def test_brief_names_one_skill_and_skills_are_read_only(ws, store):
    q = event("e1", "question", concept="tool-calling", text="다시 설명해 줘")
    book = playbooks.build(q, ingest(q, ws, store), ws, store)
    brief = book.execute_brief(q, decision("입문"), {"honorific": "하늘 님"})
    assert brief.count("/skills/") == 1 and "/skills/misconception-repair/SKILL.md" in brief
    assert "/skills/distractor-from-misconception/SKILL.md" in book.examiner_prompt
    assert "/skills/**" in write_scope(book)[1].paths
    assert ws.backend().read("/skills/worked-example/SKILL.md")
