from pathlib import Path
import argparse
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.core import (ToolError, artifact, atomic_json, atomic_text, canonical, digest, load_json,
                         minimal_diff, now, run_command, text_hash)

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


# ---------------------------------------------------------------------------
# 本地提示词文件包（C 方案：Markdown 创作为源 + manifest 索引）
#
# 定位：文本侧（更强模型）在分镜/计划冻结后「建议」把图/视频提示词落成本地文件；
# 执行侧建节点前可 scan 就绪度、用 bind 把语义代号换成真实平台 ID。
# 默认是软流程：缺文件/未绑定/过期只告警（package_status=warn，退出 0）；
# 只有 --strict 或 project.prompt_package.enforce=true 才以非零退出阻断。
# ---------------------------------------------------------------------------

PKG_SCHEMA = "prompt-package/v1"
META_RE = re.compile(r"\A\s*<!--\s*prompt-meta\s*\n(.*?)\n\s*-->\s*(?:\r?\n)?", re.S)
NODE_PH_RE = re.compile(r"\{\{\s*Node\s+([^{}]+?)\s*\}\}")
MIXED_RE = re.compile(r"\{\{\s*Mixed\b")
# 平台真实节点 id：单/双字母类型前缀 + 连字符 + 8 位以上随机串（i-xxx / a-xxx / v-xxx）。
REAL_ID_RE = re.compile(r"^[a-z]{1,3}-[A-Za-z0-9]{8,}$")
EP_RE = re.compile(r"E0*(\d+)", re.I)
NODE_RE = re.compile(r"N0*(\d+)", re.I)
KIND_PREFIX = {"video": "VP", "kf": "KF", "scene": "SC", "layout": "L", "prop": "P",
               "effect": "U", "character": "C", "voice": "Voice", "image": "IMG",
               "group": "G", "other": "P"}
FNAME_KIND = [("VP", "video"), ("KF", "kf"), ("SC", "scene"), ("VOICE", "voice"),
              ("L", "layout"), ("U", "effect"), ("P", "prop"), ("G", "group"), ("C", "character")]
SKIP_DIRS = {"bound", ".git", "node_modules", "__pycache__"}


def pkg_paths(args):
    manifest = getattr(args, "manifest", None)
    pkgdir = getattr(args, "package_dir", None)
    if manifest:
        mp = Path(manifest)
        return mp.parent, mp
    if pkgdir:
        d = Path(pkgdir)
        return d, d / "manifest.json"
    raise ToolError("missing_argument", "需要 --package-dir 或 --manifest")


def norm_ep(value):
    if value is None:
        return ""
    m = EP_RE.search(str(value))
    return f"E{int(m.group(1))}" if m else str(value)


def node_num(value):
    if value is None:
        return None
    m = NODE_RE.search(str(value))
    return int(m.group(1)) if m else None


def item_id(ep, node_ref):
    n = node_num(node_ref)
    tail = f"N{n:02d}" if n is not None else str(node_ref)
    return f"{ep or 'LOCAL'}-{tail}"


def strip_meta(text):
    m = META_RE.match(text or "")
    return text[m.end():] if m else (text or "")


def _heading_level(line):
    m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
    return (len(m.group(1)), m.group(2)) if m else (None, None)


def extract_section(text, heading):
    """heading 为空→整篇（剥 meta）；否则抽取匹配 N 号/标题包含的那一节正文（不含标题行）。"""
    text = strip_meta(text)
    if not heading:
        return text.strip("\n") + "\n"
    target = node_num(heading)
    lines = text.splitlines()
    start = level = None
    for i, line in enumerate(lines):
        lv, title = _heading_level(line)
        if lv is None:
            continue
        hit = (target is not None and node_num(title) == target) or (str(heading).strip() in title)
        if hit:
            start, level = i + 1, lv
            break
    if start is None:
        return None
    out = []
    for line in lines[start:]:
        lv, _ = _heading_level(line)
        if lv is not None and lv <= level:
            break
        out.append(line)
    return "\n".join(out).strip("\n") + "\n"


