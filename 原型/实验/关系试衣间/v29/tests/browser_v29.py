"""Real Chromium acceptance for the isolated v29 loopback workspace.

This script uses the Chrome DevTools Protocol directly so the project does not
need a Playwright or Selenium dependency. It writes screenshots and a compact
report under ``v29/artifacts/browser-v1``.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable
from urllib.request import Request, urlopen

from websockets.sync.client import connect


HERE = Path(__file__).resolve().parent
V29_ROOT = HERE.parent
DEFAULT_CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
DEFAULT_OUTPUT = V29_ROOT / "artifacts" / "browser-v1"


def wait_for(
    predicate: Callable[[], Any],
    *,
    timeout: float = 20.0,
    interval: float = 0.08,
    description: str = "condition",
) -> Any:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as error:  # The page may still be navigating.
            last_error = error
        time.sleep(interval)
    detail = f": {last_error}" if last_error else ""
    raise TimeoutError(f"timed out waiting for {description}{detail}")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


class CdpPage:
    def __init__(self, websocket_url: str) -> None:
        self.socket = connect(
            websocket_url,
            max_size=None,
            proxy=None,
            open_timeout=10,
            close_timeout=3,
        )
        self.next_id = 0
        self.events: list[dict[str, Any]] = []
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Network.enable")
        self.send("Log.enable")

    def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.next_id += 1
        request_id = self.next_id
        self.socket.send(
            json.dumps({"id": request_id, "method": method, "params": params or {}})
        )
        while True:
            message = json.loads(self.socket.recv())
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError(f"{method} failed: {message['error']}")
                return message.get("result", {})
            if "method" in message:
                self.events.append(message)

    def evaluate(self, expression: str) -> Any:
        result = self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": True,
                "returnByValue": True,
                "userGesture": True,
            },
        )
        if "exceptionDetails" in result:
            raise RuntimeError(
                f"browser evaluation failed: {result['exceptionDetails']}"
            )
        remote = result.get("result", {})
        if remote.get("subtype") == "error":
            raise RuntimeError(f"browser evaluation returned {remote}")
        return remote.get("value")

    def navigate(self, url: str) -> None:
        self.send("Page.navigate", {"url": url})
        wait_for(
            lambda: self.evaluate("document.readyState === 'complete'"),
            description="document load",
        )

    def reload(self) -> None:
        self.evaluate("window.__v29ReloadMarker = true")
        self.send("Page.reload", {"ignoreCache": True})
        time.sleep(0.2)
        wait_for(
            lambda: self.evaluate(
                "document.readyState === 'complete' && "
                "typeof window.lucide !== 'undefined' && "
                "!window.__v29ReloadMarker"
            ),
            description="reload",
        )

    def viewport(self, width: int, height: int) -> None:
        self.send(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": width,
                "height": height,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

    def screenshot(self, path: Path, *, full_page: bool = False) -> None:
        params: dict[str, Any] = {
            "format": "png",
            "fromSurface": True,
            "captureBeyondViewport": full_page,
        }
        if full_page:
            metrics = self.send("Page.getLayoutMetrics")
            content = metrics["cssContentSize"]
            params["clip"] = {
                "x": 0,
                "y": 0,
                "width": content["width"],
                "height": content["height"],
                "scale": 1,
            }
        result = self.send("Page.captureScreenshot", params)
        path.write_bytes(base64.b64decode(result["data"]))

    def close(self) -> None:
        self.socket.close()


def launch_chrome(chrome: Path, profile: Path) -> tuple[subprocess.Popen[bytes], int]:
    port = free_port()
    process = subprocess.Popen(
        [
            str(chrome),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            "--remote-allow-origins=*",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    wait_for(
        lambda: json.loads(
            urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1).read()
        ).get("webSocketDebuggerUrl"),
        timeout=15,
        description="Chrome DevTools endpoint",
    )
    return process, port


def new_page(port: int, url: str) -> str:
    request = Request(
        f"http://127.0.0.1:{port}/json/new?{url}",
        method="PUT",
    )
    payload = json.loads(urlopen(request, timeout=5).read())
    return str(payload["webSocketDebuggerUrl"])


def layout_probe(page: CdpPage) -> dict[str, Any]:
    return page.evaluate(
        r"""
        (() => {
          const visible = (el) => {
            const style = getComputedStyle(el);
            const rect = el.getBoundingClientRect();
            return style.display !== "none" && style.visibility !== "hidden"
              && Number(style.opacity) !== 0 && rect.width > 0 && rect.height > 0;
          };
          const controls = Array.from(document.querySelectorAll(
            "button, select, input, summary"
          )).filter(visible);
          const clippedControls = controls.filter((el) => {
            const rect = el.getBoundingClientRect();
            return rect.left < -0.5 || rect.right > innerWidth + 0.5
              || el.scrollWidth > el.clientWidth + 1
              || el.scrollHeight > el.clientHeight + 1;
          }).map((el) => ({
            tag: el.tagName,
            id: el.id,
            text: (el.textContent || "").trim().slice(0, 80),
            rect: el.getBoundingClientRect().toJSON(),
            scrollWidth: el.scrollWidth,
            clientWidth: el.clientWidth,
            scrollHeight: el.scrollHeight,
            clientHeight: el.clientHeight,
          }));
          const events = Array.from(document.querySelectorAll(
            "#timeline .event-row"
          )).filter(visible);
          const outOfBoundsEvents = events.filter((el) => {
            const rect = el.getBoundingClientRect();
            return rect.left < -0.5 || rect.right > innerWidth + 0.5;
          }).map((el) => ({
            action: el.dataset.actionId,
            text: (el.querySelector(".event-text")?.textContent || "").slice(0, 80),
            rect: el.getBoundingClientRect().toJSON(),
          }));
          return {
            viewport: { width: innerWidth, height: innerHeight },
            documentWidth: document.documentElement.scrollWidth,
            bodyWidth: document.body.scrollWidth,
            horizontalOverflow:
              document.documentElement.scrollWidth > innerWidth + 1,
            clippedControls,
            outOfBoundsEvents,
            visibleControls: controls.length,
            visibleEvents: events.length,
          };
        })()
        """
    )


def collect_runtime_failures(page: CdpPage) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    for event in page.events:
        method = event.get("method")
        params = event.get("params", {})
        if method == "Runtime.exceptionThrown":
            failures.append(
                {
                    "kind": "page_exception",
                    "text": params.get("exceptionDetails", {}).get("text", ""),
                }
            )
        elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            failures.append(
                {
                    "kind": "console_error",
                    "text": " ".join(
                        str(item.get("value", item.get("description", "")))
                        for item in params.get("args", [])
                    ),
                }
            )
        elif method == "Log.entryAdded" and params.get("entry", {}).get("level") == "error":
            entry = params["entry"]
            failures.append(
                {
                    "kind": "browser_log_error",
                    "text": entry.get("text", ""),
                    "source": entry.get("source", ""),
                }
            )
        elif method == "Network.loadingFailed":
            failures.append(
                {
                    "kind": "network_failure",
                    "text": params.get("errorText", ""),
                }
            )
        elif method == "Network.responseReceived":
            status = int(params.get("response", {}).get("status", 0))
            if status >= 400:
                failures.append(
                    {
                        "kind": "http_error",
                        "status": status,
                        "url": params.get("response", {}).get("url", ""),
                    }
                )
    return failures


def run_acceptance(base_url: str, output: Path, chrome: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="dormagent-v29-browser-"))
    process: subprocess.Popen[bytes] | None = None
    page: CdpPage | None = None
    checks: dict[str, Any] = {}
    try:
        process, port = launch_chrome(chrome, profile)
        page = CdpPage(new_page(port, "about:blank"))
        page.viewport(1440, 1000)
        page.navigate(base_url)
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('start-button') && "
                "document.getElementById('empty-view') && "
                "!document.getElementById('start-button').disabled"
            ),
            description="workspace ready",
        )
        initial = page.evaluate(
            "({saved: document.querySelectorAll('#saved-runs .saved-item').length, "
            "empty: !document.getElementById('empty-view').hidden})"
        )
        checks["initial_empty_workspace"] = bool(
            initial["saved"] == 0 and initial["empty"]
        )

        page.evaluate("document.getElementById('start-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .event-row').length === 20 && "
                "!document.getElementById('run-view').hidden && "
                "document.querySelectorAll('#saved-runs .saved-item').length === 1"
            ),
            timeout=30,
            description="20 root timeline entries",
        )
        root_state = page.evaluate(
            """({
              rowCount: document.querySelectorAll('#timeline .event-row').length,
              groupCount: document.querySelectorAll('#timeline .time-group').length,
              dialogueCount: document.querySelectorAll(
                '#timeline .event-row[data-mode="dialogue"]'
              ).length,
              hostCount: document.querySelectorAll(
                '#timeline .event-row[data-mode="host_record"]'
              ).length,
              timesComplete: Array.from(
                document.querySelectorAll('#timeline .event-row')
              ).every((row) => Boolean(row.dataset.timeLabel)),
              branchButtons: document.querySelectorAll('.branch-from-node').length,
              savedItems: document.querySelectorAll(
                '#saved-runs .saved-item'
              ).length,
              runKind: document.getElementById('run-kind').textContent,
            })"""
        )
        checks["root"] = root_state
        assert root_state["rowCount"] == 20
        assert root_state["groupCount"] == 12
        assert root_state["dialogueCount"] == 7
        assert root_state["hostCount"] == 13
        assert root_state["timesComplete"] is True
        assert root_state["branchButtons"] == 11
        assert root_state["savedItems"] == 1
        assert root_state["runKind"] == "根模拟"

        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(output / "root-desktop-1440x1000.png")
        page.screenshot(output / "root-desktop-full.png", full_page=True)
        desktop_layout = layout_probe(page)
        checks["desktop_1440_root_layout"] = desktop_layout
        assert desktop_layout["horizontalOverflow"] is False
        assert desktop_layout["clippedControls"] == []
        assert desktop_layout["outOfBoundsEvents"] == []

        page.evaluate("document.getElementById('mode-owner').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .owner-detail').length > 0 && "
                "document.getElementById('mode-owner').classList.contains('is-active')"
            ),
            description="owner details",
        )
        checks["owner_details"] = page.evaluate(
            """({
              count: document.querySelectorAll('#timeline .owner-detail').length,
              hasContract: Array.from(
                document.querySelectorAll('#timeline .owner-detail')
              ).some((node) => node.textContent.includes('结构化行动合同')),
              hasPrivateReason: Array.from(
                document.querySelectorAll('#timeline .owner-detail')
              ).some((node) => node.textContent.includes('行动者私有理由')),
            })"""
        )
        assert checks["owner_details"]["count"] >= 1
        assert checks["owner_details"]["hasContract"] is True
        assert checks["owner_details"]["hasPrivateReason"] is True
        page.evaluate("document.getElementById('mode-simple').click()")
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#timeline .owner-detail').length === 0"
            ),
            description="simple timeline restored",
        )

        page.evaluate("document.getElementById('replay-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('replay-button').getAttribute('aria-pressed') === 'true' && "
                "document.querySelectorAll('#timeline .event-row.is-current').length === 1 && "
                "document.getElementById('replay-progress').textContent.startsWith('1 / 20')"
            ),
            description="replay first action",
        )
        checks["replay_started"] = page.evaluate(
            """({
              progress: document.getElementById('replay-progress').textContent,
              currentTime: document.querySelector(
                '#timeline .event-row.is-current'
              ).dataset.timeLabel,
              label: document.getElementById('replay-label').textContent,
            })"""
        )
        page.evaluate("document.getElementById('replay-button').click()")
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('replay-button').getAttribute('aria-pressed') === 'false' && "
                "document.getElementById('replay-label').textContent === '重演时间线'"
            ),
            description="replay stop",
        )
        checks["replay_stopped"] = page.evaluate(
            "document.querySelectorAll('#timeline .event-row.is-current').length === 0"
        )
        assert checks["replay_stopped"] is True

        page.evaluate(
            "document.querySelector('.branch-from-node[data-node-id=\"N01\"]').click()"
        )
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('branch-dialog').open === true"
            ),
            description="branch dialog",
        )
        assert (
            page.evaluate(
                "document.getElementById('branch-context').textContent.includes('N01')"
            )
            is True
        )
        page.evaluate("document.getElementById('confirm-branch').click()")
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('run-kind').textContent === '重新推演分支' && "
                "document.querySelectorAll('#timeline .event-row').length === 21 && "
                "!document.getElementById('compare-band').hidden && "
                "document.querySelectorAll('#saved-runs .saved-item').length === 2"
            ),
            timeout=30,
            description="saved N01 branch",
        )
        branch_state = page.evaluate(
            """({
              rowCount: document.querySelectorAll('#timeline .event-row').length,
              compare: document.getElementById('compare-values').textContent,
              savedItems: document.querySelectorAll(
                '#saved-runs .saved-item'
              ).length,
              hasBackParent: !document.getElementById('back-parent').hidden,
              branchButtons: document.querySelectorAll('.branch-from-node').length,
            })"""
        )
        checks["branch"] = branch_state
        assert branch_state["rowCount"] == 21
        assert "20 → 21" in branch_state["compare"]
        assert branch_state["savedItems"] == 2
        assert branch_state["hasBackParent"] is True
        assert branch_state["branchButtons"] == 0
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(output / "branch-desktop-1440x1000.png")

        page.evaluate(
            """Array.from(document.querySelectorAll('#saved-runs .saved-item'))
              .find((item) => item.textContent.includes('根模拟')).click()"""
        )
        wait_for(
            lambda: page.evaluate(
                "document.getElementById('run-kind').textContent === '根模拟' && "
                "document.querySelectorAll('#timeline .event-row').length === 20"
            ),
            description="original root remains unchanged",
        )
        checks["root_preserved_after_branch"] = True

        page.reload()
        wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-runs .saved-item').length === 2 && "
                "!document.getElementById('run-view').hidden && "
                "document.querySelectorAll('#timeline .event-row').length > 0"
            ),
            timeout=30,
            description="saved timelines after reload",
        )
        checks["reload_restored"] = page.evaluate(
            """({
              savedItems: document.querySelectorAll(
                '#saved-runs .saved-item'
              ).length,
              rowCount: document.querySelectorAll('#timeline .event-row').length,
              runKind: document.getElementById('run-kind').textContent,
            })"""
        )
        assert checks["reload_restored"]["savedItems"] == 2

        viewport_checks: dict[str, Any] = {}
        for width, height, label in (
            (500, 920, "narrow_500"),
            (390, 844, "mobile_390"),
        ):
            page.viewport(width, height)
            time.sleep(0.25)
            page.evaluate("window.scrollTo(0, 0)")
            probe = layout_probe(page)
            viewport_checks[label] = probe
            assert probe["horizontalOverflow"] is False
            assert probe["clippedControls"] == []
            assert probe["outOfBoundsEvents"] == []
            page.screenshot(output / f"workspace-{label}.png")
        checks["viewports"] = viewport_checks

        failures = collect_runtime_failures(page)
        checks["runtime_failures"] = failures
        assert failures == []
        checks["ok"] = True
        checks["completed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        checks["base_url"] = base_url
        report = {
            "schema": "relationship-fitting-room-v29-browser-acceptance-v1",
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
    parser.add_argument("--base-url", default="http://127.0.0.1:8789")
    parser.add_argument("--chrome", type=Path, default=DEFAULT_CHROME)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    report = run_acceptance(args.base_url.rstrip("/"), args.output, args.chrome)
    print(
        json.dumps(
            {
                "ok": report["checks"]["ok"],
                "root": report["checks"]["root"],
                "branch": report["checks"]["branch"],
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
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"v29 browser acceptance failed: {error}", file=sys.stderr)
        raise
