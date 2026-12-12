"""명령줄: 모델 없이 끝나는 경로(코드가 판정하는 것과 조회 명령)."""

import sys

import pytest

from sensai import cli, knowledge
from sensai.events import Store
from sensai.workspace import Workspace


def sensai(monkeypatch, home, *argv):
    monkeypatch.setenv("SENSAI_HOME", str(home))
    monkeypatch.setattr(sys, "argv", ["sensai", *argv])
    cli.main()


def test_init_then_code_decided_commands(tmp_path, monkeypatch, capsys):
    home = tmp_path / "data"
    sensai(monkeypatch, home, "init", "--from", str(cli.ROOT / "examples" / "demo"))
    assert (home / "profile" / "profile.yaml").exists() and not (home / "events.yaml").exists()

    assert Store(Workspace(home).state_db).event("evt-h001")["status"] == "acted"  # 정정할 수 있게 지난 기록이 들어 있다
    sensai(monkeypatch, home, "ask", "고마워, 오늘도 잘 부탁해")
    assert "코드(chatter)" in capsys.readouterr().out

    sensai(monkeypatch, home, "profile", "daily_minutes=30")
    assert "코드(no_change)" in capsys.readouterr().out

    sensai(monkeypatch, home, "quiz", "tool-calling", "'애플리케이션'이라고 답함", "--right")
    assert "코드(not_wrong)" in capsys.readouterr().out

    sensai(monkeypatch, home, "status")
    assert "tool-calling" in capsys.readouterr().out
    sensai(monkeypatch, home, "log", "-n", "2")
    assert "보류 2건" in capsys.readouterr().out
    sensai(monkeypatch, home, "today")
    assert "아직 없다" in capsys.readouterr().out
    assert len(Store(Workspace(home).state_db).db.execute("SELECT * FROM events").fetchall()) == 4  # 예제의 지난 기록 1건 + 위의 3건


def test_empty_init_writes_a_profile_template_and_refuses_twice(tmp_path, monkeypatch):
    home = tmp_path / "data"
    sensai(monkeypatch, home, "init")
    assert knowledge.load_profile(Workspace(home))["level"] == "입문"
    with pytest.raises(SystemExit):
        sensai(monkeypatch, home, "init")


def test_concept_is_guessed_only_when_exactly_one_matches(ws):
    assert cli.guess_concept(ws, "도구 사용과 함수 호출이 뭐였지?") == "tool-calling"
    assert cli.guess_concept(ws, "tool-calling 과 react-loop 의 차이는?") is None
    assert cli.guess_concept(ws, "오늘 날씨 어때?") is None


def test_inbox_moves_notes_into_sources(tmp_path, monkeypatch, capsys):
    home = tmp_path / "data"
    sensai(monkeypatch, home, "init")
    sensai(monkeypatch, home, "inbox")
    assert "새 글이 없다" in capsys.readouterr().out
    (home / "inbox" / "note.md").write_text("직접 쓴 글", encoding="utf-8")
    (home / "inbox" / "photo.png").write_bytes(b"\x89PNG")
    ws = Workspace(home)
    assert cli.take_inbox(ws) == ["note.md"]
    assert (ws.sources / "note.md").read_text(encoding="utf-8") == "직접 쓴 글"
    assert (home / "inbox" / "photo.png").exists() and not (home / "inbox" / "note.md").exists()