def iter_node_sections(text):
    """枚举合辑 Markdown 里所有标题含 N 号的节：(num, title, body)。"""
    text = strip_meta(text)
    lines = text.splitlines()
    heads = []
    for i, line in enumerate(lines):
        lv, title = _heading_level(line)
        if lv is not None and node_num(title) is not None:
            heads.append((i, lv, title, node_num(title)))
    for idx, (start, lv, title, num) in enumerate(heads):
        end = len(lines)
        for j in range(start + 1, len(lines)):
            lv2, _ = _heading_level(lines[j])
            if lv2 is not None and lv2 <= lv:
                end = j
                break
        body = "\n".join(lines[start + 1:end]).strip("\n") + "\n"
        yield num, title, body


def body_of(pkgdir, item):
    rel = item.get("path")
    if not rel:
        return None, None
    path = Path(rel) if Path(rel).is_absolute() else pkgdir / rel
    if not path.is_file():
        return path, None
    raw = path.read_text(encoding="utf-8-sig")
    return path, extract_section(raw, item.get("heading"))


def placeholders_of(body):
    return sorted({m.group(1).strip() for m in NODE_PH_RE.finditer(body or "")})


def is_real_node_id(token):
    return bool(REAL_ID_RE.match(str(token).strip()))


def source_hashes(board=None, plan=None, style=None, capability=None):
    out = {}
    for kind, path in (("board", board), ("plan", plan), ("style", style), ("capability", capability)):
        if path:
            out[kind] = {"path": str(path), "hash": digest(load_json(path))}
    return out


def infer_file_kind(stem):
    upper = stem.upper()
    for prefix, kind in FNAME_KIND:
        if upper.startswith(prefix):
            return kind
    return "other"


def scan_disk_files(pkgdir, ep, split_headings):
    found = []
    for path in sorted(pkgdir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".md", ".txt"):
            continue
        rel_parts = path.relative_to(pkgdir).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if path.name.endswith(".bak") or ".bak-" in path.name:
            continue
        rel = path.relative_to(pkgdir).as_posix()
        kind = infer_file_kind(path.stem)
        fep = norm_ep(EP_RE.search(path.name).group(0)) if EP_RE.search(path.name) else ep
        raw = path.read_text(encoding="utf-8-sig")
        if split_headings:
            for num, title, body in iter_node_sections(raw):
                found.append({"id": item_id(fep, f"N{num}"), "kind": kind if kind != "other" else "video",
                              "path": rel, "heading": title, "title": title, "body": body})
            continue
        # typed 布局：只收类型前缀明确的单节点/母版文件，跳过 README、01_资产清单、02_分镜等。
        if kind == "other":
            continue
        nm = NODE_RE.search(path.stem)
        node_ref = f"N{nm.group(1)}" if nm else path.stem
        found.append({"id": item_id(fep, node_ref), "kind": kind, "path": rel,
                      "heading": None, "title": path.stem, "body": strip_meta(raw)})
    return found


