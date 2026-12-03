# LibTV MCP 真实调度指南

本指南说明：**离线技能包**与 **LibTV 官方 MCP 连接器**如何配合，才能把分镜真正变成画布上的节点并生成图片/视频。

> 一句话边界：本仓库提供规则、Schema、确定性校验器和测试用假存储，**不包含 LibTV 连接器、账号、令牌或真实 HTTP 客户端**。真正的 `create_node` / `update_node` / `generate` 由 agent 通过 LibTV 官方 MCP 工具执行。

---

## 1. 为什么还需要官方 MCP

`tools/` 下的 7 个工具都是**离线确定性校验器**：它们读 JSON、查结构、算指标、比对文本，不会访问 LibTV。测试中的 `fixtures/virtual-project/runtime/fake_node_store.py` 只是模拟授权、幂等键和"写后结果未知"的内存假对象。

真实落盘需要一条独立的运行时通道：

```text
Agent（按 skills/ 规则决策）
   └─ MCP 客户端 → LibTV 官方 MCP Server → LibTV 平台（空间 / 画布 / 节点 / 生成任务）
```

- 约定 server 名为 `libtv`，工具前缀 `mcp__libtv__*`（具体工具名、入参以你接入的官方 MCP 暴露的 schema 为准）。
- 接入地址、鉴权令牌等以 LibTV 官方控制台/接入文档为准，**不要写进 project.yaml 或提交到仓库**。
- 没有该连接器、或没有对应授权时：canvas 侧只能产出 `CanvasPlan` / `NodeContract` 等设计稿，不能建节点、不能 run。

![LibTV 真实调度链路](images/flow-libtv-mcp.png)

---

## 2. 前置检查

开工前确认：

1. MCP 客户端已配置并启用 LibTV 连接器，`doctor` 类自检返回 `ready`、`executionAdmission.canvasRun=true`（以官方工具实际返回为准）。
2. 已在 `project.yaml` 配置唯一项目空间：`canvas_policy.libtv_space.space_id`。**为空就停手报缺口，不许自建空间，也不许把资产库 `folderId` 当 `spaceId`。**
3. 已具备当前阶段授权（见第 3 节）。
4. 分镜版本冻结、`prompt-ir validate --strict` 通过；视频提示词已 `render`，引用槽位与声纹齐全。
5. 需要生成时，已用 `get_model` 读取本批模型契约，并通过 `plan-validator check-models`（见第 5 节）。

---

## 3. 三层授权：缺一层停在哪一层

只读、外部写入、计费生成是**三次相互独立**的授权，写授权不包含生成。

![授权三层](images/flow-authorization.png)

| 层级 | 允许做什么 | 缺失时的产物形态 |
|---|---|---|
| ① 只读（默认） | 读项目/画布/节点、跑离线校验、`get_model` | 正常 |
| ② 外部写入（批次写授权） | `create_project`、建/搬画布、`create_node`/`update_node`、资产挂载、入库 | 只出 CanvasPlan、坐标清单、NodeContract |
| ③ 计费生成（逐批生成授权） | 对已建节点触发 run/generate | 只建节点不 run；授权按批次明确节点、模型、参数、任务数、预算 |

生成授权对应 `schemas/runtime/generation-authorization.schema.json`，必填 `batch_id`、`approved_node_ids`、`model`、`parameters`、`max_tasks`、`budget`、`approved_by`、`approved_at`。

---

## 4. 标准真实调用序列

完整规则见 `skills/canvas/SKILL.md` 与其 `references/`，这里给出端到端顺序与每步的离线校验点。

1. **空间与画布**
   - 所有 `spaceId` 取自 `canvas_policy.libtv_space.space_id`。
   - 建画布**不传 `folderId`**；建完立即 `update_project(projectId, folderId=<项目空间>)` 搬进空间。记下稳定的 `projectId`（`projectSpaceId` 每次可能变化）。
   - 集画布按主场景占比归组；资产母版（M/R/C/X/P/U/Voice）住资产面板，**S 机位图住集画布**。

2. **挂载资产**
   - 新画布引用已有资产前，先 `apply_asset_to_canvas` 取得该画布内可用的节点号；跨画布节点 id 不通用。

3. **读取模型能力**
   - 选模型/换模型前 `get_model(model)` 读 `inputContract`，按契约写字段；记录 `contract_hash`、`fetched_at`、`raw_contract_ref`。
   - 跑 `plan-validator check-models` 确认默认、白名单与参数域（第 5 节）。

4. **创建节点（先小批回读）**
   - `x/y`、`prompt`、`model` 等参数放在**顶层**；放进 `params` 内层可能被静默忽略，节点会落在 `(0,0)` 且坐标事后无法修改。
   - 先建 **≤5 个且不 run**，回读坐标，确认重叠判据 `|Δx|<622 且 |Δy|<350` 为 0、引用绑定正常，再继续批量。
   - 同一画布并发写入 **≤2**，避免 `REVISION_CONFLICT`；不要用 `sleep` 等待落位。

5. **提示词与引用**
   - 视频提示词必须来自 `prompt-ir render`；人物行只挂 C 定妆图（出现 `R\\d` 即违规），模式用全能参考（`intent:"reference"` / `mixed2video`）。
   - 首帧只允许 `kf` 或 `scene_asset`，不允许截帧复制的 `generated_node`。

