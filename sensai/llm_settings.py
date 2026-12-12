"""화면의 설정 창에서 바꾸는 것: 프리셋, 클라우드 허용, 웹 검색 허용, API 키(모델, 검색).

키 값은 `.env`와 이 프로세스의 환경 변수에만 둔다. 화면에는 "있다/없다"만 돌려주고,
값을 응답·실행 기록·오류 문구에 싣지 않는다.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from sensai import models

# 제공자 → 키를 담는 환경 변수. 여기에 없는 이름은 화면에서 바꿀 수 없다.
KEY_ENV = {"anthropic": "ANTHROPIC_API_KEY", "google_genai": "GOOGLE_API_KEY", "openai": "OPENAI_API_KEY"}
SEARCH_KEY, ALLOW_WEB = "TAVILY_API_KEY", "SENSAI_ALLOW_WEB"  # 웹 검색(F-31)
ALL_KEYS = [*KEY_ENV.values(), SEARCH_KEY]
_KEY_VALUE = re.compile(r"^[\x21-\x7e]{8,400}$")  # 공백·줄바꿈 없는 한 줄


def env_file() -> Path:
    return Path(os.environ.get("SENSAI_ENV_FILE") or models.ROOT / ".env")


def _write_env(changes: dict[str, str]) -> None:
    """`.env`의 해당 줄만 바꾼다. 다른 줄과 주석은 그대로 둔다. 빈 값은 '설정하지 않음'이다."""
    path = env_file()
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    left = dict(changes)
    for i, line in enumerate(lines):
        name = line.split("=", 1)[0].strip()
        if "=" in line and name in left:
            lines[i] = f"{name}={left.pop(name)}"
    lines += [f"{name}={value}" for name, value in left.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)


def scrub(text: str) -> str:
    """문구에 키 값이 섞여 있으면 가린다."""
    for name in ALL_KEYS:
        value = os.environ.get(name)
        if value:
            text = text.replace(value, "(가림)")
    return text


def status() -> dict[str, Any]:
    raw = yaml.safe_load(models.CONFIG_PATH.read_text(encoding="utf-8"))
    settings = models.load_settings()
    presets = {}
    for name, roles in raw["presets"].items():
        ids = list(dict.fromkeys(i for v in roles.values() for i in ([v] if isinstance(v, str) else v)))
        cloud = [i for i in ids if not (raw.get("models") or {}).get(i, {}).get("local", False)]
        presets[name] = {
            "models": ids,
            "needs_cloud": bool(cloud) and len(cloud) == len(ids),
            "keys": sorted({KEY_ENV[p] for p in (i.split(":", 1)[0] for i in cloud) if p in KEY_ENV}),
        }
    return {
        "preset": settings.preset,
        "allow_cloud": settings.allow_cloud,
        "presets": presets,
        "allow_web": _truthy(os.environ.get(ALLOW_WEB)),
        "search_keys": [SEARCH_KEY],
        "keys": {name: bool(os.environ.get(name)) for name in ALL_KEYS},  # 값은 싣지 않는다
    }


def apply(preset: str | None = None, allow_cloud: bool | None = None,
          keys: dict[str, str] | None = None, clear: list[str] | None = None,
          allow_web: bool | None = None) -> str | None:
    """설정을 바꾼다. 문제가 있으면 이유를 돌려주고 아무것도 바꾸지 않는다."""
    current = status()
    changes: dict[str, str] = {}
    if preset is not None:
        if preset not in current["presets"]:
            return f"없는 프리셋이다: {preset}"
        changes["SENSAI_PRESET"] = preset
    if allow_cloud is not None:
        changes["SENSAI_ALLOW_CLOUD"] = "true" if allow_cloud else "false"
    for name, value in (keys or {}).items():
        if name not in ALL_KEYS:
            return f"바꿀 수 없는 이름이다: {name}"
        if not value:
            continue  # 빈 칸은 '그대로 둔다'
        if not _KEY_VALUE.match(value):
            return f"{name}의 값이 키의 모양이 아니다(공백 없는 한 줄)."
        changes[name] = value
    for name in clear or []:
        if name not in ALL_KEYS:
            return f"바꿀 수 없는 이름이다: {name}"
        changes[name] = ""
    target = changes.get("SENSAI_PRESET", current["preset"])
    cloud = _truthy(changes.get("SENSAI_ALLOW_CLOUD")) if "SENSAI_ALLOW_CLOUD" in changes else current["allow_cloud"]
    need = current["presets"][target]
    if need["needs_cloud"] and not cloud:
        return f"프리셋 '{target}'은 클라우드 모델만 쓴다. 클라우드 허용을 함께 켜야 한다."
    if cloud:
        missing = [k for k in need["keys"] if not (changes[k] if k in changes else os.environ.get(k, ""))]
        if missing and need["needs_cloud"]:
            return f"프리셋 '{target}'에 필요한 키가 없다: {', '.join(missing)}"
    if allow_web is not None:
        changes[ALLOW_WEB] = "true" if allow_web else "false"
        has_key = changes[SEARCH_KEY] if SEARCH_KEY in changes else os.environ.get(SEARCH_KEY, "")
        if allow_web and not has_key:
            return f"웹 검색을 켜려면 {SEARCH_KEY}가 있어야 한다."
    _write_env(changes)
    for name, value in changes.items():
        if value:
            os.environ[name] = value
        else:
            os.environ.pop(name, None)
    return None


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def test(role: str = "tutor") -> dict[str, Any]:
    """지금 설정으로 모델을 한 번 불러 본다. 아주 짧은 호출이다."""
    try:
        model, spec = models.get_model(role)
        reply = model.invoke("'확인'이라고만 답하라.")
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        return {"ok": True, "model": spec.id, "local": spec.local, "reply": scrub(text)[:80]}
    except Exception as exc:  # 키 오류, 연결 실패, 차단 스위치
        return {"ok": False, "error": scrub(f"{type(exc).__name__}: {exc}")[:300]}