def cmd_init_manifest(args):
    pkgdir, mp = pkg_paths(args)
    pkgdir.mkdir(parents=True, exist_ok=True)
    existing = load_json(mp) if mp.is_file() else {"schema": PKG_SCHEMA, "items": [], "bindings": {}}
    ep = norm_ep(args.ep or existing.get("ep") or (pkgdir.name if EP_RE.search(pkgdir.name) else ""))
    sources = existing.get("sources", {})
    sources.update(source_hashes(args.board, args.plan, args.style, args.capability))
    src_hash = {k: v["hash"] for k, v in sources.items() if isinstance(v, dict) and v.get("hash")}

    by_id = {it["id"]: it for it in existing.get("items", [])}
    order = []

    def ensure(iid, **kw):
        it = by_id.get(iid)
        if it is None:
            it = {"id": iid, "kind": "video", "node_ref": None, "title": "", "path": None,
                  "heading": None, "bound_path": None, "model": None, "duration_ms": None,
                  "status": "missing", "placeholders": [], "unresolved": [], "draft_hash": None,
                  "text_hash": None, "source_hashes": {}, "snapshot_ref": None,
                  "bound_at": None, "notes": ""}
            by_id[iid] = it
        for key, value in kw.items():
            if value is not None:
                it[key] = value
        if iid not in order:
            order.append(iid)
        return it

    if args.plan:
        plan = load_json(args.plan)
        for node in plan.get("nodes", []):
            nid = node.get("node_id")
            ensure(item_id(ep, nid), kind="video", node_ref=nid,
                   duration_ms=node.get("duration_ms"), source_hashes=dict(src_hash))

    for f in scan_disk_files(pkgdir, ep, args.split_headings):
        it = ensure(f["id"], kind=f["kind"], path=f["path"], heading=f.get("heading"),
                    title=f.get("title", ""))
        if f.get("body") is not None and not it.get("draft_hash"):
            it["draft_hash"] = text_hash(f["body"])
            it["placeholders"] = placeholders_of(f["body"])
            if it.get("status") in (None, "missing"):
                it["status"] = "drafted"

    for iid in by_id:  # 保留手工条目与既有顺序
        if iid not in order:
            order.append(iid)

    manifest = {"schema": PKG_SCHEMA, "ep": ep, "root": ".", "updated_at": now(),
                "defaults": existing.get("defaults", {}), "sources": sources,
                "bindings": existing.get("bindings", {}), "items": [by_id[i] for i in order]}
    out = Path(args.out) if args.out else mp
    atomic_json(out, manifest)
    counts = {}
    for it in manifest["items"]:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return {"ep": ep, "items": len(manifest["items"]), "counts": counts,
            "manifest": str(out.resolve()),
            "artifact": artifact("prompt-package", ep or "package", out, "prompt-ir")}


def load_package(args):
    pkgdir, mp = pkg_paths(args)
    if not mp.is_file():
        raise ToolError("manifest_not_found", f"未找到 {mp}；先运行 init-manifest")
    return pkgdir, mp, load_json(mp)


def refresh_sources(args, manifest, pkgdir):
    sources = dict(manifest.get("sources", {}))
    sources.update(source_hashes(getattr(args, "board", None), getattr(args, "plan", None),
                                 getattr(args, "style", None), getattr(args, "capability", None)))
    for kind, info in list(sources.items()):
        explicit = getattr(args, kind, None)
        if explicit or not isinstance(info, dict) or not info.get("path"):
            continue
        candidate = Path(info["path"])
        if not candidate.is_absolute():
            for base in (pkgdir, pkgdir.parent):
                if (base / info["path"]).exists():
                    candidate = base / info["path"]
                    break
        if candidate.is_file():
            try:
                sources[kind] = {"path": info["path"], "hash": digest(load_json(candidate))}
            except ToolError:
                pass
    return sources


