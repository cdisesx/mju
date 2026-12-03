from pathlib import Path
import argparse
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import ToolError, artifact, atomic_json, load_json, local_markers, run_command

EXPECTED = [
    "asset", "board", "canvas", "ledger", "ops", "prompt", "story",
]
SECTIONS = ["输入/输出", "默认与禁区", "预检", "执行流程", "校验/交接", "参考导航"]
CONTRACT_FIELDS = ["contract_version", "skill_id", "skill_version", "protocol_version", "inputs", "outputs",
                   "config_sections", "write_scope", "tools", "work_modes", "validation", "tests", "budgets",
                   "responsibilities"]
P1 = {"F-ACT-07", "F-CHR-07", "F-KF-09", "F-VP-10"}
P2 = {"F-BLK-06"}
# 通用项：任何人都不该把本地路径或私有脚本名写进技能正文。
# 具体项目名/角色名属于不公开信息，放仓库根的 .local-markers.json（不入库），运行时合并。
FORBIDDEN_MARKERS = ["Y:\\wpWorkBuddy", "C:\\Users\\", "/Users/", "check_prompt.py", "retime_storyboard.py"]


def parse_skill(path):
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text.replace("\r\n", "\n"), re.S)
    if not match:
        raise ToolError("invalid_frontmatter", f"frontmatter 缺失: {path}")
    front, body = match.groups()
    metadata = {}
    for line in front.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            metadata[key.strip()] = value.strip().strip('"').strip("'")
    return metadata, body, text


def inspect(root, budget_only=False):
    root = Path(root)
    skills_root = root / "skills"
    actual = sorted(p.name for p in skills_root.iterdir() if p.is_dir()) if skills_root.exists() else []
    problems = []
    if actual != sorted(EXPECTED):
        problems.append(f"技能目录不符: {actual}")
    rows = []
    all_responsibilities = []
    metadata_chars = 0
    for skill_id in EXPECTED:
        folder = skills_root / skill_id
        skill_path = folder / "SKILL.md"
        contract_path = folder / "contract.yaml"
        if not skill_path.exists() or not contract_path.exists():
            problems.append(f"{skill_id}: 缺 SKILL.md 或 contract.yaml")
            continue
        try:
            metadata, body, full_text = parse_skill(skill_path)
        except ToolError as e:
            problems.append(e.message)
            continue
        if set(metadata) != {"name", "description"}:
            problems.append(f"{skill_id}: frontmatter 只能含 name/description")
        if metadata.get("name") != skill_id or not metadata.get("description"):
            problems.append(f"{skill_id}: name/description 无效")
        metadata_chars += len(metadata.get("name", "")) + len(metadata.get("description", ""))
        for section in SECTIONS:
            if f"## {section}" not in body:
                problems.append(f"{skill_id}: 缺六段中的 {section}")
        try:
            contract = load_json(contract_path)
        except ToolError as e:
            problems.append(e.message)
            continue
        limit = int((contract.get("budgets") or {}).get("skill_chars") or 8000)
        for match in re.finditer(r"(?:\.\./([A-Za-z0-9_\-]+)/)?references/([A-Za-z0-9_\-]+\.md)", body):
            other, ref = match.group(1), match.group(2)
            base = folder if not other else skills_root / other
            if not (base / "references" / ref).is_file():
                label = f"{other}/{ref}" if other else ref
                problems.append(f"{skill_id}: 引用不存在 {label}")
        if len(body) > limit:
            problems.append(f"{skill_id}: SKILL 正文 {len(body)} > {limit}")
        for marker in FORBIDDEN_MARKERS + local_markers(root):
            if marker in full_text:
                problems.append(f"{skill_id}: 含原项目/退役脚本标记 {marker}")
        missing = [k for k in CONTRACT_FIELDS if k not in contract]
        if missing:
            problems.append(f"{skill_id}: contract 缺 {missing}")
        if contract.get("skill_id") != skill_id or contract.get("protocol_version") != 1:
            problems.append(f"{skill_id}: contract 身份或协议版本错误")
        responsibilities = contract.get("responsibilities", [])
        ids = [r.get("id") if isinstance(r, dict) else r for r in responsibilities]
        all_responsibilities.extend(ids)
        for item in responsibilities:
            if not isinstance(item, dict) or "id" not in item or "delivery" not in item:
                problems.append(f"{skill_id}: responsibility 缺 id/delivery")
                continue
            if item["id"] in P1 and item["delivery"] != "contract_only":
                problems.append(f"{skill_id}: {item['id']} 必须 contract_only")
            if item["id"] in P2 and item["delivery"] != "external_interface_only":
                problems.append(f"{skill_id}: {item['id']} 必须 external_interface_only")
            if item["id"] not in P1 | P2 and item["delivery"] != "full":
                problems.append(f"{skill_id}: {item['id']} 必须 full")
        rows.append({"skill_id": skill_id, "skill_chars": len(body), "limit": limit,
                     "responsibilities": len(ids), "metadata_chars": len(metadata.get("name", "")) + len(metadata.get("description", ""))})
    duplicates = sorted({x for x in all_responsibilities if all_responsibilities.count(x) > 1})
    if duplicates:
        problems.append(f"职责重复分配: {duplicates}")
    if len(all_responsibilities) != 130:
        problems.append(f"职责总数 {len(all_responsibilities)} != 130")
    report = {"status": "pass" if not problems else "fail", "skill_count": len(rows),
              "responsibility_count": len(all_responsibilities), "unique_responsibilities": len(set(all_responsibilities)),
              "metadata_chars": metadata_chars, "skill_body_chars": sum(r["skill_chars"] for r in rows),
              "metadata_budget": 2400, "body_budget": 45000, "skills": rows, "issues": problems}
    if metadata_chars > 2400:
        report["issues"].append(f"元数据合计 {metadata_chars} > 2400")
    if report["skill_body_chars"] > 45000:
        report["issues"].append(f"SKILL 正文合计 {report['skill_body_chars']} > 45000")
    report["status"] = "pass" if not report["issues"] else "fail"
    return report


def finish(report, out):
    if out:
        atomic_json(out, report)
    if report["issues"]:
        raise ToolError("validation_failed", f"协议校验失败 {len(report['issues'])} 项", refs=[str(out)] if out else [])
    return {"status": "pass", "skill_count": report["skill_count"],
            "responsibility_count": report["responsibility_count"],
            "skill_body_chars": report["skill_body_chars"], "metadata_chars": report["metadata_chars"],
            "report": str(Path(out).resolve()) if out else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["validate-skills", "validate-contracts", "check-budgets"])
    parser.add_argument("--root", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    return run_command(lambda: finish(inspect(args.root), args.out))


if __name__ == "__main__":
    raise SystemExit(main())
