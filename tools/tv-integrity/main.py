from pathlib import Path
import argparse
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import ToolError, atomic_json, digest, load_json, minimal_diff, run_command, text_hash

# 回读的 prompt 里常混入零宽字符，不先剥掉正则全落空，会误判「零引用」（2026-11-29 实测）
ZERO_WIDTH = dict.fromkeys(map(ord, "\u2060\u200b\u200c\u200d\ufeff"))
MIXED_PLACEHOLDER = re.compile(r"\{\{\s*Mixed\s+\d+\s*\}\}")



def cmd_plan(args):
    plan = load_json(args.input)
    space_id = plan.get("space_id")
    if not space_id:
        raise ToolError("space_unconfigured",
                        "CanvasPlan 缺 space_id：一个项目只有一个空间，必须取自 project.yaml 的 canvas_policy.libtv_space.space_id，不许新建")
    if not str(space_id).isdigit():
        raise ToolError("space_invalid", f"space_id 必须是数字串，当前 {space_id!r}（不要把 folder id 当 spaceId）")
    spacing = plan.get("spacing", {})
    for key in ("min_x", "min_y", "origin_x", "origin_y", "columns"):
        if key not in spacing:
            raise ToolError("spacing_unconfigured", f"布局缺 spacing.{key}，不采用默认像素")
    if spacing["columns"] <= 0:
        raise ToolError("spacing_invalid", "columns 必须大于 0")
    x, y = spacing["origin_x"], spacing["origin_y"]
    row_height = 0
    nodes = []
    for idx, raw in enumerate(plan.get("nodes", [])):
        node = dict(raw)
        for key in ("id", "width", "height"):
            if key not in node:
                raise ToolError("geometry_missing", f"节点缺真实 {key}: {node.get('id')}")
        if node["width"] <= 0 or node["height"] <= 0:
            raise ToolError("geometry_invalid", f"节点尺寸无效: {node['id']}")
        if "x" not in node or "y" not in node:
            if idx and idx % spacing["columns"] == 0:
                x = spacing["origin_x"]
                y += row_height + spacing["min_y"]
                row_height = 0
            node["x"], node["y"] = x, y
            x += node["width"] + spacing["min_x"]
            row_height = max(row_height, node["height"])
        nodes.append(node)
    result = {**plan, "nodes": nodes, "plan_only": True, "external_write": False}
    atomic_json(args.out, result)
    return {"canvas_id": plan.get("canvas_id"), "node_count": len(nodes), "plan_only": True,
            "layout_plan": str(Path(args.out).resolve())}


def check_geometry(nodes, spacing):
    overlaps = []
    violations = []
    for i, a in enumerate(nodes):
        for b in nodes[i + 1:]:
            for node in (a, b):
                for key in ("id", "x", "y", "width", "height"):
                    if key not in node:
                        raise ToolError("geometry_missing", f"节点缺 {key}: {node.get('id')}")
            ar, ab = a["x"] + a["width"], a["y"] + a["height"]
            br, bb = b["x"] + b["width"], b["y"] + b["height"]
            ox = min(ar, br) - max(a["x"], b["x"])
            oy = min(ab, bb) - max(a["y"], b["y"])
            if ox > 0 and oy > 0:
                overlaps.append({"a": a["id"], "b": b["id"], "overlap_x": ox, "overlap_y": oy})
                continue
            gx = max(a["x"], b["x"]) - min(ar, br)
            gy = max(a["y"], b["y"]) - min(ab, bb)
            if oy > 0 and 0 <= gx < spacing["min_x"]:
                violations.append({"axis": "x", "a": a["id"], "b": b["id"], "gap": gx, "required": spacing["min_x"]})
            if ox > 0 and 0 <= gy < spacing["min_y"]:
                violations.append({"axis": "y", "a": a["id"], "b": b["id"], "gap": gy, "required": spacing["min_y"]})
    return overlaps, violations



