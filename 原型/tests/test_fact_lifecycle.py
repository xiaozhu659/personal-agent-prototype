from __future__ import annotations

from pathlib import Path
import sys
import unittest


PROTOTYPE = Path(__file__).resolve().parents[1]
if str(PROTOTYPE) not in sys.path:
    sys.path.insert(0, str(PROTOTYPE))

from fact_lifecycle import (
    DEFAULT_FACT_LIFECYCLE,
    FACT_LIFECYCLE_ENV,
    LEGACY_FACT_LIFECYCLE,
    V14_FACT_LIFECYCLE,
    LifecycleContractError,
    compose_lifecycle,
    resolve_fact_lifecycle_mode,
)


class FactLifecycleModeTests(unittest.TestCase):
    def test_default_mode_is_v14(self):
        self.assertEqual(DEFAULT_FACT_LIFECYCLE, V14_FACT_LIFECYCLE)
        self.assertEqual(
            resolve_fact_lifecycle_mode(environ={}),
            V14_FACT_LIFECYCLE,
        )

    def test_environment_can_select_legacy_rollback(self):
        self.assertEqual(
            resolve_fact_lifecycle_mode(
                environ={FACT_LIFECYCLE_ENV: " LEGACY "},
            ),
            LEGACY_FACT_LIFECYCLE,
        )

    def test_unknown_mode_fails_closed(self):
        with self.assertRaises(ValueError):
            resolve_fact_lifecycle_mode(
                environ={FACT_LIFECYCLE_ENV: "automatic"},
            )


class FactLifecycleCompositionTests(unittest.TestCase):
    def test_state_composition_covers_all_operand_assertion_pairs(self):
        expected = {
            ("target", "asserted"): True,
            ("target", "denied"): False,
            ("complement", "asserted"): False,
            ("complement", "denied"): True,
        }
        for pair, polarity in expected.items():
            with self.subTest(pair=pair):
                lifecycle = compose_lifecycle(
                    proposition_type="state",
                    state_operand=pair[0],
                    state_assertion=pair[1],
                    event_phase=None,
                )
                self.assertEqual(lifecycle.status, "current")
                self.assertEqual(lifecycle.polarity, polarity)
                self.assertIsNone(lifecycle.event_occurred)
                self.assertIsNone(lifecycle.active_now)

    def test_event_composition_keeps_lifecycle_dimensions_separate(self):
        expected = {
            "ongoing": ("current", True, True, True),
            "completed": ("completed", True, True, False),
            "habitual": ("habitual", True, True, False),
            "prospective": ("prospective", True, False, False),
            "prospective_negative": ("prospective", False, False, False),
            "absent": ("current", False, False, False),
        }
        for phase, values in expected.items():
            with self.subTest(phase=phase):
                lifecycle = compose_lifecycle(
                    proposition_type="event",
                    state_operand=None,
                    state_assertion=None,
                    event_phase=phase,
                )
                self.assertEqual(
                    (
                        lifecycle.status,
                        lifecycle.polarity,
                        lifecycle.event_occurred,
                        lifecycle.active_now,
                    ),
                    values,
                )

    def test_invalid_state_contract_has_stable_reason(self):
        with self.assertRaises(LifecycleContractError) as raised:
            compose_lifecycle(
                proposition_type="state",
                state_operand="current",
                state_assertion="asserted",
                event_phase=None,
            )
        self.assertEqual(
            raised.exception.reason_code,
            "STATE_OPERAND_ENUM_INVALID",
        )

    def test_invalid_event_contract_has_stable_reason(self):
        with self.assertRaises(LifecycleContractError) as raised:
            compose_lifecycle(
                proposition_type="event",
                state_operand=None,
                state_assertion=None,
                event_phase="finished",
            )
        self.assertEqual(
            raised.exception.reason_code,
            "EVENT_PHASE_ENUM_INVALID",
        )


if __name__ == "__main__":
    unittest.main()
