"""Real Chrome acceptance for the v67 offline branch workbench."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading


HERE = Path(__file__).resolve().parent
V67_ROOT = HERE.parent
RELATIONSHIP = V67_ROOT.parent
for directory in (RELATIONSHIP,):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))


def _load_helpers():
    path = RELATIONSHIP / "v29" / "tests" / "browser_v29.py"
    spec = importlib.util.spec_from_file_location("v67_browser_helpers", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load browser helpers")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


helpers = _load_helpers()

from v67.branch_runtime import BranchRuntime, SAMPLE_CONDITION  # noqa: E402
from v67.server import make_server  # noqa: E402


LAYOUT_PROBE = r"""
(() => {
  const visible = (el) => {
    const style = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== "none" && style.visibility !== "hidden"
      && rect.width > 0 && rect.height > 0;
  };
  const elements = Array.from(document.querySelectorAll(
    "button, textarea, .timeline-item, .condition-summary, .badge, h1, h2, h3"
  )).filter(visible);
  const overflow = elements.filter((el) => {
    const rect = el.getBoundingClientRect();
    return rect.left < -0.5 || rect.right > innerWidth + 0.5
      || el.scrollWidth > el.clientWidth + 1;
  }).map((el) => ({
    tag: el.tagName,
    id: el.id,
    className: el.className,
    text: (el.textContent || "").trim().slice(0, 60),
    left: el.getBoundingClientRect().left,
    right: el.getBoundingClientRect().right,
    clientWidth: el.clientWidth,
    scrollWidth: el.scrollWidth
  }));
  return {
    innerWidth,
    innerHeight,
    scrollWidth: document.documentElement.scrollWidth,
    pageHeight: document.documentElement.scrollHeight,
    overflow,
    branchVisible: !document.getElementById("branch-view").hidden,
    parentTimeline: document.querySelectorAll("#parent-timeline .timeline-item").length,
    childTimeline: document.querySelectorAll("#child-timeline .timeline-item").length,
    changedItems: document.querySelectorAll("#child-timeline .changed").length,
    fixtureBadge: document.querySelector(".fixture-badge").textContent.trim(),
    realCalls: document.getElementById("real-calls").textContent.trim(),
    branchId: document.getElementById("branch-id-label").textContent.trim(),
    childText: document.getElementById("child-timeline").textContent
  };
})()
"""


def run_acceptance(output: Path, chrome: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="v67-browser-") as temp:
        temp_root = Path(temp)
        runtime = BranchRuntime(
            branch_database_path=temp_root / "branches.sqlite3",
        )
        server = make_server(0, runtime=runtime)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        process = None
        page = None
        try:
            process, debug_port = helpers.launch_chrome(
                chrome,
                temp_root / "chrome-profile",
            )
            page = helpers.CdpPage(
                helpers.new_page(debug_port, f"http://127.0.0.1:{port}/")
            )
            page.navigate(f"http://127.0.0.1:{port}/")
            helpers.wait_for(
                lambda: "公开条件" in page.evaluate(
                    "document.getElementById('parent-title').textContent"
                ),
                description="parent case",
            )
            page.evaluate(
                """(() => {
                  const input = document.getElementById("condition-input");
                  input.value = %s;
                  input.dispatchEvent(new Event("input", {bubbles: true}));
                  return input.value.length;
                })()"""
                % json.dumps(SAMPLE_CONDITION, ensure_ascii=False)
            )
            page.evaluate("document.getElementById('run-button').click()")
            helpers.wait_for(
                lambda: page.evaluate(
                    "!document.getElementById('branch-view').hidden && "
                    "document.getElementById('branch-id-label').textContent"
                    ".startsWith('V67BR-')"
                ),
                timeout=25,
                description="offline child branch",
            )
            observations = {}
            for name, width, height in (
                ("desktop-1440x1200", 1440, 1200),
                ("mobile-390x844", 390, 844),
            ):
                page.viewport(width, height)
                layout = helpers.wait_for(
                    lambda: page.evaluate(LAYOUT_PROBE),
                    description=f"{name} layout",
                )
                page.screenshot(
                    output / f"{name}.png",
                    full_page=True,
                )
                observations[name] = layout
            failures = helpers.collect_runtime_failures(page)
        finally:
            if page is not None:
                page.close()
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except Exception:
                    process.kill()
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
    checks = {
        "desktop_no_horizontal_overflow": (
            observations["desktop-1440x1200"]["scrollWidth"]
            == observations["desktop-1440x1200"]["innerWidth"]
        ),
        "mobile_no_horizontal_overflow": (
            observations["mobile-390x844"]["scrollWidth"]
            == observations["mobile-390x844"]["innerWidth"]
        ),
        "desktop_no_element_overflow": not observations[
            "desktop-1440x1200"
        ]["overflow"],
        "mobile_no_element_overflow": not observations[
            "mobile-390x844"
        ]["overflow"],
        "both_timelines_visible": all(
            item["parentTimeline"] == 7 and item["childTimeline"] == 7
            for item in observations.values()
        ),
        "changed_bubble_marked": all(
            item["changedItems"] >= 1 for item in observations.values()
        ),
        "fixture_marked": all(
            "离线夹具" in item["fixtureBadge"]
            and item["realCalls"] == "0"
            for item in observations.values()
        ),
        "new_condition_in_child_timeline": all(
            SAMPLE_CONDITION in item["childText"]
            for item in observations.values()
        ),
        "no_runtime_failures": not failures,
    }
    report = {
        "ok": all(checks.values()),
        "checks": checks,
        "observations": observations,
        "runtime_failures": failures,
        "screenshots": [
            str(output / "desktop-1440x1200.png"),
            str(output / "mobile-390x844.png"),
        ],
    }
    (output / "acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=V67_ROOT / "artifacts" / "browser-v1",
    )
    parser.add_argument(
        "--chrome",
        type=Path,
        default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    )
    args = parser.parse_args()
    report = run_acceptance(args.output, args.chrome)
    print(json.dumps({
        "ok": report["ok"],
        "checks": report["checks"],
        "runtime_failure_count": len(report["runtime_failures"]),
        "screenshots": report["screenshots"],
    }, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
