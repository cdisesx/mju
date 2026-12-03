from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import (ToolError, artifact, atomic_json, deep_copy, digest, file_lock, load_json, now,
                         run_command)


def blank_registry(project_id):
    return {"schema_version": "1", "project_id": project_id, "policies": {}, "counters": {},
            "records": {}, "requests": {}, "production_requests": {}, "reviews": {}, "archive": []}


def load_registry(path):
    return load_json(path) if Path(path).exists() else blank_registry("project")


def validate_request(req):
    required = ["project_id", "kind", "semantic_key", "payload_hash", "id_required", "image_required", "derived_from", "requester", "idempotency_key"]
    missing = [k for k in required if k not in req]
    if missing:
        raise ToolError("schema_error", f"ensure-request 缺字段: {missing}")


def allocate(reg, kind, requested_id=None):
    policy = reg["policies"][kind]
    records = reg["records"]
    if requested_id:
        if requested_id in records or requested_id in reg.get("archive", []):
            raise ToolError("id_collision", f"ID 已使用或归档，禁止重用: {requested_id}")
        return requested_id
    if policy.get("allocator") != "sequence":
        raise ToolError("id_not_allocatable", f"{kind} 需要审核后显式 ID 或外部映射")
    if "sequence_start" not in policy or "pattern" not in policy:
        raise ToolError("numbering_unconfigured", f"{kind} 缺 sequence_start/pattern")
    seq = reg["counters"].get(kind, policy["sequence_start"])
    while True:
        ident = policy["pattern"].format(seq=seq)
        seq += 1
        if ident not in records and ident not in reg.get("archive", []):
            reg["counters"][kind] = seq
            return ident


def ensure_tx(reg, req, review=False):
    validate_request(req)
    if req["idempotency_key"] in reg["requests"] and not review:
        return {**reg["requests"][req["idempotency_key"]]["result"], "idempotent": True}
    if req["project_id"] != reg["project_id"]:
        raise ToolError("project_mismatch", "ensure-request 与 Registry 项目不一致")
    if req["kind"] not in reg["policies"]:
        raise ToolError("policy_missing", f"未配置 {req['kind']} 的 IdPolicy")
    if not req["id_required"]:
        result = {"outcome": "deferred", "id": None, "record_version": 0,
                  "review_reason": "语义已登记但本阶段不需要正式 ID", "conflict_refs": []}
        reg["requests"][req["idempotency_key"]] = {"request": deep_copy(req), "result": result}
        return result
    matches = [r for r in reg["records"].values() if r["kind"] == req["kind"] and r["semantic_key"] == req["semantic_key"]]
    if matches:
        record = matches[0]
        if record.get("parent_id") != req.get("parent_id") or record.get("entity_id") != req.get("entity_id"):
            result = {"outcome": "needs_review", "id": record["id"], "record_version": record["record_version"],
                      "review_reason": "同语义 key 对应不同 parent/entity，禁止自动改引用", "conflict_refs": [record["id"]]}
        elif record["versions"] and record["versions"][-1]["payload_hash"] == req["payload_hash"]:
            result = {"outcome": "existing_id", "id": record["id"], "record_version": record["record_version"],
                      "review_reason": None, "conflict_refs": []}
        else:
            record["record_version"] += 1
            record["versions"].append({"payload_hash": req["payload_hash"], "requester": req["requester"], "created_at": now(),
                                       "derived_from": req["derived_from"]})
            record["current_version_ref"] = f"{record['id']}@v{len(record['versions'])}"
            result = {"outcome": "version_only", "id": record["id"], "record_version": record["record_version"],
                      "review_reason": None, "conflict_refs": []}
        reg["requests"][req["idempotency_key"]] = {"request": deep_copy(req), "result": result}
        return result
    policy = reg["policies"][req["kind"]]
    confidence = req.get("classification_confidence")
    threshold = policy.get("auto_threshold")
    if not review:
        if confidence is None or threshold is None:
            raise ToolError("classification_unconfigured", "新分类必须显式提供 confidence 与 auto_threshold")
        if confidence < threshold:
            result = {"outcome": "needs_review", "id": None, "record_version": 0,
                      "review_reason": f"分类置信度 {confidence} 低于 {threshold}", "conflict_refs": []}
            reg["requests"][req["idempotency_key"]] = {"request": deep_copy(req), "result": result}
            return result
    ident = allocate(reg, req["kind"], req.get("requested_id") if review else None)
    record = {"project_id": req["project_id"], "id": ident, "kind": req["kind"], "semantic_key": req["semantic_key"],
              "entity_id": req.get("entity_id"), "parent_id": req.get("parent_id"), "record_version": 1,
              "lifecycle": "active", "current_version_ref": f"{ident}@v1",
              "versions": [{"payload_hash": req["payload_hash"], "requester": req["requester"], "created_at": now(),
                            "derived_from": req["derived_from"]}],
              "production": {"image_required": req["image_required"], "status": "registered", "commits": []},
              "external_mappings": [], "state_refs": [], "archive_refs": []}
    reg["records"][ident] = record
    result = {"outcome": "new_id", "id": ident, "record_version": 1, "review_reason": None, "conflict_refs": []}
    reg["requests"][req["idempotency_key"]] = {"request": deep_copy(req), "result": result}
    return result


