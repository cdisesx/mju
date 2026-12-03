from pathlib import Path
import argparse
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import ToolError, artifact, atomic_json, atomic_text, load_json, run_command, text_hash



ORIENT_MARKERS = ("面向", "背对", "侧身", "侧对", "越肩", "回首", "转头", "正对", "背侧", "转向", "视线", "半侧")
CAMERA_FACING = ("面向镜头", "对着镜头", "看向镜头", "正对镜头", "直视镜头")
FACING_PARTNER = ("面向对方", "面向他", "面向她", "面向角色", "背对镜头", "侧对", "侧身", "半侧", "越肩")
# 与 board/references/metrics.md §1 同一口径：4.45 字/秒；这里只判「装得下」，留白另算
DIALOGUE_CHARS_PER_SECOND = 4.45


def dialogue_density_problems(shot):
    """台词必须装得进这一镜：字数 ÷ 4.45 ≤ 时长，否则成片必吞字、口型错位。"""
    chars_total = sum(chars(cue.get("text", "")) for cue in shot.get("dialogue", []))
    if not chars_total:
        return []
    need_ms = round(chars_total / DIALOGUE_CHARS_PER_SECOND * 1000)
    duration = shot.get("duration_ms")
    if isinstance(duration, int) and not isinstance(duration, bool) and need_ms > duration:
        return [f"{shot.get('shot_id')}: 台词超出时长——{chars_total} 字需 ≥{need_ms}ms，当前 {duration}ms"
                f"（4.45 字/秒；不要压台词，加时长或拆节点）"]
    return []



def orientation_problems(shot):
    """多人对白镜必须写清朝向；禁止把「面向镜头」当双人对白的默认。"""
    sid = shot.get("shot_id", "<missing>")
    def ref_id(ref):
        return str(ref.get("id", "")) if isinstance(ref, dict) else str(ref)

    visible = {ref_id(ref) for ref in shot.get("asset_refs", []) if ref_id(ref).startswith("C")}
    cues = [cue for cue in shot.get("dialogue", []) if not cue.get("offscreen")]
    if len(visible) < 2 or not cues:
        return []
    text = shot.get("visual_action", "") or ""
    if not any(word in text for word in ORIENT_MARKERS):
        return [f"{sid}: 多人对白镜缺朝向——写清谁面向谁、谁背对/侧对镜头"]
    if any(word in text for word in CAMERA_FACING) and not any(word in text for word in FACING_PARTNER):
        return [f"{sid}: 朝向写成「面向镜头」——双人对白应朝向对方（越肩/侧身/背对镜头），"
                f"只有对观众或画外说话才正面朝镜头"]
    return []

def validate_board(board):
    problems = []
    shots = board.get("shots", [])
    units = {u["unit_id"]: u for u in board.get("units", [])}
    if not shots:
        problems.append("分镜没有镜头")
    ids = set()
    covered_units = set()
    covered_ev = set()
    for shot in shots:
        sid = shot.get("shot_id", "<missing>")
        for key in ("shot_id", "unit_id", "ev_refs", "framing", "visual_action", "dialogue", "sounds", "duration_ms", "duration_mode", "asset_refs"):
            if key not in shot:
                problems.append(f"{sid}: 缺 {key}")
        if sid in ids:
            problems.append(f"镜号重复: {sid}")
        ids.add(sid)
        if shot.get("unit_id") not in units:
            problems.append(f"{sid}: unit 不存在 {shot.get('unit_id')}")
        covered_units.add(shot.get("unit_id"))
        covered_ev.update(shot.get("ev_refs", []))
        duration = shot.get("duration_ms")
        if not isinstance(duration, int) or isinstance(duration, bool) or duration <= 0:
            problems.append(f"{sid}: duration_ms 必须为正整数")
        if shot.get("duration_mode") == "fixed" and not shot.get("fixed_reason"):
            problems.append(f"{sid}: 固定时长缺 fixed_reason")
        if shot.get("duration_mode") in ("fixed", "waiver") and not shot.get("duration_basis_ref"):
            problems.append(f"{sid}: 固定/豁免时长缺 duration_basis_ref")
        for cue in shot.get("dialogue", []):
            if cue.get("text_hash") != text_hash(cue.get("text", "")):
                problems.append(f"{sid}/{cue.get('cue_id')}: 台词 hash 不一致")
        for sound in shot.get("sounds", []):
            if sound.get("kind") == "silence" and not sound.get("value"):
                problems.append(f"{sid}: 静默需原因")
        problems.extend(orientation_problems(shot))
        problems.extend(dialogue_density_problems(shot))
    for uid, unit in units.items():
        if uid not in covered_units and unit.get("canon_status", "main") == "main":
            problems.append(f"主故事单元未覆盖: {uid}")
        missing_ev = set(unit.get("ev_refs", [])) - covered_ev
        if missing_ev:
            problems.append(f"{uid}: EV 未覆盖 {sorted(missing_ev)}")
    return problems


