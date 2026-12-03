# 模块 · canvas 画布与生成

## 模块定位

**「排节点 → 判要不要出帧 → 建画布 → 建节点 → 接链」是一次连续动作**，中间切到别处就会出现"S 图建错画布"这类断层。

## 什么时候使用

- 画布归组、节点组成与拆分。
- 判断节点衔接、断点类型与关键帧 KF。
- 建画布、建节点、坐标规划与接链。
- 写入回读、失败恢复。

## 动手前三问

1. **建在哪个 project/画布**：集画布还是资产面板？画布先建了吗、搬进项目空间了吗？
2. **x/y 给了吗**：坐标必须创建时传顶层，漏传永久落 `(0,0)` 且事后改不了。
3. **run 了吗/该不该 run**：先建 ≤5 个回读坐标，全对才 run；没生成授权只建不跑。

## 画布执行流程

![画布流程](images/flow-canvas.png)

## 核心机制

### 1. 落位与归组

| 产物 | 住哪 | 判据 |
|---|---|---|
| 集画布 | 一集或连续几集合一张，按主场景占比归组 | 主场景≥50% 才并；过渡集跟上一集；一集两个全新地点单开 |
| 资产面板 | 一部剧一个 | 只住 M/R/C/X/P/U/Voice 母版；S 图不进面板 |
| 试验画布 | 段落出现第 3 条拍法才另开 | 一两条拍法走主画布 |

画布名 = 集号区间裸写（全角 `–`，多集写首尾）；`folderId == projectSpaceId` 才算进对空间。

### 2. 节点与 KF

- 节点 KF：一节点一张首帧（首帧数 = 节点数）。四问判必要性：构图是叙事信息？姿态关键易错？人数排布硬约束？必须精确的实物关系？有一个成立才出帧。KF 的参考也不挂 R（挂场景 + C + 群像 + P）。
- 视频节点首帧只能是图片：`first_frame.source` 只许 `kf`/`scene_asset`，`generated_node` 废弃。
- 断点四类：N-A 单镜 / N-B 连镜 / N-C 硬切 / N-D 遮挡；`transition_note` 写清"从什么状态到什么状态、断在哪个动作"。
- 衔接靠 KF 不靠截帧，`首帧：{{Video}}` 非法。

### 3. 空间只有一个

- 所有 create_project/建画布/搬节点的 spaceId 一律取自 `project.yaml` 的 `canvas_policy.libtv_space.space_id`。配置为空就停手报缺口，不许自建空间。
- 不许把资产库 folderId 当 spaceId（两套 id，串层各自长画布）。
- 建画布不传 folderId（传了不生效）；建完立刻 update_project 搬进本剧项目空间。记下 projectId（唯一稳定定位键，projectSpaceId 每次都变）。

### 4. 坐标与回读

- x/y、prompt、model 全放顶层：写进 params 内层会被静默忽略，节点落 (0,0)，update_node 没有坐标字段改不回来。
- 建 4 个（≤5）不 run → 回读 position → 全对才 run；禁用 sleep 等落位。重叠判据 `|Δx|<622 且 |Δy|<350` 必须为 0。
- 新层往 x 上加（y=10000 会被钳到原点）；同画布并发 ≤2，否则 REVISION_CONFLICT。

### 5. 模型选择、模型门与生成预算

模型不是写死的出厂默认，而是按优先级解析、以实时能力契约为准：

1. 节点显式 `model`（或 `--model`）；
2. 批次生成授权 `generation-authorization.model`；
3. `project.yaml` 的 `runtime.model_preferences.defaults`（`kf`/`asset`/`image`/`video`/`default`）；
4. 仍为空：非 `enforce` 时告警并按 `get_model` 契约显式选模，`enforce: true` 直接阻塞。

`allowed` 非空时，节点、授权、CapabilityProfile 的模型都必须在白名单内。建节点前可按用途解析默认，批次 `generate` 前用 `plan-validator check-models` 校验授权覆盖、一批一模型、时长/参考/模式参数域（命令与错误码见[工具手册](工具使用手册.md)）。

![模型选择与配置读取链路](images/flow-model-selection.png)

