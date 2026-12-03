#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用漫剧技能 —— 文档流程图生成器。

用 Pillow（PIL）把工作流画成 PNG：文字准确、配色统一、可离线复现。
运行：
    python docs/build_diagrams.py
输出：
    docs/images/*.png
新增流程图：在本文件追加 draw_xxx() 并注册到 MAIN 即可。
"""
from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageFont, ImageDraw

# ---------------------------------------------------------------- 常量

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "images"
FONT_REG = "C:/Windows/Fonts/msyh.ttc"      # 微软雅黑
FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"  # 微软雅黑 粗体

INK = "#1E293B"        # 主文字
SUB = "#475569"        # 次要文字
LINE = "#94A3B8"       # 辅助线
WHITE = "#FFFFFF"

# 模块主题色：深色（边框/标题/箭头） + 浅色（底）
PALETTE = {
    "ops":    ("#475569", "#F1F5F9"),
    "story":  ("#2563EB", "#DBEAFE"),
    "board":  ("#7C3AED", "#EDE9FE"),
    "asset":  ("#0D9488", "#CCFBF1"),
    "prompt": ("#EA580C", "#FFEDD5"),
    "canvas": ("#DC2626", "#FEE2E2"),
    "ledger": ("#0891B2", "#CFFAFE"),
    "decision": ("#D97706", "#FEF3C7"),
    "gate":   ("#DB2777", "#FCE7F3"),
    "neutral": ("#64748B", "#F8FAFC"),
}

SCALE = 2  # 超采样：逻辑坐标 ×2 输出，保证清晰


# ---------------------------------------------------------------- 画布

class Diagram:
    def __init__(self, w: int, h: int, bg: str = WHITE):
        self.W, self.H = w, h
        self.img = Image.new("RGB", (w * SCALE, h * SCALE), bg)
        self.d = ImageDraw.Draw(self.img)
        self._fonts: dict[tuple, ImageFont.FreeTypeFont] = {}

    def font(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (size, bold)
        if key not in self._fonts:
            self._fonts[key] = ImageFont.truetype(
                FONT_BOLD if bold else FONT_REG, size * SCALE)
        return self._fonts[key]

    # 基础绘制（入参均为逻辑坐标）
    def rect(self, x, y, w, h, fill=None, outline=None, width=2, radius=14):
        s = SCALE
        box = [x * s, y * s, (x + w) * s, (y + h) * s]
        if radius:
            self.d.rounded_rectangle(box, radius=int(radius * s), fill=fill,
                                     outline=outline, width=int(width * s))
        else:
            self.d.rectangle(box, fill=fill, outline=outline,
                             width=int(width * s))

    def line(self, points, fill=LINE, width=2, dashed=False):
        pts = [(x * SCALE, y * SCALE) for x, y in points]
        if dashed:
            self._dashed(pts, fill, width)
        else:
            self.d.line(pts, fill=fill, width=int(width * SCALE),
                        joint="curve")

    def _dashed(self, pts, fill, width, dash=10, gap=7):
        s = SCALE
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            dx, dy = x2 - x1, y2 - y1
            dist = math.hypot(dx, dy)
            if dist == 0:
                continue
            ux, uy = dx / dist, dy / dist
            t = 0.0
            while t < dist:
                t2 = min(t + dash * s, dist)
                self.d.line([(x1 + ux * t, y1 + uy * t),
                             (x1 + ux * t2, y1 + uy * t2)],
                            fill=fill, width=int(width * s))
                t += (dash + gap) * s

    def polygon(self, points, fill, outline=None, width=2):
        pts = [(x * SCALE, y * SCALE) for x, y in points]
        self.d.polygon(pts, fill=fill)
        if outline:
            self.d.line(pts + [pts[0]], fill=outline,
                        width=int(width * SCALE))

    # 文字
    def text(self, x, y, content, size=18, bold=False, fill=INK,
             anchor="la", align="left"):
        self.d.text((x * SCALE, y * SCALE), content, font=self.font(size, bold),
                    fill=fill, anchor=anchor, align=align)

    def text_size(self, content, size, bold=False):
        f = self.font(size, bold)
        b = self.d.textbbox((0, 0), content, font=f)
        return b[2] / SCALE - b[0] / SCALE, b[3] / SCALE - b[1] / SCALE

    def wrap(self, content, size, max_w, bold=False):
        """按可用宽度逐字换行（中文友好），保留显式 \\n。"""
        f = self.font(size, bold)
        lines_out: list[str] = []
        for raw in content.split("\n"):
            cur = ""
            for ch in raw:
                trial = cur + ch
                w = self.d.textlength(trial, font=f) / SCALE
                if w > max_w and cur:
                    lines_out.append(cur)
                    cur = ch
                else:
                    cur = trial
            lines_out.append(cur)
        return lines_out

    # 语义元素 -----------------------------------------------------------
    def box(self, x, y, w, h, title, body="", key="neutral", title_size=20,
            body_size=16, radius=16):
        dark, light = PALETTE[key]
        self.rect(x, y, w, h, fill=light, outline=dark, width=2.5, radius=radius)
        pad = 14
        cy = y + pad
        if title:
            tlines = self.wrap(title, title_size, w - pad * 2, bold=True)
            for tl in tlines:
                tw = self.text_size(tl, title_size, True)[0]
                self.text(x + w / 2, cy, tl, title_size, True, dark,
                          anchor="ma")
                cy += title_size + 5
            if body:
                cy += 6
        if body:
            blines = self.wrap(body, body_size, w - pad * 2)
            for bl in blines:
                bw = self.text_size(bl, body_size)[0]
                self.text(x + w / 2, cy, bl, body_size, False, SUB,
                          anchor="ma")
                cy += body_size + 5

    def diamond(self, cx, cy, w, h, content, key="decision", size=18):
        dark, light = PALETTE[key]
        self.polygon([(cx, cy - h / 2), (cx + w / 2, cy),
                      (cx, cy + h / 2), (cx - w / 2, cy)],
                     fill=light, outline=dark, width=2.5)
        lines = self.wrap(content, size, w * 0.62, bold=True)
        total = len(lines) * (size + 4) - 4
        yy = cy - total / 2
        for ln in lines:
            self.text(cx, yy, ln, size, True, dark, anchor="ma")
            yy += size + 4

    def arrow(self, points, key=None, color=None, width=3, label=None,
              dashed=False, label_size=15, head=12, label_xy=None):
        col = color or PALETTE[key][0]
        self.line(points, fill=col, width=width, dashed=dashed)
        x1, y1 = points[-2]
        x2, y2 = points[-1]
        ang = math.atan2(y2 - y1, x2 - x1)
        a1, a2 = ang + math.radians(155), ang - math.radians(155)
        tri = [(x2, y2),
               (x2 + head * math.cos(a1), y2 + head * math.sin(a1)),
               (x2 + head * math.cos(a2), y2 + head * math.sin(a2))]
        self.polygon(tri, fill=col)
        if label:
            if label_xy is not None:
                mx, my = label_xy
            else:
                mx, my = points[0]
                if len(points) >= 3:
                    mid = len(points) // 2
                    mx, my = points[mid]
                else:
                    mx = (x1 + x2) / 2
                    my = (y1 + y2) / 2
            tw, th = self.text_size(label, label_size, True)
            self.rect(mx - tw / 2 - 6, my - th / 2 - 3,
                      tw + 12, th + 6, fill=WHITE, radius=6)
            self.text(mx, my, label, label_size, True, col, anchor="mm")

    def band(self, x, y, w, h, label, key, size=18):
        dark, light = PALETTE[key]
        self.rect(x, y, w, h, fill=light, outline=None, radius=12)
        self.text(x + 16, y + 12, label, size, True, dark)

    def title(self, content, sub=""):
        self.text(40, 28, content, 30, True, INK)
        if sub:
            self.text(42, 72, sub, 17, False, SUB)

    def legend(self, x, y, items, size=15):
        cx = x
        for label, key in items:
            dark, light = PALETTE[key]
            tw = self.text_size(label, size)[0]
            self.rect(cx, y, 22, 22, fill=light, outline=dark, width=2,
                      radius=5)
            self.text(cx + 30, y + 11, label, size, False, INK,
                      anchor="lm")
            cx += 30 + tw + 22

    def save(self, name: str):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        p = OUT_DIR / name
        self.img.save(p, "PNG")
        return p


# ---------------------------------------------------------------- 图 1：四层结构

def draw_architecture() -> str:
    g = Diagram(1500, 920)
    g.title("四层结构：卡 → 细则 → 契约 → 校验器",
            "同一条规则只写一处；卡给结论与指针，细则给完整规则，工具只做确定性检查")

    # 顶部入口
    g.box(490, 120, 520, 96, "ops 唯一入口 · 动作索引",
          "任何产出动作先查索引：动作 → 必读 → 动手前三问", "ops")

    cols = [
        ("skills/<skill>/SKILL.md", "执行卡", "这一刻做什么、禁区、预检、步骤与交接；答不上三问不动手", "ops", 40),
        ("skills/<skill>/references/", "细则", "某类问题的完整规则；只有卡指向时才读，改规则只改这一处", "story", 385),
        ("schemas/", "契约", "54 份 JSON Schema：输入输出数据结构，工具与人工都按它校验", "ledger", 730),
        ("tools/", "校验器", "7 个确定性工具：结构/契约检查，不代替创作判断，不补默认值", "canvas", 1075),
    ]
    cw, ch = 335, 300
    for path, tag, desc, key, x in cols:
        g.box(x, 330, cw, ch, tag, path + "\n\n" + desc, key,
              title_size=22, body_size=16)

    # 关系箭头
    g.arrow([(750, 216), (750, 270), (207, 270), (207, 330)], key="ops",
            label="定位当前动作")
    for rx in (375, 720, 1065):
        g.arrow([(rx, 480), (rx + 10, 480)], color=LINE, width=2.5, head=9)

    # 底部规则
    g.box(40, 700, 1420, 165, "四条运转规则",
          "① 单一入口：先查 ops 动作索引，再选技能　　② 一个动作一个 owner：职责不重叠，跨技能只在交付处发生\n"
          "③ 一条规则只写一处：细则在 references，卡里只留结论与指针　　④ 工具通过 ≠ 内容通过：成片质量由人/模型验收",
          "neutral", title_size=20, body_size=17)
    return str(g.save("architecture.png"))


# ---------------------------------------------------------------- 图 2：端到端总工作流

def draw_overview() -> str:
    g = Diagram(1600, 1140)
    g.title("端到端生产工作流：四个阶段，每步唯一 owner",
            "故事线 / 视觉线 / 执行线并行汇合；B+ 为建议的提示词落盘步骤（非硬门）；ops 路由交付，ledger 贯穿编号")

    # 阶段 A
    g.band(40, 110, 1520, 175, "阶段 A · 项目与来源准备", "ops")
    g.box(60, 155, 280, 110, "ops：定目标范围", "run_mode、授权边界、查第一步", "ops")
    g.box(360, 155, 320, 110, "story：原文入库", "登记 hash、SourceRef、证据窗口", "story")
    g.box(700, 155, 340, 110, "asset：建画风（可并行）", "无 approved 画风走五步 SOP", "asset")
    g.box(1060, 155, 300, 110, "人工确认门", "来源完整性、冲突版本、画风试产", "gate")
    g.arrow([(800, 285), (800, 315)], color=INK, width=3.5)

    # 阶段 B
    g.band(40, 320, 1520, 180, "阶段 B · 故事与分镜", "story")
    g.box(60, 365, 300, 115, "story：抽 EV / BEAT / PU", "组织单元、开放承诺、分集", "story")
    g.box(380, 365, 300, 115, "story：Focus Loop", "begin→check→commit 逐单元锁状态", "story")
    g.box(700, 365, 330, 115, "board：写分镜", "SceneContract、Shot、对白音效、指标", "board")
    g.box(1050, 365, 310, 115, "人工确认门", "语义质量、canon 一致、冻结范围", "gate")
    g.arrow([(800, 500), (800, 530)], color=INK, width=3.5)

    # 建议步骤 B+（软门，非强制）
    g.box(40, 510, 1520, 96,
          "建议步骤 B+ · 文本侧批量落本地提示词文件（非硬门，可跳过）",
          "分镜/计划冻结 → 强模型批量写图/视频提示词（语义代号占位）→ prompt-ir init-manifest / scan；真实 ID 与能力就绪后 bind 派生 bound；不落地仍可走 IR render",
          "prompt", title_size=17, body_size=15)
    g.arrow([(800, 606), (800, 633)], color=INK, width=3.5, dashed=True)

    # 阶段 C
    g.band(40, 633, 1520, 170, "阶段 C · 资产注册与制作", "asset")
    g.box(60, 675, 280, 112, "board：提资产需求", "AssetRequirement，区分编号/出图", "board")
    g.box(360, 675, 290, 112, "ledger：ensure 判重", "复用/新号/升版/延迟/人工审", "ledger")
    g.box(670, 675, 360, 112, "asset：分类出图", "R/C/X 人物、M/L/S 场景、P/F 道具、U 特效", "asset")
    g.box(1050, 675, 310, 112, "ledger：回填入库", "commit-production + 账实 reconcile", "ledger")
    g.arrow([(800, 803), (800, 832)], color=INK, width=3.5)

    # 阶段 D
    g.band(40, 832, 1520, 190, "阶段 D · 节点、提示词与画布执行", "canvas")
    d5 = [
        ("canvas：归组判 KF", "节点组成、断点 N-A/B/C/D", "canvas", 60),
        ("prompt：包或 IR", "有包 scan/bind 取 bound；否则 validate→render", "prompt", 348),
        ("canvas：建画布节点", "授权后 create，先建≤5回读", "canvas", 636),
        ("授权 run + 回读", "tv-integrity 核对布局文本", "canvas", 924),
        ("ops：集成交付", "媒体证据、残余风险", "ops", 1212),
    ]
    for t, b, k, x in d5:
        g.box(x, 874, 270, 120, t, b, k)

    g.box(40, 1040, 1520, 66, "贯穿全程的人工确认",
          "低置信分类与改号合并废号、每批外部写入、每批计费生成、真实图片/视频内容验收——文本通过不等于成片通过",
          "gate", title_size=18, body_size=16)
    return str(g.save("flow-overview.png"))


# ---------------------------------------------------------------- 图 3：单一入口路由

def draw_routing() -> str:
    g = Diagram(1400, 940)
    g.title("路由流程：动作 → 索引 → 三问 → 唯一 owner",
            "不是先想技能名再进去看，而是先查动作索引那一行")

    g.box(500, 110, 400, 85, "用户提出任务", "一句话目标 + 范围 + 授权说明", "neutral")
    g.arrow([(700, 195), (700, 225)], color=INK)
    g.box(470, 225, 460, 90, "ops：查 action-index 动作索引",
          "这一行列出必读顺序与动手前三问", "ops")
    g.arrow([(700, 315), (700, 335)], color=INK)

    g.diamond(700, 400, 280, 130, "三问能答上？", "decision", 18)
    # 否分支
    g.arrow([(560, 400), (340, 400)], key="decision", dashed=True,
            label="否：停手")
    g.box(60, 360, 280, 80, "返回短缺口", "补齐版本/授权/事实再动", "gate")
    # 是分支树
    g.arrow([(700, 465), (700, 520)], key="decision", label="是")
    owners = [
        ("ops", "谁去干、按什么顺序"),
        ("story", "戏该不该存在、谁想要什么"),
        ("board", "这镜怎么拍、怎么切"),
        ("asset", "几套衣服、画成啥样"),
        ("prompt", "提示词怎么写"),
        ("canvas", "节点能不能跑、落盘"),
        ("ledger", "号能不能新开"),
    ]
    bw, gap, x0 = 175, 12, 51
    centers = []
    for i, (name, desc) in enumerate(owners):
        x = x0 + i * (bw + gap)
        g.box(x, 555, bw, 175, name, desc, name, title_size=20, body_size=15)
        centers.append(x + bw / 2)
    g.line([(centers[0], 520), (centers[-1], 520)], fill=PALETTE["decision"][0],
           width=2.5)
    for cx in centers:
        g.arrow([(cx, 520), (cx, 555)], color=PALETTE["decision"][0],
                width=2.5, head=9)

    g.box(51, 775, 1297, 105, "run-context 何时建",
          "轻量单步（改一句、查一个号）不建；一集分镜、一批出图/节点、外部写入、计费生成、中断接手必建——字段只留目标、下一动作、版本、产物引用与风险",
          "neutral", title_size=18, body_size=16)
    return str(g.save("flow-routing.png"))


# ---------------------------------------------------------------- 图 4：Focus Loop

def draw_focus_loop() -> str:
    g = Diagram(1400, 1060)
    g.title("Focus Loop：逐单元创作，失败不污染正式稿",
            "连续叙事不直接写正文，而是 packet → candidate → 硬校验 → 语义复核 → 原子提交")

    bx, bw = 420, 480
    g.box(bx, 110, bw, 90, "begin：锁 state_version", "构建 FocusPacket，只带当前单元所需信息", "story")
    g.box(bx, 225, bw, 90, "candidate：单元草稿", "说明 coverage 覆盖项与 state_delta 状态变化", "story")
    g.box(bx, 340, bw, 95, "check：五类硬检查", "版本、覆盖、未来边界、已知锚点、未声明重复", "story")
    g.diamond(660, 510, 280, 120, "硬检查通过？", "decision")
    g.box(bx, 600, bw, 90, "语义复核（模型/人）", "重复对白、设定遗忘、逻辑不连贯", "gate")
    g.diamond(660, 770, 280, 120, "复核通过？", "decision")
    g.box(bx, 860, bw, 95, "commit：原子提交", "绑定 candidate/review hash 与状态版本，乐观锁+幂等键", "story")

    # 主链箭头
    for y1, y2 in [(200, 225), (315, 340), (435, 450), (570, 600),
                   (690, 710), (830, 860)]:
        g.arrow([(660, y1), (660, y2)], color=INK, width=3)

    # 左侧失败回路
    g.arrow([(520, 510), (370, 510), (370, 270), (420, 270)],
            key="decision", dashed=True, label="硬检查失败",
            label_xy=(445, 510))
    g.arrow([(520, 770), (320, 770), (320, 270), (370, 270)],
            key="decision", dashed=True, label="复核驳回",
            label_xy=(420, 770))
    g.box(60, 860, 320, 95, "版本冲突", "重建 packet 后再提交，不覆盖前态", "ledger")

    # 右侧说明
    g.box(960, 225, 380, 170, "FocusPacket 只带",
          "前态、canon、系统/等级、场景/道具、前拍结果、未来禁区 forbidden", "story")
    g.box(960, 600, 380, 120, "resume 中断恢复",
          "只恢复当前单元与 pending journal，不重放已提交内容", "ops")
    g.arrow([(900, 155), (960, 270)], key="story", dashed=True, width=2)
    return str(g.save("flow-focus-loop.png"))


# ---------------------------------------------------------------- 图 5：资产注册与制作

def draw_asset_flow() -> str:
    g = Diagram(1500, 1000)
    g.title("资产注册与制作流程：先 ensure 拿号，再出图入库",
            "编号需求与出图需求分开；自动编号不等于自动出图，低置信分类走人工")

    g.box(500, 105, 500, 85, "board：AssetRequirement",
          "区分 id_required 与 image_required", "board")
    g.arrow([(750, 190), (750, 215)], color=INK)
    g.box(480, 215, 540, 90, "ledger：ensure 判重编号",
          "按 semantic_key 判重，高置信在锁内分配 ID", "ledger")

    results = [
        ("existing_id", "复用既有号", "ledger"),
        ("new_id", "高置信新号", "ledger"),
        ("version_only", "同号升版", "ledger"),
        ("deferred", "只登记语义", "gate"),
        ("needs_review", "人工 apply-review", "gate"),
    ]
    rw, gap, x0 = 270, 15, 45
    for i, (name, desc, key) in enumerate(results):
        x = x0 + i * (rw + gap)
        g.box(x, 340, rw, 90, name, desc, key, title_size=19, body_size=15)
    g.arrow([(750, 305), (750, 340)], color=INK)

    # 出图分类
    cats = [
        ("人物 R → C → X", "R 身份母版定版出声纹；必产首张 C 定妆；每个上片造型一张 C；X 微表情", "asset", 45),
        ("场景 M → L / S", "M 全览→L 俯视布局；S 机位背景从 M 派生，S 住集画布", "asset", 410),
        ("道具 P / F", "P 稳定实体一件一卡四面图；F 一次性小件", "asset", 775),
        ("特效 U", "纯黑底只画形状；形状复现≥2 次才出图", "asset", 1140),
    ]
    cw, ch = 345, 195
    centers = []
    for t, b, k, x in cats:
        g.box(x, 510, cw, ch, t, b, k, title_size=20, body_size=16)
        centers.append(x + cw / 2)
    g.line([(750, 430), (750, 480)], fill=INK, width=3)
    g.line([(centers[0], 480), (centers[-1], 480)], fill=INK, width=3)
    for cx in centers:
        g.arrow([(cx, 480), (cx, 510)], color=INK, width=2.5, head=10)

    g.box(45, 745, 690, 95, "commit-production 回填",
          "版本、媒体、外部映射，以 expected_record_version 提交", "ledger")
    g.box(765, 745, 690, 95, "reconcile 账实对账",
          "缺失、假完成、野号、映射不一致；只读报告不自动修", "ledger")
    g.arrow([(735, 792), (765, 792)], color=INK)
    g.box(45, 875, 1410, 80, "人工确认",
          "画风批准、改号/合并/废号、风格一致性、真实图片质量——没出图的号走缺口报告，不撤号",
          "gate", title_size=18, body_size=16)
    return str(g.save("flow-asset.png"))


# ---------------------------------------------------------------- 图 6：提示词渲染

def draw_prompt_flow() -> str:
    g = Diagram(1400, 880)
    g.title("提示词流程：Prompt IR → 确定性渲染 → 快照",
            "本技能只生产文本，不碰画布；引用按需槽位，台词独立成段")

    g.box(380, 105, 520, 80, "输入",
          "NodeContract、StyleProfile、cue、CapabilityProfile", "neutral")
    g.box(380, 210, 520, 90, "构建 Prompt IR",
          "refs / blocks / dialogue / global_constraints / provenance", "prompt")
    g.box(380, 330, 520, 80, "validate 校验",
          "引用、时间轨、版本与参考上限", "prompt")
    g.box(380, 435, 520, 85, "render 确定性渲染",
          "按 StyleProfile 框架输出，绑定留到执行期", "prompt")
    g.box(380, 545, 520, 85, "snapshot 快照",
          "冻结 rendered_text_hash，修改只出最小 diff", "prompt")
    for y1, y2 in [(185, 210), (300, 330), (410, 435), (520, 545)]:
        g.arrow([(640, y1), (640, y2)], color=INK, width=3)

    g.box(60, 210, 290, 240, "十个引用槽位",
          "首帧/关键帧模仿/尾帧/平面布局/背景场景/人物/声音/群像/道具/特效——按需选，人物只许 C，不挂上游视频",
          "asset", title_size=19, body_size=15)
    g.box(930, 210, 410, 150, "声纹与情绪",
          "Voice 与 R 同号；开口必有声纹；情绪写文本侧，声纹只定音色", "prompt")
    g.box(930, 385, 410, 120, "diff",
          "修改后最小差异；未变化不重渲染、不重复快照", "prompt")
    g.box(60, 670, 1280, 90, "人工确认（P1）",
          "真实成片内容需外部验收：不以文本/校验通过冒充成片通过；音效行不写 BGM 与配乐",
          "gate", title_size=18, body_size=16)
    return str(g.save("flow-prompt.png"))


# ---------------------------------------------------------------- 图 7：画布执行

def draw_canvas_flow() -> str:
    g = Diagram(1500, 1010)
    g.title("画布执行流程：归组 → 节点 → 画布 → 回读 → 授权运行",
            "坐标只在创建时能传；先建≤5 个回读全对，才按授权 run")

    bx, bw, cx = 380, 600, 680
    steps = [
        (105, 80, "归组", "几集一张画布；S 住集画布，母版住资产面板"),
        (205, 85, "节点组成", "断点 N-A/B/C/D，覆盖镜恰好一次"),
        (310, 85, "KF 判定", "四问判必要性，三种强制出帧"),
        (415, 85, "建画布", "不传 folderId，建完搬进项目空间"),
        (520, 80, "坐标规划", "x/y 放顶层，步长 900/600，重叠为 0"),
        (620, 85, "建 ≤5 回读", "先建不 run，回读坐标全对才继续"),
    ]
    for y, h, t, b in steps:
        g.box(bx, y, bw, h, t, b, "canvas", title_size=19, body_size=15)
    links = [(185, 205), (290, 310), (395, 415), (500, 520), (600, 620),
             (705, 720)]
    for y1, y2 in links:
        g.arrow([(cx, y1), (cx, y2)], color=INK, width=2.8)

    g.diamond(cx, 775, 300, 110, "写/生成授权到手？", "decision", 17)
    g.box(bx, 860, bw, 90, "run → 回读 → 交付",
          "tv-integrity 核对布局文本；ops 集成交付列残余风险", "ops")
    g.arrow([(cx, 830), (cx, 860)], key="decision", label="是")

    g.box(50, 730, 300, 90, "否：停在当前层",
          "只出设计稿 / 只建不 run，等授权", "gate")
    g.arrow([(530, 775), (350, 775)], key="decision", dashed=True)
    g.box(50, 310, 300, 200, "写入与恢复",
          "结果未知按幂等键查询；节点冻结出副本；禁 sleep；出错先查 mcp-pitfalls",
          "canvas", title_size=19, body_size=15)
    g.box(1010, 205, 430, 190, "模型与模式",
          "参数取当前 CapabilityProfile；先 create 再 update 切模型；模式一律全能参考",
          "canvas", title_size=19, body_size=15)
    g.box(1010, 415, 430, 190, "生成预算",
          "单节点≤2 次；单集≤帧数+3；整批≤Σ帧数×1.5；同节点同词不重复跑",
          "canvas", title_size=19, body_size=15)
    return str(g.save("flow-canvas.png"))


# ---------------------------------------------------------------- 图 8：授权三层

def draw_authorization() -> str:
    g = Diagram(1300, 820)
    g.title("授权三层：缺一层就停在哪一层",
            "只读、外部写入、计费生成是三次独立授权，写授权不包含生成")

    layers = [
        ("① 只读", "默认允许", "读项目/画布/账本，跑校验工具", "neutral", 50),
        ("② 外部写入", "批次写授权", "建改画布与节点、入库改账；没有授权只出设计稿", "ops", 450),
        ("③ 计费生成", "逐批生成授权", "图片/视频/语音；没有授权只建不 run", "gate", 850),
    ]
    for t, tag, b, k, x in layers:
        g.box(x, 180, 360, 280, t, tag + "\n\n" + b, k, title_size=24,
              body_size=17)
    g.arrow([(410, 320), (450, 320)], color=INK, width=3.5)
    g.arrow([(810, 320), (850, 320)], color=INK, width=3.5)

    g.box(50, 520, 1200, 220, "三条铁律",
          "① 写授权不包含生成，generate 需另外批次授权\n"
          "② 生成授权按批次，不按项目；逐批明确节点、模型、参数、任务数与预算\n"
          "③ 授权范围变了重新确认，不沿用上一批的「上次都行」",
          "decision", title_size=21, body_size=18)
    return str(g.save("flow-authorization.png"))


# ---------------------------------------------------------------- 图 9：失败恢复

def draw_recovery() -> str:
    g = Diagram(1400, 920)
    g.title("失败恢复：先分诊，再各回各家",
            "同一个错第二次出现，说明上一次归错了类——先重新分类，别急着再试")

    g.box(500, 105, 400, 85, "执行失败 / 结果未知", "报错、超时、驳回、回读不一致", "neutral")
    g.arrow([(700, 190), (700, 205)], color=INK)
    g.diamond(700, 275, 320, 130, "分诊：哪一类？", "decision", 18)

    kinds = [
        ("技术失败", "报错/超时/参数静默；回 canvas mcp-pitfalls，按幂等键查询", "canvas", 50),
        ("内容失败", "画面不对/脸不像/动作不通；回 asset 造型或 board 镜头", "asset", 380),
        ("结构失败", "漏镜/时长不平/接不上；回 board 指标再到 canvas", "board", 710),
        ("审核失败", "复核驳回/越红线；回当前单元改 candidate", "gate", 1040),
    ]
    bw, bh = 310, 200
    centers = []
    for t, b, k, x in kinds:
        g.box(x, 420, bw, bh, t, b, k, title_size=20, body_size=16)
        centers.append(x + bw / 2)
    g.line([(700, 340), (700, 380)], fill=PALETTE["decision"][0], width=3)
    g.line([(centers[0], 380), (centers[-1], 380)],
           fill=PALETTE["decision"][0], width=3)
    for cxp in centers:
        g.arrow([(cxp, 380), (cxp, 420)], color=PALETTE["decision"][0],
                width=2.5, head=10)

    g.box(50, 680, 1300, 170, "恢复原则",
          "① 写结果未知：用原 idempotency_key 定向查询，不换键重发、不盲目重放\n"
          "② 生成失败必须分诊，禁止盲目换词重试；同一提示词同一节点不重复跑\n"
          "③ 上游有问题只返回短缺口，接收者不顺手改上游权威产物",
          "neutral", title_size=20, body_size=17)
    return str(g.save("flow-recovery.png"))


# ---------------------------------------------------------------- 图 10：分镜生产与打斗分级

def draw_board_flow() -> str:
    g = Diagram(1400, 890)
    g.title("分镜生产：调度 → 镜头 → 音轨 → 配平，打斗按 A/B/C 分级",
            "BLOCK 管叙事空间，BOARD 管镜头，ACTION 管打斗，三者不互相代替")

    g.box(450, 105, 500, 75, "输入：StoryUnit + NarrativeState",
          "场景 canon、能力力量关系、项目 pacing", "neutral")
    g.arrow([(700, 180), (700, 210)], color=INK)

    g.box(60, 215, 380, 135, "BLOCK 叙事空间",
          "站位/朝向/画外/轴线，产出 SceneContract", "board")
    g.box(510, 215, 380, 135, "BOARD 镜头",
          "起幅/一次动作/落幅 + CameraSpec", "board")
    g.box(960, 215, 380, 135, "音轨",
          "DialogueCue 台词、SoundCue 音效与静默原因", "board")
    g.arrow([(440, 282), (510, 282)], color=INK, width=2.5)
    g.arrow([(890, 282), (960, 282)], color=INK, width=2.5)

    g.arrow([(700, 350), (700, 385)], color=INK)
    g.box(300, 385, 800, 95, "三项配平（board-metrics）",
          "字数↔时长、静音/无台词占比、单镜时长——写的时候一起算，改一项重算另两项", "board")

    g.box(60, 530, 380, 160, "A 级打斗",
          "本集唯一爽点，独立番外可多镜；一集最多一个，不许降级", "gate")
    g.box(510, 530, 380, 160, "B 级打斗",
          "次要冲突，只改画面列、≤1 姿态锚点，复用已有特效形状", "board")
    g.box(960, 530, 380, 160, "C 级打斗",
          "余波威慑，只给「少了什么」，无光无招式", "board")
    g.arrow([(700, 480), (700, 510)], color=INK)

    g.arrow([(700, 690), (700, 720)], color=INK)
    g.box(300, 720, 800, 80, "输出：Shot + BoardMetrics",
          "阅读版从已接受分镜单向生成，不回写权威正文", "neutral")
    return str(g.save("flow-board.png"))


# ---------------------------------------------------------------- 图 11：编号状态机

def draw_ledger_flow() -> str:
    g = Diagram(1400, 920)
    g.title("编号状态机：ensure 判重决定复用、新号还是人工审",
            "任何技能都可提交语义，只有 ledger 分配 ID；已发 ID 永不重用")

    g.box(450, 105, 500, 80, "输入：EnsureRequest",
          "semantic_key + payload_hash + 幂等键", "neutral")
    g.arrow([(700, 185), (700, 190)], color=INK)
    g.diamond(700, 255, 300, 120, "semantic_key 已存在？", "decision")

    g.box(80, 215, 300, 100, "是：复用，不换号",
          "existing_id；payload 变了 version_only 升版", "ledger")
    g.arrow([(550, 255), (380, 255)], key="decision", label="是")

    g.arrow([(700, 315), (700, 370)], key="decision", label="否")
    g.diamond(700, 430, 320, 120, "分类置信度 ≥ 阈值？", "decision")
    g.box(1020, 390, 300, 100, "是：new_id",
          "高置信在锁内分配，初始化生产记录", "ledger")
    g.arrow([(860, 430), (1020, 430)], key="decision", label="是")

    g.arrow([(700, 490), (700, 545)], key="decision", label="否")
    g.box(500, 545, 400, 90, "needs_review / deferred",
          "人工 apply-review 裁定；deferred 只登记语义", "gate")

    g.box(80, 700, 600, 120, "commit-production",
          "出图即入库，只认 i- 源节点；回填版本、媒体与外部映射", "ledger")
    g.box(720, 700, 600, 120, "reconcile 账实对账",
          "缺失/假完成/野号/映射不一致；缺口不撤号，报告只读", "ledger")
    g.arrow([(680, 760), (720, 760)], color=INK, width=2.5)
    return str(g.save("flow-ledger.png"))


# ---------------------------------------------------------------- 图 12：模型选择与配置读取链路

def draw_model_selection() -> str:
    g = Diagram(1500, 1130)
    g.title("模型选择与配置读取链路",
            "显式 ＞ 批次授权 ＞ 项目默认 ＞ 实时能力契约；model_preferences 是项目策略，不是平台能力")

    cx = 600
    g.box(370, 104, 460, 66, "建节点 / 批次 generate",
          "确定用途 kf / asset / video 与节点清单", "neutral", title_size=19, body_size=15)
    g.arrow([(cx, 170), (cx, 196)], color=INK)

    g.box(370, 196, 460, 92, "按优先级解析模型",
          "显式 model ＞ 批次授权 model ＞ defaults[用途]\nkf/asset → image 兜底 → default",
          "canvas", title_size=19, body_size=15)
    g.arrow([(cx, 288), (cx, 322)], color=INK)

    g.diamond(cx, 380, 300, 116, "解析到模型？", "decision", 18)
    g.box(40, 330, 292, 100, "否：看 enforce",
          "true → model_unresolved 阻塞\nfalse → 告警，按 get_model 显式选模",
          "gate", title_size=18, body_size=15)
    g.arrow([(450, 380), (332, 380)], key="decision", dashed=True, label="否")
    g.arrow([(cx, 438), (cx, 470)], key="decision", label="是")

    g.diamond(cx, 528, 330, 116, "白名单校验通过？", "decision", 18)
    g.box(40, 480, 292, 96, "model_not_allowed",
          "allowed 非空且未命中：停手\n改 allowed/defaults 或换模型",
          "gate", title_size=18, body_size=15)
    g.arrow([(435, 528), (332, 528)], key="decision", dashed=True, label="否")
    g.arrow([(cx, 586), (cx, 616)], key="decision", label="是/名单为空")

    g.box(370, 616, 460, 96, "读 CapabilityProfile（get_model）",
          "参数名、supported_modes、时长域、参考上限\n记录 contract_hash / fetched_at",
          "prompt", title_size=19, body_size=15)
    g.arrow([(cx, 712), (cx, 742)], color=INK)

    g.box(370, 742, 460, 88, "批次授权核对",
          "approved_node_ids 全覆盖；节点显式模型 = 授权 model（一批一模型）",
          "ops", title_size=19, body_size=15)
    g.arrow([(cx, 830), (cx, 863)], color=INK)

    g.diamond(cx, 918, 300, 110, "全部通过？", "decision", 18)
    g.box(40, 872, 292, 92, "停在当前层",
          "改配置 / 重读契约 / 补授权\n不盲目换词重试",
          "gate", title_size=18, body_size=15)
    g.arrow([(450, 918), (332, 918)], key="decision", dashed=True, label="否")
    g.arrow([(cx, 973), (cx, 1004)], key="decision", label="是")

    g.box(370, 1004, 460, 80, "create/update 节点 → 授权后 generate",
          "先建 ≤5 个回读坐标；产出后 tv-integrity + text_diff 验收",
          "ledger", title_size=18, body_size=15)

    # 右侧说明栏
    g.box(890, 196, 570, 150, "配置从哪来",
          "project.yaml → runtime.model_preferences：\nenforce、allowed、defaults(kf/asset/image/video/default)、parameters\n--project-config 自动提取 runtime 段，也可 --preferences 传 JSON",
          "neutral", title_size=19, body_size=15)
    g.box(890, 372, 570, 172, "三条原则",
          "① 偏好 ≠ 平台能力，参数以实时 CapabilityProfile 为准\n"
          "② 出厂 defaults 全为 null，不偷藏具体模型\n"
          "③ 批次授权 model 是生成时权威；节点显式值必须与它一致",
          "decision", title_size=19, body_size=15)
    g.box(890, 568, 570, 196, "确定性工具：plan-validator check-models",
          "--usage 做单点默认解析；\n--nodes + --authorization + --capability 做批次门\n"
          "子码：model_not_allowed、model_unresolved\n"
          "node_not_approved、authorization_model_mismatch\n"
          "duration_out_of_domain、too_many_references",
          "canvas", title_size=19, body_size=15)
    g.box(890, 776, 570, 140, "YAML / JSON 与零依赖",
          "工具核心零第三方依赖：直接读 .yaml 需可选 PyYAML；\n"
          "否则由 agent 把 runtime.model_preferences 物化为 JSON 传入。\n"
          "无配置不影响离线设计、校验与只建不 run。",
          "ledger", title_size=19, body_size=15)
    return str(g.save("flow-model-selection.png"))


# ---------------------------------------------------------------- 图 13：LibTV MCP 真实调度链路

def draw_libtv_mcp() -> str:
    g = Diagram(1500, 900)
    g.title("LibTV 真实调度链路：离线技能层 → Agent → 官方 MCP → 平台",
            "本包只规定怎么用并提供离线校验器；真实写入与计费生成必须经 LibTV MCP 连接器与三层授权")

    cols = [
        (40, 300, "① 离线工作层（本技能包）", "neutral",
         "skills 规则与动作索引\nschemas 数据契约\n7 个确定性工具\n产物：Plan / PromptIR / 授权 JSON\n测试用 fake_node_store，不联网"),
        (385, 305, "② Agent 编排层", "ops",
         "读 project.yaml 与授权三层\nprompt-ir 渲染、check-models 模型门\n按动作索引选择 MCP 方法\n幂等键、run-context、失败分诊"),
        (730, 330, "③ LibTV 官方 MCP 连接器", "canvas",
         "server 名 libtv，前缀 mcp__libtv__*\ndoctor / get_model / search_models\ncreate_project / update_project\ncreate_node / update_node\napply_asset_to_canvas / read_node\nrun·generate 以官方工具定义为准"),
        (1105, 355, "④ LibTV 平台", "ledger",
         "项目空间（唯一 spaceId）\n集画布 / 资产面板\n节点、参考图与生成任务\n图片 / 视频 / 声音产物\n回读坐标、引用绑定与文本"),
    ]
    for x, w, title, key, body in cols:
        g.box(x, 118, w, 350, title, body, key, title_size=19, body_size=15)
    for x1, x2 in [(340, 385), (690, 730), (1060, 1105)]:
        g.arrow([(x1, 293), (x2, 293)], color=INK, width=3.2)

    g.box(40, 492, 1420, 92, "标准真实时序（外部写入 + 生成授权齐备）",
          "取 spaceId → 建画布并 update_project 搬进空间 → apply_asset_to_canvas 挂母版 → get_model 读契约并过 check-models →\n"
          "create_node（x/y、model、prompt 放顶层，先建 ≤5 个）→ 回读坐标/绑定 → tv-integrity + text_diff → 批次授权后 generate → 回读媒体验收",
          "prompt", title_size=18, body_size=15)

    g.box(40, 608, 690, 158, "结果未知与故障恢复",
          "按幂等键定向查询，不换键重放、不盲目重跑；坐标只在创建时能传；同画布并发 ≤2；\n"
          "MODEL_CATALOG 405 是平台模型目录通道故障，只能等待；\n"
          "平台可能静默改写提示词，以回读 text_diff 为验收，建改视频节点显式 autoCompliance=0。",
          "canvas", title_size=18, body_size=15)
    g.box(770, 608, 690, 158, "没有 MCP 连接器或授权时",
          "技能包不内置连接器、账号或令牌；只读与离线校验照常；\n"
          "外部写入未授权：只产出 CanvasPlan / NodeContract 设计稿；\n"
          "生成未授权：只建节点不 run；fake_node_store 仅用于测试，不代表真实落盘。",
          "gate", title_size=18, body_size=15)

    g.box(40, 790, 1420, 66, "授权三层",
          "只读默认允许  →  外部写入按批次写授权  →  计费生成逐批授权（节点 / 模型 / 参数 / 任务数 / 预算）；详见 flow-authorization.png",
          "decision", title_size=18, body_size=15)
    return str(g.save("flow-libtv-mcp.png"))


# ---------------------------------------------------------------- 图 14：本地提示词文件包流程

def draw_prompt_package() -> str:
    g = Diagram(1500, 1052)
    g.title("本地提示词文件包：文本侧创作 → 代号绑定 → 执行侧建节点",
            "建议流程、默认不阻断（recommended=true / enforce=false）；强模型写稿，快模型执行，缺包回退 IR render")
    cx = 570

    # 主列
    g.box(300, 104, 540, 62, "分镜 / 节点计划冻结",
          "记录 board、plan、style、capability 源 hash", "board", 18, 14)
    g.arrow([(cx, 166), (cx, 188)], color=INK)

    g.box(300, 188, 540, 88, "建议 · 文本侧（强模型）批量创作",
          "出图 KF/SC/P/U 与视频 VP 提示词；语义代号占位，可单独执行、提前人工评审",
          "prompt", 18, 14)
    g.arrow([(cx, 276), (cx, 298)], color=INK)

    g.box(300, 298, 540, 78, "init-manifest 建 / 合并清单",
          "写 Markdown/TXT：typed 分类目录，或 bundle 按 ## N01 分节",
          "prompt", 18, 14)
    g.arrow([(cx, 376), (cx, 398)], color=INK)

    g.box(300, 398, 540, 84, "scan（别名 check-package）就绪检查",
          "missing / drafted / stale / modified / unresolved / Mixed\n默认 package_status=warn、退出 0",
          "ops", 18, 14)
    g.arrow([(cx, 482), (cx, 501)], color=INK)

    g.diamond(cx, 556, 330, 112, "--strict 或 enforce=true 且未就绪？", "decision", 17)

    # 强制未过：左侧阻断 + 回环补稿
    g.box(36, 498, 252, 120, "阻断并回文本侧",
          "错误码\nprompt_package_incomplete\n补 missing/stale/未解析代号\n执行侧不临场代写",
          "gate", 17, 13)
    g.arrow([(405, 556), (288, 556)], key="gate", dashed=True, label="是·强制")
    g.arrow([(162, 498), (162, 232), (300, 232)], key="prompt", dashed=True,
            label="补 / 改稿", label_xy=(162, 372))

    # 默认放行
    g.arrow([(cx, 612), (cx, 636)], key="decision", label="否 / 默认仅告警")

    g.box(300, 636, 540, 80, "资产声纹就绪 + bind 绑定",
          "代号→真实 ID 映射；派生 bound/ 执行版，不覆盖创作源", "ledger", 18, 14)
    g.arrow([(cx, 716), (cx, 740)], color=INK)

    g.box(300, 740, 540, 84, "执行侧建节点：读包或回退",
          "有 ready/bound 条目取 bound_path 正文；无包回退 prompt-ir render；执行模型不临场创作",
          "canvas", 18, 14)
    g.arrow([(cx, 824), (cx, 848)], color=INK)

    g.box(300, 848, 540, 78, "模型门 + 授权 + 回读验收",
          "check-models、写/生成授权；写入后 text_diff 逐字一致、Mixed 占位为 0",
          "canvas", 18, 14)

    # 右侧说明栏
    rx, rw = 880, 584
    g.box(rx, 104, rw, 150, "两级产物与状态机",
          "创作版 drafted：语义代号 {{Node KF..}}/{{Node 角色C}}/{{Node Voice..}}\n"
          "绑定版：bind 派生 bound/，状态 bound→ready\n"
          "上游变更 stale、手改文件 modified；{{Mixed n}} 即缺陷",
          "neutral", 18, 14)
    g.box(rx, 270, rw, 118, "软 / 硬策略",
          "默认 recommended=true、enforce=false：有缺口只 warn、退出 0\n"
          "仅 scan --strict 或 prompt_package.enforce=true 时阻断\n"
          "缺包不影响既有 IR render 路径",
          "decision", 18, 14)
    g.box(rx, 404, rw, 176, "命令速查（tools/prompt-ir）",
          "init-manifest --package-dir DIR --plan P [--split-headings]\n"
          "scan（=check-package）[--strict] [--sync] [--project-config]\n"
          "bind --bindings ids.json [--set K=V] [--node N01]\n"
          "export --manifest m.json --node N01 --out vp.txt\n"
          "render / snapshot / diff 仍读写 RenderResult JSON",
          "prompt", 18, 14)
    g.box(rx, 596, rw, 150, "不替代既有质量门",
          "图片画风仍逐字复用 prompt-ir card\n"
          "IR 路线仍过 validate --strict\n"
          "批次生成仍过 plan-validator check-models\n"
          "写入后仍做 text_diff；scan 只管文件/绑定/时效",
          "canvas", 18, 14)
    g.box(rx, 762, rw, 164, "配置与零依赖",
          "project.yaml → prompt_package：\n"
          "recommended / enforce / layout(typed|bundle|free)\n"
          "file_template / track_sources[board,plan,style,capability]\n"
          "无 PyYAML 时用 --project-config 传 JSON；manifest 始终是 JSON",
          "ledger", 18, 14)

    g.box(36, 952, 1428, 72, "分工与边界",
          "强模型在文本侧批量创作（可单独执行）；快模型在执行侧绑定、建节点与回读。"
          "文件包是建议交接层而非默认硬门；真实写入与计费仍需 LibTV MCP 与三层授权。",
          "gate", 17, 14)
    return str(g.save("flow-prompt-package.png"))


MAIN = [draw_architecture, draw_overview, draw_routing, draw_focus_loop,
        draw_asset_flow, draw_prompt_flow, draw_canvas_flow,
        draw_authorization, draw_recovery, draw_board_flow, draw_ledger_flow,
        draw_model_selection, draw_libtv_mcp, draw_prompt_package]


if __name__ == "__main__":
    for fn in MAIN:
        print("saved:", fn())