def evaluate_items(pkgdir, manifest, sources):
    bindings = manifest.get("bindings", {})
    current = {k: v.get("hash") for k, v in sources.items() if isinstance(v, dict) and v.get("hash")}
    results = []
    for it in manifest.get("items", []):
        issues = []
        body = None
        rel = it.get("path")
        if not rel:
            issues.append(("missing_file", "未登记提示词文件路径"))
        else:
            _, body = body_of(pkgdir, it)
            if body is None:
                where = f"{rel}" + (f"#{it.get('heading')}" if it.get("heading") else "")
                issues.append(("missing_file", f"提示词文件或分节不存在: {where}"))

        placeholders = placeholders_of(body) if body is not None else list(it.get("placeholders", []))
        unresolved, mixed = [], False
        if body is not None:
            if MIXED_RE.search(body):
                mixed = True
                issues.append(("mixed_placeholder", "出现 {{Mixed n}} 手写编号痕迹，须整篇改为 {{Node <id>}}"))
            for tok in placeholders:
                if is_real_node_id(tok):
                    continue
                if is_real_node_id(bindings.get(tok, "")):
                    continue
                unresolved.append(tok)
            if unresolved:
                issues.append(("unbound_placeholder", "代号未绑定真实 ID: " + "、".join(unresolved[:12])))
            if it.get("draft_hash") and text_hash(body) != it["draft_hash"]:
                issues.append(("prompt_modified", "创作文件已修改但未重新绑定（draft_hash 不一致）"))

        stale_sources = []
        old_hashes = it.get("source_hashes") or {}
        pkg_sources = manifest.get("sources", {})
        for kind, new_hash in current.items():
            old_hash = old_hashes.get(kind)
            if not old_hash and isinstance(pkg_sources.get(kind), dict):
                old_hash = pkg_sources[kind].get("hash")
            if old_hash and old_hash != new_hash:
                stale_sources.append(kind)
        if stale_sources:
            issues.append(("stale_source", "上游变更需复核: " + ",".join(stale_sources)))

        codes = {c for c, _ in issues}
        if "missing_file" in codes:
            status = "missing"
        elif "stale_source" in codes:
            status = "stale"
        elif "prompt_modified" in codes:
            status = "modified"
        elif unresolved or mixed:
            status = "drafted"
        elif it.get("bound_path"):
            bound_file = pkgdir / it["bound_path"]
            status = "ready" if bound_file.is_file() and not stale_sources else "bound"
        else:
            status = "drafted"

        results.append({"id": it["id"], "kind": it.get("kind"), "node_ref": it.get("node_ref"),
                        "status": status, "path": rel, "heading": it.get("heading"),
                        "bound_path": it.get("bound_path"), "placeholders": placeholders,
                        "unresolved": unresolved, "mixed": mixed, "stale_sources": stale_sources,
                        "issues": [{"code": c, "message": m} for c, m in issues]})
    return results


def cmd_scan_package(args):
    pkgdir, mp, manifest = load_package(args)
    sources = refresh_sources(args, manifest, pkgdir)
    results = evaluate_items(pkgdir, manifest, sources)
    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    incomplete = [r for r in results if r["status"] in ("missing", "stale", "modified", "drafted")]

    enforce = bool(getattr(args, "strict", False))
    project_config = getattr(args, "project_config", None)
    if project_config:
        cfg = load_json(project_config)
        enforce = enforce or bool((cfg.get("prompt_package") or {}).get("enforce"))

    if enforce and incomplete:
        detail = "；".join(f"{r['id']}:{r['status']}" for r in incomplete[:20])
        raise ToolError("prompt_package_incomplete", f"提示词包未就绪（{len(incomplete)} 项）：{detail}")

    if getattr(args, "sync", False):
        by_id = {r["id"]: r for r in results}
        for it in manifest.get("items", []):
            r = by_id[it["id"]]
            it["status"] = r["status"]
            it["placeholders"] = r["placeholders"]
            it["unresolved"] = r["unresolved"]
        manifest["updated_at"] = now()
        atomic_json(mp, manifest)

    report = {"schema": PKG_SCHEMA, "ep": manifest.get("ep"),
              "package_status": "warn" if incomplete else "pass", "recommended": True,
              "enforce": enforce, "counts": counts, "items": results}
    if getattr(args, "out", None):
        atomic_json(args.out, report)
    return {"ep": manifest.get("ep"), "package_status": report["package_status"], "enforce": enforce,
            "counts": counts, "incomplete": len(incomplete),
            "issue_count": sum(len(r["issues"]) for r in results), "items": results,
            "report": str(Path(args.out).resolve()) if getattr(args, "out", None) else None,
            "manifest": str(mp.resolve())}


def _selected_items(manifest, wanted):
    selected = []
    wanted_nums = set()
    for w in wanted:
        n = node_num(w)
        if n is not None:
            wanted_nums.add(n)
    for it in manifest.get("items", []):
        if it.get("status") == "missing" or not it.get("path"):
            continue
        if not wanted:
            selected.append(it)
            continue
        n = node_num(it.get("node_ref")) or node_num(it["id"])
        if it["id"] in wanted or it.get("node_ref") in wanted or (n is not None and n in wanted_nums):
            selected.append(it)
    return selected


