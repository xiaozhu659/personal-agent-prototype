"""Reviewed model choices for the isolated v14 extraction experiment."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))

from model_profiles import MODEL_PROFILES, ModelProfile, resolve_model_profile


STRONG_MODEL_PROFILE = "deepseek-v4-pro"
COMPARISON_MODEL_PROFILES = ("deepseek-flash", STRONG_MODEL_PROFILE)


def resolve_v14_model(alias: str | None = None) -> ModelProfile:
    """Resolve only reviewed v14 extraction profiles."""
    profile = resolve_model_profile(alias)
    if profile.alias not in MODEL_PROFILES:
        raise ValueError(f"unreviewed v14 model profile: {profile.alias}")
    return profile


__all__ = [
    "COMPARISON_MODEL_PROFILES",
    "STRONG_MODEL_PROFILE",
    "resolve_v14_model",
]
