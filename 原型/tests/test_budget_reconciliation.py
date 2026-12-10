from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deepseek_client import BudgetLedger, ClientError


def pending_ledger(path: Path) -> BudgetLedger:
    ledger = BudgetLedger(path)
    ledger.reserve(Decimal("1"), "fictional-pending-request")
    ledger.mark_attempt("fictional-pending-request")
    ledger.mark_pending("fictional-pending-request", "RESPONSE_UNVERIFIED")
    return ledger


class BudgetReconciliationTests(unittest.TestCase):
    def test_pending_request_settles_at_reserved_upper_and_unblocks(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = pending_ledger(Path(directory) / "ledger.json")

            result = ledger.settle_pending_at_reserved_upper()

            self.assertEqual(result["status"], "settled_reserved_upper")
            self.assertEqual(Decimal(result["settled_cny"]), Decimal("1"))
            summary = ledger.summary()
            self.assertEqual(summary["status"], "ready")
            self.assertEqual(Decimal(summary["reserved_cny"]), Decimal("0"))
            self.assertEqual(Decimal(summary["spent_cny"]), Decimal("1"))
            state = json.loads((Path(directory) / "ledger.json").read_text(
                encoding="utf-8",
            ))
            self.assertEqual(state["blocked"], "")
            self.assertIsNone(state["calls"][0]["prompt_tokens"])
            self.assertIsNone(state["calls"][0]["completion_tokens"])
            self.assertEqual(state["calls"][0]["candidate_status"], "unparsed")

    def test_pending_settlement_is_idempotent_and_requires_one_pending_request(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = pending_ledger(Path(directory) / "ledger.json")

            ledger.settle_pending_at_reserved_upper()

            with self.assertRaisesRegex(ClientError, "恰好一条") as error:
                ledger.settle_pending_at_reserved_upper()
            self.assertEqual(error.exception.code, "LEDGER_INVALID")
            self.assertEqual(ledger.summary()["status"], "ready")


if __name__ == "__main__":
    unittest.main()