- 参数（字段名、分辨率、时长区间、参考上限、模式）一律以当前 `get_model` 的 CapabilityProfile 为准；经验起点（KF 用 5-5、资产图用 5.0-pro、视频常用 star-video2-fast 720p 整数 4–15s）只是未配置时的参考，不是项目承诺。
- 模式一律全能参考，换模型不改模式：先 create 落 mixed2video，再 update_node(model=…) 切；详见 `skills/canvas/references/capability.md`。
- 预算：单节点 ≤2 次（第 3 次须作者点头）；单集 ≤ 有帧数+3；整批 ≤ Σ帧数×1.5。同一提示词同一节点跑两次不对，是判词或参考图问题。
- 真实建节点与生成通过 LibTV MCP 连接器执行，接入与调用序列见 [LibTV MCP 真实调度指南](LibTV-MCP真实调度指南.md)。

### 6. 节点冻结与跨画布

- 出过产物（taskInfo 有值或 url 非空）一律建"· 抽重-N"副本再改。
- 跨画布节点 id 不通用；新画布挂已有资产先 apply_asset_to_canvas 拿节点号。

## 完整使用步骤

1. 按连续性、共享约束与运行时能力组成/拆分节点，分配节点 ID 与覆盖镜（恰好一次）。
2. 对齐节点、视觉块、cue 的绝对时间轨，声明首帧来源、收尾状态、下一接法与跨段不变项。
3. 判定 KF：需要就设计起幅/落幅、构图与引用（M→S→C→P），多人接触用 ContactPoseSpec 固定部位与朝向。
4. 按归组判据算几集一张，建画布 → 搬进项目空间 → 规划坐标（真实几何，三档尺寸，步长 900/600）。
5. 建节点：先建 ≤5 个回读坐标，全对再 run；按授权执行 create/update。
6. 建视频节点前取**受控提示词**：本地提示词包有 `ready/bound` 条目时直接读其 `bound_path` 正文（代号已绑真实 ID；绑定/过期用 `prompt-ir scan/bind`）；没有则回退 `prompt-ir render`，引用头按槽位写。缺包只建议回文本侧补，执行侧不临场创作；仅 `prompt_package.enforce=true` 时 scan 未过不建。
7. 回读节点、坐标、尺寸、绑定与媒体，跑 tv-integrity 核验布局与文本 hash，按 imageListOrder 反查编号。
8. 需要冲击帧只输出 ImpactFramePlan（锚点处截帧重绘），不预生成。

收尾六条：verify → node_check → asset_check → 时间码末值==时长 → retime +0.0s → text_diff。

## 输入 / 输出

- **输入**：已接受 Shot、SceneContract、ActionScore、资产节点引用、CapabilityProfile、写入与生成授权。
- **输出**：NodeContract、AssetRequirement、FramePlan、ContactPoseSpec、ImpactFramePlan、CanvasPlan、ExecutionReceipt、Layout/TextIntegrityReport。

## 默认与禁区

- 默认只设计或按授权建节点，不触发生成；create/update 需写授权，generate 另需批次授权。
- 写入超时或结果未知先定向查询，禁止重放。
- 布局与文本 hash 单向验收，回读与设计不一致就停下，不"顺手"改上游正文。
- 零 KF、设计 KF、尾帧接链三类节点都可校验；P1 后期未完成只交 handoff，不伪造完成帧。

## 常见误判

| 误判 | 真实规则 | 代价 |
|---|---|---|
| 建完再统一挪坐标 | 坐标只在创建时能传 | 全落 (0,0)，删了重建 |
| 建画布顺手传 folderId | 传了不生效 | 作者空间看不见 |
| 新内容加在 y 上 | 新层往 x 加 | y 被钳到原点 |
| 并发建更快 | 同画布并发 ≤2 | REVISION_CONFLICT |
| 上一版成片接着用 | 首帧只许 kf/scene_asset | 脸偏光偏一路复制 |
| 跑两次不行再跑第三次 | 单节点 ≤2 | 烧预算，问题在判词 |

## 对应工具与参考

- 工具：`plan-validator`（validate、**check-models**）、`tv-integrity`（plan-layout/check-layout/verify-text）。
- 参考：`grouping`、`node-transition`、`joins`、`necessity`、`contact-poses`、`impact-handoff`、`canvas-creation`、`canvas-grouping`、`canvas`、`capability`（含 §7 模型门）、`mcp-pitfalls`、`node-freeze`、`write-recovery`、`text-integrity`、`../prompt/references/package-workflow.md`（本地提示词包）。
- 配置节：`canvas_policy`、`runtime.model_preferences`、`prompt_package`、`approvals`。
- Schema：`runtime/`（含 `model-preferences`、`generation-authorization`、`capability-profile`）、`planning/`。
