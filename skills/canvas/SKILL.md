---
name: canvas
description: 画布归组、节点规划、关键帧与 LibTV 写入恢复。用于把分镜变成真实节点，并保证落位、坐标与衔接都对。
---

# 画布与生成

> **「排节点 → 判要不要出帧 → 建画布 → 建节点 → 接链」是一次连续动作**，所以它们在同一张卡里：中间任何一步切到别处，就会出现「S 图建错画布」这类断层。

## 动手前三问（答不上就不动手）

① **建在哪个 project／画布**——集画布还是资产面板？这一镜属于哪一组？画布先建了吗、搬进项目空间了吗？
② **x/y 给了吗**——坐标必须在创建时传顶层，漏传就永久落在 `(0,0)` 且事后改不了。
③ **run 了吗／该不该 run**——先建 ≤5 个回读坐标，全对才 run；没有生成授权时只建不跑。

## 落位与节点判定

| 产物 | 住哪 | 判据 |
|---|---|---|
| **集画布** | 一集或连续几集合一张，按主场景占比归组 | 主场景 ≥50% 才并；过渡集跟上一集走；一集两个全新地点单开 |
| **资产面板** | 一部剧一个 | 只住 M／R／C／X／P／U／Voice 母版；**S 图不进面板** |
| **试验画布** | 段落出现第 3 条拍法才另开 | 一两条拍法走主画布 |
| **节点 KF** | 一节点一张首帧（首帧数＝节点数） | 四问：构图是叙事信息？姿态关键易错？人数排布是硬约束？必须精确的实物关系？有一个成立才出帧。**KF 的参考也不挂 R**（挂 场景＋C＋群像＋P） |
| **视频节点** | 首帧只能是图片 | `first_frame.source` 只许 `kf`／`scene_asset`；**`generated_node` 废弃** |

**画布名＝集号区间裸写**（全角 `–`，多集写首尾）；**`folderId == projectSpaceId` 才算进对了空间**。

## 该找谁

| 你的问题 | 归这里 | 不归这里 |
|---|---|---|
| 这集该建几张画布、怎么归组 | ✅ `canvas-grouping.md` | `asset`（资产只说 S 住集画布） |
| 这一镜切几个节点、怎么接 | ✅ `node-transition.md` | `board`（分镜不管节点） |
| 这节点要不要出 KF | ✅ `necessity.md` | `asset`（资产只负责把帧画出来） |
| 这段提示词怎么写 | ❌ 找 `prompt`（本卡只落文本） | — |
| 这个模式／模型能不能跑 | ✅ `capability.md` + `mcp-pitfalls.md` | `prompt`（提示词不碰运行时） |
| 这个号该不该开 | ❌ 找 `ledger` | — |

## 输入/输出
- 输入：已接受 Shot、SceneContract、ActionScore、资产节点引用、CapabilityProfile、写入与生成授权。
- 输出：NodeContract、AssetRequirement、FramePlan、ContactPoseSpec、ImpactFramePlan、CanvasPlan、ExecutionReceipt、Layout／TextIntegrityReport。

## 默认与禁区
- **默认只设计或按授权建节点，不触发生成**；create/update 需写授权，generate 另需批次授权。
- **空间只有一个**：所有 `create_project`／建画布／搬节点的 `spaceId` 一律取自 `project.yaml` 的 `canvas_policy.libtv_space.space_id`。**配置为空就停手报缺口，不许自建空间**；也不许把资产库 `folderId` 当 `spaceId`（两套 id，串层会各自长出一片画布）。
- **建画布不传 `folderId`**（传了不生效）；建完立刻 `update_project(projectId, folderId=<本剧项目空间>)`，不搬就在作者的项目空间里看不见。记下 `projectId`——它是唯一稳定定位键，`projectSpaceId` 每次都变。
- **`x/y`、`prompt`、`model` 全放顶层**：写进 `params` 内层会被静默忽略，节点落 `(0,0)`，而 `update_node` 没有坐标字段，改不回来。
- **建 4 个（≤5）不 run → 回读 position → 全对才 run**；**禁用 `sleep` 等落位**。重叠判据 `|Δx|<622 且 |Δy|<350` 必须为 0。
- **衔接靠 KF，不靠截帧**（四种断点、`plan` 必带字段见 `references/node-transition.md`）；`首帧：{{Video}}` 非法。
- **跨画布节点 id 不通用**；新画布要挂已有资产，先 `apply_asset_to_canvas` 拿节点号。
- **节点冻结**：出过产物（`taskInfo` 有值或 `url` 非空）一律建 `· 抽重-N` 副本再改。
- **生成预算**：单节点 ≤2 次（第 3 次须作者点头）；单集 ≤ 有帧数＋3；整批 ≤ Σ帧数×1.5。同一提示词同一节点跑两次不对，是判词或参考图的问题。
- **模型选择顺序**：节点显式 `model` ＞批次授权 `model`＞`project.yaml` 的 `runtime.model_preferences.defaults`（kf/asset/video）＞实时 `get_model` 契约；`allowed` 非空时必须命中白名单。参数（字段名/分辨率/时长/参考上限/模式）一律以 CapabilityProfile 为准，经验起点（`KF-*` 5-5、资产 5.0-pro、视频 `star-video2-fast`）与换模型调用顺序见 `references/capability.md`。**批次 generate 前跑 `plan-validator check-models`**；模式一律全能参考，换模型不改模式（见 `../prompt/references/reference-mode.md`）。

## 常见误判

