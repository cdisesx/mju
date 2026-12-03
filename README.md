# 通用漫剧技能

一套可跨项目复用的 **AI 漫剧生产工作流**：把长文本变成有来源的设定、有结算点的故事单元、可开拍的分镜、可复现的提示词，以及落在画布上的资产与节点。

> **7 个技能 · 130 项职责 · 55 份 Schema · 7 个确定性工具 · 94 项测试全部通过**
> 零第三方依赖，仅需 Python 3.11+，可整包搬走、离线跑通。

---

## 一、它解决什么问题

| 痛点 | 本项目的解法 |
|---|---|
| 长文本改成分镜后前后矛盾 | 静态设定（canon）与当前状态（STATE）分离；每次创作在锁住前态的单元里进行 |
| 一张图用在哪几镜、有没有出图，全靠记忆 | 全链路唯一编号者（ledger）+ 账实对账，不靠台账文字 |
| 提示词改一版就复现不出来 | Prompt IR → 确定性渲染 → 快照与 hash，改动只出 diff |
| 建节点时坐标、引用、模式出错 | 工具先校验契约，画布侧有落位表与回读检查 |
| 中断、换 agent 后无法续跑 | run-context 记录恢复点，按幂等键查询，不盲目重放 |

---

## 二、功能全景

它是一套**生产工作流**，不是提示词合集，也不是一键出片脚本。

**能做：**

- 把小说、故事材料整理为有来源的 canon、故事单元（EV/BEAT/PU）和动态叙事状态。
- 通过 Focus Loop 逐单元创作，减少重复对白、设定遗忘、提前泄露后续剧情。
- 把故事单元转为场景调度、动作设计、结构化分镜、对白轨与声音轨。
- 建立整体画风，分别制作 R/C 人物、M/L/S 场景、P/F 道具、U 特效资产。
- 统一管理素材语义、编号、版本、生产状态与账实对账。
- 生成可校验的 Prompt IR、提示词文本、快照与差异报告。
- 分镜后可把图/视频提示词批量落成本地文件包：语义代号占位、建节点前再绑定真实 ID、上游变更自动判过期（**建议流程，非强制**）。
- 授权后对接 LibTV 画布，检查布局、引用绑定、文本一致性与写入恢复。

**不会默认做：**

- 不会未授权调用真实生成或支付费用。
- 不会把文本校验通过等同于真实图片/视频验收通过。
- 不会强制每个角色出 R、每个特效出 U、每个节点出 KF。
- 不会自动改号、合并资产或批量改写历史引用。

---

## 三、整体架构

```text
skills/<skill>/SKILL.md       →  卡：这一刻该做什么、答不上哪三问就不许动手
skills/<skill>/references/    →  细则：某类问题的完整规则（只有卡指向时才读）
schemas/                      →  契约：数据结构，工具与人工都按它校验
tools/                        →  校验器：确定性检查（不代替创作判断）
```

![四层结构](docs/images/architecture.png)

**四条运转规则：**

1. **单一入口**：任何产出动作都先从 `skills/ops/SKILL.md` 的动作索引查起。
2. **一个动作一个 owner**：七个技能职责不重叠，跨技能只在交付处发生。
3. **一条规则只写一处**：细则写在 references，卡里只留结论与指针。
4. **工具通过 ≠ 内容通过**：工具只证明结构与契约，成片质量由模型或人验收。

---

## 四、工作流程

完整项目分四个阶段，每一步都有唯一 owner；故事线、视觉线、执行线并行汇合，`ops` 负责路由与交付，`ledger` 贯穿编号与对账。

![端到端工作流](docs/images/flow-overview.png)

| 阶段 | 关键动作 | 出口产物 |
|---|---|---|
| **A 来源与准备** | ops 定范围授权；story 原文入库；asset 建画风（可并行） | SourceIndex、canon 裁定、StyleProfile |
| **B 故事与分镜** | story 抽 EV/BEAT/PU 并走 Focus Loop；board 写分镜与指标 | StoryUnit、Shot、BoardMetrics |
| **C 资产制作** | board 提需求；ledger ensure 判重；asset 分类出图；回填入库 | R/C/M/S/P/F/U 图 + 入库记录 |
| **D 节点与生成** | canvas 归组判 KF；prompt 渲染；canvas 建节点、授权 run、回读交付 | NodeContract、ExecutionReceipt |

