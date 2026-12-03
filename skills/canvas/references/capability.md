# 运行时能力与换模型

## 读取时机

选择模型、节点类型或参数时；**以及任何一次换模型之前**（§2）。

## 规则

- CapabilityProfile 记录 adapter、model、node_type、contract_hash、cache_scope 和 raw_contract_ref。
- 缓存只在相同 scope/hash 内复用。
- 不把历史参考上限、时长或默认模型带入新任务。

---

## 1. 为什么必须读契约

**各家模型的参数名不通用，而且失败方式不一样。**

| 模型 | 图像参数写法 |
|---|---|
| `lib-image-2.5-s` | `resolution:"2K"` ＋ `quality:"high"` |
| `doubao-seedream-5-0-pro` | **没有 `resolution`**，只有 `quality:"1K"/"2K"` |
| `doubao-seedream-5-5`（关键帧） | 同上：`quality:"2K"`、`ratio:"16:9"`、`count:1` |
| 视频 `star-video2-fast` | `resolution:"720p"`（**小写**）、`duration` 4–15 **整数** |
| 视频 `wanx3.0` | `resolution:"720P"`（**大写**）、`duration` 2–30 |

**换模型不读契约的典型症状**：`NODE_VALIDATION_FAILED` 参数不认；或者更糟——参数被**静默忽略**，出来的图尺寸／画质与预期不符，而你以为是模型能力问题。

## 2. 换模型的标准动作

```text
① get_model(model) 读 inputContract
② 按 contract 重写 params（不是改一两个字段，是照抄它的字段名）
③ 先用 1 个节点试跑，确认出片尺寸与参数一致
④ 再批量
```

**三条不许：**

| 不许 | 原因 |
|---|---|
| 拿旧模型的 params 直接套新模型 | 字段名可能不存在，且**不报错** |
| 假设"新模型一定支持老模型的写法" | 参考图上限、时长区间、是否支持 resolution 全都不同 |
| 把历史任务的默认值带进新任务 | 不把历史参考上限、时长或默认模型带入新任务 |

## 3. 模式由 `intent` 决定，不由「挂了几张图」决定（视频侧）

**先分清两条路，别用错代价大的那条：**

| 目的 | 正确做法 | 代价 |
|---|---|---|
| **想让节点是「全能参考」**（多图混参） | `update_node(intent:"reference", leftEnsure=[…], prompt="…{{Node id}}…")` —— **`reference` 就是全能参考**，`get_model` 的 `inputContract.parameterSchemas.reference` 存在即可用 | 零。一次调用改完 |
| 节点已被锁成 `image2video`，**且必须换成另一个模型** | 才走下面的 wanx3.0 弯路 | 两次调用 + 参数重写 |

**判据**：`star-video2-fast` 的 `parameterSchemas` 里有 `reference` → **它本来就能全能参考，不需要换模型**。只有目标模型确实没有 `reference` 时，才需要下面这条。

**症状**：直接 `create` 目标模型，`modeType` 被锁死成 `image2video`，改不回来。

**换模型的路径（只在真的换模型时用）：**

```text
① 先用 wanx3.0 create（prompt 里写 {{Node id}} ＋ left 给全 → 落 mixed2video）
   ⚠ 不要再靠手写 {{Mixed n}} 去"触发" mixed2video —— 那是 2026-11-29 引用错位事故的源头，见 `mcp-pitfalls.md` §2.1
② 再 update_node(model=<目标模型>, params=<它的契约>)
③ 批量改只传 model ＋ params，不带 prompt
```

**两种模式的 UI 叫法与后果**（详见 `prompt/references/reference-mode.md`）：

| UI | 标识 | 能吃几张 | 后果 |
|---|---|---|---|
| 图片参考 | `image2video` | 1 张（首帧） | 人物脸、道具形制全靠文字猜 |
| **全能参考** | `mixed2video`（`intent:"reference"`） | 见 `../../prompt/references/reference-mode.md` §5 | 每张图各管一件事 |

## 4. 参考上限也在契约里

| 节点类型 | 上限 | 出处 |
|---|---|---|
| 图片节点 | **6 张** | 硬上限，超了报 `图片 N` |
| 视频节点 | 见 `../../prompt/references/reference-mode.md` §5 | `star-video2-fast` 自动模式 |

