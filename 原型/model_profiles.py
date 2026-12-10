"""Reviewed DeepSeek model profiles used by the local client boundary."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
import os
from types import MappingProxyType


MODEL_PROFILE_ENV = "DORM_AGENT_MODEL"
DEFAULT_MODEL_PROFILE_ALIAS = "deepseek-flash"


@dataclass(frozen=True)
class ModelProfile:
    alias: str
    display_name: str
    documented_version: str
    documentation_checked_at: str
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal
    published_peak_input_cny_per_million: Decimal
    published_peak_output_cny_per_million: Decimal
    context_tokens: int
    max_output_tokens: int
    concurrency_limit: int
    supports_vision: bool
    supports_thinking: bool


FLASH_PROFILE = ModelProfile(
    alias="deepseek-flash",
    display_name="DeepSeek V4.1 Flash",
    documented_version="DeepSeek-V4.1-Flash-1017",
    documentation_checked_at="2026-12-08",
    input_usd_per_million=Decimal("0.30"),
    output_usd_per_million=Decimal("1.20"),
    published_peak_input_cny_per_million=Decimal("2"),
    published_peak_output_cny_per_million=Decimal("8"),
    context_tokens=1_000_000,
    max_output_tokens=384_000,
    concurrency_limit=2_500,
    supports_vision=True,
    supports_thinking=True,
)

V4_PRO_PROFILE = ModelProfile(
    alias="deepseek-v4-pro",
    display_name="DeepSeek V4 Pro",
    documented_version="DeepSeek-V4-Pro-0813",
    documentation_checked_at="2026-12-08",
    input_usd_per_million=Decimal("1.32"),
    output_usd_per_million=Decimal("3.96"),
    published_peak_input_cny_per_million=Decimal("9"),
    published_peak_output_cny_per_million=Decimal("27"),
    context_tokens=1_000_000,
    max_output_tokens=384_000,
    concurrency_limit=500,
    supports_vision=False,
    supports_thinking=True,
)

MODEL_PROFILES: Mapping[str, ModelProfile] = MappingProxyType({
    profile.alias: profile
    for profile in (V4_PRO_PROFILE, FLASH_PROFILE)
})


def resolve_model_profile(
    alias: str | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> ModelProfile:
    """Resolve an explicit alias or the process-level override.

    Unknown values fail closed instead of silently falling back to a model
    whose price or capabilities were not reviewed.
    """
    if alias is None:
        env = os.environ if environment is None else environment
        alias = env.get(MODEL_PROFILE_ENV, DEFAULT_MODEL_PROFILE_ALIAS).strip()
    profile = MODEL_PROFILES.get(alias)
    if profile is None:
        allowed = ", ".join(sorted(MODEL_PROFILES))
        raise ValueError(f"unknown model profile {alias!r}; expected one of: {allowed}")
    return profile


__all__ = [
    "DEFAULT_MODEL_PROFILE_ALIAS",
    "FLASH_PROFILE",
    "MODEL_PROFILE_ENV",
    "MODEL_PROFILES",
    "ModelProfile",
    "V4_PRO_PROFILE",
    "resolve_model_profile",
]