def cmd_ensure(args):
    req = load_json(args.input)
    path = Path(args.registry)
    with file_lock(str(path) + ".lock"):
        reg = load_registry(path)
        result = ensure_tx(reg, req)
        atomic_json(path, reg)
    return {**result, "idempotent": result.get("idempotent", False)}


def cmd_get(args):
    reg = load_registry(args.registry)
    if args.id not in reg["records"]:
        raise ToolError("not_found", f"ID 不存在: {args.id}")
    record = reg["records"][args.id]
    return {"id": args.id, "record_version": record["record_version"], "kind": record["kind"],
            "lifecycle": record["lifecycle"], "current_version_ref": record["current_version_ref"]}


def cmd_query(args):
    reg = load_registry(args.registry)
    records = list(reg["records"].values())
    if args.kind:
        records = [r for r in records if r["kind"] == args.kind]
    if args.semantic_key:
        records = [r for r in records if r["semantic_key"] == args.semantic_key]
    return {"count": len(records), "ids": [r["id"] for r in records], "versions": {r["id"]: r["record_version"] for r in records}}


def cmd_commit(args):
    req = load_json(args.input)
    required = ["id", "expected_record_version", "intake_type", "lifecycle", "artifact_refs", "external_mappings", "verification_ref", "idempotency_key"]
    missing = [k for k in required if k not in req]
    if missing:
        raise ToolError("schema_error", f"production-commit 缺字段: {missing}")
    path = Path(args.registry)
    with file_lock(str(path) + ".lock"):
        reg = load_registry(path)
        if req["idempotency_key"] in reg["production_requests"]:
            return {**reg["production_requests"][req["idempotency_key"]], "idempotent": True}
        if req["id"] not in reg["records"]:
            raise ToolError("not_found", f"ID 不存在: {req['id']}")
        record = reg["records"][req["id"]]
        if record["record_version"] != req["expected_record_version"]:
            raise ToolError("record_conflict", "record_version 冲突，禁止覆盖", retryable=True)
        record["record_version"] += 1
        record["lifecycle"] = req["lifecycle"]
        record["production"].update({"status": req["lifecycle"], "last_intake_type": req["intake_type"],
                                     "artifact_refs": req["artifact_refs"], "verification_ref": req["verification_ref"]})
        record["production"]["commits"].append(deep_copy(req))
        record["external_mappings"] = req["external_mappings"]
        result = {"id": req["id"], "record_version": record["record_version"], "production_status": req["lifecycle"], "idempotent": False}
        reg["production_requests"][req["idempotency_key"]] = result
        atomic_json(path, reg)
    return result


