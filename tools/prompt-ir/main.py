from pathlib import Path
import argparse
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import (ToolError, artifact, atomic_json, canonical, digest, load_json, minimal_diff,
                         run_command, text_hash)

REQUIRED = ["ir_version", "node_ref", "style_ref", "semantic_mode", "refs", "blocks", "dialogue",
            "primary_critical_check_ref", "global_constraints", "negative", "negative_policy", "content_policy_ref", "provenance"]
SOURCE_ROLES = {"generated_node", "imported_copy", "external_media", "selected_version", "derived_frame"}


def validate_ir(ir, registry_path=None, strict=False):
    missing = [k for k in REQUIRED if k not in ir]
    if missing:
        raise ToolError("schema_error", f"PromptIR 缺字段: {missing}")
    problems = []
    slots = set()
    visible = set()
    for ref in ir["refs"]:
        for key in ("slot", "role", "entity_or_asset_ref", "source_role"):
            if key not in ref:
                problems.append(f"引用缺 {key}: {ref}")
        slot = ref.get("slot")
        if slot in slots:
            problems.append(f"引用 slot 重复: {slot}")
        slots.add(slot)
        if ref.get("source_role") not in SOURCE_ROLES:
            problems.append(f"未知 source_role: {ref.get('source_role')}")
        visible.update(ref.get("visible_characters", []))
    for cue in ir["dialogue"]:
        for key in ("cue_id", "speaker", "text", "text_hash"):
            if key not in cue:
                problems.append(f"DialogueCue 缺 {key}: {cue.get('cue_id')}")
        if cue.get("text_hash") and cue["text_hash"] != text_hash(cue.get("text", "")):
            problems.append(f"台词 hash 不一致: {cue.get('cue_id')}")
        if cue.get("lip_sync") and visible and cue.get("speaker") not in visible:
            problems.append(f"口型角色不在可见引用: {cue.get('speaker')}")
        if cue.get("start_ms") is not None:
            if cue.get("end_ms", -1) <= cue["start_ms"]:
                problems.append(f"台词时间无效: {cue.get('cue_id')}")
            duration = ir.get("extensions", {}).get("duration_ms")
            if duration is not None and cue.get("end_ms", 0) > duration:
                problems.append(f"台词越过节点时长: {cue.get('cue_id')}")
    previous_end = 0
    for idx, block in enumerate(ir["blocks"]):
        if block.get("start_ms") is None or block.get("end_ms") is None:
            problems.append(f"视觉块缺绝对时间: {idx}")
            continue
        if block["start_ms"] != previous_end:
            problems.append(f"视觉块不连续: {idx}")
        if block["end_ms"] <= block["start_ms"]:
            problems.append(f"视觉块时长无效: {idx}")
        previous_end = block["end_ms"]
    duration = ir.get("extensions", {}).get("duration_ms")
    if duration is not None and ir["blocks"] and previous_end != duration:
        problems.append(f"视觉块总时长 {previous_end} != 节点 {duration}")
    if ir["negative_policy"] not in ("compact", "detailed"):
        problems.append("negative_policy 无效")
    if not ir["primary_critical_check_ref"]:
        problems.append("缺单一 primary_critical_check_ref")
    if registry_path:
        registry = load_json(registry_path)
        for ref in ir["refs"]:
            value = ref.get("entity_or_asset_ref")
            if isinstance(value, str) and value in registry.get("records", {}):
                continue
            if isinstance(value, str) and value.startswith(("R", "C", "M", "S", "P", "F", "U")):
                problems.append(f"引用未在 Registry 登记: {value}")
    problems.extend(space_contract_problems(ir))
    problems.extend(node_quality_problems(ir, strict))
    if problems:
        raise ToolError("prompt_ir_invalid", "；".join(problems))
    return True


M_BACKGROUND_REASONS = {"叙事大局", "飞行俯拍"}
IMAGE_REF_LIMIT = 9  # 2026-11-24 网关实测：第 10 张报「图片最多 9 个」；换模型后重新实测


