from pathlib import Path
import argparse
import os
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import (ToolError, apply_delta, artifact, atomic_json, canonical, deep_copy, digest,
                         file_lock, load_json, read_jsonl, append_jsonl, run_command)

PACKET_REQUIRED = ["packet_id", "unit_id", "state_version", "objective", "source_refs", "canon_anchors",
                   "state_before", "previous_result", "future", "required", "forbidden", "creative_space", "output_contract"]
CANDIDATE_REQUIRED = ["candidate_id", "unit_id", "state_version", "artifact_candidates", "coverage", "state_delta", "claims", "intentional_callbacks"]


def require_fields(value, fields, kind):
    missing = [k for k in fields if k not in value]
    if missing:
        raise ToolError("schema_error", f"{kind} 缺字段: {missing}")


def all_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from all_strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from all_strings(child)


def norm(text):
    return re.sub(r"\s+", "", text).strip()


def anchor_ids(packet):
    ids = set()
    for ref in packet.get("source_refs", []):
        if isinstance(ref, str):
            ids.add(ref)
        elif isinstance(ref, dict):
            ids.update(str(ref.get(k)) for k in ("source_id", "ref", "id") if ref.get(k))
    for anchor in packet.get("canon_anchors", []):
        if isinstance(anchor, str):
            ids.add(anchor)
        elif isinstance(anchor, dict):
            ids.update(str(anchor.get(k)) for k in ("anchor_id", "canon_id", "id", "source_ref") if anchor.get(k))
    return ids


def hard_check(packet, candidate):
    require_fields(candidate, CANDIDATE_REQUIRED, "candidate")
    problems = []
    if candidate["unit_id"] != packet["unit_id"] or candidate["state_version"] != packet["state_version"]:
        problems.append("unit_id/state_version 与 Packet 不一致")
    coverage = set()
    for item in candidate.get("coverage", []):
        coverage.add(item if isinstance(item, str) else item.get("required_id", ""))
    missing = [x for x in packet.get("required", []) if x not in coverage]
    if missing:
        problems.append(f"required 未覆盖: {missing}")
    text = "\n".join(all_strings(candidate.get("artifact_candidates", [])))
    forbidden = list(packet.get("forbidden", []))
    future = packet.get("future", {})
    if isinstance(future, dict):
        forbidden += list(future.get("forbidden", []))
    hits = [x for x in forbidden if x and x in text]
    if hits:
        problems.append(f"命中未来/禁止边界: {hits}")
    allowed = anchor_ids(packet)
    unknown_claims = [x for x in candidate.get("claims", []) if x not in allowed]
    if unknown_claims:
        problems.append(f"claims 无锚点: {unknown_claims}")
    allowed_evidence = set(allowed)
    for delta in candidate.get("state_delta", []):
        if not delta.get("evidence_ref"):
            problems.append(f"StateDelta 缺证据: {delta.get('path')}")
        elif isinstance(delta["evidence_ref"], str) and delta["evidence_ref"] not in allowed_evidence:
            problems.append(f"StateDelta 证据未注册: {delta['evidence_ref']}")
    intentional = candidate.get("intentional_callbacks", [])
    def permitted_duplicate(line):
        return any(callback and (callback in line or line in callback) for callback in intentional)
    lines = [norm(x) for x in re.split(r"[\n。！？!?]", text) if len(norm(x)) >= 2]
    seen = set()
    duplicates = []
    for line in lines:
        if line in seen and not permitted_duplicate(line):
            duplicates.append(line)
        seen.add(line)
    previous = [norm(x) for x in all_strings(packet.get("previous_result", "")) if len(norm(x)) >= 2]
    for line in lines:
        if any(line == old or (len(line) >= 6 and line in old) for old in previous) and not permitted_duplicate(line):
            duplicates.append(line)
    if duplicates:
        problems.append(f"未声明重复表达: {sorted(set(duplicates))[:5]}")
    return {"hard_status": "pass" if not problems else "fail", "issues": problems, "candidate_hash": digest(candidate)}


def packet_path(work, packet_id):
    return Path(work) / "packets" / f"{packet_id}.json"


def load_packet(work, candidate):
    packet_id = candidate.get("packet_id")
    if packet_id:
        path = packet_path(work, packet_id)
        if not path.exists():
            raise ToolError("packet_not_found", f"Packet 不存在: {packet_id}")
        return load_json(path)
    packets = []
    for path in (Path(work) / "packets").glob("*.json"):
        packet = load_json(path)
        if packet["unit_id"] == candidate["unit_id"] and packet["state_version"] == candidate["state_version"]:
            packets.append(packet)
    if len(packets) != 1:
        raise ToolError("packet_ambiguous", "无法唯一定位 Packet；candidate 应携带 packet_id")
    return packets[0]


