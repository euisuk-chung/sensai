"""설정: 키 값은 파일과 환경 변수에만 있고 어디에도 되돌아 나오지 않는다."""

import json
import os

import pytest

from sensai import llm_settings

FAKE = "test-key-0123456789abcdef"


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("# 주석\nGOOGLE_API_KEY=\nOTHER=keep\n", encoding="utf-8")
    monkeypatch.setenv("SENSAI_ENV_FILE", str(path))
    for name in (*llm_settings.KEY_ENV.values(), "SENSAI_PRESET", "SENSAI_ALLOW_CLOUD"):
        monkeypatch.delenv(name, raising=False)
    yield path
    for name in (*llm_settings.KEY_ENV.values(), "SENSAI_PRESET", "SENSAI_ALLOW_CLOUD"):
        os.environ.pop(name, None)


def test_status_never_carries_key_values(env):
    assert llm_settings.apply(keys={"ANTHROPIC_API_KEY": FAKE}) is None
    status = llm_settings.status()
    assert status["keys"]["ANTHROPIC_API_KEY"] is True and FAKE not in json.dumps(status)
    text = env.read_text(encoding="utf-8")
    assert f"ANTHROPIC_API_KEY={FAKE}" in text and "OTHER=keep" in text and "# 주석" in text
    assert oct(env.stat().st_mode)[-3:] == "600"
    assert llm_settings.scrub(f"오류: {FAKE}") == "오류: (가림)"


def test_cloud_preset_needs_the_switch_and_a_key(env):
    assert "클라우드 허용" in llm_settings.apply(preset="api")
    assert "필요한 키가 없다" in llm_settings.apply(preset="api", allow_cloud=True)
    assert llm_settings.status()["preset"] == "local"  # 거절되면 아무것도 바뀌지 않는다
    assert llm_settings.apply(preset="api", allow_cloud=True, keys={"ANTHROPIC_API_KEY": FAKE}) is None
    status = llm_settings.status()
    assert (status["preset"], status["allow_cloud"]) == ("api", True)
    assert llm_settings.apply(preset="local", allow_cloud=False, clear=["ANTHROPIC_API_KEY"]) is None
    assert llm_settings.status()["keys"]["ANTHROPIC_API_KEY"] is False and "ANTHROPIC_API_KEY=\n" in env.read_text()


def test_bad_input_is_refused(env):
    assert llm_settings.apply(preset="nope")
    assert llm_settings.apply(keys={"PATH": "/tmp/xxxxxxxx"})
    assert llm_settings.apply(keys={"GOOGLE_API_KEY": "two lines\nINJECTED=1"})
    assert "INJECTED" not in env.read_text(encoding="utf-8")
    assert llm_settings.apply(keys={"GOOGLE_API_KEY": ""}) is None  # 빈 칸은 그대로 둔다


def test_web_search_needs_its_key_and_the_key_is_hidden_too(env, monkeypatch):
    for name in (llm_settings.SEARCH_KEY, llm_settings.ALLOW_WEB):
        monkeypatch.delenv(name, raising=False)
    assert "TAVILY_API_KEY" in llm_settings.apply(allow_web=True)                 # 키 없이 켤 수 없다
    assert llm_settings.status()["allow_web"] is False
    assert llm_settings.apply(allow_web=True, keys={"TAVILY_API_KEY": FAKE}) is None
    status = llm_settings.status()
    assert status["allow_web"] and status["keys"]["TAVILY_API_KEY"] is True and status["search_keys"] == ["TAVILY_API_KEY"]
    assert FAKE not in json.dumps(status) and FAKE not in llm_settings.scrub(f"오류: {FAKE}")
    assert llm_settings.apply(allow_web=False, clear=["TAVILY_API_KEY"]) is None and not llm_settings.status()["keys"]["TAVILY_API_KEY"]
    for name in (llm_settings.SEARCH_KEY, llm_settings.ALLOW_WEB):
        os.environ.pop(name, None)


def test_every_cloud_preset_names_a_key_the_screen_can_set(env):
    presets = llm_settings.status()["presets"]
    assert presets["api-openai"]["keys"] == ["OPENAI_API_KEY"] and presets["api-openai"]["needs_cloud"]
    assert all(p["keys"] for p in presets.values() if p["needs_cloud"])          # 키 칸이 없는 클라우드 프리셋은 없다
    assert "OPENAI_API_KEY" in llm_settings.apply(preset="api-openai", allow_cloud=True)   # 키 없이는 고를 수 없다