def space_contract_problems(ir):
    """空间契约四查：背景槽只许 S（M 需 m_reason）；图片引用 ≤10；视频节点必须有 scene_meta；机位数须与 L 一致。"""
    problems = []
    ext = ir.get("extensions") or {}
    meta = ext.get("scene_meta") or {}
    scene_refs = [r for r in ir["refs"] if r.get("role") == "scene"]
    layout_refs = [r for r in ir["refs"] if r.get("role") == "layout"]

    for ref in scene_refs:
        aid = str(ref.get("entity_or_asset_ref") or "")
        if re.match(r"^S\d+-\d+", aid):
            continue
        if re.match(r"^M\d+", aid):
            if meta.get("m_reason") not in M_BACKGROUND_REASONS:
                problems.append("背景槽用了 M（%s）但缺 m_reason：只允许「叙事大局」「飞行俯拍」" % aid)
            continue
        problems.append("背景槽引用非法（应 S 号，M 需 m_reason）：%s" % aid)

    image_refs = [r for r in ir["refs"] if r.get("role") != "audio"]
    if len(image_refs) > IMAGE_REF_LIMIT:
        problems.append("图片类引用 %d 张，超过上限 %d" % (len(image_refs), IMAGE_REF_LIMIT))

    if ir.get("semantic_mode") == "video":
        if "scene_meta" not in ext:
            problems.append("视频节点缺 extensions.scene_meta（true_cameras / layout_ref）")
        else:
            true_cameras = meta.get("true_cameras")
            layout_ref = meta.get("layout_ref")
            if not isinstance(true_cameras, int) or true_cameras < 1:
                problems.append("scene_meta.true_cameras 必须是 >=1 的整数")
            if not layout_ref:
                problems.append("scene_meta.layout_ref 不能为空：写 L 号，或显式写「单机位·无 L」")
            elif true_cameras == 1 and layout_ref != "单机位·无 L":
                problems.append("单机位场景 layout_ref 应为「单机位·无 L」，当前 %s" % layout_ref)
            elif isinstance(true_cameras, int) and true_cameras >= 2:
                if not re.match(r"^L\d+", str(layout_ref)):
                    problems.append("多机位场景 layout_ref 必须是 L 号，当前 %s" % layout_ref)
                if not layout_refs:
                    problems.append("多机位场景缺「平面布局」引用行（L 只做几何约束，不进背景槽）")
    return problems


AUDIO_REF_LIMIT = 3
IMAGE_NODE_REF_LIMIT = 6
LOCAL_SCALES = {"中景", "近景", "特写"}
FULL_SCALES = {"远景", "大全景", "全景"}


def node_quality_problems(ir, strict=False):
    """节点质量七查：背景尺度是否配景别、同框人数、一镜一特效主体、首帧 1:1、一次性光效、人物只挂 C、图/音上限。

    `strict=True` 才查「视频节点必须有且只有一张首帧」——这项要求生产必带，
    但 IR 单测与文本渲染阶段允许缺首帧，故不进默认门。
    """
    problems = []
    ext = ir.get("extensions") or {}
    meta = ext.get("scene_meta") or {}
    refs = ir["refs"]
    mode = ir.get("semantic_mode")

    audio_refs = [r for r in refs if r.get("role") == "audio"]
    image_refs = [r for r in refs if r.get("role") != "audio"]
    if len(audio_refs) > AUDIO_REF_LIMIT:
        problems.append("音频引用 %d 条，超过上限 %d" % (len(audio_refs), AUDIO_REF_LIMIT))
    if mode == "image" and len(image_refs) > IMAGE_NODE_REF_LIMIT:
        problems.append("图片节点参考 %d 张，超过上限 %d" % (len(image_refs), IMAGE_NODE_REF_LIMIT))

    characters = [r for r in refs if r.get("role") == "character"]
    for ref in characters:
        aid = str(ref.get("entity_or_asset_ref") or "")
        if re.match(r"^R\d", aid):
            problems.append("人物行挂了 R 号（%s）：R 是多格素模，不能出镜，只许挂 C" % aid)

    for ref in refs:
        if ref.get("role") == "effect" and (ref.get("one_shot") is True or ref.get("reusable") is False):
            problems.append("一次性光效不得挂板（%s）：只出现一次的形状写进画面描述，不批 U 号"
                            % ref.get("entity_or_asset_ref"))

    # 一镜一特效主体：第二块特效板起必须声明与另一块的关系（派生／相接）
    effect_refs = [r for r in refs if r.get("role") == "effect"]
    if len(effect_refs) > 1:
        effect_ids = {str(r.get("entity_or_asset_ref") or "") for r in effect_refs}
        for ref in effect_refs[1:]:
            aid = str(ref.get("entity_or_asset_ref") or "")
            link = str(ref.get("derived_from") or ref.get("paired_with") or "")
            if not link:
                problems.append(
                    "一镜一特效主体：本节点挂了 %d 块特效板（%s），「%s」没写 derived_from／paired_with——"
                    "模型会把它们生成两段互不关联的动画；改成派生写法、拆节点，或声明关联"
                    % (len(effect_refs), "、".join(sorted(effect_ids)), aid))
            elif link not in effect_ids or link == aid:
                problems.append("特效板「%s」的关联目标「%s」不是本节点的另一块特效板：关联必须指回同一节点"
                                % (aid, link))

    # 景别 ↔ 背景尺度：近/中/特写不许挂整场全景；全景节点不许只挂局部板
    scale = meta.get("shot_scale")
    if scale:
        scene_ref = next((r for r in refs if r.get("role") == "scene"), None)
        scope = (scene_ref or {}).get("scope")
        if scene_ref is None:
            problems.append("声明了 shot_scale=%s 却没有背景引用行" % scale)
        elif scope not in ("full", "local"):
            problems.append("声明了 shot_scale=%s，背景行必须显式写 scope=full|local，否则无从判尺度" % scale)
        elif scale in LOCAL_SCALES and scope != "local":
            problems.append("%s 节点挂了整场背景（scope=full）：近中景必须挂同机位局部背景板，否则模型会把背景拉成全景"
                            % scale)
        elif scale in FULL_SCALES and scope == "local":
            problems.append("%s 节点挂了局部背景板：全景必须挂全景 S/M" % scale)

    # 同框人数：分镜要求几人同框，人物引用就必须凑齐几人
    required = meta.get("required_on_screen")
    if required is not None:
        if not isinstance(required, int) or isinstance(required, bool) or required < 1:
            problems.append("scene_meta.required_on_screen 必须是 >=1 的整数")
        else:
            named = set()
            for ref in characters:
                named.update(ref.get("visible_characters") or [])
            actual = len(named) if named else len(characters)
            if actual != required:
                problems.append("同框人数不符：要求 %d 人，人物引用只有 %d（%s）"
                                % (required, actual, "、".join(sorted(named)) or "未标 visible_characters"))

    if strict and mode == "video":
        first_frames = [r for r in refs if r.get("role") == "first_frame"]
        if len(first_frames) != 1:
            problems.append("视频节点必须有且只有一张首帧 KF，当前 %d 张：一节点一 KF，首帧锁死景别与背景"
                            % len(first_frames))
    return problems