**砍图顺序**（2026-11-24 重排）：特效 U → 道具 P → 群像 C → 平面布局 L；**人物 C／背景 S／首帧 KF 不砍**（砍人物＝换脸，砍 S＝空间漂）。

## 5. 能力读取要留证据

| 项 | 要求 |
|---|---|
| `contract_hash` ＋ `fetched_at` | 每次读能力都记下来；缓存只在相同 scope/hash 内复用 |
| `raw_contract_ref` | 原始契约要能回查，不能只留结论 |
| 判"模型不可用"之前 | 先 `doctor()`；若 `status=ready` 且 `executionAdmission.canvasRun=true`，问题在部署侧不在你 |

## 6. 平台侧通道故障，别误判成参数错

| 现象 | 判 |
|---|---|
| 新建画布后「资产面板里看不到」/ 出现第二个同名空间 | `create_project` 没带 `spaceId`，或带的是资产库 `folderId` —— LibTV 会**新建一个空间**。**唯一做法**：从 `project.yaml` 的 `canvas_policy.libtv_space.space_id` 取，取不到就停手报缺口（`missing_policy: block`）；已经在错误空间里建出来的画布，**不要删了重建**，先向作者报「多出的 space 与其画布清单」，由人决定迁移还是废弃 |

| `create_node` / `get_model` / `search_models` 全报 `MODEL_CATALOG_UNAVAILABLE ... 405` | **不是限流、不是额度、不是连接失效**。`create_project` / 读画布 / 搜资产全正常，只有"模型目录"这条通道挂了。换模型、重连、重启都无效，**只能等**（实测 24 分钟自愈） |

此时该做的是：把提示词与坐标清单写好，通道恢复后一次建完。

---

## 7. 项目默认模型与模型门（model_preferences）

`project.yaml` 的 `runtime.model_preferences` 是**项目策略，不是平台能力**；字段结构见 `docs/配置手册.md` 的 runtime 节。出厂 `defaults` 全为 `null`、`allowed` 为空，即不内置任何具体模型默认。

**解析优先级**（`plan-validator check-models` 与人工选模同一口径）：

```text
节点显式 model / --model ＞ 批次生成授权 model ＞ defaults.<用途> ＞ defaults.image|video ＞ defaults.default ＞ 空
```

- 用途键：`kf`（关键帧）、`asset`（R/C/M/S/L/P/F/U/X）、`image`（其他图片）、`video`、`default`；`r/c/s/...` 会先归并到 `asset`，`kf/asset` 未配置时回退 `image`。
- `allowed` 非空：节点模型、授权 `model`、CapabilityProfile 模型都必须在白名单内，否则 `model_not_allowed`。
- `enforce: true`：解析不出模型直接 `model_unresolved`；默认 `false` 只给 `model_unconfigured` 警告，仍需按 `get_model` 契约显式选模。
- 提供 `--capability` 时校验可结构化的部分：模型/节点类型一致、`semantic_mode` 属于 `supported_modes`、`duration_ms`（或契约显式标注秒单位时的 `duration`）落在时长域、参考条数不超过 `reference_limits.max_refs`。**字段名与单位不明确就跳过，不猜参数。**
- 同时给 `--authorization` 与 `--nodes` 时：`approved_node_ids` 必须覆盖本批节点；节点**显式**模型必须与授权 `model` 一致（一批一模型）；未显式写模型的节点以授权模型为准。

```powershell
# 建节点前：按用途解析项目默认（不给 --capability 时只做配置/白名单解析）
python tools/plan-validator/main.py check-models --project-config project.json --usage video

# 批次 generate 前：节点 + 批次授权 + 实时能力契约一起校验
python tools/plan-validator/main.py check-models `
  --project-config project.json --nodes execution-request.json `
  --authorization generation-authorization.json --capability capability-star.json
```

> 工具核心零第三方依赖：直接传 `.yaml` 需要可选的 PyYAML；没有时让 agent 把 `runtime.model_preferences` 物化为 JSON（`--preferences prefs.json`），或传 JSON 版项目配置。技能卡里的经验模型（5-5 / 5.0-pro / star-video2-fast）只是**未配置且暂无契约时的起点**，不能替代 `get_model` 实时契约，也不是项目默认值。