def cmd_bind_package(args):
    pkgdir, mp, manifest = load_package(args)
    bindings = dict(manifest.get("bindings", {}))
    if getattr(args, "bindings", None):
        bindings.update(load_json(args.bindings))
    for kv in (getattr(args, "set", None) or []):
        if "=" not in kv:
            raise ToolError("invalid_binding", f"--set 应为 代号=真实ID：{kv}")
        key, value = kv.split("=", 1)
        bindings[key.strip()] = value.strip()

    selected = _selected_items(manifest, getattr(args, "node", None) or [])
    if not selected:
        raise ToolError("no_items", "没有可绑定的条目（先 init-manifest 并准备提示词文件）")

    planned = []
    for it in selected:
        _, body = body_of(pkgdir, it)
        if body is None:
            raise ToolError("prompt_file_missing", f"{it['id']}: {it.get('path')}")
        unresolved = []

        def repl(match):
            token = match.group(1).strip()
            if is_real_node_id(token):
                return f"{{{{Node {token}}}}}"
            real = bindings.get(token)
            if real and is_real_node_id(real):
                return f"{{{{Node {real}}}}}"
            unresolved.append(token)
            return match.group(0)

        bound = NODE_PH_RE.sub(repl, body)
        planned.append((it, bound, sorted(set(unresolved)), bool(MIXED_RE.search(bound))))

    if getattr(args, "strict", False):
        bad = [(it["id"], u, mx) for it, _, u, mx in planned if u or mx]
        if bad:
            raise ToolError("prompt_unbound",
                            "；".join(f"{i} 未解析={u} mixed={mx}" for i, u, mx in bad[:10]))

    outdir = pkgdir / (getattr(args, "out_dir", None) or "bound")
    outdir.mkdir(parents=True, exist_ok=True)
    bound_count = 0
    all_unresolved, mixed_ids = {}, []
    for it, bound, unresolved, mixed in planned:
        prefix = KIND_PREFIX.get(it.get("kind"), "P")
        target = outdir / f"{prefix}-{it['id']}.txt"
        text = bound if bound.endswith("\n") else bound + "\n"
        atomic_text(target, text)
        it["bound_path"] = target.relative_to(pkgdir).as_posix()
        it["placeholders"] = placeholders_of(text)
        it["unresolved"] = unresolved
        it["text_hash"] = text_hash(text)
        it["bound_at"] = now()
        it["status"] = "drafted" if (unresolved or mixed) else "bound"
        if mixed:
            mixed_ids.append(it["id"])
        if unresolved:
            all_unresolved[it["id"]] = unresolved
        else:
            bound_count += 1

    manifest["bindings"] = bindings
    manifest["updated_at"] = now()
    atomic_json(mp, manifest)
    return {"bound": bound_count, "items": len(planned), "unresolved": all_unresolved,
            "mixed": mixed_ids, "bound_dir": str(outdir.resolve()),
            "artifact": artifact("prompt-bound", manifest.get("ep") or "package", mp, "prompt-ir")}