def cmd_validate(args):
    validate_ir(load_json(args.input), args.registry, getattr(args, "strict", False))
    return {"ir_version": load_json(args.input)["ir_version"], "reference_count": len(load_json(args.input)["refs"]),
            "dialogue_count": len(load_json(args.input)["dialogue"])}


def render_ir(ir, style, capability):
    validate_ir(ir)
    for key in ("adapter", "model", "node_type", "fetched_at", "contract_hash", "supported_modes"):
        if key not in capability:
            raise ToolError("capability_error", f"CapabilityProfile 缺 {key}")
    if ir["semantic_mode"] not in capability["supported_modes"]:
        raise ToolError("unsupported_mode", f"运行时不支持 {ir['semantic_mode']}")
    if style.get("status") != "approved":
        raise ToolError("style_not_approved", "StyleProfile 未验收")
    lines = [f"[STYLE {style['style_id']}@{style['style_version']}]", style.get("visual_statement", "")]
    binding_plan = []
    for ref in ir["refs"]:
        lines.append(f"[REF {ref['slot']}] role={ref['role']}; source={ref['source_role']}")
        binding_plan.append({"slot": ref["slot"], "entity_or_asset_ref": ref["entity_or_asset_ref"],
                             "source_role": ref["source_role"], "runtime_binding": "deferred_to_execution"})
    for block in ir["blocks"]:
        lines.append(f"[BLOCK {block['start_ms']}-{block['end_ms']}ms]")
        for key in ("camera", "visual", "action"):
            if block.get(key):
                lines.append(f"{key.upper()}: {block[key]}")
    for cue in ir["dialogue"]:
        start = cue.get("start_ms", "unspecified")
        end = cue.get("end_ms", "unspecified")
        lines.append(f"[DIALOGUE {start}-{end}ms] {cue['speaker']}: {cue['text']}")
    lines.append(f"[AUDIO_POLICY] {ir['content_policy_ref']}")
    lines.extend(f"[NEGATIVE] {item}" for item in ir["negative"])
    lines.append(f"[CRITICAL] {ir['primary_critical_check_ref']}")
    text = "\n".join(lines) + "\n"
    return {"text": text, "semantic_binding_plan": binding_plan, "rendered_text_hash": text_hash(text),
            "reference_order_hash": digest([r["slot"] for r in ir["refs"]])}


