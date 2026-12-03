# Prompt IR

## 读取时机

构建或校验 IR 时；`render` 报错、要判断是 IR 的问题还是环境的问题时；以及**只改一个字段**、要算清会影响哪些下游时。

## 规则

- `refs` 使用 ReferenceSemantics 表达"每张图管什么"，`blocks` 使用绝对时间（ms），两者不混。
- `DialogueCue` 只从 `board` 的权威台词轨复制，并核 `text_hash`——**台词本技能不生产**。
- `provenance` 记录输入版本；`extensions` 只放上游约定的扩展（如 `duration_ms`），**不承载另一套私有语义**。

---

## 1. 十三个必填字段

`ir_version`、`node_ref`、`style_ref`、`semantic_mode`、`refs`、`blocks`、`dialogue`、`primary_critical_check_ref`、`global_constraints`、`negative`、`negative_policy`、`content_policy_ref`、`provenance`。

缺一个就 `schema_error`，报错原文是 `PromptIR 缺字段: [...]`。

| 字段 | 一句话 |
|---|---|
| `node_ref` | 这份 IR 对应哪个节点（一个节点一份 IR，不合并两份） |
| `style_ref` | 指向已 `approved` 的 StyleProfile（带 `style_version`） |
| `semantic_mode` | 语义模式，必须在该 CapabilityProfile 的 `supported_modes` 里 |
| `primary_critical_check_ref` | **唯一一条**最关键的检查项；写两条等于没有重点 |
| `negative_policy` | 只允许 `compact` / `detailed` 两值 |
| `provenance` | 上游版本指纹（分镜版本、状态版本、资产版本） |

## 2. `refs` 五要素

每一张参考都要写全：`slot`、`role`、`entity_or_asset_ref`、`source_role`、`visible_characters`（可选但建议）。

| 规则 | 说明 |
|---|---|
| `slot` 全表唯一 | 同一个槽位出现两次报 `引用 slot 重复` |
| `source_role` 五选一 | `generated_node`／`imported_copy`／`external_media`／`selected_version`／`derived_frame` |
| `visible_characters` 会被**并集**汇总 | 口型校验拿它比对"说话的人是否在画面里" |
| 以 `R/C/M/S/P/F/U` 开头的 `entity_or_asset_ref` 必须在 Registry 登记 | 否则报 `引用未在 Registry 登记` |

> **别把 `source_role=generated_node` 和 `first_frame.source` 搞混。** 前者表示"这张参考来自某个已生成节点"（合法）；后者是 canvas 里的首帧来源枚举（只许 `kf`／`scene_asset`，`generated_node` 已废弃）。名字像，管的事完全不同。

## 3. `blocks` 三条硬约束

1. **每块必须带 `start_ms` 与 `end_ms`**，缺一个就报 `视觉块缺绝对时间`。
2. **必须首尾相接**：第 N 块的 `start_ms` == 第 N-1 块的 `end_ms`，否则报 `视觉块不连续`。
3. **总长必须等于节点时长**：末块 `end_ms` == `extensions.duration_ms`，否则报 `视觉块总时长 != 节点`。

块内字段按需：`camera`（景别运镜）、`visual`（画面）、`action`（动作）。三个都不写，这一块就是空的——**空块等于白占时间**。

## 4. `dialogue` 四条

| 检查 | 报错 |
|---|---|
| `cue_id`／`speaker`／`text`／`text_hash` 四字段必有 | `DialogueCue 缺 X` |
| `text_hash` 必须等于按 `text` 算出来的 hash | `台词 hash 不一致` |
| `lip_sync=true` 时 `speaker` 必须在 `visible_characters` 并集里 | `口型角色不在可见引用` |
| `0 ≤ start_ms < end_ms ≤ duration_ms` | `台词时间无效`／`台词越过节点时长` |

`text_hash` **自己算一遍再填**，不要从别处复制——复制错了，等于把两版台词混在一份 IR 里。

## 5. `extensions.scene_meta`：视频节点的空间契约

