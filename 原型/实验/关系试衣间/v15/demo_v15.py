"""Generate deterministic offline artifacts for the v15 autonomous prototype."""

from __future__ import annotations

import json
from pathlib import Path

from simulator import TANG, branch_from_node, run_autonomous


HERE = Path(__file__).resolve().parent
ARTIFACTS = HERE / "artifacts"


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    root = run_autonomous("demo-root-v15")
    branch = branch_from_node(
        root,
        run_id="demo-branch-v15",
        from_node="N01",
        changes=[
            {
                "actor_id": TANG,
                "traits": {"fairness": 0.05, "generosity": 0.05},
            }
        ],
    )
    write_json(ARTIFACTS / "demo-root-v15.json", root.run)
    write_json(ARTIFACTS / "demo-branch-v15.json", branch.run)
    changed_nodes = []
    for root_node, branch_node in zip(root.run["nodes"], branch.run["nodes"]):
        if root_node != branch_node:
            changed_nodes.append(
                {
                    "node_id": branch_node["id"],
                    "time": branch_node["time_label"],
                    "root_status": root_node["outcome"]["status"],
                    "branch_status": branch_node["outcome"]["status"],
                }
            )
    summary = {
        "schema": "relationship-fitting-room-v15-demo-summary-v1",
        "offline": True,
        "external_model_calls": 0,
        "root_run_id": root.run["run_id"],
        "root_trace_sha256": root.run["trace_sha256"],
        "root": root.run["result"]["stats"],
        "branch": branch.run["result"]["stats"],
        "branch_parent": branch.run["parent"],
        "changed_after_branch": changed_nodes,
    }
    write_json(ARTIFACTS / "demo-summary-v15.json", summary)
    print(
        "v15 演示完成：",
        f"原轨迹 {len(root.run['nodes'])} 节点 / "
        f"{len(root.run['result']['simulated_arrangements'])} 条模拟内安排 / "
        f"{len(root.run['result']['pending_human_decisions'])} 条待本人确认；",
        f"分支 {len(branch.run['nodes'])} 节点 / "
        f"{len(branch.run['result']['simulated_arrangements'])} 条模拟内安排 / "
        f"{branch.run['result']['stats']['open_simulation_items']} 条开放事项；",
        "外部模型调用 0。",
    )


if __name__ == "__main__":
    main()
