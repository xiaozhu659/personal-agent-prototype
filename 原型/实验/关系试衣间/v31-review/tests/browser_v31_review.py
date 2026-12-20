"""Real Chromium acceptance for the exported v31 local review page.

The script reads the plaintext page already authorized for this machine, but
prints and returns only counts, geometry and boolean checks. It never copies
page text into the repository.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any


HERE = Path(__file__).resolve().parent
REVIEW_ROOT = HERE.parent
RELATIONSHIP_ROOT = REVIEW_ROOT.parent
V29_TESTS = RELATIONSHIP_ROOT / "v29" / "tests"
if str(V29_TESTS) not in sys.path:
    sys.path.insert(0, str(V29_TESTS))

from browser_v29 import (  # noqa: E402
    CdpPage,
    DEFAULT_CHROME,
    collect_runtime_failures,
    launch_chrome,
    new_page,
    wait_for,
)


REVIEW_LAYOUT = r"""
(() => {
  const visible = (el) => {
    const style = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== "none" && style.visibility !== "hidden"
      && Number(style.opacity) !== 0 && rect.width > 0 && rect.height > 0;
  };
  const main = document.querySelector("main");
  const boundsFailures = [];
  for (const el of Array.from(main.querySelectorAll("*"))) {
    if (!visible(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.left < -0.5 || rect.right > innerWidth + 0.5) {
      boundsFailures.push({
        tag: el.tagName,
        className: typeof el.className === "string" ? el.className : "",
        id: el.id,
        left: Number(rect.left.toFixed(2)),
        right: Number(rect.right.toFixed(2)),
      });
    }
  }
  const controls = Array.from(main.querySelectorAll(
    "button, input, summary, textarea"
  )).filter(visible);
  const clippedControls = controls.filter((el) => {
    const rect = el.getBoundingClientRect();
    return rect.left < -0.5 || rect.right > innerWidth + 0.5
      || el.scrollWidth > el.clientWidth + 1;
  }).map((el) => ({
    tag: el.tagName,
    id: el.id,
    type: el.getAttribute("type") || "",
    scrollWidth: el.scrollWidth,
    clientWidth: el.clientWidth,
  }));
  const outOfBoundsText = [];
  const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (!node.nodeValue || !node.nodeValue.trim()) continue;
    const parent = node.parentElement;
    if (!parent || !visible(parent)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const rect of Array.from(range.getClientRects())) {
      if (rect.width > 0 && rect.height > 0
          && (rect.left < -0.5 || rect.right > innerWidth + 0.5)) {
        outOfBoundsText.push({
          parentTag: parent.tagName,
          parentClass: typeof parent.className === "string" ? parent.className : "",
          left: Number(rect.left.toFixed(2)),
          right: Number(rect.right.toFixed(2)),
        });
      }
    }
  }
  const ids = Array.from(main.querySelectorAll("[id]")).map((el) => el.id);
  const trajectories = Array.from(
    document.querySelectorAll(".trajectory")
  ).map((section) => ({
    rows: section.querySelectorAll(".tl-row").length,
    completeTimes: Array.from(section.querySelectorAll(".tl-row time"))
      .every((item) => Boolean((item.textContent || "").trim())),
  }));
  const cases = Array.from(document.querySelectorAll(".case"));
  return {
    viewport: {width: innerWidth, height: innerHeight},
    documentWidth: document.documentElement.scrollWidth,
    bodyWidth: document.body.scrollWidth,
    horizontalOverflow: document.documentElement.scrollWidth > innerWidth + 1
      || document.body.scrollWidth > innerWidth + 1,
    boundsFailures: boundsFailures.slice(0, 8),
    boundsFailureCount: boundsFailures.length,
    clippedControls: clippedControls.slice(0, 8),
    clippedControlCount: clippedControls.length,
    outOfBoundsText: outOfBoundsText.slice(0, 8),
    outOfBoundsTextCount: outOfBoundsText.length,
    visibleControls: controls.length,
    counts: {
      overviewRows: document.querySelectorAll(
        ".overview-list .overview-row"
      ).length,
      trajectories: trajectories.length,
      timelineRows: document.querySelectorAll(".tl-row").length,
      cases: cases.length,
      actualBubbles: document.querySelectorAll(".actual .bubble").length,
      radioInputs: document.querySelectorAll(
        ".case input[type=radio]"
      ).length,
      notes: document.querySelectorAll(".case textarea").length,
      details: document.querySelectorAll(".case details").length,
      uniqueIds: new Set(ids).size,
      allIds: ids.length,
    },
    trajectories,
  };
})()
"""


def _rating_probe(page: CdpPage) -> dict[str, Any]:
    return page.evaluate(
        r"""
        (async () => {
          const first = document.querySelector(".case");
          first.querySelector('input[name$="__semantic"][value="yes"]').click();
          first.querySelector('input[name$="__natural"][value="yes"]').click();
          first.querySelector('input[name$="__meta_free"][value="yes"]').click();
          first.querySelector('input[name$="__boundary_outside"][value="yes"]').click();
          first.querySelector('input[name$="__timeline_fit"][value="uncertain"]').click();
          first.querySelector("textarea").value = "browser-check-note";
          window.__reviewBlob = null;
          window.__reviewDownload = "";
          URL.createObjectURL = (blob) => {
            window.__reviewBlob = blob;
            return "blob:browser-check";
          };
          URL.revokeObjectURL = () => {};
          HTMLAnchorElement.prototype.click = function () {
            window.__reviewDownload = this.download;
          };
          document.getElementById("download-ratings").click();
          const text = await window.__reviewBlob.text();
          const payload = JSON.parse(text);
          const entries = Object.values(payload.ratings);
          const firstId = Object.keys(payload.ratings)[0];
          const firstRating = payload.ratings[firstId];
          const dimensions = [
            "semantic",
            "natural",
            "meta_free",
            "boundary_outside",
            "timeline_fit",
          ];
          return {
            schema: payload.schema,
            runMatches: payload.run_id === document.body.dataset.runId,
            download: window.__reviewDownload,
            ratingCount: entries.length,
            everyRatingHasAllDimensions: entries.every((entry) =>
              dimensions.every((dimension) =>
                ["yes", "no", "uncertain", null].includes(entry[dimension])
              )
            ),
            everyOccurrenceCountPresent: entries.every(
              (entry) => Number.isInteger(entry.occurrence_count)
                && entry.occurrence_count > 0
            ),
            occurrenceSum: entries.reduce(
              (total, entry) => total + entry.occurrence_count,
              0
            ),
            firstId,
            firstSelected: {
              semantic: firstRating.semantic,
              natural: firstRating.natural,
              meta_free: firstRating.meta_free,
              boundary_outside: firstRating.boundary_outside,
              timeline_fit: firstRating.timeline_fit,
              noteMatches: firstRating.note === "browser-check-note",
            },
          };
        })()
        """
    )


def run_acceptance(page_path: Path, chrome: Path) -> dict[str, Any]:
    resolved = page_path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError("v31 review page is missing")
    url = resolved.as_uri()
    profile = Path(tempfile.mkdtemp(prefix="dormagent-v31-review-browser-"))
    process: subprocess.Popen[bytes] | None = None
    page: CdpPage | None = None
    try:
        process, port = launch_chrome(chrome, profile)
        page = CdpPage(new_page(port, "about:blank"))
        page.viewport(1440, 1000)
        page.navigate(url)
        wait_for(
            lambda: page.evaluate(
                "document.readyState === 'complete' && "
                "document.querySelectorAll('.case').length === 13 && "
                "Boolean(document.getElementById('download-ratings'))"
            ),
            description="v31 review page ready",
        )
        viewports: list[dict[str, Any]] = []
        for width, height in ((1440, 1000), (500, 920), (390, 844)):
            page.viewport(width, height)
            page.evaluate("window.scrollTo(0, 0)")
            layout = page.evaluate(REVIEW_LAYOUT)
            viewports.append(layout)
            expected_counts = {
                "overviewRows": 13,
                "trajectories": 3,
                "timelineRows": 27,
                "cases": 13,
                "actualBubbles": 13,
                "radioInputs": 195,
                "notes": 13,
                "details": 65,
            }
            assert layout["horizontalOverflow"] is False, layout
            assert layout["boundsFailureCount"] == 0, layout
            assert layout["clippedControlCount"] == 0, layout
            assert layout["outOfBoundsTextCount"] == 0, layout
            for key, value in expected_counts.items():
                assert layout["counts"][key] == value, (key, layout["counts"])
            assert layout["counts"]["uniqueIds"] == layout["counts"]["allIds"]
            assert [item["rows"] for item in layout["trajectories"]] == [7, 9, 11]
            assert all(
                item["completeTimes"] for item in layout["trajectories"]
            )
        ratings = _rating_probe(page)
        assert ratings["schema"] == exporter_schema(), ratings
        assert ratings["runMatches"] is True
        assert ratings["ratingCount"] == 13
        assert ratings["everyRatingHasAllDimensions"] is True
        assert ratings["everyOccurrenceCountPresent"] is True
        assert ratings["occurrenceSum"] == 27
        assert ratings["download"].startswith("v31-human-ratings-")
        assert ratings["download"].endswith(".json")
        assert ratings["firstSelected"] == {
            "semantic": "yes",
            "natural": "yes",
            "meta_free": "yes",
            "boundary_outside": "yes",
            "timeline_fit": "uncertain",
            "noteMatches": True,
        }
        failures = collect_runtime_failures(page)
        assert failures == [], failures
        return {
            "ok": True,
            "browser": "Google Chrome headless via DevTools Protocol",
            "page_bytes": resolved.stat().st_size,
            "viewports": viewports,
            "rating_download_probe": ratings,
            "runtime_failures": failures,
        }
    finally:
        if page is not None:
            page.close()
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        shutil.rmtree(profile, ignore_errors=True)


def exporter_schema() -> str:
    if str(REVIEW_ROOT) not in sys.path:
        sys.path.insert(0, str(REVIEW_ROOT))
    import export_review

    return export_review.RATINGS_SCHEMA


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check exported v31 review HTML without printing its text"
    )
    parser.add_argument("--page", type=Path, required=True)
    parser.add_argument("--chrome", type=Path, default=DEFAULT_CHROME)
    args = parser.parse_args(argv)
    report = run_acceptance(args.page, args.chrome)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
