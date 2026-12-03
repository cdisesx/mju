from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import ToolError, atomic_json, load_structured, run_command


# ---------------------------------------------------------------- 节点规划校验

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


# ---------------------------------------------------------------- 模型选择门

ASSET_USAGES = {"r", "c", "x", "m", "l", "s", "p", "f", "u", "asset",
                "character", "scene", "prop", "effect", "style"}


def extract_preferences(data):
    """接受完整 project 配置（含 runtime.model_preferences）或 model_preferences 段本身。"""
    if not isinstance(data, dict):
        return {}
    runtime = data.get("runtime")
    if isinstance(runtime, dict) and "model_preferences" in runtime:
        data = runtime.get("model_preferences") or {}
    return data if isinstance(data, dict) else {}


def normalize_prefs(data):
    raw = extract_preferences(data)
    defaults_raw = raw.get("defaults") if isinstance(raw.get("defaults"), dict) else {}
    defaults = {}
    for key, value in defaults_raw.items():
        if value:
            defaults[str(key)] = str(value)
    allowed_raw = raw.get("allowed") if isinstance(raw.get("allowed"), list) else []
    return {
        "enforce": bool(raw.get("enforce", False)),
        "allowed": [str(x) for x in allowed_raw if x],
        "defaults": defaults,
        "parameters": raw.get("parameters") if isinstance(raw.get("parameters"), dict) else {},
    }


def normalize_usage(usage, node_type=None):
    u = str(usage or "").strip().lower()
    if u in ("kf", "keyframe"):
        return "kf"
    if u == "video":
        return "video"
    if u in ("image", "img", "picture"):
        return "image"
    if u in ASSET_USAGES:
        return "asset"
    if u:
        return u  # 允许项目自定义用途键，直接查 defaults
    return node_type if node_type in ("image", "video") else "default"


def default_candidates(usage, node_type):
    """用途 → defaults 键的回退顺序。KF/资产图都属于图片，可退到 image 兜底。"""
    u = normalize_usage(usage, node_type)
    keys = []
    if u and u != "default":
        keys.append(u)
    if u in ("kf", "asset") and "image" not in keys:
        keys.append("image")
    if node_type in ("image", "video") and node_type not in keys:
        keys.append(node_type)
    keys.append("default")
    return keys


def pick_default(defaults, usage, node_type):
    for key in default_candidates(usage, node_type):
        if defaults.get(key):
            return defaults[key], f"default:{key}"
    return None, None


def node_id(node):
    return node.get("node_id") or node.get("id") or "<missing>"


def node_type_of(node):
    value = node.get("node_type") or node.get("type")
    return str(value) if value else None


def node_params(node):
    params = node.get("parameters") or node.get("params") or {}
    return params if isinstance(params, dict) else {}


def normalize_nodes(data):
    if data is None:
        return []
    if isinstance(data, list):
        return [n for n in data if isinstance(n, dict)]
    if isinstance(data, dict):
        for key in ("node_specs", "nodes"):
            if isinstance(data.get(key), list):
                return [n for n in data[key] if isinstance(n, dict)]
        if data.get("node_id") or data.get("id"):
            return [data]
    return []


def normalize_id_list(value):
    if not isinstance(value, list):
        return None
    result = set()
    for item in value:
        if isinstance(item, str):
            result.add(item)
        elif isinstance(item, dict):
            ident = item.get("node_id") or item.get("id")
            if ident:
                result.add(str(ident))
        elif item is not None:
            result.add(str(item))
    return result


def capability_modes(cap):
    modes = set()
    for mode in cap.get("supported_modes") or []:
        if isinstance(mode, str):
            modes.add(mode)
        elif isinstance(mode, dict):
            for key in ("mode", "name", "id", "semantic_mode"):
                value = mode.get(key)
                if isinstance(value, str):
                    modes.add(value)
    return modes