def cmd_card(args):
    """从 StyleProfile 导出一段可直接用于出图的"画风卡"。

    这是图片侧唯一的画风传导入口：R/C/S/M/P/U/KF 的提示词第一段必须是本命令输出的
    style_prefix 原文，逐字复用，不许改写、不许用同类词替换。
    """
    style = load_json(args.style)
    if style.get("status") != "approved":
        raise ToolError("style_not_approved", "StyleProfile 未验收，不得出图")
    prefix = (style.get("style_prefix") or style.get("visual_statement") or "").strip()
    if not prefix:
        raise ToolError("style_prefix_missing",
                        "StyleProfile 既无 style_prefix 也无 visual_statement，无法传导画风")
    kind = getattr(args, "kind", "image") or "image"
    category = getattr(args, "category", None)
    suffix = (style.get("style_suffix") or "").strip()
    override = ((style.get("category_overrides") or {}).get(category) or "").strip() if category else ""
    negative = style.get("image_negative") if kind == "image" else style.get("global_negative")
    negative = [str(x).strip() for x in (negative or []) if str(x).strip()]

    lines = [f"[STYLE {style['style_id']}@{style['style_version']}]", prefix]
    if suffix:
        lines.append(suffix)
    if override:
        lines.append(override)
    if negative:
        lines.append("【负面】" + "；".join(negative))
    text = "\n".join(lines) + "\n"

    card = {
        "style_ref": f"{style['style_id']}@{style['style_version']}",
        "kind": kind,
        "category": category,
        "prefix": prefix,
        "suffix": suffix,
        "category_override": override,
        "negative": negative,
        "card_text": text,
        "card_hash": text_hash(text),
    }
    atomic_json(args.out, card)
    return {"style_ref": card["style_ref"], "kind": kind, "category": category,
            "card_hash": card["card_hash"], "chars": len(text),
            "artifact": artifact("style-card", card["style_ref"], args.out, "prompt-ir")}


def cmd_render(args):
    ir = load_json(args.input)
    result = render_ir(ir, load_json(args.style), load_json(args.capability))
    atomic_json(args.out, result)
    return {"rendered_text_hash": result["rendered_text_hash"], "reference_order_hash": result["reference_order_hash"],
            "artifact": artifact("render-result", ir["node_ref"], args.out, "prompt-ir")}


def cmd_diff(args):
    expected = load_json(args.expected)
    actual = load_json(args.actual)
    same = expected.get("rendered_text_hash") == actual.get("rendered_text_hash") and expected.get("reference_order_hash") == actual.get("reference_order_hash")
    differences = []
    if not same:
        differences = minimal_diff(expected.get("text", ""), actual.get("text", ""))
    report = {"status": "match" if same else "mismatch", "expected_hash": expected.get("rendered_text_hash"),
              "actual_hash": actual.get("rendered_text_hash"), "differences": differences}
    if args.out:
        atomic_json(args.out, report)
    return {"diff_status": report["status"], "difference_count": len(differences),
            "report": str(Path(args.out).resolve()) if args.out else None}


def cmd_snapshot(args):
    ir = load_json(args.input)
    rendered = load_json(args.render)
    validate_ir(ir, args.registry)
    snapshot = {"ir_ref": {"node_ref": ir["node_ref"], "ir_version": ir["ir_version"], "hash": digest(ir)},
                "rendered_text_hash": rendered["rendered_text_hash"],
                "external_node_refs": args.external_node or [],
                "media_refs": args.media or [], "frozen_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}
    atomic_json(args.out, snapshot)
    return {"rendered_text_hash": snapshot["rendered_text_hash"], "artifact": artifact("prompt-snapshot", ir["node_ref"], args.out, "prompt-ir")}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("validate")
    sp.add_argument("--input", required=True)
    sp.add_argument("--registry")
    sp.add_argument("--strict", action="store_true",
                    help="出片前验收用：额外要求视频节点有且只有一张首帧 KF")
    sp = sub.add_parser("card")
    sp.add_argument("--style", required=True)
    sp.add_argument("--kind", choices=["image", "video"], default="image")
    sp.add_argument("--category")
    sp.add_argument("--out", required=True)
    sp = sub.add_parser("render")
    sp.add_argument("--input", required=True)
    sp.add_argument("--style", required=True)
    sp.add_argument("--capability", required=True)
    sp.add_argument("--out", required=True)
    sp = sub.add_parser("diff")
    sp.add_argument("--expected", required=True)
    sp.add_argument("--actual", required=True)
    sp.add_argument("--out")
    sp = sub.add_parser("snapshot")
    sp.add_argument("--input", required=True)
    sp.add_argument("--render", required=True)
    sp.add_argument("--registry")
    sp.add_argument("--external-node", action="append")
    sp.add_argument("--media", action="append")
    sp.add_argument("--out", required=True)
    args = parser.parse_args()
    handlers = {"validate": cmd_validate, "card": cmd_card, "render": cmd_render, "diff": cmd_diff, "snapshot": cmd_snapshot}
    return run_command(lambda: handlers[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
