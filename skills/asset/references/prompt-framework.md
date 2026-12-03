# 提示词框架（槽位与传导）

## 读取时机

确定类别槽位时；写任何出图／出视频提示词前；发现"同一个项目里画风不一致"时。

## 规则

- **画风只在一个地方定义**：`StyleProfile.style_prefix`。别处一律引用，不许改写。
- 每个提示词 = **固定段（逐字）＋ 类别槽位 ＋ 本次主体**，三段顺序固定。
- 类别差异放 `category_overrides`，不在每个资产技能里复制框架。
- 负面同样分两层：`image_negative`（图片）／`global_negative`（视频），不混用。

---

## 1. 三段式结构

```text
【第一段·固定段】StyleProfile.style_prefix ＋ style_suffix ＋ category_overrides[类别]
                  ← 逐字复用，一个标点都不改。改它就是换画风，必须升 style_version。

【第二段·主体】这一张画谁／画哪／画什么：外貌、服装、姿态、空间结构。
                  ← 每个资产技能各管自己那段。

【第三段·负面】StyleProfile.image_negative（或 global_negative）
                  ＋ 本次特有的禁令（如"手上不许出现剑"）。
```

**判据**：把两张不同角色的 R 图并排，**第一段应当一字不差**。如果第一段有差异，说明有人手写了画风——这就是漂移的起点。

## 2. 各资产类别的槽位

| 类别 | 第一段（固定） | 第二段（主体） |
|---|---|---|
| `R` 人物封面 | style_prefix ＋ `category_overrides.R` | 外貌／发型／服装 ＋ 封面版式（三张脸＋带环境全身） |
| `C` 定妆板 | style_prefix ＋ `category_overrides.C` | 阶段服装 ＋ 本阶段道具 ＋ 定妆板版式（脸三视图／人物+道具／细节条） |
| `X` 微表情 | style_prefix ＋ `category_overrides.X` | 同一张脸 ＋ 四格情绪描述 |
| `M` 全览 | style_prefix ＋ `category_overrides.M` | 空间骨架／出入口／关键陈设 |
| `S` 机位 | style_prefix ＋ `category_overrides.S` | 机位、焦段、光位、可见范围 |
| `P` 道具 | style_prefix ＋ `category_overrides.P` | 器物形制、尺寸锚点、四面图 |
| `U` 特效 | style_prefix ＋ `category_overrides.U` | 形状来源、体积、颜色 |
| `KF` 关键帧 | style_prefix | 画面内容 ＋ 首帧引用 |
| `VP` 视频 | style_prefix | 分块画面 ＋ 台词 ＋ 音效 |

## 3. 怎么拿到固定段

```bash
python tools/prompt-ir/main.py card \
  --style project/style-profile.json \
  --kind image --category R \
  --out runs/style-card-R.json
```

输出里的 `card_text` 就是第一段，`card_hash` 记下来——**这一批出图的提示词里都应该含这段 hash**。

## 4. 覆盖规则（唯一允许的偏离）

| 情况 | 允许 | 不允许 |
|---|---|---|
| 某类别需要额外固定句（如 R 要纯色底） | 写进 `category_overrides[类别]` | 在提示词里临时手写 |
| 某个镜头需要特殊光线 | 写在**第二段**（主体） | 改第一段的画风词 |
| 要换整部剧的画风 | **升 style_version，全量重出** | 只改新图，旧图不动（会分裂） |

**"这一张特殊，破例改一下画风"——这句话说过一次，整部剧的画风就再也统一不了。**