def bump(version):
    if isinstance(version, int):
        return version + 1
    if isinstance(version, str) and version.isdigit():
        return str(int(version) + 1)
    match = re.fullmatch(r"v(\d+)", str(version))
    if match:
        return f"v{int(match.group(1)) + 1}"
    raise ToolError("version_error", f"state_version 应为整数、数字字符串或 vN: {version}")


def cmd_begin(args):
    packet = load_json(args.input)
    require_fields(packet, PACKET_REQUIRED, "focus-packet")
    state = load_json(args.state)
    if state["state_version"] != packet["state_version"]:
        raise ToolError("state_conflict", "Packet 的前态版本与当前状态不一致", retryable=True)
    packet = deep_copy(packet)
    packet["packet_hash"] = digest(packet)
    packet["created_at"] = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    path = packet_path(args.work, packet["packet_id"])
    if path.exists():
        raise ToolError("packet_exists", f"Packet 已存在: {packet['packet_id']}")
    atomic_json(path, packet)
    return {"packet_id": packet["packet_id"], "packet_hash": packet["packet_hash"], "next_action": "submit_candidate"}


def cmd_check(args):
    candidate = load_json(args.input)
    packet = load_packet(args.work, candidate)
    report = hard_check(packet, candidate)
    report.update({"candidate_id": candidate["candidate_id"], "semantic_required": True})
    if args.out:
        atomic_json(args.out, report)
    return {"candidate_id": candidate["candidate_id"], "candidate_hash": report["candidate_hash"],
            "hard_status": report["hard_status"], "issue_count": len(report["issues"]),
            "semantic_required": True, "report": str(Path(args.out).resolve()) if args.out else None}


def validate_review(review, candidate_hash):
    require_fields(review, ["candidate_hash", "checker", "verdict", "issues", "resolutions", "reviewed_at"], "semantic-review")
    if review["candidate_hash"] != candidate_hash:
        raise ToolError("review_hash_mismatch", "语义复核对应了不同 candidate")
    if review["verdict"] != "pass":
        raise ToolError("semantic_rejected", "语义复核未通过；正式状态未改变")
    if not review["checker"]:
        raise ToolError("reviewer_missing", "必须记录真实模型或人工复核者")


def do_commit(work, state_path, candidate, review, idempotency_key, expected_state_version, fail_point=None):
    work = Path(work)
    packet = load_packet(work, candidate)
    check = hard_check(packet, candidate)
    if check["hard_status"] != "pass":
        raise ToolError("hard_check_failed", "；".join(check["issues"]))
    candidate_hash = check["candidate_hash"]
    validate_review(review, candidate_hash)
    with file_lock(work / ".focus-commit.lock"):
        index_path = work / "commit-index.json"
        index = load_json(index_path) if index_path.exists() else {"keys": {}, "candidates": {}}
        if idempotency_key in index["keys"]:
            previous = index["keys"][idempotency_key]
            committed = index["candidates"].get(previous["candidate_id"], {})
            if committed.get("candidate_hash") != candidate_hash:
                raise ToolError("idempotency_payload_mismatch", "同一幂等键对应了不同 candidate 内容")
            return {**previous, "idempotent": True}
        candidate_id = candidate["candidate_id"]
        if candidate_id in index["candidates"]:
            if index["candidates"][candidate_id].get("candidate_hash") != candidate_hash:
                raise ToolError("immutable_candidate", "candidate_id 相同但内容不同")
            raise ToolError("candidate_committed", "candidate 已提交；幂等请复用原 key")
        state = load_json(state_path)
        if state["state_version"] != expected_state_version and state.get("last_candidate_id") != candidate_id:
            raise ToolError("state_conflict", f"状态已变化: {state['state_version']} != {expected_state_version}", retryable=True)
        stored_candidate = work / "candidates" / f"{candidate_id}.json"
        stored_review = work / "reviews" / f"{candidate_id}.json"
        if stored_candidate.exists() and digest(load_json(stored_candidate)) != candidate_hash:
            raise ToolError("immutable_candidate", "candidate_id 相同但内容不同")
        atomic_json(stored_candidate, candidate)
        atomic_json(stored_review, review)
        staging = work / "staging" / f"{candidate_id}.json"
        if not staging.exists():
            atomic_json(staging, {"candidate": candidate, "packet_hash": packet["packet_hash"], "candidate_hash": candidate_hash})
        journal = work / "journal.jsonl"
        entries = read_jsonl(journal)
        if not any(e.get("candidate_id") == candidate_id and e.get("event") == "staged" for e in entries):
            append_jsonl(journal, {"event": "staged", "candidate_id": candidate_id, "idempotency_key": idempotency_key})
        if fail_point == "staged" or (fail_point is None and os.environ.get("FOCUS_FAIL_POINT") == "staged"):
            raise ToolError("injected_interruption", "已在提交前注入中断；执行 resume 恢复", retryable=True)
        new_version = bump(expected_state_version)
        if state.get("last_candidate_id") != candidate_id:
            next_state = deep_copy(state)
            for delta in candidate.get("state_delta", []):
                next_state = apply_delta(next_state, delta)
            next_state["state_version"] = new_version
            next_state["last_candidate_id"] = candidate_id
            atomic_json(state_path, next_state)
        formal = work / "formal" / candidate["unit_id"] / f"{candidate_id}.json"
        if not formal.exists():
            formal.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staging, formal)
        ref = artifact("focus-candidate", candidate_id, formal, "focus-loop")
        result = {"candidate_id": candidate_id, "state_version": new_version, "artifact": ref, "idempotent": False}
        index["keys"][idempotency_key] = result
        index["candidates"][candidate_id] = {"candidate_hash": candidate_hash, "state_version": new_version}
        atomic_json(index_path, index)
        append_jsonl(journal, {"event": "committed", "candidate_id": candidate_id, "idempotency_key": idempotency_key, "state_version": new_version})
        return result