6. **回读与文本验收**
   - 跑 `tv-integrity plan-layout/check-layout` 核布局，`verify-text` 核文本：剥零宽字符、扫 `{{Mixed n}}`，归一化 `{{Image n}}/{{Audio n}}` 后逐字比对。
   - 收工判据：`text_status=="match"` 且 `mixed_placeholder_count==0`。
   - 建/改视频节点显式传 `params.autoCompliance=0`：平台可能在落库前做动词替换或整句过滤且返回 `ok:true`，必须以回读 `text_diff` 为准。

7. **批次生成**
   - 授权与 `check-models` 通过后才触发 generate；按授权的 `approved_node_ids`、`max_tasks`、预算执行。
   - 预算经验值：单节点 ≤2 次（第 3 次需作者同意）、单集 ≤ 有帧数+3、整批 ≤ Σ帧数×1.5。同一提示词同一节点重复跑通常是判词或参考图问题，不是"再试一次"。

8. **产物回填与对账**
   - 定版资产走 ledger 入库（只认 `i-` 源节点），回填外部映射；批次结束跑 `registry-engine reconcile` 账实对账。

---

## 5. 模型选择与模型门

项目可以在 `runtime.model_preferences` 配置按用途默认模型与白名单；**留空也能运行**，此时按实时 CapabilityProfile 显式选模。

![模型选择与配置读取链路](images/flow-model-selection.png)

解析优先级：

```text
节点显式 model / --model ＞ 批次授权 model ＞ defaults.<用途> ＞ image/video/default 兜底 ＞ 空
```

常用命令（完整参数与错误码见 [工具使用手册](工具使用手册.md) 的 plan-validator 一节）：

```powershell
# 建节点前：按用途看默认解析到哪个模型
python tools/plan-validator/main.py check-models --project-config project.json --usage video

# 批次生成前：节点 + 授权 + 能力契约一起校验
python tools/plan-validator/main.py check-models `
  --project-config project.json --nodes execution-request.json `
  --authorization generation-authorization.json --capability capability-star.json
```

校验子码包括 `model_not_allowed`、`model_unresolved`、`node_not_approved`、`authorization_model_mismatch`、`capability_model_mismatch`、`unsupported_mode`、`duration_out_of_domain`、`too_many_references`。

> 工具核心零第三方依赖：直接读 `.yaml` 需可选 PyYAML；否则把 `runtime.model_preferences` 物化为 JSON，或使用 JSON 版项目配置。字段说明见 [配置手册](配置手册.md#runtime)。

### 换模型的特殊顺序

不同模型参数名、时长区间、参考上限不同，**不能拿旧 params 直接套**。若目标模型节点会被锁成 `image2video` 而又必须换模型，按 `skills/canvas/references/capability.md` 的顺序：先用 `wanx3.0` create 落 `mixed2video`（prompt 用 `{{Node id}}` 与完整 left，不要手写 `{{Mixed n}}`），再 `update_node(model=<目标>, params=<按契约重写>)`；批量改只传 `model` + `params`，不带 prompt。

---

## 6. 结果未知、报错与恢复

| 现象 | 处置 |
|---|---|
| 创建/更新超时或返回结果未知 | 用原 `idempotency_key` 定向查询（read_node / 写入恢复流程），**不换键重发、不盲目重放** |
| 节点坐标全在 `(0,0)` | 多为 `x/y/model/prompt` 误放进 `params` 内层；坐标创建后不可改，只能按节点冻结规则建副本重建 |
| `REVISION_CONFLICT` | 同画布并发过高；降到 ≤2 并发，串行化同画布写入 |
| `MODEL_CATALOG_UNAVAILABLE ... 405`（`get_model`/`search_models` 全挂，画布与读资产正常） | 平台模型目录通道故障，换模型/重连/重启无效，**只能等待**（曾观测约数十分钟自愈）；先把提示词与坐标清单备好 |
| 回读文本与原稿不一致 / 出现 `{{Mixed n}}` | 判该节点未完成；以 `text_diff` 列差异交人确认，不自行改上游正文；整篇重写为 `{{Node <id>}}` 让服务端回写 |
| 已出过产物的节点要改 | 节点冻结：建 `· 抽重-N` 副本再改，不覆盖已有产物 |
| 误建到错误空间 | 不要删了重建；先列出多出的 space 与画布清单交作者决定迁移或废弃 |

更多坑见 `skills/canvas/references/mcp-pitfalls.md`、`write-recovery.md`、`node-freeze.md`、`text-integrity.md`。

---

## 7. 没有真实环境时能验证什么

- 全部故事、分镜、指标、Prompt IR、编号台账、布局/文本校验都可离线运行：`python tests/run_tests.py`。
- 用 `plan-validator validate/check-models`、`prompt-ir render`、`tv-integrity` 等在**不联网**情况下验证结构、授权一致性与参数域。
- `fake_node_store.py` 演示写授权、幂等键、未知结果恢复的测试语义，但**不代表 LibTV 真实 API**；接入真实 MCP 后应以官方工具返回与回读为准。

---

## 8. 相关文档

- [模块 · canvas 画布与生成](模块-canvas-画布与生成.md)
- [工具使用手册](工具使用手册.md)
- [配置手册 · runtime](配置手册.md)
- [工作流程总览](02-工作流程总览.md)
- 技能细则：`skills/canvas/SKILL.md`、`skills/canvas/references/capability.md`、`skills/ops/references/action-index.md`