def check_capability(cap, *, model, node_type, semantic_mode, params, where, issues):
    """只校验 CapabilityProfile 中有明确结构的字段；单位/字段不明确时跳过，避免误报。"""
    if not cap:
        return
    cap_model = cap.get("model")
    if model and cap_model and str(model) != str(cap_model):
        issues.append(
            f"capability_model_mismatch: {where} 使用模型 {model}，但 CapabilityProfile 属于 "
            f"{cap_model}；请用 get_model({model}) 重新读取该模型契约")
    cap_type = cap.get("node_type")
    if node_type and cap_type and str(node_type) != str(cap_type):
        issues.append(
            f"capability_node_type_mismatch: {where} 节点类型 {node_type} 与契约 {cap_type} 不一致")
    modes = capability_modes(cap)
    if semantic_mode and modes and str(semantic_mode) not in modes:
        issues.append(
            f"unsupported_mode: {where} semantic_mode={semantic_mode} 不在 {cap_model or '该模型'} "
            f"支持集合 {sorted(modes)}")

    params = params if isinstance(params, dict) else {}
    domain = cap.get("duration_domain") if isinstance(cap.get("duration_domain"), dict) else {}

    duration_ms = params.get("duration_ms")
    if isinstance(duration_ms, (int, float)) and not isinstance(duration_ms, bool):
        low, high = domain.get("min_ms"), domain.get("max_ms")
        if ((low is not None and duration_ms < low) or
                (high is not None and duration_ms > high)):
            issues.append(
                f"duration_out_of_domain: {where} duration_ms={duration_ms} 超出契约区间 "
                f"[{low}, {high}]")
    elif str(domain.get("unit") or cap.get("duration_unit") or "").lower() == "s":
        duration_s = params.get("duration")
        low = domain.get("min_s", domain.get("min"))
        high = domain.get("max_s", domain.get("max"))
        if isinstance(duration_s, (int, float)) and not isinstance(duration_s, bool):
            if ((low is not None and duration_s < low) or
                    (high is not None and duration_s > high)):
                issues.append(
                    f"duration_out_of_domain: {where} duration={duration_s}s 超出契约区间 "
                    f"[{low}, {high}]s")

    limits = cap.get("reference_limits") if isinstance(cap.get("reference_limits"), dict) else {}
    max_refs = limits.get("max_refs") or limits.get("max")
    count = None
    if isinstance(params.get("reference_count"), int):
        count = params["reference_count"]
    else:
        for key in ("reference_images", "refs", "leftEnsure"):
            value = params.get(key)
            if isinstance(value, list):
                count = len(value)
                break
    if max_refs and count is not None and count > max_refs:
        issues.append(
            f"too_many_references: {where} 参考条目数 {count} 超过契约上限 {max_refs}；"
            "按 U→P→群像→L 顺序砍，人物 C/背景 S/首帧 KF 不砍")


def evaluate_models(*, prefs_raw=None, nodes_raw=None, authorization=None, capability=None,
                    usage=None, model=None, node_type=None, semantic_mode=None):
    prefs = normalize_prefs(prefs_raw)
    allowed, enforce, defaults = prefs["allowed"], prefs["enforce"], prefs["defaults"]
    auth = authorization if isinstance(authorization, dict) else None
    cap = capability if isinstance(capability, dict) else None
    nodes = normalize_nodes(nodes_raw)

    issues, warnings, resolved = [], [], []
    auth_model = auth.get("model") if auth else None
    approved = normalize_id_list(auth.get("approved_node_ids")) if auth else None

    def allow_check(chosen, where):
        if chosen and allowed and str(chosen) not in allowed:
            issues.append(
                f"model_not_allowed: {where} 模型 {chosen} 不在 runtime.model_preferences.allowed "
                f"白名单 {allowed}")

    def resolve_model(explicit, use, ntype):
        # 优先级：节点/命令行显式 model ＞ 批次授权 model ＞ 项目 defaults ＞ 空。
        if explicit:
            return explicit, "explicit"
        if auth_model:
            return auth_model, "authorization"
        picked, source = pick_default(defaults, use, ntype)
        if picked:
            return picked, source
        return None, None

    def missing_issue(ident):
        msg = f"{ident}: 未确定模型（显式 model、批次授权、defaults 均为空）"
        if enforce:
            issues.append("model_unresolved: " + msg + "，且 model_preferences.enforce=true")
        else:
            warnings.append("model_unconfigured: " + msg +
                            "；非 enforce 模式，请按 get_model 的 CapabilityProfile 显式选模")

    if nodes:
        for node in nodes:
            ident = str(node_id(node))
            ntype = node_type_of(node) or node_type
            use = node.get("model_usage") or node.get("usage") or usage
            params = node_params(node)
            mode = node.get("semantic_mode") or semantic_mode
            explicit = node.get("model")
            chosen, source = resolve_model(explicit, use, ntype)
            if not chosen:
                missing_issue(ident)
            else:
                allow_check(chosen, ident)
            # 只有节点显式声明了模型，才与批次授权比对；授权模型本身是未声明节点的兜底。
            if auth and explicit and auth_model and str(explicit) != str(auth_model):
                issues.append(
                    f"authorization_model_mismatch: {ident} 显式模型 {explicit} 与批次授权 model "
                    f"{auth_model} 不一致（一批一模型）")
            if auth and approved is not None and ident not in approved:
                issues.append(
                    f"node_not_approved: {ident} 不在 generation-authorization.approved_node_ids "
                    f"{sorted(approved)}")
            if params:
                check_capability(cap, model=chosen, node_type=ntype, semantic_mode=mode,
                                 params=params, where=ident, issues=issues)
            resolved.append({
                "node_id": ident, "model": chosen, "source": source,
                "usage": normalize_usage(use, ntype), "node_type": ntype,
            })
    else:
        chosen, source = resolve_model(model, usage, node_type)
        if not chosen:
            missing_issue("single")
        else:
            allow_check(chosen, "single")
        if auth and model and auth_model and str(model) != str(auth_model):
            issues.append(
                f"authorization_model_mismatch: 显式模型 {model} 与批次授权 model {auth_model} 不一致")
        resolved.append({
            "node_id": "single", "model": chosen, "source": source,
            "usage": normalize_usage(usage, node_type), "node_type": node_type,
        })

    if auth:
        if not auth_model:
            issues.append("invalid_authorization: generation-authorization 缺必填字段 model")
        if approved is None:
            issues.append("invalid_authorization: generation-authorization 缺 approved_node_ids 或不是数组")
        # 批次参数是生成时的权威参数，统一按授权模型的契约校验一次。
        if auth.get("parameters"):
            check_capability(cap, model=auth_model or chosen, node_type=node_type,
                             semantic_mode=semantic_mode, params=auth["parameters"],
                             where="authorization.parameters", issues=issues)

    status = "fail" if issues else ("warn" if warnings else "pass")
    return {
        "status": status,
        "enforce": enforce,
        "allowed_count": len(allowed),
        "resolved": resolved,
        "issues": issues,
        "warnings": warnings,
    }


