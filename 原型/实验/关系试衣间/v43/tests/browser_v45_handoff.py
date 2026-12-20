"""Chromium acceptance for a v45 injected case shown by the v43 workbench."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading


HERE = Path(__file__).resolve().parent
V43 = HERE.parent
V45 = V43.parent / "v45"
V29_BROWSER = V43.parent / "v29" / "tests" / "browser_v29.py"
for directory in (V43, V45):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))


def _helpers():
    spec = importlib.util.spec_from_file_location(
        "v29_browser_helpers_for_v45_handoff",
        V29_BROWSER,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load browser helpers")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TestCipher:
    def protect(self, plaintext: bytes, _entropy: bytes) -> bytes:
        return b"V45-BROWSER-" + bytes(value ^ 0x5A for value in plaintext)

    def unprotect(self, protected: bytes, _entropy: bytes) -> bytes:
        prefix = b"V45-BROWSER-"
        if not protected.startswith(prefix):
            raise ValueError("wrong test cipher")
        return bytes(value ^ 0x5A for value in protected[len(prefix):])


def main() -> int:
    helpers = _helpers()
    from local_server import make_server
    import run_v45
    from workbench_runtime import WorkbenchRuntime

    temporary = Path(tempfile.mkdtemp(prefix="v45-handoff-browser-"))
    chrome_profile = Path(tempfile.mkdtemp(prefix="v45-handoff-chrome-"))
    process = None
    page = None
    server = None
    thread = None
    try:
        run_v45.run_injected_rehearsal(
            temporary / "execution",
            cipher=TestCipher(),
        )
        database = temporary / "execution" / "v43.sqlite3"
        server = make_server(0, runtime=WorkbenchRuntime(database))
        url = f"http://127.0.0.1:{server.server_address[1]}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        process, port = helpers.launch_chrome(
            helpers.DEFAULT_CHROME,
            chrome_profile,
        )
        page = helpers.CdpPage(helpers.new_page(port, "about:blank"))
        page.viewport(1440, 1000)
        page.navigate(url)
        helpers.wait_for(
            lambda: page.evaluate(
                "document.querySelectorAll('#saved-cases .saved-item').length === 1 && "
                "document.querySelectorAll('#timeline .event-row').length === 16"
            ),
            timeout=30,
            description="v45 case opened in v43",
        )
        result = page.evaluate(
            """({
              mode: document.getElementById('mode-badge').textContent,
              truth: document.getElementById('truth-badge').textContent,
              pill: document.getElementById('case-mode-pill').textContent,
              meta: document.getElementById('case-meta').textContent,
              saved: document.querySelector('.saved-meta').textContent,
              cases: document.querySelectorAll('#saved-cases .saved-item').length,
              rows: document.querySelectorAll('#timeline .event-row').length,
              expressionLabels: Array.from(
                document.querySelectorAll(
                  '#timeline .event-row[data-mode="dialogue"] .script-chip'
                )
              ).map((node) => node.textContent),
              outcome: document.getElementById('outcome-overview').textContent,
            })"""
        )
        assert result["mode"] == "注入运输演练"
        assert "假运输响应" in result["truth"]
        assert result["pill"] == "v45 注入运输演练"
        assert "假运输响应" in result["meta"] or "注入运输演练表达" in result["meta"]
        assert "注入演练" in result["saved"]
        assert result["cases"] == 1
        assert result["rows"] == 16
        assert result["expressionLabels"] == [
            "注入运输演练表达"
        ] * 7
        assert "没有真实模型输出" not in result["outcome"]

        page.evaluate(
            """document.querySelector(
              '#timeline .event-row[data-mode="dialogue"]'
            ).click()"""
        )
        helpers.wait_for(
            lambda: page.evaluate(
                "document.getElementById('detail-dialog').open"
            ),
            description="injected dialogue detail",
        )
        detail = page.evaluate(
            "document.getElementById('detail-content').textContent"
        )
        assert "没有任何真实模型调用" in detail
        assert "real_model_output=false" in detail
        assert "v45_injected_transport_rehearsal" in detail
        failures = helpers.collect_runtime_failures(page)
        assert failures == []
        print(json.dumps({
            "ok": True,
            "cases": result["cases"],
            "rows": result["rows"],
            "mode": result["mode"],
            "truth": result["truth"],
            "expression_labels": result["expressionLabels"],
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
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=5)
        shutil.rmtree(chrome_profile, ignore_errors=True)
        shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