**出口产物缺一项就不进下一阶段**，不是"先进去再补"。

---

## 五、如何使用

### 1. 准备环境

- Python 3.11 或更高版本。
- 一个能读取技能目录的 agent 环境。
- 一个独立的项目工作目录。
- 只有真实写入/生成阶段才需要 LibTV；故事、分镜、语义、提示词阶段均可离线运行。

### 2. 安装到本机技能目录（推荐）

```powershell
git clone https://github.com/cdisesx/mju.git
cd mju
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

一键安装到 `%USERPROFILE%\.agents\skills\mju`（含 `skills/`、`tools/`、`schemas/`、`templates/`、`project.example.yaml`）；更新版本重跑即可。**不要只复制单个 SKILL.md**——工具依赖 `tools/` 与 `schemas/`。手动发布可用 `python publish.py`，详见 [快速上手](docs/01-快速上手.md)。

### 3. 在空目录 init 并填写配置

新建并进入一个空项目目录，让 agent 执行 **init**：它会从本地 `MJU_HOME`（默认 `~/.agents/skills/mju`）复制 `project.example.yaml` 与 `templates/project/` 目录骨架，**不覆盖已有文件、不联网拉取、不编造模型/空间 ID**。操练流程见 `skills/ops/references/init-project.md`。

也可手动 `copy project.example.yaml project.yaml` 并按 `templates/project/directories.txt` 建目录。逐字段填写 `project_id`、`profile_version`、`paths`；暂时不用的阶段保持 `null`，详见 [配置手册](docs/配置手册.md)。

图片/视频默认模型在 `runtime.model_preferences` 配置（按 `kf`/`asset`/`video` 等用途给默认值与 `allowed` 白名单）；**留空也能跑**——由 agent 按平台实时能力契约选模，批次生成前用 `plan-validator check-models` 校验。

### 4. 先验收技能本身

```powershell
python tests/run_tests.py
python tools/protocol-validator/main.py validate-skills --root . --out reports/protocol-validation.json
```

预期：94 项测试通过、7 个技能协议通过，且不访问真实画布。

### 5. 让 agent 从唯一入口开始

给 agent 一个**范围明确**的指令，例如：

> 读 `skills/ops/SKILL.md`，用项目根目录的 project.yaml，只完成当前故事的单元结构与 Focus candidate，不进入分镜、不生成图片。

![路由流程](docs/images/flow-routing.png)

任务范围说得越窄，加载的技能与配置越少。

### 授权三层

真实执行涉及三层独立授权，**缺一层就停在哪一层**：

![授权三层](docs/images/flow-authorization.png)

- **只读**（默认允许）：读项目、跑校验。
- **外部写入**（批次写授权）：建改画布节点、入库；没有授权只出设计稿。
- **计费生成**（逐批生成授权）：出图/视频/语音；没有授权只建不 run。

---

## 六、七个技能速览

| 技能 | 什么时候用 | 主要产出 |
|---|---|---|
| `ops` | 开工、换阶段、报错、换 agent、判断下一步 | Dispatch、run-context、交付与残余风险 |
| `story` | 导入原文、抽事件单元、分集、连续创作、维护状态 | SourceIndex、CanonEntry、StoryUnit、NarrativeState |
| `board` | 排站位轴线、写分镜、对白音效、算指标、打斗分级 | SceneContract、Shot、CameraSpec、DialogueCue、ActionScore |
| `asset` | 定画风、判该不该开号、出 R/C/X/M/S/L/P/F/U 图 | StyleProfile 引用、各资产定义与出图 |
| `prompt` | 建视频节点前写提示词、挂引用与声纹 | PromptIR、RenderResult、Snapshot、Diff |
| `canvas` | 归组节点、判衔接、出 KF、建画布节点、恢复 | NodeContract、FramePlan、CanvasPlan、ExecutionReceipt |
| `ledger` | 新素材登记、判重、编号、版本、验收、对账 | EnsureResult、RegistryRecord、ReconcileReport |

**不需要每次用全部七个。** 例如只做一个道具：`ops` 查索引 → `asset` 出图 → `ledger` 编号入库，即结束。

---

## 七、文档导航

| 文档 | 内容 |
|---|---|
| [快速上手](docs/01-快速上手.md) | 从零到第一次产出的最短路径 |
| [工作流程总览](docs/02-工作流程总览.md) | 四阶段、三条线、常用任务精简流程 |
| [模块 · ops 编排与守卫](docs/模块-ops-编排与守卫.md) | 动作索引、授权、run-context、阶段门 |
| [模块 · story 叙事与状态](docs/模块-story-叙事与状态.md) | 原文、canon、单元、Focus Loop |
| [模块 · board 分镜与动作](docs/模块-board-分镜与动作.md) | 站位轴线、镜头正文、指标、打斗分级 |
| [模块 · asset 视觉资产](docs/模块-asset-视觉资产.md) | 画风与八类资产的落位、母版与出图 |
| [模块 · prompt 视频提示词](docs/模块-prompt-视频提示词.md) | 引用槽位、声纹、确定性渲染、本地提示词包 |
| [本地提示词文件包工作流](docs/本地提示词文件包工作流.md) | 分镜后批量落盘、manifest、代号绑定与过期判定（建议非强制） |
| [模块 · canvas 画布与生成](docs/模块-canvas-画布与生成.md) | 归组、节点、KF、写入恢复 |
| [模块 · ledger 编号与台账](docs/模块-ledger-编号与台账.md) | 判重、编号、生命周期、对账 |
| [工具使用手册](docs/工具使用手册.md) | 7 个工具的完整命令与参数（含 check-models 模型门） |
| [配置手册](docs/配置手册.md) | project.yaml 逐节说明（含默认模型与白名单） |
| [LibTV MCP 真实调度指南](docs/LibTV-MCP真实调度指南.md) | 接入官方 MCP、真实建节点/生成的调用序列、授权与恢复 |

---

## 八、开发与发布

```powershell
python tests/run_tests.py                                         # 94 项回归
python tools/protocol-validator/main.py validate-skills --root .  # 7 卡 / 130 职责
python tools/protocol-validator/main.py validate-contracts --root .