def cmd_commit(args):
    candidate = load_json(args.input)
    review = load_json(args.review)
    expected = args.expected_state_version or candidate["state_version"]
    key = args.idempotency_key or digest({"candidate": candidate["candidate_id"], "expected": expected})
    return do_commit(args.work, args.state, candidate, review, key, expected, args.fail_point)


def cmd_resume(args):
    work = Path(args.work)
    entries = read_jsonl(work / "journal.jsonl")
    committed = {e["candidate_id"] for e in entries if e.get("event") == "committed"}
    pending = [e for e in entries if e.get("event") == "staged" and e["candidate_id"] not in committed]
    if pending:
        item = pending[-1]
        candidate_id = item["candidate_id"]
        candidate = load_json(work / "candidates" / f"{candidate_id}.json")
        review = load_json(work / "reviews" / f"{candidate_id}.json")
        result = do_commit(work, args.state, candidate, review, item["idempotency_key"], candidate["state_version"])
        return {**result, "recovered": True, "next_action": "continue_unit"}
    packets = sorted((work / "packets").glob("*.json"), key=lambda p: p.stat().st_mtime)
    if not packets:
        return {"recovered": False, "next_action": "begin"}
    packet = load_json(packets[-1])
    state = load_json(args.state)
    return {"recovered": False, "unit_id": packet["unit_id"], "state_version": state["state_version"],
            "packet_hash": packet["packet_hash"], "next_action": "submit_candidate" if state["state_version"] == packet["state_version"] else "rebuild_packet"}


def cmd_query(args):
    packet = load_json(packet_path(args.work, args.packet_id))
    allowed = {"source_refs", "canon_anchors", "state_before", "previous_result", "future", "required", "forbidden", "creative_space"}
    unknown = [k for k in args.keys if k not in allowed]
    if unknown:
        raise ToolError("invalid_anchor_query", f"不允许的查询字段: {unknown}")
    return {"packet_id": args.packet_id, "anchors": {k: packet[k] for k in args.keys}, "invented_anchors": []}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("begin", "check", "commit"):
        sp = sub.add_parser(name)
        sp.add_argument("--input", required=True)
        sp.add_argument("--work", required=True)
        if name == "begin":
            sp.add_argument("--state", required=True)
        if name == "check":
            sp.add_argument("--out")
        if name == "commit":
            sp.add_argument("--state", required=True)
            sp.add_argument("--review", required=True)
            sp.add_argument("--expected-state-version")
            sp.add_argument("--idempotency-key")
            sp.add_argument("--fail-point", choices=["staged"])
    sp = sub.add_parser("resume")
    sp.add_argument("--work", required=True)
    sp.add_argument("--state", required=True)
    for name in ("expand", "query"):
        sp = sub.add_parser(name)
        sp.add_argument("--work", required=True)
        sp.add_argument("--packet-id", required=True)
        sp.add_argument("--keys", nargs="+", required=True)
    args = parser.parse_args()
    handlers = {"begin": cmd_begin, "check": cmd_check, "commit": cmd_commit, "resume": cmd_resume,
                "expand": cmd_query, "query": cmd_query}
    return run_command(lambda: handlers[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
