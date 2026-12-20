"""Build deterministic offline v28 timeline-integration artifacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V20_ROOT = HERE.parent / "v20"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(V20_ROOT) not in sys.path:
    sys.path.append(str(V20_ROOT))

import engine as v20_engine  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    OfflineAtomEchoUtteranceGenerator,
    OfflineFaithfulUtteranceReviewer,
)
from timeline_presentation import (  # noqa: E402
    present_timeline,
    verify_natural_timeline_trace,
)


ARTIFACTS = HERE / "artifacts"
ARTIFACT_NAME = "offline-timeline-rehearsal-v1.json"


def _present(source_run: dict[str, object]) -> dict[str, object]:
    generator = OfflineAtomEchoUtteranceGenerator()
    reviewer = OfflineFaithfulUtteranceReviewer()
    presented = present_timeline(source_run, generator, reviewer)
    verify_natural_timeline_trace(presented)
    summary = presented["natural_presentation"]
    dialogue_count = summary["by_mode"]["dialogue"]
    if generator.snapshot()["generation_calls"] != dialogue_count:
        raise AssertionError("生成调用数与气泡数不一致")
    if reviewer.snapshot()["review_calls"] != dialogue_count:
        raise AssertionError("复核调用数与气泡数不一致")
    return presented


def _compact(presented: dict[str, object]) -> dict[str, object]:
    summary = presented["natural_presentation"]
    entries = presented["natural_timeline_entries"]
    return {
        "run_id": presented["run_id"],
        "source_trace_sha256": presented["source_trace_sha256"],
        "trace_sha256": presented["trace_sha256"],
        "stats": presented["result"]["stats"],
        "presentation_summary": summary,
        "timeline": entries,
        "open_items": presented["result"]["open_items"],
        "pending_human_decisions": presented["result"][
            "pending_human_decisions"
        ],
    }


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    root_artifact = v20_engine.run_autonomous("v28-offline-root")
    source_before = json.dumps(
        root_artifact.run,
        ensure_ascii=False,
        sort_keys=True,
    )
    root = _present(root_artifact.run)
    source_after = json.dumps(
        root_artifact.run,
        ensure_ascii=False,
        sort_keys=True,
    )
    if source_before != source_after:
        raise AssertionError("v28 呈现层不得修改 v20 源运行")

    branch_artifact = v20_engine.branch_from_node(
        root_artifact,
        run_id="v28-offline-branch-alternative",
        from_node="N01",
        changes=[
            {
                "actor_id": v20_engine.TANG,
                "traits": {"fairness": 0.85, "generosity": 0.85},
            }
        ],
    )
    branch = _present(branch_artifact.run)

    dialogue_bubbles = [
        entry["bubble_text"]
        for entry in root["natural_timeline_entries"]
        if entry["mode"] == "dialogue"
    ]
    if any(
        "这是本次宿舍模拟中的有限行动表达" in text
        for text in dialogue_bubbles
    ):
        raise AssertionError("旧主机尾句进入了 v28 人物气泡")

    report = {
        "schema": "relationship-fitting-room-v28-offline-rehearsal-v1",
        "offline": True,
        "real_network_calls": 0,
        "real_profile_or_key_access": False,
        "semantic_quality_established": False,
        "scripted_offline_generation_is_atom_echo": True,
        "source_run_unchanged": True,
        "root": _compact(root),
        "branch_from_n01": _compact(branch),
        "mechanism_invariants": {
            "root_nodes": len(root["nodes"]),
            "root_actions": sum(
                len(node["actions"]) for node in root["nodes"]
            ),
            "root_new_memories": root["result"]["stats"]["new_memories"],
            "root_pending_human_items": root["result"]["stats"][
                "pending_human_items"
            ],
            "branch_parent_run_id": branch["parent"]["run_id"],
            "branch_from_node": branch["parent"]["branch_from_node_id"],
            "v20_source_trace_verified": True,
            "v28_trace_verified": True,
        },
    }
    encoded = (
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    path = ARTIFACTS / ARTIFACT_NAME
    path.write_bytes(encoded)
    print(
        "v28 离线集成完成："
        f"{root['schema']}；"
        f"{root['natural_presentation']['by_mode']['dialogue']} 个气泡，"
        f"{root['natural_presentation']['by_mode']['host_record']} 条主机时间线记录；"
        f"分支 {len(branch['nodes'])} 节点；真实网络调用 0。"
    )
    print("artifact_sha256=" + hashlib.sha256(encoded).hexdigest().upper())


if __name__ == "__main__":
    main()