# ---------------------------------------------------------------- CLI

def run_validate(args):
    data = load_structured(args.input)
    problems = validate_plan(data)
    report = {"status": "pass" if not problems else "fail",
              "node_count": len(data.get("nodes", [])),
              "shot_count": len(data.get("shots", [])), "issues": problems}
    if args.out:
        atomic_json(args.out, report)
    if problems:
        raise ToolError("plan_invalid", f"节点校验失败 {len(problems)} 项", refs=[args.out] if args.out else [])
    return {"plan_status": "pass", "node_count": report["node_count"],
            "shot_count": report["shot_count"]}


def run_check_models(args):
    prefs_raw = None
    if args.preferences:
        prefs_raw = load_structured(args.preferences)
    elif args.project_config:
        prefs_raw = load_structured(args.project_config)

    nodes_raw = load_structured(args.nodes) if args.nodes else None
    authorization = load_structured(args.authorization) if args.authorization else None
    capability = load_structured(args.capability) if args.capability else None

    result = evaluate_models(
        prefs_raw=prefs_raw, nodes_raw=nodes_raw, authorization=authorization,
        capability=capability, usage=args.usage, model=args.model,
        node_type=args.node_type, semantic_mode=args.semantic_mode)

    if args.out:
        atomic_json(args.out, result)
    if result["issues"]:
        detail = " | ".join(result["issues"][:8])
        raise ToolError(
            "model_gate_failed",
            f"模型门校验失败 {len(result['issues'])} 项: {detail}",
            refs=[args.out] if args.out else [])

    response = {"model_status": result["status"],
                "issue_count": len(result["issues"]),
                "warning_count": len(result["warnings"])}
    if len(result["resolved"]) == 1:
        one = result["resolved"][0]
        response.update({"resolved_model": one["model"], "source": one["source"],
                         "usage": one["usage"]})
    else:
        response["node_count"] = len(result["resolved"])
        response["models"] = [
            {"node_id": x["node_id"], "model": x["model"], "source": x["source"]}
            for x in result["resolved"]]
    if result["warnings"]:
        response["warnings"] = result["warnings"][:5]
    return response


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate")
    validate.add_argument("--input", required=True)
    validate.add_argument("--out")
    validate.set_defaults(handler=run_validate)

    check = sub.add_parser("check-models")
    check.add_argument("--project-config", help="完整 project 配置（JSON/YAML），取 runtime.model_preferences")
    check.add_argument("--preferences", help="直接给 model_preferences 段（JSON/YAML），优先于 --project-config")
    check.add_argument("--nodes", help="待建节点：execution-request / plan.json / 节点数组")
    check.add_argument("--authorization", help="generation-authorization JSON（逐批生成授权）")
    check.add_argument("--capability", help="当前模型的 CapabilityProfile JSON")
    check.add_argument("--usage", help="单点用途：kf/asset/image/video/default 或自定义键")
    check.add_argument("--model", help="显式模型 id（单点或覆盖）")
    check.add_argument("--node-type", choices=["image", "video"], help="节点类型")
    check.add_argument("--semantic-mode", help="显式 semantic_mode（如 image/video），用于契约模式校验")
    check.add_argument("--out")
    check.set_defaults(handler=run_check_models)

    args = parser.parse_args()
    return run_command(lambda: args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
