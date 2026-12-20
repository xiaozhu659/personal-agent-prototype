"""Real Chromium acceptance for the v32 read-only reviewed-expression workbench."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
V32_ROOT = HERE.parent
V29_BROWSER_PATH = V32_ROOT.parent / "v29" / "tests" / "browser_v29.py"
DEFAULT_OUTPUT = V32_ROOT / "artifacts" / "browser-v1"


def _load_browser_helpers():
    spec = importlib.util.spec_from_file_location(
        "v29_browser_helpers_for_v32",
        V29_BROWSER_PATH,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load v29 browser helpers")
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_browser_helpers()
wait_for = helpers.wait_for


def default_external_screenshot_directory() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return (
        base
        / "DormAgent"
        / "development"
        / "v32-reviewed-expression-workbench"
        / "browser-v1"
    )


def select_run(page, run_id: str, rows: int) -> None:
    page.evaluate(
        f"document.querySelector('.saved-item[data-run-id=\"{run_id}\"]').click()"
    )
    wait_for(
        lambda: page.evaluate(
            f"document.querySelectorAll('#timeline .event-row').length === {rows} && "
            f"document.querySelector('.saved-item.is-active')?.dataset.runId === '{run_id}'"
        ),
        timeout=30,
        description=f"saved run {run_id}",
    )


def timeline_counts(page) -> dict:
    return page.evaluate(
        """({
          rows: document.querySelectorAll('#timeline .event-row').length,
          groups: document.querySelectorAll('#timeline .time-group').length,
          dialogues: document.querySelectorAll(
            '#timeline .event-row[data-mode="dialogue"]'
          ).length,
          hosts: document.querySelectorAll(
            '#timeline .event-row[data-mode="host_record"]'
          ).length,
          realBadges: document.querySelectorAll(
            '#timeline .source-chip.is-real'
          ).length,
          hostBadges: document.querySelectorAll(
            '#timeline .source-chip.is-host'
          ).length,
          open: Number(document.getElementById('open-count').textContent),
          pending: Number(document.getElementById('pending-count').textContent),
          arrangements: Number(
            document.getElementById('arrangement-count').textContent
          ),
          branchButtons: document.querySelectorAll('.branch-from-node').length,
          saved: document.querySelectorAll('#saved-runs .saved-item').length,
          runKind: document.getElementById('run-kind').textContent,
          backParentVisible: !document.getElementById('back-parent').hidden,
          compareVisible: !document.getElementById('compare-band').hidden,
          boundaryNote: document.getElementById('boundary-note').textContent,
        })"""
    )


def run_acceptance(
    base_url: str,
    output: Path,
    screenshot_directory: Path | None,
    chrome: Path,
) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    if screenshot_directory is not None:
        screenshot_directory.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="dormagent-v32-browser-"))
    process: subprocess.Popen[bytes] | None = None
    page = None
    checks: dict = {}
    screenshot_names: list[str] = []
    try:
        process, port = helpers.launch_chrome(chrome, profile)
        page = helpers.CdpPage(helpers.new_page(port, "about:blank"))
        page.viewport(1440, 1000)
        page.navigate(base_url)
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-runs .saved-item').length === 3 && "
                "document.querySelectorAll('#timeline .event-row').length === 20"
            ),
            timeout=30,
            description="v32 read-only workbench ready",
        )

        checks["default_root"] = timeline_counts(page)
        assert checks["default_root"] == {
            "rows": 20,
            "groups": 12,
            "dialogues": 7,
            "hosts": 13,
            "realBadges": 7,
            "hostBadges": 13,
            "open": 2,
            "pending": 1,
            "arrangements": 0,
            "branchButtons": 0,
            "saved": 3,
            "runKind": "根模拟",
            "backParentVisible": False,
            "compareVisible": False,
            "boundaryNote": (
                "气泡是已保存的真实 Flash 已审证据；行动、主机记录与结果仍由"
                "离线合成机制固定，本次读取没有调用模型。"
            ),
        }
        checks["read_only_controls_hidden"] = bool(
            page.evaluate(
                "!document.getElementById('start-button') && "
                "!document.getElementById('seed-input') && "
                "!document.getElementById('confirm-branch')"
            )
        )
        assert checks["read_only_controls_hidden"] is True

        select_run(page, "branch-0000000001", 24)
        checks["first_branch"] = timeline_counts(page)
        assert checks["first_branch"]["rows"] == 24
        assert checks["first_branch"]["groups"] == 14
        assert checks["first_branch"]["dialogues"] == 9
        assert checks["first_branch"]["hosts"] == 15
        assert checks["first_branch"]["realBadges"] == 9
        assert checks["first_branch"]["hostBadges"] == 15
        assert checks["first_branch"]["open"] == 4
        assert checks["first_branch"]["pending"] == 1
        assert checks["first_branch"]["arrangements"] == 0
        assert checks["first_branch"]["branchButtons"] == 0
        assert checks["first_branch"]["runKind"] == "重新推演分支"
        assert checks["first_branch"]["backParentVisible"] is True
        assert checks["first_branch"]["compareVisible"] is True

        select_run(page, "branch-8000000001", 24)
        checks["nested_branch"] = timeline_counts(page)
        expected_nested = {
            "rows": 24,
            "groups": 14,
            "dialogues": 11,
            "hosts": 13,
            "realBadges": 11,
            "hostBadges": 13,
            "open": 2,
            "pending": 1,
            "arrangements": 2,
            "branchButtons": 0,
            "saved": 3,
            "runKind": "重新推演分支",
            "backParentVisible": True,
            "compareVisible": True,
        }
        assert {
            key: checks["nested_branch"][key] for key in expected_nested
        } == expected_nested

        page.evaluate("document.getElementById('mode-owner').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .owner-detail').length > 0"
            ),
            description="owner details enabled",
        )
        checks["owner_details"] = page.evaluate(
            """(() => {
              const dialogueRows = Array.from(document.querySelectorAll(
                '#timeline .event-row[data-mode="dialogue"]'
              ));
              const evidenceBlocks = Array.from(document.querySelectorAll(
                '#timeline .owner-detail .evidence-review'
              ));
              evidenceBlocks.forEach((block) => {
                const detail = block.closest('details');
                if (detail) detail.open = true;
              });
              return {
                ownerDetails: document.querySelectorAll(
                  '#timeline .owner-detail'
                ).length,
                dialogueRowsWithDetails: dialogueRows.filter(
                  (row) => row.querySelector('.owner-detail')
                ).length,
                evidenceBlocks: evidenceBlocks.length,
                structuredContracts: document.querySelectorAll(
                  '#timeline .owner-detail .detail-code'
                ).length,
                atomReasons: document.querySelectorAll(
                  '#timeline .owner-detail .review-atoms li'
                ).length,
                humanBoundaryBlocks: Array.from(
                  document.querySelectorAll(
                    '#timeline .owner-detail .human-outcome'
                  )
                ).filter((node) => node.textContent.includes('负责人')).length,
                ownerModeActive:
                  document.getElementById('mode-owner').classList.contains(
                    'is-active'
                  ),
              };
            })()"""
        )
        assert checks["owner_details"]["ownerDetails"] == 24
        assert checks["owner_details"]["dialogueRowsWithDetails"] == 11
        assert checks["owner_details"]["evidenceBlocks"] == 11
        assert checks["owner_details"]["structuredContracts"] == 24
        assert checks["owner_details"]["atomReasons"] > 0
        assert checks["owner_details"]["humanBoundaryBlocks"] == 11
        assert checks["owner_details"]["ownerModeActive"] is True

        page.evaluate("document.getElementById('replay-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row.is-current').length === 1 && "
                "document.getElementById('replay-label').textContent === '停止重演'"
            ),
            description="replay start",
        )
        checks["replay_started"] = page.evaluate(
            """({
              current: document.querySelectorAll(
                '#timeline .event-row.is-current'
              ).length,
              visited: document.querySelectorAll(
                '#timeline .event-row.is-visited'
              ).length,
              progress: document.getElementById('replay-progress').textContent,
              label: document.getElementById('replay-label').textContent,
            })"""
        )
        assert checks["replay_started"]["current"] == 1
        assert checks["replay_started"]["visited"] == 1
        assert checks["replay_started"]["progress"].startswith("1 / 24")
        assert checks["replay_started"]["label"] == "停止重演"

        page.evaluate("document.getElementById('replay-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row.is-current').length === 0 && "
                "document.getElementById('replay-label').textContent === '重演时间线'"
            ),
            description="replay stop and reset",
        )
        checks["replay_stopped_and_reset"] = True

        page.evaluate("document.getElementById('mode-simple').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .owner-detail').length === 0 && "
                "document.getElementById('mode-simple').classList.contains('is-active')"
            ),
            description="return to simple mode",
        )

        page.evaluate("document.getElementById('back-parent').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelector('.saved-item.is-active')?.dataset.runId === "
                "'branch-0000000001' && "
                "document.querySelectorAll('#timeline .event-row').length === 24 && "
                "document.getElementById('open-count').textContent === '4'"
            ),
            description="back to first-level parent",
        )
        checks["back_parent_preserves_first_branch"] = True

        page.reload()
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-runs .saved-item').length === 3 && "
                "document.querySelectorAll('#timeline .event-row').length === 20 && "
                "document.querySelector('.saved-item.is-active')?.dataset.runId === "
                "'run-0000000030'"
            ),
            timeout=30,
            description="saved records restored after reload",
        )
        checks["reload_restored_three_saved_records"] = timeline_counts(page)
        assert checks["reload_restored_three_saved_records"]["saved"] == 3
        assert checks["reload_restored_three_saved_records"]["rows"] == 20

        select_run(page, "branch-8000000001", 24)
        desktop_layout = helpers.layout_probe(page)
        checks["desktop_1440_nested_layout"] = desktop_layout
        assert desktop_layout["horizontalOverflow"] is False
        assert desktop_layout["clippedControls"] == []
        assert desktop_layout["outOfBoundsEvents"] == []
        if screenshot_directory is not None:
            page.evaluate("window.scrollTo(0, 0)")
            screenshot_names.append("reviewed-workbench-desktop-1440x1000.png")
            page.screenshot(screenshot_directory / screenshot_names[-1])

        viewports: dict[str, dict] = {}
        for width, height, label in (
            (500, 920, "narrow_500"),
            (390, 844, "mobile_390"),
        ):
            page.viewport(width, height)
            wait_for(
                lambda: page.evaluate(f"innerWidth === {width}"),
                description=f"viewport {width}",
            )
            page.evaluate("window.scrollTo(0, 0)")
            probe = helpers.layout_probe(page)
            viewports[label] = probe
            assert probe["horizontalOverflow"] is False
            assert probe["clippedControls"] == []
            assert probe["outOfBoundsEvents"] == []
            if screenshot_directory is not None:
                screenshot_names.append(f"reviewed-workbench-{label}.png")
                page.screenshot(screenshot_directory / screenshot_names[-1])
        checks["viewports"] = viewports

        failures = helpers.collect_runtime_failures(page)
        checks["runtime_failures"] = failures
        assert failures == []
        checks["ok"] = True
        checks["completed_at"] = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )
        checks["base_url"] = base_url
        report = {
            "schema": "relationship-fitting-room-v32-browser-acceptance-v1",
            "browser": "Google Chrome headless via DevTools Protocol",
            "evidence_surface": "real v31 reviewed expression replayed read-only",
            "body_text_recorded_in_report": False,
            "checks": checks,
            "screenshots": screenshot_names,
            "screenshots_contain_plaintext": bool(screenshot_names),
            "screenshots_directory": (
                str(screenshot_directory) if screenshot_directory else None
            ),
        }
        (output / "acceptance.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return report
    finally:
        if page is not None:
            page.close()
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        shutil.rmtree(profile, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8791")
    parser.add_argument("--chrome", type=Path, default=helpers.DEFAULT_CHROME)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--screenshot-directory",
        type=Path,
        default=default_external_screenshot_directory(),
        help=(
            "Plaintext screenshots are written here and must stay outside the "
            "repository. Pass an explicit directory, or use --no-screenshots."
        ),
    )
    parser.add_argument("--no-screenshots", action="store_true")
    args = parser.parse_args()
    screenshots = None if args.no_screenshots else args.screenshot_directory
    report = run_acceptance(
        args.base_url.rstrip("/"),
        args.output,
        screenshots,
        args.chrome,
    )
    print(
        json.dumps(
            {
                "ok": report["checks"]["ok"],
                "default_root": report["checks"]["default_root"],
                "first_branch": report["checks"]["first_branch"],
                "nested_branch": report["checks"]["nested_branch"],
                "owner_details": report["checks"]["owner_details"],
                "replay_started": report["checks"]["replay_started"],
                "reload": report["checks"][
                    "reload_restored_three_saved_records"
                ],
                "viewports": {
                    name: {
                        "width": probe["viewport"]["width"],
                        "overflow": probe["horizontalOverflow"],
                        "clippedControls": len(probe["clippedControls"]),
                    }
                    for name, probe in report["checks"]["viewports"].items()
                },
                "runtime_failures": len(
                    report["checks"]["runtime_failures"]
                ),
                "screenshots": report["screenshots"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
