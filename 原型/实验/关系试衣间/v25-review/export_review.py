"""Explicit, fully offline plaintext export for v25 wording evidence.

This isolated tool consumes the frozen v25 case set and the existing
DPAPI-protected evidence vault. It never calls a model or changes the vault.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP_ROOT = HERE.parent
V25_ROOT = RELATIONSHIP_ROOT / "v25"
V24_ROOT = RELATIONSHIP_ROOT / "v24"
V22_ROOT = RELATIONSHIP_ROOT / "v22"
PROJECT = HERE.parents[3]
for directory in (V22_ROOT, V24_ROOT, V25_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    validate_evidence_payload,
)
from fidelity_contract import case_frame  # noqa: E402
import review_export as v24_review_export  # noqa: E402
import run_revision_development as v25_runner  # noqa: E402


EXPORT_CONFIRMATION = "V25_EXPLICIT_PLAINTEXT_REVIEW_EXPORT"
MAX_REVIEW_HTML_BYTES = 2 * 1024 * 1024
FREEZE_PATH = V25_ROOT / "artifacts" / "development-freeze-v1.json"
_SCRIPT_V25 = v24_review_export._SCRIPT.replace(
    "relationship-fitting-room-v24-human-ratings-v1",
    "relationship-fitting-room-v25-human-ratings-v1",
).replace(
    "v24-human-ratings-",
    "v25-human-ratings-",
)


class ReviewExportError(RuntimeError):
    """Safe to report without exposing model wording or credentials."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _inside_repository(path: Path) -> bool:
    try:
        path.relative_to(PROJECT.resolve())
        return True
    except ValueError:
        return False


