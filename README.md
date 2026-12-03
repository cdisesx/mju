# 通用漫剧技能

一套可跨项目复用的 **AI 漫剧生产工作流**：把长文本变成有来源的设定、有结算点的故事单元、可开拍的分镜、可复现的提示词，以及落在画布上的资产与节点。

包含 **7 个技能、130 项职责、53 份 Schema、7 个确定性工具、88 项验收测试**，零第三方依赖（Python 3.11+）。

## 它解决什么

| 问题 | 这套东西怎么解 |
|---|---|
| 长文本改成分镜后前后矛盾 | 静态设定（canon）与当前状态（STATE）分开；每次创作在锁住前态的单元里进行 |
| 一张图到底用在哪几镜、有没有出图 | 全链路唯一编号者（`ledger`）+ 账实对账，不靠记忆和台账文字 |
| 提示词改一版就复现不出来 | Prompt IR → 确定性渲染 → 快照与 hash，改动只出 diff |
| 建节点时坐标、引用、模式出错 | 工具先校验契约，画布侧有落位表与回读检查 |

## 怎么运转：四层结构

```text
skills/<skill>/SKILL.md       →  卡：这一刻该做什么、答不上哪三问就不许动手
skills/<skill>/references/    →  细则：某类问题的完整规则（只有卡指向时才读）
schemas/                      →  契约：数据结构，工具与人工都按它校验
tools/                        →  校验器：确定性检查（不代替创作判断）
```

**四条运转规则**：

1. **单一入口**：任何产出动作都先从 `skills/ops/SKILL.md` 的动作索引查起——它告诉你这个动作用读哪张卡、必须先答哪三问。
2. **一个动作一个 owner**：七个技能职责不重叠，跨技能只在交付处发生（谁产出、谁接收写在卡里）。
3. **一条规则只写一处**：细则写在 references，卡里只留结论与指针；改规则只改一处。
4. **工具通过 ≠ 内容通过**：工具只证明结构与契约，画面、表演、成片质量永远由模型或人验收。

## 目录

```text
.
├── skills/                     7 个技能（每个含 SKILL.md + contract.yaml + references/）
│   ├── ops/                    编排与守卫（唯一入口：动作索引、授权、恢复、交付）
│   ├── story/                  叙事与状态（原文、canon、EV/BEAT/PU、分集、Focus）
│   ├── board/                  分镜与动作（站位轴线、镜头正文、对白音效、指标、打斗分级）
│   ├── asset/                  视觉资产（画风、R/C/X、M/S/L、P/F、U 的定义与出图）
│   ├── prompt/                 视频提示词（IR、引用槽位、声纹、确定性渲染）
│   ├── canvas/                 画布与生成（归组、节点、KF、写入与恢复）
│   └── ledger/                 编号与台账（注册、判重、编号、版本、对账）
├── schemas/                    53 份 JSON Schema（common / narrative / planning / prompt / registry / runtime / storyboard / visual / assets）
├── tools/                      7 个确定性工具（见下表）
├── fixtures/virtual-project/   可运行的中性示例项目（不访问真实画布、不计费）
├── tests/                      88 项回归验收
├── docs/项目接入与使用指南.md   面向人的完整流程与人工确认门
└── project.example.yaml        项目配置模板（逐字段说明）
```

## 七个技能

| 技能 | 什么时候用 | 主要产出 |
|---|---|---|
| `ops` | 开工、换阶段、报错、换 agent、要判断下一步 | Dispatch、run-context、交付与剩余风险 |
| `story` | 导入原文、抽事件与单元、分集、连续创作、维护状态 | SourceIndex、CanonEntry、StoryUnit、NarrativeState |
| `board` | 排站位与轴线、写分镜、对白音效、算指标、分级打斗 | SceneContract、Shot、CameraSpec、DialogueCue、ActionScore |
| `asset` | 定画风、判该不该开号、出 R/C/X/M/S/L/P/F/U 图 | StyleProfile 引用、各资产定义与出图 |
| `prompt` | 建视频节点前写提示词、挂引用与声纹 | PromptIR、RenderResult、Snapshot、Diff |
| `canvas` | 归组节点、判衔接、出 KF、建画布与节点、恢复 | NodeContract、FramePlan、CanvasPlan、ExecutionReceipt |
| `ledger` | 新素材登记、判重、编号、版本、验收、对账 | EnsureResult、RegistryRecord、ReconcileReport |

**不需要每次用全部七个。** 例：只做一个道具 → `ops` 查索引 → `asset` 出图（画风已锁则只读 profile）→ `ledger` 编号入库，结束。

## 当前任务怎么加载

