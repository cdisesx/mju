from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import ToolError, atomic_json, load_json, run_command


def validate_plan(data):
    nodes = data.get("nodes", [])
    shots = {s["shot_id"]: s for s in data.get("shots", [])}
    problems = []
    node_ids = set()
    coverage = {}
    for node in nodes:
        nid = node.get("node_id", "<missing>")
        for key in ("node_id", "plan_version", "board_version", "coverage_shots", "duration_ms", "timeline",
                    "primary_critical_check", "required_inputs", "first_frame", "node_boundary", "clip_link", "intake"):
            if key not in node:
                problems.append(f"{nid}: 缺 {key}")
        if nid in node_ids:
            problems.append(f"节点重复: {nid}")
        node_ids.add(nid)
        for sid in node.get("coverage_shots", []):
            if sid not in shots:
                problems.append(f"{nid}: 覆盖未知镜头 {sid}")
            coverage.setdefault(sid, []).append(nid)
        expected_duration = sum(shots[sid]["duration_ms"] for sid in node.get("coverage_shots", []) if sid in shots)
        if node.get("duration_ms") != expected_duration:
            problems.append(f"{nid}: 节点时长 {node.get('duration_ms')} != 镜头合计 {expected_duration}")
        cursor = 0
        for idx, block in enumerate(node.get("timeline", [])):
            if block.get("start_ms") != cursor or block.get("end_ms", 0) <= block.get("start_ms", 0):
                problems.append(f"{nid}: 时间块 {idx} 不连续或无效")
            cursor = block.get("end_ms", cursor)
        if cursor != node.get("duration_ms"):
            problems.append(f"{nid}: 时间轴总长 {cursor} != {node.get('duration_ms')}")
        check = node.get("primary_critical_check")
        if not isinstance(check, dict) or not check.get("id") or not check.get("description"):
            problems.append(f"{nid}: 必须有且仅有一个有效 primary_critical_check")
        first = node.get("first_frame", {})
        if first.get("source") == "generated_node" and first.get("node_id") not in node_ids:
            problems.append(f"{nid}: 首帧依赖不存在或前向循环 {first.get('node_id')}")
        link = node.get("clip_link", {}).get("next_node")
        if link and link not in {n.get("node_id") for n in nodes}:
            problems.append(f"{nid}: 接链目标不存在 {link}")
    for sid in shots:
        if sid not in coverage:
            problems.append(f"镜头未覆盖: {sid}")
        elif len(coverage[sid]) != 1:
            problems.append(f"镜头重复覆盖: {sid} -> {coverage[sid]}")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("validate", nargs="?", default="validate")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    def execute():
        data = load_json(args.input)
        problems = validate_plan(data)
        report = {"status": "pass" if not problems else "fail", "node_count": len(data.get("nodes", [])),
                  "shot_count": len(data.get("shots", [])), "issues": problems}
        if args.out:
            atomic_json(args.out, report)
        if problems:
            raise ToolError("plan_invalid", f"节点校验失败 {len(problems)} 项", refs=[args.out] if args.out else [])
        return {"plan_status": "pass", "node_count": report["node_count"], "shot_count": report["shot_count"]}
    return run_command(execute)


if __name__ == "__main__":
    raise SystemExit(main())
