"""Offline tests for the reviewed DeepSeek model registry."""

from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from model_profiles import (
    DEFAULT_MODEL_PROFILE_ALIAS,
    MODEL_PROFILES,
    resolve_model_profile,
)


class ModelProfileTests(unittest.TestCase):
    def test_primary_is_flash_and_v4_pro_remains_available(self):
        self.assertEqual(DEFAULT_MODEL_PROFILE_ALIAS, "deepseek-flash")
        primary = resolve_model_profile(environment={})
        fallback = resolve_model_profile("deepseek-v4-pro", environment={})
        self.assertEqual(primary.documented_version, "DeepSeek-V4.1-Flash-1017")
        self.assertEqual(fallback.documented_version, "DeepSeek-V4-Pro-0813")
        self.assertEqual(set(MODEL_PROFILES), {"deepseek-v4-pro", "deepseek-flash"})

    def test_environment_override_is_explicit_and_fails_closed(self):
        chosen = resolve_model_profile(
            environment={"DORM_AGENT_MODEL": "deepseek-v4-pro"},
        )
        self.assertEqual(chosen.alias, "deepseek-v4-pro")
        with self.assertRaises(ValueError):
            resolve_model_profile(
                environment={"DORM_AGENT_MODEL": "unreviewed-model"},
            )

    def test_reviewed_prices_and_capability_differences_are_explicit(self):
        primary = resolve_model_profile("deepseek-flash", environment={})
        fallback = resolve_model_profile("deepseek-v4-pro", environment={})
        self.assertEqual(primary.input_usd_per_million, Decimal("0.30"))
        self.assertEqual(primary.output_usd_per_million, Decimal("1.20"))
        self.assertEqual(fallback.input_usd_per_million, Decimal("1.32"))
        self.assertEqual(fallback.output_usd_per_million, Decimal("3.96"))
        self.assertEqual(primary.context_tokens, fallback.context_tokens)
        self.assertTrue(primary.supports_vision)
        self.assertFalse(fallback.supports_vision)


if __name__ == "__main__":
    unittest.main()