def cmd_reconcile(args):
    actual = load_json(args.input)
    path = Path(args.registry)
    reg = load_registry(path)
    artifacts = actual.get("artifacts", {})
    report = {"status": "pass", "missing": [], "false_complete": [], "stray": [], "inconsistent": []}
    for ident, record in reg["records"].items():
        required = record["production"].get("image_required")
        if required == "yes" and record["lifecycle"] not in ("retired", "deferred") and ident not in artifacts:
            report["missing"].append(ident)
        if record["production"].get("status") in ("complete", "accepted") and ident not in artifacts:
            report["false_complete"].append(ident)
        if ident in artifacts:
            actual_hash = artifacts[ident].get("hash") if isinstance(artifacts[ident], dict) else None
            expected_hashes = {r.get("hash") for r in record["production"].get("artifact_refs", []) if isinstance(r, dict)}
            if actual_hash and expected_hashes and actual_hash not in expected_hashes:
                report["inconsistent"].append({"id": ident, "expected": sorted(expected_hashes), "actual": actual_hash})
    for ident in artifacts:
        if ident not in reg["records"]:
            report["stray"].append(ident)
    if report["missing"] or report["false_complete"] or report["stray"] or report["inconsistent"]:
        report["status"] = "needs_review"
    if args.mode == "repair":
        approved = actual.get("approved_changes", [])
        if not approved:
            raise ToolError("approval_missing", "repair 需要显式 approved_changes；禁止无依据修复")
        with file_lock(str(path) + ".lock"):
            reg = load_registry(path)
            for change in approved:
                if change.get("action") == "archive_stray":
                    reg.setdefault("archive", []).append(change["id"])
                elif change.get("action") == "set_production_status":
                    reg["records"][change["id"]]["production"]["status"] = change["status"]
                else:
                    raise ToolError("unsupported_repair", f"不支持的修复: {change.get('action')}")
            atomic_json(path, reg)
    if args.out:
        atomic_json(args.out, report)
    return {"reconcile_status": report["status"], "missing": len(report["missing"]),
            "false_complete": len(report["false_complete"]), "stray": len(report["stray"]),
            "inconsistent": len(report["inconsistent"]), "report": str(Path(args.out).resolve()) if args.out else None}


def cmd_review(args):
    review = load_json(args.input)
    for key in ("request_key", "approved", "reviewer"):
        if key not in review:
            raise ToolError("schema_error", f"apply-review 缺 {key}")
    path = Path(args.registry)
    with file_lock(str(path) + ".lock"):
        reg = load_registry(path)
        if review["request_key"] not in reg["requests"]:
            raise ToolError("not_found", "原 ensure 请求不存在")
        req = deep_copy(reg["requests"][review["request_key"]]["request"])
        if not review["approved"]:
            result = {"outcome": "deferred", "id": None, "record_version": 0, "review_reason": review.get("reason", "审核驳回"), "conflict_refs": []}
            reg["requests"][review["request_key"]]["result"] = result
        else:
            if review.get("requested_id"):
                req["requested_id"] = review["requested_id"]
            req["requester"] = review["reviewer"]
            result = ensure_tx(reg, req, review=True)
        reg["reviews"][review["request_key"]] = deep_copy(review)
        atomic_json(path, reg)
    return result


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("ensure", "commit-production", "reconcile", "apply-review"):
        sp = sub.add_parser(name)
        sp.add_argument("--input", required=True)
        sp.add_argument("--registry", required=True)
        if name == "reconcile":
            sp.add_argument("--mode", choices=["inspect", "verify", "repair"], default="inspect")
            sp.add_argument("--out")
    sp = sub.add_parser("get")
    sp.add_argument("--registry", required=True)
    sp.add_argument("--id", required=True)
    sp = sub.add_parser("query")
    sp.add_argument("--registry", required=True)
    sp.add_argument("--kind")
    sp.add_argument("--semantic-key")
    args = parser.parse_args()
    handlers = {"ensure": cmd_ensure, "get": cmd_get, "query": cmd_query, "commit-production": cmd_commit,
                "reconcile": cmd_reconcile, "apply-review": cmd_review}
    return run_command(lambda: handlers[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
