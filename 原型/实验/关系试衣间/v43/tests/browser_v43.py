"""Real Chromium acceptance for the v43 offline workbench."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
V43_ROOT = HERE.parent
V29_BROWSER = V43_ROOT.parent / "v29" / "tests" / "browser_v29.py"


def _helpers():
    spec = importlib.util.spec_from_file_location(
        "v29_browser_helpers_for_v43",
        V29_BROWSER,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load v29 browser helpers")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


helpers = _helpers()
wait_for = helpers.wait_for


def default_external_directory() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return base / "DormAgent" / "development" / "v43-workbench" / "browser-v1"


def counts(page) -> dict:
    return page.evaluate(
        """({
          cases: document.querySelectorAll('#saved-cases .saved-item').length,
          rows: document.querySelectorAll('#timeline .event-row').length,
          dialogues: document.querySelectorAll(
            '#timeline .event-row[data-mode="dialogue"]'
          ).length,
          hosts: document.querySelectorAll(
            '#timeline .event-row[data-mode="host_record"]'
          ).length,
          activeCase:
            document.querySelector('#saved-cases .saved-item.is-active')
              ?.dataset.caseId || null,
          title: document.getElementById('case-title').textContent,
          offlineBoundary: document.querySelector('.demo-badge').textContent,
          scriptBoundary:
            document.querySelector('.topbar-meta').textContent,
          archiveStatus: document.getElementById('archive-status').textContent,
          integrityButton: Boolean(document.getElementById('integrity-button')),
          startLabel: document.getElementById('start-label').textContent,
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
    profile = Path(tempfile.mkdtemp(prefix="dormagent-v43-browser-"))
    process: subprocess.Popen[bytes] | None = None
    page = None
    checks: dict = {}
    screenshots: list[str] = []
    try:
        process, port = helpers.launch_chrome(chrome, profile)
        page = helpers.CdpPage(helpers.new_page(port, "about:blank"))
        page.viewport(1440, 1000)
        page.navigate(base_url)
        wait_for(
            lambda: page.evaluate(
                "!document.getElementById('empty-view').hidden && "
                "!document.getElementById('empty-start-button').disabled"
            ),
            timeout=30,
            description="v43 empty first-run state",
        )
        checks["empty_state"] = page.evaluate(
            """({
              emptyVisible: !document.getElementById('empty-view').hidden,
              cases: document.querySelectorAll('#saved-cases .saved-item').length,
              boundary: document.querySelector('.topbar-meta').textContent,
            })"""
        )
        assert checks["empty_state"]["emptyVisible"] is True
        assert checks["empty_state"]["cases"] == 0
        assert "不是真实模型输出" in checks["empty_state"]["boundary"]

        page.evaluate("document.getElementById('empty-start-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-cases .saved-item').length === 3 && "
                "document.querySelectorAll('#timeline .event-row').length === 16"
            ),
            timeout=30,
            description="first offline simulation and case view",
        )
        checks["case_a"] = counts(page)
        assert checks["case_a"]["cases"] == 3
        assert checks["case_a"]["rows"] == 16
        assert checks["case_a"]["dialogues"] == 7
        assert checks["case_a"]["hosts"] == 9
        assert checks["case_a"]["activeCase"] == "V34LIFE-A"
        assert "离线确定性演示" in checks["case_a"]["offlineBoundary"]
        assert "不是真实模型输出" in checks["case_a"]["scriptBoundary"]
        assert "已封存 3 案" in checks["case_a"]["archiveStatus"]

        page.evaluate(
            """document.querySelector(
              '#timeline .event-row[data-mode="dialogue"]'
            ).click()"""
        )
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('detail-dialog').open"
            ),
            description="decision detail dialog",
        )
        checks["detail"] = page.evaluate(
            """({
              open: document.getElementById('detail-dialog').open,
              title: document.getElementById('detail-title').textContent,
              hasDecision: document.getElementById('detail-content')
                .textContent.includes('结构化决定与条件'),
              hasTerms: document.getElementById('detail-content')
                .textContent.includes('terms'),
              hasExpressionEvidence: document.getElementById('detail-content')
                .textContent.includes('real_model_output=false'),
              hasDigests: document.getElementById('detail-content')
                .textContent.includes('source_entry_sha256'),
            })"""
        )
        assert checks["detail"] == {
            "open": True,
            "title": checks["detail"]["title"],
            "hasDecision": True,
            "hasTerms": True,
            "hasExpressionEvidence": True,
            "hasDigests": True,
        }
        assert checks["detail"]["title"]
        page.evaluate("document.getElementById('close-detail').click()")

        page.evaluate(
            """document.querySelector(
              '#saved-cases .saved-item[data-case-id="V34LIFE-B"]'
            ).click()"""
        )
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row').length === 9 && "
                "document.querySelector('#saved-cases .is-active')?.dataset.caseId === "
                "'V34LIFE-B'"
            ),
            description="case switch to V34LIFE-B",
        )
        checks["case_b"] = counts(page)
        assert checks["case_b"]["dialogues"] == 4
        assert checks["case_b"]["hosts"] == 5

        page.evaluate("document.getElementById('replay-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row.is-current').length === 1 && "
                "document.getElementById('replay-label').textContent === '停止重演'"
            ),
            description="read-only replay start",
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
            })"""
        )
        assert checks["replay_started"]["current"] == 1
        assert checks["replay_started"]["visited"] == 1
        assert checks["replay_started"]["progress"].startswith("1 / 9")
        page.evaluate("document.getElementById('replay-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row.is-current').length === 0 && "
                "document.getElementById('replay-label').textContent === '重演时间线'"
            ),
            description="replay stop and reset",
        )

        page.reload()
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-cases .saved-item').length === 3 && "
                "document.querySelectorAll('#timeline .event-row').length === 9 && "
                "document.querySelector('#saved-cases .is-active')?.dataset.caseId === "
                "'V34LIFE-B'"
            ),
            timeout=30,
            description="archive and selected case restored after reload",
        )
        checks["reload"] = counts(page)
        assert checks["reload"]["activeCase"] == "V34LIFE-B"
        assert "已从本机归档恢复" in page.evaluate(
            "document.getElementById('launch-status').textContent"
        )

        page.evaluate("window.scrollTo(0, 0)")
        checks["desktop_layout"] = helpers.layout_probe(page)
        assert checks["desktop_layout"]["horizontalOverflow"] is False
        assert checks["desktop_layout"]["clippedControls"] == []
        assert checks["desktop_layout"]["outOfBoundsEvents"] == []
        if screenshot_directory is not None:
            name = "v43-workbench-desktop-1440x1000.png"
            page.screenshot(screenshot_directory / name)
            screenshots.append(name)

        checks["viewports"] = {}
        for width, height, label in (
            (500, 920, "narrow-500"),
            (390, 844, "mobile-390"),
        ):
            page.viewport(width, height)
            wait_for(
                lambda: page.evaluate(f"innerWidth === {width}"),
                description=f"viewport {width}",
            )
            page.evaluate("window.scrollTo(0, 0)")
            probe = helpers.layout_probe(page)
            checks["viewports"][label] = probe
            assert probe["horizontalOverflow"] is False
            assert probe["clippedControls"] == []
            assert probe["outOfBoundsEvents"] == []
            if screenshot_directory is not None:
                name = f"v43-workbench-{label}.png"
                page.screenshot(screenshot_directory / name)
                screenshots.append(name)

        failures = helpers.collect_runtime_failures(page)
        checks["runtime_failures"] = failures
        assert failures == []
        checks["ok"] = True
        checks["completed_at"] = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )
        report = {
            "schema": "relationship-fitting-room-v43-browser-acceptance-v1",
            "browser": "Google Chrome headless through DevTools Protocol",
            "surface": "offline deterministic v42 integration in v43 workbench",
            "body_text_recorded_in_report": False,
            "checks": checks,
            "screenshots": screenshots,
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
    parser.add_argument("--base-url", default="http://127.0.0.1:8792")
    parser.add_argument("--chrome", type=Path, default=helpers.DEFAULT_CHROME)
    parser.add_argument("--output", type=Path, default=default_external_directory())
    parser.add_argument("--no-screenshots", action="store_true")
    args = parser.parse_args()
    report = run_acceptance(
        args.base_url.rstrip("/"),
        args.output,
        None if args.no_screenshots else args.output / "screenshots",
        args.chrome,
    )
    print(
        json.dumps(
            {
                "ok": report["checks"]["ok"],
                "case_a": report["checks"]["case_a"],
                "case_b": report["checks"]["case_b"],
                "detail": report["checks"]["detail"],
                "reload": report["checks"]["reload"],
                "viewports": {
                    name: {
                        "overflow": probe["horizontalOverflow"],
                        "clippedControls": len(probe["clippedControls"]),
                    }
                    for name, probe in report["checks"]["viewports"].items()
                },
                "screenshots": report["screenshots"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
