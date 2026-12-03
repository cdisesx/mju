# 节点校验与建节点纪律

## 读取时机

验收 NodeContract 时；**以及真正往画布上建节点之前**（§2）。

## 规则

- 校验 coverage、timeline、首帧、接链、intake 和主验收判据。
- primary_critical_check 每节点唯一。
- 工具不替代模型语义复核或真实生成验收。

---

## 1. 语义校验（NodeContract 层）

| 项 | 判据 |
|---|---|
| coverage | 本节点的 `coverage_shots` 是否完整覆盖该段所有镜，既不漏也不重 |
| timeline | 每镜 `start_ms/end_ms` 连续无空洞；末值 == `duration_ms` |
| 首帧 | `first_frame` 要么指向场景资产，要么指向上一节点（含 `frame: tail/head`），不许为空 |
| 接链 | `clip_link.next_node` 与相邻节点一致；`invariants` 至少含 look 与 scene |
| intake | `new`／`takeover` 说清来源；takeover 必须带原媒体证据 |
| 主验收 | `primary_critical_check` 每节点唯一，且是**可验证的画面判据**，不是"氛围对" |

---

## 2. 建节点六条硬纪律（写进调用里，不是写进文档里）

### 2.1 坐标必须显式给，且放在参数顶层

```text
create_node(..., x=<int>, y=<int>)        ✅
create_node(..., params={x:…, y:…})       ❌ 静默忽略，落 (0,0)
```

- 漏传 → 落 `(0,0)`；**`update_node` 没有坐标字段，事后改不了**，只能删了重建。
- 写进 `params` 内层同样被忽略，且**不报错**——这是最容易自证成功的一条。

### 2.1.1 出图必须走 `create_node` 再 `run`，不要用订阅式提交

| 方式 | 坐标能否指定 | 结论 |
|---|---|---|
| `create_node(x, y)` → `update_node(run=true)` | ✅ 可控 | **默认，出图一律走这条** |
| 直接 `generation_submit(...)` | ❌ **没有坐标参数，节点恒落 `(0,0)`** | 只在"这一个节点放哪都行"时用 |

**踩过的坑**：在已排好版的资产面板上直接 `generation_submit` 出设定板，图是出来了，但节点砸在 `(0,0)`——正好压住已导入的第一张场景图；而 `update_node` 没有坐标字段，**这张图永远挪不走**，只能删了重出（白烧一次生成）。

**规矩**：只要画布上已经有东西，出图就先 `create_node` 占位（x/y 显式给、放在顶层），再用 `update_node(run=true)` 在同一节点上生成。多一步，省一次重出。

### 2.1.2 坐标从哪来：锚点法，不是固定大数

**禁止**用固定大坐标当起点（`y=18000`、`x=14500` 这类）。2026-11-24 的画布就是按"每层一个固定 x_base"排出来的：资产在右上、视频在几千像素外，引用边全成了长竖线。

```text
① read_project 拿本组已有节点的 position + measured
② 组内有空位先补空位；组内满了才新起一行：
   y = 本组 bbox 底边 + min_y（紧接，不留空行）
③ 换组（资产 → 视频）：
   y = 上一组 bbox 底边 + 2 × min_y，x 对齐组左
```

判据：**任意引用边两端距离 ≤ 一屏（约 900×600）**；组内相邻行间隙 ≤ 1.5×`min_y`；组间 ≤ 2×`min_y`。超标就重排，别指望"画布能缩放"。（完整规则见 `canvas.md` §3–§5）

### 2.2 先建一小批，回读对了再往下

```text
建 ≤5 个（只 create_node，不 run）
  → read_project 回读这几个的 position
  → 全对：继续下一批
  → 有落 (0,0) 的：删掉重建（此刻还没出图＝零损失），再回读
```

**绝对不许用 `sleep` 等落位**——会被系统判成循环、直接掐断工具。

### 2.3 重叠判据

```text
|Δx| < 622 且 |Δy| < 350   → 重叠（16:9 节点）
```

整批建完，重叠数必须为 0。判据与步长见 `canvas.md`。

### 2.4 建之前先读一次画布

作者可能已经删过几个被替代的节点。**每次动手前先 `read_project`**，否则会对不存在的 nodeId 发命令。

### 2.5 参考图上限