1. 从动作索引定位当前动作，选出唯一 owner。
2. 只读该技能的 `SKILL.md`、相关项目配置节和指定输入。
3. 仅当卡里指向某个 `references/<topic>.md` 时才展开那一份。
4. 同一上下文、同技能同版本不重复读；换 agent、上下文压缩或版本变化时重读当前卡。
5. 调用共享工具时不额外读它的 owner 卡；轻量任务不建 run-context。

## 七个工具

| 工具 | 命令 | 干什么 |
|---|---|---|
| `protocol-validator` | `validate-skills` / `validate-contracts` / `check-budgets` | 校验技能卡、契约与字数预算 |
| `focus-loop` | `begin` / `check` / `commit` / `resume` / `expand` | 单元创作的前态锁、硬检查、幂等提交 |
| `registry-engine` | `ensure` / `get` / `query` / `commit-production` / `reconcile` / `apply-review` | 判重、编号、生产验收、账实对账 |
| `prompt-ir` | `validate` / `card` / `render` / `diff` / `snapshot` | IR 校验、画风卡、确定性渲染、快照 |
| `board-metrics` | `validate` / `metrics` / `render-reading` | 分镜覆盖与时长/静音/单镜指标 |
| `plan-validator` | `validate` | 节点规划与覆盖校验 |
| `tv-integrity` | `plan-layout` / `check-layout` / `verify-text` | 画布布局与文本一致性 |

工具成功只返回短 JSON（计数、hash、失败定位）；长报告写文件并返回路径。

## 快速开始

```powershell
# 1. 配置项目：复制模板后逐字段填写
copy project.example.yaml project.yaml

# 2. 先验收这套技能本身
python tests/run_tests.py
python tools/protocol-validator/main.py validate-skills --root . --out reports/protocol-validation.json

# 3. 交给 agent：从唯一入口开始
#    「读 skills/ops/SKILL.md，用项目根目录的 project.yaml，
#      只完成当前故事的单元结构与 Focus candidate，不进入分镜、不生成图片。」
```

任务范围说得越窄，加载的技能与配置越少。

## 开发与维护

```text
python tests/run_tests.py                                        # 72 项回归
python tools/protocol-validator/main.py validate-skills --root . # 7 卡 / 130 职责
python tools/protocol-validator/main.py validate-contracts --root .

python publish.py --check        # 发布前：只看与已安装位置差多少，不写盘
python publish.py --test         # 一键发布 + 在目标目录跑回归
```

**一键发布**（`publish.py`）：逐文件覆盖到已安装位置，**不删除目标独有文件**——所以安装位置的容器卡（`SKILL.md`）会保留，不会被冲掉。默认目标是 `~/.agents/skills/mju`，可用 `--target` 或环境变量 `MJU_TARGET` 覆盖。**源码是唯一真相，安装位置只作分发**；两边不一致时以源码为准，跑一次 `publish.py` 即对齐。

改技能卡或细则前后各跑一次，并做四条自查（PowerShell / bash 均可）：

```text
1. 卡里出现的每个 references/<file>.md 都能落盘
2. 参考文件里的跨卡引用写成 ../../<skill>/references/<file>.md（卡里写 ../<skill>/…）
3. 没有出现任何具体项目名、角色名、本机路径、外部技能或插件名
4. 一条规则只在 references 里写一次细则，卡里只留结论 + 指针
```

## 边界

- **P0（已实现）**：技能卡、细则、Schema、确定性工具、回归测试。
- **P1（只给契约）**：动作变体、人物派生增强、冲击帧后期、真实成片内容验收——需要外部制作与人工验收。
- **P2（只给结构）**：平面调度图仅提供 `SceneContract`，不含 renderer。
- **不做**：不自动改号、不合并资产、不改写历史引用；不默认调用计费生成；不承诺成片效果或播放表现。
- **不依赖（规则层）**：技能卡、细则、Schema、校验工具与测试都不引用任何外部技能、插件或项目内路径，可整包搬走、离线跑通。
- **执行依赖（运行层）**：真要读写画布、提交生成，需要 **LibTV 已作为 MCP 连接器连接并授权**（`streamable-http`，server 名 `libtv`，端点 `https://mcp.liblib.tv/mcp`，工具名前缀 `mcp__libtv__*`）。**技能 ≠ 连接器**：本包只规定"怎么用"，不打包连接器本身；没有授权时，`canvas` 侧只能出设计稿、不能落盘。

## 本地不公开清单（可选）

`tools/protocol-validator` 与 `tests` 会拦截两类标记：**通用项**（本机路径、私有脚本名）写在代码里；**具体项目名与角色名**属于不公开信息，放在仓库根的 `.local-markers.json`（已在 `.gitignore` 中，不入库）：

```json
{ "markers": ["某项目名", "某角色名"] }
```

文件不存在时该检查自动跳过，校验不会因此失败；本地保留一份，泄漏拦截照旧生效。

## 许可证

[MIT](LICENSE) © 2026 XimHong