def cmd_export(args):
    if getattr(args, "manifest", None):
        pkgdir, _, manifest = load_package(argparse.Namespace(manifest=args.manifest, package_dir=None))
        if not getattr(args, "node", None):
            raise ToolError("missing_argument", "--manifest 导出需要 --node")
        nn = node_num(args.node)
        item = next((x for x in manifest["items"]
                     if x["id"] == args.node or x.get("node_ref") == args.node
                     or (nn is not None and (node_num(x.get("node_ref")) == nn or node_num(x["id"]) == nn))), None)
        if item is None:
            raise ToolError("item_not_found", f"manifest 中找不到节点: {args.node}")
        rel = item.get("bound_path") or item.get("path")
        if not rel:
            raise ToolError("no_prompt_file", f"{args.node} 尚未登记提示词文件")
        path = pkgdir / rel
        if not path.is_file():
            raise ToolError("prompt_file_missing", str(path))
        raw = path.read_text(encoding="utf-8-sig")
        is_bound = bool(item.get("bound_path") and rel == item.get("bound_path"))
        body = strip_meta(raw) if is_bound else extract_section(raw, item.get("heading"))
    else:
        if not getattr(args, "input", None):
            raise ToolError("missing_argument", "需要 --input，或 --manifest + --node")
        path = Path(args.input)
        if path.suffix.lower() == ".json":
            data = load_json(path)
            body = data.get("text")
            if body is None:
                raise ToolError("no_text_field", f"{path} 不是 RenderResult（缺 text 字段）")
        else:
            body = path.read_text(encoding="utf-8-sig")
        if getattr(args, "strip_meta", True):
            body = strip_meta(body)

    if not body.endswith("\n"):
        body += "\n"
    atomic_text(args.out, body)
    return {"out": str(Path(args.out).resolve()), "chars": len(body), "text_hash": text_hash(body),
            "artifact": artifact("prompt-text", getattr(args, "node", None) or "export",
                                 args.out, "prompt-ir")}


def _add_pkg_location(parser):
    parser.add_argument("--package-dir")
    parser.add_argument("--manifest")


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

    # 本地提示词文件包（建议流程，默认不阻断）
    sp = sub.add_parser("init-manifest", help="从节点计划与已落盘提示词文件生成/更新 manifest")
    _add_pkg_location(sp)
    sp.add_argument("--ep")
    sp.add_argument("--plan")
    sp.add_argument("--board")
    sp.add_argument("--style")
    sp.add_argument("--capability")
    sp.add_argument("--split-headings", action="store_true", help="把 03/05 这类按 ## N01 分节的合辑拆成条目")
    sp.add_argument("--out")

    sp = sub.add_parser("scan", aliases=["check-package"], help="检查提示词包缺失/未绑定/过期；默认只告警")
    _add_pkg_location(sp)
    sp.add_argument("--plan")
    sp.add_argument("--board")
    sp.add_argument("--style")
    sp.add_argument("--capability")
    sp.add_argument("--project-config", help="读取 prompt_package.enforce 决定是否硬阻断")
    sp.add_argument("--strict", action="store_true", help="未就绪即非零退出（默认 warn，退出 0）")
    sp.add_argument("--sync", action="store_true", help="把计算出的状态/占位回写 manifest")
    sp.add_argument("--out")

    sp = sub.add_parser("bind", help="把语义代号替换为真实节点 ID，派生 bound 正文（不覆盖创作源）")
    _add_pkg_location(sp)
    sp.add_argument("--bindings", help="代号->真实ID 的 JSON 映射文件")
    sp.add_argument("--set", action="append", help="追加单个映射，形如 KF60-01=i-xxx，可重复")
    sp.add_argument("--node", action="append", help="只绑定指定节点（id/node_ref/N 号），可重复")
    sp.add_argument("--out-dir", default="bound")
    sp.add_argument("--strict", action="store_true", help="存在未解析代号或 Mixed 时不写文件并报错")

    sp = sub.add_parser("export", help="从 RenderResult JSON 或提示词包条目导出纯正文 .txt/.md")
    sp.add_argument("--input")
    sp.add_argument("--manifest")
    sp.add_argument("--node")
    sp.add_argument("--out", required=True)
    sp.add_argument("--keep-meta", dest="strip_meta", action="store_false")
    sp.set_defaults(strip_meta=True)

    args = parser.parse_args()
    handlers = {"validate": cmd_validate, "card": cmd_card, "render": cmd_render, "diff": cmd_diff,
                "snapshot": cmd_snapshot, "init-manifest": cmd_init_manifest, "scan": cmd_scan_package,
                "check-package": cmd_scan_package, "bind": cmd_bind_package, "export": cmd_export}
    return run_command(lambda: handlers[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
