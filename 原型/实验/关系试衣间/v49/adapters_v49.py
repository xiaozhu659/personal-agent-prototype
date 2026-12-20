"""Default-closed v49 adapters over the reviewed v41 and v35 clients.

The v49 marker enables this isolated one-case runner only. Construction does
not read a credential, create a ledger, or open a socket. The underlying
clients retain their transport, budget, settlement, and failure behavior.
"""

from __future__ import annotations

from decimal import Decimal
import importlib.util
from pathlib import Path
import sys
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
for directory in (
    RELATIONSHIP / "v41",
    RELATIONSHIP / "v35",
    RELATIONSHIP / "v23",
    RELATIONSHIP / "v25",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))


def _load_alias(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


v41 = _load_alias(
    "v49_underlying_v41_adapters",
    RELATIONSHIP / "v41" / "natural_adapters.py",
)
v35 = _load_alias(
    "v49_underlying_v35_adapters",
    RELATIONSHIP / "v35" / "natural_adapters.py",
)

from v49.negotiation_guidance import (  # noqa: E402
    guidance_text,
    next_action_guidance,
)


AUTHORIZATION = "V49_ONE_CASE_CONTROLLED_MULTIDAY"
MODEL_ID = "deepseek-flash"
DECISION_GENERATOR_ID = "v49-decision-deepseek-flash-generator"
DECISION_REVIEWER_ID = "v49-decision-deepseek-flash-reviewer"
EXPRESSION_GENERATOR_ID = "v49-expression-deepseek-flash-generator"
EXPRESSION_REVIEWER_ID = "v49-expression-deepseek-flash-reviewer"
MAX_CALLS_PER_PORT = 8
AdapterError = v41.AdapterError


def generator_request_body(
    request: dict[str, Any],
    *,
    guidance: dict[str, Any] | None = None,
) -> bytes:
    """Serialize the reviewed request with v49's dynamic host guidance."""

    checked = guidance or next_action_guidance(request)
    system = v41.generator_system_prompt() + guidance_text(checked)
    return v41._encode_body(
        request,
        model_id=MODEL_ID,
        system=system,
        max_tokens=v41.GENERATOR_MAX_OUTPUT_TOKENS,
    )


def _mapped_authorization(
    authorization: str | None,
    *,
    underlying: Any,
) -> str | None:
    if authorization not in {None, AUTHORIZATION}:
        raise AdapterError("v49 授权标记无效", code="AUTHORIZATION_INVALID")
    return (
        underlying.AUTHORIZATION
        if authorization == AUTHORIZATION
        else None
    )


class DecisionGeneratorClient(
    v41.DeepSeekAutonomousDecisionGeneratorClient
):
    provider_id = DECISION_GENERATOR_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v41.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v41,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )
        self.guidance_records: list[dict[str, Any]] = []

    def _request_body(self, request: dict[str, Any]) -> bytes:
        guidance = next_action_guidance(request)
        body = generator_request_body(request, guidance=guidance)
        self.guidance_records.append({
            "sequence": len(self.guidance_records) + 1,
            "actor_id": guidance["actor_id"],
            "phase": guidance["phase"],
            "reason_code": guidance["reason_code"],
            "allowed_actions": list(guidance["allowed_actions"]),
            "counterproposals_remaining": guidance[
                "counterproposals_remaining"
            ],
            "questions_remaining": guidance["questions_remaining"],
            "request_body_bytes": len(body),
        })
        return body


class DecisionReviewerClient(
    v41.DeepSeekAutonomousDecisionReviewerClient
):
    reviewer_id = DECISION_REVIEWER_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v41.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v41,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )


class ExpressionGeneratorClient(
    v35.DeepSeekDecisionExpressionGeneratorClient
):
    provider_id = EXPRESSION_GENERATOR_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v35.v25_adapters.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v35,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )


class ExpressionReviewerClient(
    v35.DeepSeekDecisionExpressionReviewerClient
):
    reviewer_id = EXPRESSION_REVIEWER_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v35.v25_adapters.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v35,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )


def default_ledger_paths(root: Path | None = None) -> tuple[Path, ...]:
    if root is None:
        import os

        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        root = (
            Path(local_appdata).resolve() / "DormAgent"
            if local_appdata
            else Path.home() / "AppData" / "Local" / "DormAgent"
        )
    checked = Path(root).expanduser().resolve()
    return (
        checked / "v49_decision_generation_budget_ledger.json",
        checked / "v49_decision_reviewer_budget_ledger.json",
        checked / "v49_expression_generation_budget_ledger.json",
        checked / "v49_expression_reviewer_budget_ledger.json",
    )


def generator_reservation(byte_count: int) -> Decimal:
    return v41.generator_reservation(byte_count)


def reviewer_reservation(byte_count: int) -> Decimal:
    return v41.reviewer_reservation(byte_count)


def expression_generator_reservation(byte_count: int) -> Decimal:
    return v35.generator_reservation(byte_count)


def expression_reviewer_reservation(byte_count: int) -> Decimal:
    return v35.reviewer_reservation(byte_count)


__all__ = [
    "AUTHORIZATION",
    "AdapterError",
    "DECISION_GENERATOR_ID",
    "DECISION_REVIEWER_ID",
    "DecisionGeneratorClient",
    "DecisionReviewerClient",
    "EXPRESSION_GENERATOR_ID",
    "EXPRESSION_REVIEWER_ID",
    "ExpressionGeneratorClient",
    "ExpressionReviewerClient",
    "MAX_CALLS_PER_PORT",
    "MODEL_ID",
    "default_ledger_paths",
    "expression_generator_reservation",
    "expression_reviewer_reservation",
    "generator_reservation",
    "reviewer_reservation",
]