def cmd_validate(args):
    board = load_json(args.input)
    problems = validate_board(board)
    report = {"status": "pass" if not problems else "fail", "issues": problems, "shot_count": len(board.get("shots", []))}
    if args.out:
        atomic_json(args.out, report)
    if problems:
        raise ToolError("board_invalid", f"分镜校验失败 {len(problems)} 项", refs=[args.out] if args.out else [])
    return {"board_status": "pass", "shot_count": report["shot_count"], "issue_count": 0}


def chars(text):
    return len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", text))


def cmd_metrics(args):
    board = load_json(args.input)
    config = load_json(args.config)
    problems = validate_board(board)
    if problems:
        raise ToolError("board_invalid", "先修复分镜结构再统计")
    if not args.scope:
        raise ToolError("scope_required", "metrics 必须显式 --scope，禁止隐式全量或混入变体")
    scope = args.scope
    known = {u["unit_id"] for u in board["units"]}
    unknown = set(scope) - known
    if unknown:
        raise ToolError("scope_unknown", f"统计范围不存在: {sorted(unknown)}")
    shots = [s for s in board["shots"] if s["unit_id"] in scope]
    duration = sum(s["duration_ms"] for s in shots)
    dialogue_chars = sum(chars(c["text"]) for s in shots for c in s["dialogue"])
    rate = config.get("pacing", {}).get("dialogue_chars_per_second")
    silence = None
    if rate is not None:
        if rate <= 0:
            raise ToolError("config_error", "dialogue_chars_per_second 必须大于 0")
        speech = sum(round(chars(c["text"]) / rate * 1000) for s in shots for c in s["dialogue"])
        silence = max(duration - speech, 0)
    pacing = config.get("pacing", {})
    issues = []
    cap = pacing.get("shot_max_ms")
    if cap is not None:
        for shot in shots:
            if shot["duration_ms"] > cap and shot["duration_mode"] not in ("fixed", "waiver"):
                issues.append(f"{shot['shot_id']}: 超过项目单镜上限")
    silence_ratio = silence / duration if silence is not None and duration else None
    budget = pacing.get("silence_budget_ratio")
    if silence_ratio is not None and budget is not None and silence_ratio > budget:
        issues.append("静音比例超过项目预算")
    report = {"board_ref": board.get("board_id"), "scope": scope, "shot_count": len(shots), "duration_ms": duration,
              "dialogue_chars": dialogue_chars, "silence_ms": silence, "silence_ratio": silence_ratio,
              "coverage": {"units": sorted({s["unit_id"] for s in shots}), "ev": sorted({e for s in shots for e in s["ev_refs"]})},
              "issues": issues}
    if args.out:
        atomic_json(args.out, report)
    return {"shot_count": len(shots), "duration_ms": duration, "dialogue_chars": dialogue_chars,
            "silence_ms": silence, "issue_count": len(issues), "report": str(Path(args.out).resolve()) if args.out else None}


def cmd_reading(args):
    board = load_json(args.input)
    problems = validate_board(board)
    if problems:
        raise ToolError("board_invalid", "只有已接受且结构有效的分镜才能投影阅读版")
    lines = [f"# {board.get('board_id', '分镜阅读版')}", ""]
    for unit in board["units"]:
        shots = [s for s in board["shots"] if s["unit_id"] == unit["unit_id"]]
        if not shots:
            continue
        lines += [f"## {unit['unit_id']}｜{unit.get('objective', '')}", "", "| 镜号 | 时长(ms) | 画面 | 台词 | 声音 |", "|---|---:|---|---|---|"]
        for shot in shots:
            dialogue = "<br>".join(f"{c['speaker']}：{c['text']}" for c in shot["dialogue"])
            sounds = "<br>".join(f"{c['kind']}：{c['value']}" for c in shot["sounds"])
            visual = str(shot["visual_action"]).replace("|", "\\|")
            lines.append(f"| {shot['shot_id']} | {shot['duration_ms']} | {visual} | {dialogue} | {sounds} |")
        lines.append("")
    atomic_text(args.out, "\n".join(lines))
    return {"artifact": artifact("reading-board", board.get("board_id", "board"), args.out, "board-metrics"),
            "source_mutated": False}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("validate")
    sp.add_argument("--input", required=True)
    sp.add_argument("--out")
    sp = sub.add_parser("metrics")
    sp.add_argument("--input", required=True)
    sp.add_argument("--config", required=True)
    sp.add_argument("--scope", nargs="+", required=True)
    sp.add_argument("--out")
    sp = sub.add_parser("render-reading")
    sp.add_argument("--input", required=True)
    sp.add_argument("--out", required=True)
    args = parser.parse_args()
    handlers = {"validate": cmd_validate, "metrics": cmd_metrics, "render-reading": cmd_reading}
    return run_command(lambda: handlers[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
