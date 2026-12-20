"""Chromium check for the condensed presentation of the archived v47 loop."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
V29_BROWSER = HERE.parent.parent / "v29" / "tests" / "browser_v29.py"


def _helpers():
    spec = importlib.util.spec_from_file_location(
        "v29_browser_helpers_for_v48",
        V29_BROWSER,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load browser helpers")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8794/")
    parser.add_argument("--screenshot", type=Path)
    arguments = parser.parse_args()
    helpers = _helpers()
    profile = Path(tempfile.mkdtemp(prefix="v48-browser-"))
    process = None
    page = None
    try:
        process, port = helpers.launch_chrome(helpers.DEFAULT_CHROME, profile)
        page = helpers.CdpPage(helpers.new_page(port, "about:blank"))
        page.viewport(1440, 1000)
        page.navigate(arguments.url)
        helpers.wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-cases .saved-item').length >= 4"
            ),
            timeout=30,
            description="archived cases visible",
        )
        page.evaluate(
            """document.querySelector(
              '#saved-cases .saved-item[data-case-id="V47LIVE-A"]'
            ).click()"""
        )
        helpers.wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row').length === 3 && "
                "!!document.querySelector('#timeline .loop-summary-card')"
            ),
            timeout=30,
            description="v47 condensed reading view",
        )
        summary = page.evaluate(
            """({
              rows: document.querySelectorAll('#timeline .event-row').length,
              dialogues: document.querySelectorAll(
                '#timeline .event-row[data-mode="dialogue"]'
              ).length,
              hosts: document.querySelectorAll(
                '#timeline .event-row[data-mode="host_record"]'
              ).length,
              summaryCards:
                document.querySelectorAll('#timeline .loop-summary-card').length,
              switchHidden:
                document.getElementById('timeline-view-switch').hidden,
              outcome: document.getElementById('outcome-overview').textContent,
            })"""
        )
        assert summary["rows"] == 3
        assert summary["dialogues"] == 2
        assert summary["hosts"] == 1
        assert summary["summaryCards"] == 1
        assert summary["switchHidden"] is False
        assert "完整 10 条记录仍可切换查看" in summary["outcome"]
        if arguments.screenshot is not None:
            arguments.screenshot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(arguments.screenshot)

        page.evaluate(
            """document.querySelector(
              '#timeline-view-switch [data-timeline-view="full"]'
            ).click()"""
        )
        helpers.wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row').length === 10"
            ),
            description="full v47 record restored",
        )
        full = page.evaluate(
            """({
              rows: document.querySelectorAll('#timeline .event-row').length,
              dialogues: document.querySelectorAll(
                '#timeline .event-row[data-mode="dialogue"]'
              ).length,
              hosts: document.querySelectorAll(
                '#timeline .event-row[data-mode="host_record"]'
              ).length,
              summaryCards:
                document.querySelectorAll('#timeline .loop-summary-card').length,
            })"""
        )
        assert full == {
            "rows": 10,
            "dialogues": 8,
            "hosts": 2,
            "summaryCards": 0,
        }

        page.evaluate(
            """document.querySelector(
              '#timeline-view-switch [data-timeline-view="summary"]'
            ).click()"""
        )
        page.evaluate("document.getElementById('replay-button').click()")
        helpers.wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row').length === 10 && "
                "document.querySelectorAll('#timeline .event-row.is-current').length === 1"
            ),
            timeout=30,
            description="replay expands the complete record",
        )
        page.evaluate("document.getElementById('replay-button').click()")
        page.viewport(390, 844)
        helpers.wait_for(
            lambda: page.evaluate("innerWidth === 390"),
            description="mobile viewport",
        )
        page.evaluate(
            """document.querySelector(
              '#timeline-view-switch [data-timeline-view="summary"]'
            ).click()"""
        )
        layout = helpers.layout_probe(page)
        assert layout["horizontalOverflow"] is False
        assert layout["clippedControls"] == []
        assert layout["outOfBoundsEvents"] == []
        failures = helpers.collect_runtime_failures(page)
        assert failures == []
        print(json.dumps({
            "ok": True,
            "summary": summary,
            "full": full,
            "mobile_layout": {
                "horizontal_overflow": layout["horizontalOverflow"],
            },
            "runtime_failures": failures,
        }, ensure_ascii=False, indent=2))
        return 0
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


if __name__ == "__main__":
    raise SystemExit(main())