def render_review_html(payload: object, cases: list[dict[str, Any]]) -> str:
    evidence_payload = validate_evidence_payload(payload)
    by_id: dict[str, dict[str, Any]] = {}
    for evidence in evidence_payload["cases"]:
        sequence = evidence["sequence"]
        if (
            sequence < 1
            or sequence > len(cases)
            or cases[sequence - 1]["case_id"] != evidence["case_id"]
            or case_frame(cases[sequence - 1])["frame_digest"]
            != evidence["frame_digest"]
        ):
            raise EvidenceVaultError(
                "证据与 v25 冻结题集不一致",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        by_id[evidence["case_id"]] = evidence
    accepted = sum(
        bool(item["accepted"]) for item in evidence_payload["cases"]
    )
    rejected = len(evidence_payload["cases"]) - accepted
    cards = "".join(
        v24_review_export._render_case(case, by_id.get(case["case_id"]))
        for case in cases
    )
    run_id = evidence_payload["run_id"]
    return (
        "<!doctype html>\n"
        "<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<meta http-equiv=\"Content-Security-Policy\" "
        "content=\"default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline'; connect-src 'none'; img-src 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none'\">"
        "<title>关系试衣间 v25 模型正文人工复核</title>"
        f"<style>{v24_review_export._STYLE}</style></head>"
        f"<body data-run-id=\"{_escape(run_id)}\"><main>"
        "<div class=\"top\"><div>"
        "<h1>v25 模型正文人工复核</h1>"
        "<p class=\"meta\">关系试衣间 v25 · 生成与复核均为 "
        "<code>deepseek-flash</code> · 同模型二次复核不具独立性<br>"
        f"运行 {_escape(run_id)}</p>"
        "</div><div class=\"actions\">"
        "<button type=\"button\" id=\"download-ratings\">下载评分 JSON</button>"
        "</div></div>"
        "<p class=\"notice\">本文件含完整模型候选、最终渲染与原始响应，"
        "仅供本机人工复核；不要上传、转发或放入公开仓库。</p>"
        "<p class=\"notice\"><b>v25 专项复核重点：</b>模型正文只应表达"
        "封存含义帧中的原子，不应自行补充前提、可用性、时长、频率、"
        "程度、方式、例子或其他限定。最终渲染中的固定尾句由主机追加，"
        "不属于模型正文；同 Flash 复核仍可能漏判，请直接阅读模型措辞。</p>"
        "<div class=\"summary\">"
        f"<div class=\"metric\"><b>{len(cases)}</b><span>冻结题数</span></div>"
        f"<div class=\"metric\"><b>{len(evidence_payload['cases'])}</b>"
        "<span>已捕获</span></div>"
        f"<div class=\"metric\"><b>{accepted}</b><span>自动接纳</span></div>"
        f"<div class=\"metric\"><b>{rejected}</b><span>自动拒绝</span></div>"
        "</div>"
        f"{cards}"
        "</main><script>"
        f"{_SCRIPT_V25}</script></body></html>\n"
    )


def write_review_html(
    output: Path,
    html_text: str,
    *,
    confirmation: str | None,
) -> Path:
    if confirmation != EXPORT_CONFIRMATION:
        raise ReviewExportError(
            "导出 v25 明文复核页需要明确确认标记",
            code="EXPORT_CONFIRMATION_REQUIRED",
        )
    path = Path(output).expanduser().resolve()
    if _inside_repository(path):
        raise ReviewExportError(
            "v25 明文复核页必须写入仓库外",
            code="EXPORT_INSIDE_REPOSITORY",
        )
    if path.suffix.lower() not in {".html", ".htm"}:
        raise ReviewExportError(
            "复核页输出必须为 .html 文件",
            code="EXPORT_SUFFIX_INVALID",
        )
    encoded = html_text.encode("utf-8")
    if not 0 < len(encoded) <= MAX_REVIEW_HTML_BYTES:
        raise ReviewExportError(
            "复核页大小无效",
            code="EXPORT_SIZE_INVALID",
        )
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    descriptor: int | None = None
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = None
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        raise FileExistsError("复核页输出已存在，不覆盖") from None
    except OSError:
        raise ReviewExportError(
            "复核页无法写入",
            code="EXPORT_WRITE_FAILED",
        ) from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return path


def export_review(
    vault_path: Path,
    output: Path,
    *,
    confirmation: str | None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    record = v25_runner.load_freeze(freeze_path)
    vault = EvidenceVault(vault_path, cipher=cipher)
    vault_hash_before = vault.sha256()
    payload = vault.load()
    if payload["freeze_sha256"] != record["freeze_sha256"]:
        raise ReviewExportError(
            "v25 证据库与冻结不匹配",
            code="EVIDENCE_FREEZE_MISMATCH",
        )
    html_text = render_review_html(payload, record["cases"])
    path = write_review_html(output, html_text, confirmation=confirmation)
    if vault.sha256() != vault_hash_before:
        raise ReviewExportError(
            "v25 证据库在导出期间发生变化",
            code="EVIDENCE_CHANGED",
        )
    encoded = path.read_bytes()
    return {
        "output": str(path),
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "run_id": payload["run_id"],
        "records": len(payload["cases"]),
        "accepted": sum(bool(item["accepted"]) for item in payload["cases"]),
        "rejected": sum(not item["accepted"] for item in payload["cases"]),
        "vault_unchanged": True,
        "plaintext_exported": True,
        "real_model_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v25 本机离线明文复核页导出（不调用模型）"
    )
    parser.add_argument("--vault", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    parser.add_argument("--confirmation")
    args = parser.parse_args(argv)
    try:
        result = export_review(
            args.vault,
            args.output,
            confirmation=args.confirmation,
            freeze_path=args.freeze,
        )
    except (ReviewExportError, EvidenceVaultError, v25_runner.DevelopmentError) as error:
        print(
            json.dumps(
                {
                    "ok": False,
                    "code": getattr(error, "code", "EXPORT_FAILED"),
                },
                ensure_ascii=False,
            )
        )
        return 2
    except FileExistsError:
        print(json.dumps({"ok": False, "code": "OUTPUT_EXISTS"}))
        return 2
    print(json.dumps({"ok": True, **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "EXPORT_CONFIRMATION",
    "FREEZE_PATH",
    "MAX_REVIEW_HTML_BYTES",
    "ReviewExportError",
    "export_review",
    "main",
    "render_review_html",
    "write_review_html",
]