python docs/build_diagrams.py        # 重新生成 docs/images 下全部流程图
python publish.py --check            # 发布前只比对，不写盘
python publish.py --test             # 一键发布 + 在目标目录跑回归
```

**一键发布**（`publish.py`）逐文件覆盖到已安装位置，**不删除目标独有文件**，默认目标 `~/.agents/skills/mju`，可用 `--target` 或环境变量 `MJU_TARGET` 覆盖；Windows 可直接跑 `install.ps1`（自动建目录，或在无本地源码时浅克隆后发布）。`templates/project/` 是 init 的公用配置与目录骨架，随包分发到安装目录，init 时直接本地复制。源码是唯一真相，安装位置只作分发。

---

## 九、边界与依赖

- **P0（已实现）**：技能卡、细则、Schema、确定性工具、回归测试。
- **P1（只给契约）**：动作变体、人物派生增强、冲击帧后期、真实成片内容验收。
- **P2（只给结构）**：平面调度图仅提供 `SceneContract`，不含 renderer。
- **不做**：不自动改号、不合并资产、不改写历史引用；不默认调用计费生成；不承诺成片效果。
- **运行层依赖**：真实读写画布与计费生成需 **LibTV 官方 MCP 连接器连接并授权**（server 名 `libtv`，工具前缀 `mcp__libtv__*`）。技能 ≠ 连接器：本包只规定"怎么用"并提供离线校验器，不内置连接器、账号或令牌；没有 MCP/授权时 canvas 侧只能出设计稿、不能落盘。接入步骤、标准调用序列与故障恢复见 [LibTV MCP 真实调度指南](docs/LibTV-MCP真实调度指南.md)。

---

## 许可证

[MIT](LICENSE) © 2026 XimHong