这五个字段是工具唯一能替你判"尺度对不对、人齐不齐"的地方，**视频节点必须写**（字段缺失则对应检查跳过，不写等于放弃这道门）：

| 字段 | 值 | 工具拿它判什么 |
|---|---|---|
| `true_cameras` | ≥1 的整数 | 机位数；≥2 时必须给 L 号 |
| `layout_ref` | `L\d+…` 或 `单机位·无 L` | 站位图是谁；不许留空 |
| `m_reason` | `叙事大局`／`飞行俯拍` | 背景槽挂 M 的唯一理由 |
| `shot_scale` | 远景／大全景／全景／中景／近景／特写 | 本节点主景别；**近中景＋整场背景 → 判错** |
| `required_on_screen` | ≥1 的整数 | 分镜要求几人同框；与人物引用并集人数不等即判错 |

**背景行（`role=scene`）必须带 `scope`**，与 `shot_scale` 配对：

```json
{ "role": "scene", "slot": "scene", "entity_or_asset_ref": "S73-02",
  "scope": "local", "source_role": "selected_version" }
```

| `scope` | 含义 | 配哪种景别 |
|---|---|---|
| `full` | 整场全景板（或 M 全览） | 远景／大全景／全景 |
| `local` | 同机位局部板（墙根／越肩／地面近景） | 中景／近景／特写 |

**判据**：写了 `shot_scale` 却不写 `scope`，等于声明了尺度又拒绝接受检查——工具直接报错，不当默认值处理。

**一次性光效**：`role=effect` 的引用可带 `one_shot: true`；带了就判「一次性光效不得挂板」，改回画面文字描述。

**一镜一特效主体**：一个节点里 `role=effect` 的引用**只许 1 条**。挂第二条起，必须在那一行显式声明它和第一块的关系，否则模型会把两块各生成一段互不关联的动画（写法见 `board/references/action-beats.md` §一镜一特效主体）：

| 字段 | 值 | 什么时候用 |
|---|---|---|
| `derived_from` | 同节点另一块特效板的资产号 | 派生：第二个形状由第一个变出来（丝梢绞成掌影） |
| `paired_with` | 同节点另一块特效板的资产号 | 两力相接：两道形状撞在同一点，同属一个事件 |

```json
{ "role": "effect", "slot": "effect_b", "entity_or_asset_ref": "U01-02",
  "source_role": "selected_version", "derived_from": "U01-01", "visible_characters": [] }
```

**关联目标必须指回本节点已存在的另一块特效板**——写成节点外或不存在的号，等于没声明。

## 6. 报错怎么读

| 报错 | 说明 | 处置 |
|---|---|---|
| `schema_error` | 缺顶层字段 | 补字段，不要塞进 `extensions` 绕过 |
| `prompt_ir_invalid` | 分号分隔的多条问题 | 逐条改；一次列全说明它先做完了全部检查 |
| `capability_error` | CapabilityProfile 缺 `adapter`／`model`／`node_type`／`fetched_at`／`contract_hash`／`supported_modes` | 重新拉运行时能力，不带旧缓存 |
| `unsupported_mode` | 当前模型不支持这个 `semantic_mode` | 换模式**或**换模型，别硬推 |
| `style_not_approved` | StyleProfile 没验收 | 回 `asset` 走完五步 SOP |

## 7. 提交前自查

1. 十三个顶层字段齐全，`primary_critical_check_ref` 只有一条。
2. 每个 ref 五要素齐、slot 不重复、资产号在 Registry 里有记录。
3. 视觉块首尾相接，末块结束时间 == 节点时长。
4. 每条台词 hash 自算、时间不越界、口型说话人可见。
5. `provenance` 里的分镜/状态/资产版本是**当前**那一版。
6. 视频节点：`shot_scale` 与背景行 `scope` 配对、`required_on_screen` 等于实际同框人数、首帧恰一张。
7. `role=effect` 只有 1 条；多于 1 条时每条都写了 `derived_from`／`paired_with` 且指回本节点。
8. 出片前用 **`validate --strict`** 跑一遍——默认门不查首帧 1:1，strict 才查。