| 误判 | 真实规则 | 代价 |
|---|---|---|
| 「先建完再统一挪坐标」 | 坐标只在创建时能传 | 全部落 `(0,0)`，只能删了重建 |
| 「建画布时顺手传 folderId」 | 传了不生效 | 以为搬了，作者空间里看不见 |
| 「三层新内容加在 y 上」 | 新层往 x 上加 | `y=10000` 被钳到原点 |
| 「并发建快一点」 | 同画布并发 ≤2 | `REVISION_CONFLICT`，状态不一致 |
| 「上一版成片接着用最省事」 | 首帧只许 kf／scene_asset | 脸偏光偏一路复制，越后越难纠 |
| 「跑两次不行再跑第三次」 | 单节点 ≤2 | 烧预算，且问题在判词不在次数 |

## 预检
- 分镜版本冻结且结构验收通过；镜内切点、节点边界、跨片段接链分别处理。
- 归组表已出给作者看过；目标画布存在且已搬进项目空间。
- 每个节点标了断点类型 N-A／N-B／N-C／N-D，`transition_note` 写清「从什么状态到什么状态、断在哪个动作」。
- 读取运行时能力并记下 `contract_hash` 与 `fetched_at`；批次生成前过 `plan-validator check-models`（默认解析、白名单、授权覆盖、参数域）；写入超时或结果未知先定向查询，**禁止重放**。

## 执行流程
1. 按连续性、共享约束与运行时能力组成/拆分节点，分配节点 ID 与覆盖镜（恰好一次）。
2. 对齐节点、视觉块、DialogueCue／SoundCue 的绝对时间轨；声明首帧来源、收尾状态、下一接法与跨段不变项。
3. 判定 KF：需要就设计起幅/落幅、构图与引用（M→S→C→P），多人接触用 ContactPoseSpec 固定部位与朝向。
4. 画布：按归组判据算出几集一张，建画布 → 搬进项目空间 → 规划坐标（真实几何，三档尺寸，步长 900/600）。
5. 建节点：先建 ≤5 个，回读坐标，全对再 run；按授权执行 create/update。
6. 建视频节点前取**受控提示词**：本地提示词包有 `ready/bound` 条目时直接取其 `bound_path` 正文（代号已绑真实 ID；绑定/过期用 `prompt-ir scan/bind`）；没有则回退 `prompt` 的 `prompt-ir render`，引用头按槽位写。缺包只**建议**回文本侧补，执行侧不临场创作；仅 `prompt_package.enforce=true` 时 scan 未过不建。
7. 回读节点、坐标、尺寸、绑定与媒体引用；跑 `tv-integrity` 核验布局与文本 hash，并按 `imageListOrder` **反查编号**（边序先后不承载语义，不比顺序）。
8. 需要冲击帧时只输出 ImpactFramePlan（锚点处截帧重绘），不预生成。

## 校验/交接
- 镜头覆盖恰好一次，时长合计一致，首帧无循环，接链目标存在；缺配置即阻塞。
- 零 KF、设计 KF、尾帧接链三类节点都可校验；P1 后期未完成时只交 handoff，不伪造完成帧。
- 布局与文本 hash 单向验收：回读结果与设计不一致就停下，不「顺手」改上游正文。
- 收尾六条：`verify` → `node_check` → `asset_check` → 时间码末值==时长 → `retime +0.0s` → **`text_diff`**（见 `../ops/references/action-index.md` §三）。

## 参考导航
**排节点与接链**
- `组成、拆分或接管节点，或给一集排节点时` 读取 `references/grouping.md`。
- **`判两个节点怎么接`／`plan` 里要写首帧来源时** 读取 `references/node-transition.md`（四种断点、`transition` 必填、截帧法废弃）。
- `设计跨片段首尾关系时` 读取 `references/joins.md`（首帧只两种来源、收尾三要素、跨段不变项）。

**关键帧**
- `决定是否生成 KF 时` 读取 `references/necessity.md`（四问逐问判据、三种强制出帧）。
- `多人接触或器械交互时` 读取 `references/contact-poses.md`（六字段、contacts 四条硬规矩）。
- `需要抽帧重绘或后期插入时` 读取 `references/impact-handoff.md`（三 method、五项交接、状态机）。

**画布与坐标**
- **`要新建画布、或不确定画布/空间/文件夹的关系时`** 读取 `references/canvas-creation.md`（不传 folderId、建完搬进项目空间）。
- **`决定几集并成一张画布、资产放哪里、S 图放哪时`** 读取 `references/canvas-grouping.md`。
- `规划导入、分组和节点坐标时` 读取 `references/canvas.md`（三档尺寸、步长、占用避让、粘连自检）。
- `选择模型、节点类型或参数时` 读取 `references/capability.md`（换模型的调用顺序）。

**写入、回读与恢复**
- **`建节点、批量改节点、或撞了任何报错之后`** 读取 `references/mcp-pitfalls.md`（参数放错位置＝静默失败）。
- `要重抽一张、改提示词、或准备动一个已出过图的节点时` 读取 `references/node-freeze.md`。
- `执行外部写入或生成时` 读取 `references/write-recovery.md`。
- `回读提示词、引用或媒体时` 读取 `references/text-integrity.md`。
- `建视频节点前要核对引用头写法时` 读 `../prompt/references/reference-mode.md`。
- `本地有提示词文件包、要取 bound 正文/绑代号/查过期时` 读取 `../prompt/references/package-workflow.md`（默认建议非强制）。
