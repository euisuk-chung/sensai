"""역할 → 모델 라우팅.

코드는 모델 이름을 모른다. `get_model("tutor")`처럼 역할로 요청하면
`config/sensai.yaml`의 프리셋이 정한 모델 목록에서 순서대로 고른다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "sensai.yaml"

# 빈 값은 "설정하지 않음"으로 다룬다. 이미 있는 환경 변수는 덮어쓰지 않는다.
load_dotenv(ROOT / ".env", override=False)


class CloudNotAllowed(RuntimeError):
    """allow_cloud가 꺼져 있는데 로컬이 아닌 모델만 남았을 때."""


@dataclass(frozen=True)
class ModelSpec:
    id: str  # "제공자:모델"
    local: bool = False
    vision: bool = False
    input_budget: int = 8000
    params: dict[str, Any] = field(default_factory=dict)

    @property
    def provider(self) -> str:
        return self.id.split(":", 1)[0]

    @property
    def name(self) -> str:
        return self.id.split(":", 1)[1]


@dataclass(frozen=True)
class Settings:
    preset: str
    allow_cloud: bool
    roles: dict[str, list[str]]
    models: dict[str, ModelSpec]


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_settings(path: Path | None = None) -> Settings:
    raw = yaml.safe_load((path or CONFIG_PATH).read_text(encoding="utf-8"))
    preset = os.environ.get("SENSAI_PRESET") or raw["preset"]
    if preset not in raw["presets"]:
        raise KeyError(f"프리셋 '{preset}'이 설정에 없다: {sorted(raw['presets'])}")
    env_cloud = os.environ.get("SENSAI_ALLOW_CLOUD")
    allow_cloud = _truthy(env_cloud) if env_cloud else bool(raw.get("allow_cloud", False))
    roles = {
        role: [ids] if isinstance(ids, str) else list(ids)
        for role, ids in raw["presets"][preset].items()
    }
    models = {
        model_id: ModelSpec(
            id=model_id,
            local=bool(spec.get("local", False)),
            vision=bool(spec.get("vision", False)),
            input_budget=int(spec.get("input_budget", 8000)),
            params=dict(spec.get("params") or {}),
        )
        for model_id, spec in (raw.get("models") or {}).items()
    }
    return Settings(preset=preset, allow_cloud=allow_cloud, roles=roles, models=models)


def candidates(role: str, settings: Settings | None = None) -> list[ModelSpec]:
    """역할에 쓸 수 있는 모델을 우선순위대로 돌려준다. 클라우드 차단을 반영한다."""
    settings = settings or load_settings()
    if role not in settings.roles:
        raise KeyError(f"역할 '{role}'이 프리셋 '{settings.preset}'에 없다")
    specs = [settings.models.get(mid) or ModelSpec(id=mid) for mid in settings.roles[role]]
    usable = [s for s in specs if s.local or settings.allow_cloud]
    if not usable:
        raise CloudNotAllowed(
            f"역할 '{role}'의 모델이 모두 클라우드인데 allow_cloud가 꺼져 있다: "
            f"{[s.id for s in specs]}"
        )
    return usable


def build(spec: ModelSpec) -> BaseChatModel:
    return init_chat_model(spec.name, model_provider=spec.provider, **spec.params)


def get_model(role: str, index: int = 0, settings: Settings | None = None) -> tuple[BaseChatModel, ModelSpec]:
    """역할의 index번째 모델. index를 올리면 다음 모델로 넘어간다."""
    specs = candidates(role, settings)
    spec = specs[min(index, len(specs) - 1)]
    return build(spec), spec