| 节点类型 | 上限 | 砍图顺序 |
|---|---|---|
| 图片节点 | **6 张**（硬上限） | 砍图顺序：特效 U → 道具 P → 群像 C → 平面布局 L；**人物 C／背景 S／首帧 KF 不砍**（砍人物＝换脸，砍 S＝空间漂） |
| 视频节点 | 见 `../../prompt/references/reference-mode.md` §5 | 首帧 → 场景 → 主要人物 → 道具；弃中段重复 KF 与不入画的画外音角色 |

超限报 `NODE_VALIDATION_FAILED: 图片 N`，数字是实际张数。

### 2.6 引用两处必须同步

提示词里写了 `{{Node <id>}}`，`left`／`imageListOrder` 里就必须有它。少一处报 `Media reference not connected`。

**引用一律写 `{{Node <id>}}`，不写 `{{Image n}}`**——写死编号等于把"谁当首帧"交给左侧顺序，而 `leftEnsure` 只保证存在、不排序，`leftAdd` 只追加到末尾，一追加首帧就变成第 2 位。

---

## 2.7 引用前三检：能显示 ≠ 能引用（2026-11-24 实测）

**画布 graph 里看得到、`bindingStatus` 显示 present，都不代表这个节点能被引用。**

E25–E28 实战里有个 L03 副本：graph 投影里有、binding 显示 present，但 `read_node` 返回 `NODE_NOT_FOUND`，建视频节点两次原子提交全失败。肉眼"素材齐全"，实际引用一个不可解析节点。

**一个节点能进参考清单，必须同时过三关**（缺一即判「幽灵」，禁用）：

```text
① 在本画布 graph 投影里（read_project 的 manifest 能看到）
② read_node 能读到，且 url / resourceIds 非空
③ 拿它建一条最小的引用（或调 read_node 解析一次）不报 NODE_NOT_FOUND
```

**处置**：不从"看起来对"的副本里挑；回到**权威资产节点**（`i-` 原始生成节点）重新 `apply_asset_to_canvas` 生成本地副本，用新副本号。旧副本只读留证，不再进任何 payload。

**另一类要单独扫**：`bindingStatus = missing` 的节点——改名不受影响，但**一旦被引用必失败**。建视频节点前批量扫一遍，存在 missing 先补素材或抽重，**不带着缺口建节点**。

> 为什么这一步不能省：文本检查（引用是否合规、数量是否超限）**查不出幽灵节点**——它长得跟正常节点一模一样，只在真正提交时炸。

---

## 3. 几条高频报错的标准处置

| 报错 | 处置 |
|---|---|
| `REVISION_CONFLICT` | **不传 `expectedRevision`**（传了必 `SNAPSHOT_REVISION_MISMATCH`）；`read_project` 读一次拿新 manifest，原样重发，不改提示词。同画布 3–4 个连续提交必撞一次，属正常 |
| `NODE_VALIDATION_FAILED: 图片 N` | 参考图超限，按 §2.5 砍 |
| `NODE_VALIDATION_FAILED: Media reference not connected` | 提示词与 `left` 不一致，两处一起改 |
| `IDEMPOTENCY_CONFLICT` | 同一 key 只能对应一次写；重跑换新 key |
| 节点建好了但想改成图生视频 | 同一次调用里同时传 `intent="generate"` ＋ `prompt`（含 `{{Node id}}`）＋ `leftEnsure=[…]`，不传 model／params／run；单独发 `intent` 会空转 |
| `SUPPORT_MODELS_CHANNEL_ID 405` | 平台侧模型目录通道挂了，不是限流不是额度；`doctor()` 仍 ready。**只能等**（实测 24 分钟自愈），此时先把提示词与坐标清单写好 |

---

## 4. 建节点前的一张单

- [ ] 画布是本集的吗？（不是"哪张正好有参考图"）
- [ ] 坐标算好了吗？（显式 `x`/`y` 顶层，不是 params 里）
- [ ] 参考边顺序对吗？（首帧 → 场景 → 人物 → 道具）
- [ ] 参考图超 6 张了吗？
- [ ] 这是新节点还是重出版？（原节点出过产物就不能动）
- [ ] `run` 传了吗？——**绝对不能传。**
- [ ] **一次给全了吗？**——视频节点**禁建空壳**：`left` / `imageList` / `audioList` / `params` / `prompt` 必须同一次提交给全。先建空节点再补引用补不回来（默认 `text2video`，之后 `update_node(leftEnsure=…)` 报「已连接媒体输入，无法使用纯文生视频」，而 `modeType` 是网关托管字段、`update_node` 不接受）
- [ ] **参考清单过三检了吗？**（§2.7：graph 有 / `read_node` 可读 / 不报 `NODE_NOT_FOUND`）
