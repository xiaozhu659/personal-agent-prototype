"""Generate deterministic offline artifacts for the v16 planning prototype."""

from __future__ import annotations

import json
from pathlib import Path

from engine import TANG, branch_from_node, run_autonomous


HERE = Path(__file__).resolve().parent
ARTIFACTS = HERE / "artifacts"


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    root = run_autonomous("demo-root-v16", {"seed": 15})
    branch = branch_from_node(
        root,
        run_id="demo-branch-v16",
        from_node="N01",
        changes=[
            {
                "actor_id": TANG,
                "traits": {"fairness": 0.05, "generosity": 0.05},
            }
        ],
    )
    write_json(ARTIFACTS / "demo-root-v16.json", root.run)
    write_json(ARTIFACTS / "demo-branch-v16.json", branch.run)
    changed_nodes = []
    for index, branch_node in enumerate(branch.run["nodes"][1:], start=1):
        root_node = root.run["nodes"][index] if index < len(root.run["nodes"]) else None
        if root_node != branch_node:
            changed_nodes.append(
                {
                    "node_id": branch_node["id"],
                    "time": branch_node["time_label"],
                    "root_status": root_node["outcome"]["status"] if root_node else None,
                    "branch_status": branch_node["outcome"]["status"],
                }
            )
    summary = {
        "schema": "relationship-fitting-room-v16-demo-summary-v1",
        "offline": True,
        "external_model_calls": 0,
        "root_run_id": root.run["run_id"],
        "root_trace_sha256": root.run["trace_sha256"],
        "root": root.run["result"]["stats"],
        "root_external_calendar": root.run["external_calendar"],
        "branch": branch.run["result"]["stats"],
        "branch_parent": branch.run["parent"],
        "changed_after_branch": changed_nodes,
    }
    write_json(ARTIFACTS / "demo-summary-v16.json", summary)
    print(
        "v16 演示完成：",
        f"原轨迹 {len(root.run['nodes'])} 节点 / "
        f"{root.run['result']['stats']['planned_days']} 天自主计划 / "
        f"{len(root.run['result']['simulated_arrangements'])} 条模拟内安排；",
        f"分支 {len(branch.run['nodes'])} 节点 / "
        f"{branch.run['result']['stats']['open_simulation_items']} 条开放事项；",
        "外部模型调用 0。",
    )


if __name__ == "__main__":
    main()
