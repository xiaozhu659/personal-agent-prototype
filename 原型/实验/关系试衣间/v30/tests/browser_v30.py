"""Real Chromium acceptance for v30 nested-branch timeline reruns."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
V30_ROOT = HERE.parent
V29_BROWSER_PATH = V30_ROOT.parent / "v29" / "tests" / "browser_v29.py"
DEFAULT_OUTPUT = V30_ROOT / "artifacts" / "browser-v1"


def _load_browser_helpers():
    spec = importlib.util.spec_from_file_location(
        "v29_browser_helpers_for_v30",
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


def set_preset_and_open(page, node_id: str, preset: str) -> None:
    page.evaluate(
        f"document.querySelector('.branch-from-node[data-node-id=\"{node_id}\"]').click()"
    )
    wait_for(
        lambda: page.evaluate("document.getElementById('branch-dialog').open === true"),
        description=f"branch dialog for {node_id}",
    )
    page.evaluate(
        f"""(() => {{
          const select = document.getElementById('branch-preset');
          select.value = '{preset}';
          select.dispatchEvent(new Event('change', {{ bubbles: true }}));
        }})()"""
    )


def run_acceptance(base_url: str, output: Path, chrome: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="dormagent-v30-browser-"))
    process: subprocess.Popen[bytes] | None = None
    page = None
    checks: dict = {}
    try:
        process, port = helpers.launch_chrome(chrome, profile)
        page = helpers.CdpPage(helpers.new_page(port, "about:blank"))
        page.viewport(1440, 1000)
        page.navigate(base_url)
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('start-button') && "
                "!document.getElementById('start-button').disabled"
            ),
            description="v30 workspace ready",
        )
        checks["initial_empty"] = bool(
            page.evaluate(
                "document.querySelectorAll('#saved-runs .saved-item').length === 0 && "
                "!document.getElementById('empty-view').hidden"
            )
        )
        assert checks["initial_empty"] is True

        page.evaluate("document.getElementById('start-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row').length === 20 && "
                "document.querySelectorAll('#saved-runs .saved-item').length === 1"
            ),
            timeout=30,
            description="default root",
        )

        set_preset_and_open(page, "N01", "tang_low_cooperation")
        page.evaluate("document.getElementById('confirm-branch').click()")
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('run-kind').textContent === '重新推演分支' && "
                "document.querySelectorAll('#timeline .event-row').length === 24 && "
                "document.querySelectorAll('#saved-runs .saved-item').length === 2 && "
                "document.querySelectorAll('.branch-from-node').length > 0"
            ),
            timeout=30,
            description="first branch with v30 nested-branch controls",
        )
        checks["first_branch"] = page.evaluate(
            """({
              rows: document.querySelectorAll('#timeline .event-row').length,
              dialogues: document.querySelectorAll(
                '#timeline .event-row[data-mode="dialogue"]'
              ).length,
              hosts: document.querySelectorAll(
                '#timeline .event-row[data-mode="host_record"]'
              ).length,
              branchButtons: document.querySelectorAll('.branch-from-node').length,
              open: Number(document.getElementById('open-count').textContent),
              arrangements: Number(
                document.getElementById('arrangement-count').textContent
              ),
              compare: document.getElementById('compare-values').textContent,
              saved: document.querySelectorAll('#saved-runs .saved-item').length,
            })"""
        )
        assert checks["first_branch"]["rows"] == 24
        assert checks["first_branch"]["dialogues"] == 9
        assert checks["first_branch"]["hosts"] == 15
        assert checks["first_branch"]["branchButtons"] == 13
        assert checks["first_branch"]["open"] == 4
        assert checks["first_branch"]["arrangements"] == 0
        assert checks["first_branch"]["saved"] == 2

        set_preset_and_open(page, "N06", "tang_high_cooperation")
        page.evaluate("document.getElementById('confirm-branch').click()")
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('run-kind').textContent === '重新推演分支' && "
                "document.querySelectorAll('#timeline .event-row').length === 24 && "
                "document.querySelectorAll('#saved-runs .saved-item').length === 3 && "
                "document.getElementById('compare-title').textContent.includes('N06') && "
                "document.getElementById('open-count').textContent === '2'"
            ),
            timeout=30,
            description="nested branch from first branch",
        )
        checks["nested_branch"] = page.evaluate(
            """({
              rows: document.querySelectorAll('#timeline .event-row').length,
              groups: document.querySelectorAll('#timeline .time-group').length,
              dialogues: document.querySelectorAll(
                '#timeline .event-row[data-mode="dialogue"]'
              ).length,
              hosts: document.querySelectorAll(
                '#timeline .event-row[data-mode="host_record"]'
              ).length,
              branchButtons: document.querySelectorAll('.branch-from-node').length,
              open: Number(document.getElementById('open-count').textContent),
              arrangements: Number(
                document.getElementById('arrangement-count').textContent
              ),
              compareTitle: document.getElementById('compare-title').textContent,
              compare: document.getElementById('compare-values').textContent,
              saved: document.querySelectorAll('#saved-runs .saved-item').length,
              a019: Array.from(
                document.querySelectorAll('#timeline .event-row')
              ).find((row) => row.dataset.actionId === 'A-019')
                ?.querySelector('.event-text')?.textContent || '',
              allBubbles: Array.from(
                document.querySelectorAll(
                  '#timeline .event-row[data-mode="dialogue"] .event-text'
                )
              ).map((node) => node.textContent).join('\\n'),
            })"""
        )
        nested = checks["nested_branch"]
        assert nested["rows"] == 24
        assert nested["groups"] == 14
        assert nested["dialogues"] == 11
        assert nested["hosts"] == 13
        assert nested["branchButtons"] == 13
        assert nested["open"] == 2
        assert nested["arrangements"] == 2
        assert "N06" in nested["compareTitle"]
        assert "24 → 24" in nested["compare"]
        assert "4 → 2" in nested["compare"]
        assert "0 → 2" in nested["compare"]
        assert nested["saved"] == 3
        assert (
            nested["a019"]
            == "可以，试行：工作日晚九点后线上活动默认戴耳机，确需外放先说明。"
        )
        assert "现实承诺" not in nested["allBubbles"]
        assert "这次模拟" not in nested["allBubbles"]

        nested_layout = helpers.layout_probe(page)
        checks["desktop_1440_nested_layout"] = nested_layout
        assert nested_layout["horizontalOverflow"] is False
        assert nested_layout["clippedControls"] == []
        assert nested_layout["outOfBoundsEvents"] == []
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(output / "nested-branch-desktop-1440x1000.png")

        page.evaluate("document.getElementById('back-parent').click()")
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('open-count').textContent === '4' && "
                "document.getElementById('arrangement-count').textContent === '0' && "
                "document.querySelectorAll('#saved-runs .saved-item').length === 3"
            ),
            description="back to first branch",
        )
        checks["back_parent_preserves_three_records"] = True

        page.reload()
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-runs .saved-item').length === 3 && "
                "document.querySelectorAll('#timeline .event-row').length === 24 && "
                "document.getElementById('open-count').textContent === '2'"
            ),
            timeout=30,
            description="nested branch restored after reload",
        )
        checks["reload_restored"] = page.evaluate(
            """({
              saved: document.querySelectorAll('#saved-runs .saved-item').length,
              rows: document.querySelectorAll('#timeline .event-row').length,
              open: Number(document.getElementById('open-count').textContent),
              arrangements: Number(
                document.getElementById('arrangement-count').textContent
              ),
              branchButtons: document.querySelectorAll('.branch-from-node').length,
            })"""
        )
        assert checks["reload_restored"] == {
            "saved": 3,
            "rows": 24,
            "open": 2,
            "arrangements": 2,
            "branchButtons": 13,
        }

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
            page.screenshot(output / f"nested-workspace-{label}.png")
        checks["viewports"] = viewports

        failures = helpers.collect_runtime_failures(page)
        checks["runtime_failures"] = failures
        assert failures == []
        checks["ok"] = True
        checks["completed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        checks["base_url"] = base_url
        report = {
            "schema": "relationship-fitting-room-v30-browser-acceptance-v1",
            "browser": "Google Chrome headless via DevTools Protocol",
            "checks": checks,
            "screenshots": sorted(path.name for path in output.glob("*.png")),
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
    parser.add_argument("--base-url", default="http://127.0.0.1:8790")
    parser.add_argument("--chrome", type=Path, default=helpers.DEFAULT_CHROME)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    report = run_acceptance(args.base_url.rstrip("/"), args.output, args.chrome)
    print(
        json.dumps(
            {
                "ok": report["checks"]["ok"],
                "first_branch": report["checks"]["first_branch"],
                "nested_branch": {
                    key: value
                    for key, value in report["checks"]["nested_branch"].items()
                    if key not in {"allBubbles"}
                },
                "reload": report["checks"]["reload_restored"],
                "viewports": {
                    name: {
                        "width": probe["viewport"]["width"],
                        "overflow": probe["horizontalOverflow"],
                        "clippedControls": len(probe["clippedControls"]),
                    }
                    for name, probe in report["checks"]["viewports"].items()
                },
                "runtime_failures": len(report["checks"]["runtime_failures"]),
                "screenshots": report["screenshots"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