def check_density(nodes, spacing, edges=None, row_factor=1.5, group_factor=2.0, edge_limit=900.0):
    """密度三查：组内不留空行、组间不另起一片、引用边不跨屏。只在节点带 group 或给了 edges 时生效。"""
    problems = []
    min_y = spacing.get("min_y", 0)
    groups = {}
    for node in nodes:
        label = node.get("group")
        if label is not None:
            groups.setdefault(label, []).append(node)
    if groups and min_y > 0:
        for label, items in groups.items():
            rows = {}
            for node in items:
                rows.setdefault(node["y"], []).append(node)
            ys = sorted(rows)
            for a, b in zip(ys, ys[1:]):
                row_h = max(n["height"] for n in rows[a])
                gap = b - (a + row_h)
                limit = min_y * row_factor
                if gap > limit:
                    problems.append({"kind": "intra_group_gap", "group": label,
                                     "from_y": a, "to_y": b, "gap": gap, "limit": round(limit, 1)})
        boxes = {label: (min(n["y"] for n in items), max(n["y"] + n["height"] for n in items))
                 for label, items in groups.items()}
        order = sorted(boxes, key=lambda key: boxes[key][0])
        for a, b in zip(order, order[1:]):
            gap = boxes[b][0] - boxes[a][1]
            limit = min_y * group_factor
            if gap > limit:
                problems.append({"kind": "inter_group_gap", "from": a, "to": b,
                                 "gap": gap, "limit": round(limit, 1)})
    if edges:
        centers = {n["id"]: (n["x"] + n["width"] / 2.0, n["y"] + n["height"] / 2.0) for n in nodes}
        lengths = []
        for pair in edges:
            if len(pair) < 2:
                continue
            a, b = pair[0], pair[1]
            if a in centers and b in centers:
                dx = centers[a][0] - centers[b][0]
                dy = centers[a][1] - centers[b][1]
                lengths.append((dx * dx + dy * dy) ** 0.5)
        if lengths:
            lengths.sort()
            median = lengths[len(lengths) // 2]
            if median > edge_limit:
                problems.append({"kind": "edge_too_long", "median_edge": round(median, 1),
                                 "limit": edge_limit})
    return problems

def cmd_check(args):
    data = load_json(args.input)
    spacing = data.get("spacing", {})
    if "min_x" not in spacing or "min_y" not in spacing:
        raise ToolError("spacing_unconfigured", "check-layout 需要显式 min_x/min_y")
    overlaps, violations = check_geometry(data.get("nodes", []), spacing)
    density = check_density(data.get("nodes", []), spacing, data.get("edges"))
    passed = not overlaps and not violations and not density
    report = {"canvas_ref": data.get("canvas_id"), "status": "pass" if passed else "fail",
              "overlaps": overlaps, "spacing_violations": violations,
              "density_violations": density,
              "measured_size_refs": [{"id": n["id"], "width": n["width"], "height": n["height"]} for n in data.get("nodes", [])]}
    atomic_json(args.out, report)
    return {"layout_status": report["status"], "overlap_count": len(overlaps), "spacing_violation_count": len(violations),
            "density_violation_count": len(density),
            "report": str(Path(args.out).resolve())}


def cmd_text(args):
    data = load_json(args.input)
    for key in ("source_text", "expected_text", "actual_text"):
        if key not in data:
            raise ToolError("text_missing", f"verify-text 缺 {key}")
    expected_hash = text_hash(data["expected_text"])
    actual_hash = text_hash(data["actual_text"])
    expected_refs = data.get("expected_reference_order", data.get("reference_order", []))
    actual_refs = data.get("actual_reference_order", data.get("reference_order", []))
    refs_match = expected_refs == actual_refs
    bindings_match = data.get("expected_bindings", []) == data.get("actual_bindings", [])
    # 手写编号的铁证：`{{Mixed n}}` 只由「人手写编号」产生，服务端写 {{Node id}} 只会回写 Image/Audio。
    # 它与 Image/Audio 是两套编号，看着对、落盘错、不报错 —— 所以出现即判不通过（2026-11-29 事故）。
    mixed_hits = MIXED_PLACEHOLDER.findall(str(data["actual_text"]).translate(ZERO_WIDTH))
    placeholder_status = "fail" if mixed_hits else "pass"
    status = "match" if expected_hash == actual_hash and refs_match and bindings_match and not mixed_hits else "mismatch"
    report = {"source_text_hash": text_hash(data["source_text"]), "expected_render_hash": expected_hash,
              "actual_render_hash": actual_hash, "reference_order_hash": digest(actual_refs), "status": status,
              "reference_order_match": refs_match, "bindings_match": bindings_match,
              "placeholder_status": placeholder_status, "mixed_placeholders": mixed_hits,
              "minimal_diff": [] if status == "match" else minimal_diff(data["expected_text"], data["actual_text"])}
    atomic_json(args.out, report)
    return {"text_status": status, "expected_render_hash": expected_hash, "actual_render_hash": actual_hash,
            "reference_order_match": refs_match, "bindings_match": bindings_match,
            "placeholder_status": placeholder_status, "mixed_placeholder_count": len(mixed_hits),
            "report": str(Path(args.out).resolve())}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("plan-layout")
    sp.add_argument("--input", required=True)
    sp.add_argument("--out", required=True)
    sp = sub.add_parser("check-layout")
    sp.add_argument("--input", required=True)
    sp.add_argument("--out", required=True)
    sp = sub.add_parser("verify-text")
    sp.add_argument("--input", required=True)
    sp.add_argument("--out", required=True)
    args = parser.parse_args()
    handlers = {"plan-layout": cmd_plan, "check-layout": cmd_check, "verify-text": cmd_text}
    return run_command(lambda: handlers[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
