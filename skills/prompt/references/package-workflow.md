# 本地提示词文件包工作流（建议落盘 · C 方案）

## 0. 定位：这是推荐流程，不是新硬门

文本侧（理解剧情、写动作情绪与槽位，适合更强的模型）在**分镜与节点计划冻结后**，建议把图/视频提示词批量落成本地 Markdown/文本文件；执行侧（建节点、绑 ID、回读校验，适合逻辑强、速度快的模型）建节点时优先读这些文件并做确定性绑定。

- **默认不强制**：没有本地文件包，仍可走 `PromptIR → render` 或既有流程，`scan` 只产生 `warn`、退出码 0。
- **只有两种情况变硬**：本次命令带 `--strict`，或项目配置 `prompt_package.enforce=true`，此时 `missing/stale/modified/drafted` 才以 `prompt_package_incomplete` 非零退出。
- 落盘的价值：可单独批量生产、可人工评审、可版本留档、执行侧不临场创作、改稿可按节点 diff 与判过期。

> 本文件是「提示词文件包」唯一细则出处；`prompt/SKILL.md`、`ops/action-index.md`、`canvas/SKILL.md` 只写结论与指针。

## 1. 两级产物与状态

创作时真实平台节点 ID 往往还不存在（资产未上画布、未跨画布 `apply_asset_to_canvas`），因此分两级：

| 级别 | 谁产出 | 占位形态 | 说明 |
|---|---|---|---|
| **创作版** drafted | 文本侧强模型 | 语义代号 `{{Node KF60-01}}`、`{{Node 苏沐雪C}}`、`{{Node Voice105}}` | 可在分镜/计划后立即批量写，不依赖真实 ID |
| **绑定版** bound/ready | 执行侧 + 工具 | 真实 `{{Node i-...}}`、`{{Node a-...}}` | 资产/声纹上画布、拿到 ID 并填好模型参数后派生，用于写节点 |

`manifest.json` 中每个条目的状态：

- `missing`：计划里有节点，但还没有提示词文件。
- `drafted`：有创作文件，但代号尚未全部绑定（或还没派生 bound 文件）。
- `bound`：代号已替换为真实 ID 并派生文件，但尚未经 `scan` 确认/可能过期。
- `ready`：bound 文件在、占位全解析、无 `Mixed`、上游未过期。
- `stale`：board/plan/style/capability 等上游 hash 已变，需复核。
- `modified`：创作文件在最近一次登记/绑定后被改过，需重新绑定。

## 2. 目录与命名（不强制，manifest.path 才是权威）

兼容两种真实习惯：

- **typed 分类文件**（历史 `prompts/video/VP-E58-N01.txt`、`prompts/kf/KF-E58-N01.txt`）：
  ```text
  prompts/<EP>/
    manifest.json
    video/VP-<EP>-<NN>.md
    image/KF-<EP>-<NN>.md  image/SC-...  image/P-...  image/U-...
    bound/                 # bind 派生，勿手改、勿当创作源
  ```
- **bundle 按集合辑**（如 E68 的 `03_关键帧提示词.md`、`05_视频节点提示词.md`，一个文件内 `## N01 …` 分节）：`init-manifest --split-headings` 会按 `##` 标题里的 `N<号>` 拆成逻辑条目，条目用 `path + heading` 定位同一文件的一节。

可选 JSON 元数据头（合法 Markdown 注释，`export` 会自动剥除）：

```markdown
<!-- prompt-meta
{
  "schema": "prompt-item/v1",
  "kind": "video",
  "node_ref": "N01",
  "model": "wanx3.0",
  "duration_ms": 26000
}
-->
首帧：{{Node KF60-01}}
人物：……
```

没有元数据头的旧 `.txt/.md` 也能被扫描接管，不要求回填。

## 3. 标准流程

以下命令都由 `tools/prompt-ir/main.py` 提供；在仓库根目录执行。

### 3.1 从计划生成清单骨架并扫描已有文件

```bash
# 有 NodeContract/plan.json：枚举视频节点（时长、node_ref、源 hash）
python tools/prompt-ir/main.py init-manifest \
  --package-dir prompts/E68 --ep E68 \
  --plan <项目>/plans/E68.plan.json \
  --board <项目>/storyboard/E68.board.json \
  --style <style-profile.json>

# bundle 合辑（03/05 这类 ## N01 分节）加 --split-headings
python tools/prompt-ir/main.py init-manifest \
  --package-dir <E68包目录> --ep E68 --split-headings
```

重复执行是幂等合并：保留已有 `bindings`、`bound_path`、`snapshot_ref`，登记新文件与 hash，不覆盖创作正文。

### 3.2 文本侧批量创作（强模型，可单独执行）

按 `reference-mode.md` 的槽位顺序、人物只挂 C、声纹与情绪、台词时间码、负向等规范，为每个 `missing/drafted` 条目写 Markdown；代号用语义 key，不手算 `Image/Mixed` 序号。图片提示词第一段仍必须逐字复用 `prompt-ir card` 的 `card_text`（画风硬规则不因落盘而改变）。

### 3.3 就绪检查（默认建议，不阻断）

```bash
python tools/prompt-ir/main.py scan --package-dir prompts/E68 \
  --plan <plan.json> --board <board.json> --style <style.json> \
  [--project-config project.json] [--sync] [--out reports/e68-package.json]
```

- 返回 `package_status = pass | warn` 与每项 `status/unresolved/stale_sources/issues`；默认 `enforce=false`，有缺口也退出 0。
- `--sync` 把计算出的状态与占位回写 `manifest.json`。
- `--strict` 或配置 `prompt_package.enforce=true` 时，未就绪退出 1（`prompt_package_incomplete`）。
- `{{Mixed n}}` 无论是否 strict 都被标为缺陷：它是编号被手写过的痕迹，须整篇写成 `{{Node <id>}}`。

### 3.4 执行侧绑定真实 ID

先准备代号→真实 ID 映射（来自资产清单、画布台账或 `read_node` 回读）：

```json
{ "KF60-01": "i-zOve9nx7JG", "苏沐雪C": "a-0300b0a8...", "Voice105": "a-6ef0ef67..." }
```

```bash
python tools/prompt-ir/main.py bind --package-dir prompts/E68 \
  --bindings bindings.json \
  [--set KF60-01=i-xxx] [--node N01] [--out-dir bound] [--strict]
```

- 创作源文件**不被覆盖**；每个条目派生 `bound/<前缀>-<EP>-<NN>.txt`（可直接粘贴/写入），并回写 `bound_path/text_hash/bound_at`。
- 已是真实 ID 形态（`i-xxxxxxxx`、`a-xxxxxxxx` 等）的占位原样保留；解析不了的代号留在 `unresolved`，默认部分绑定也落盘并告警，`--strict` 则不写文件直接报 `prompt_unbound`。

### 3.5 导出纯正文

```bash
# 从 RenderResult JSON 取 text（render 仍写 JSON，export 才写可粘贴文本）
python tools/prompt-ir/main.py export --input render-E68-N01.json --out VP-E68-N01.txt

# 或从包条目导出（优先 bound 版，自动剥 meta 头/抽取分节）
python tools/prompt-ir/main.py export --manifest prompts/E68/manifest.json --node N01 --out vp.txt
```

### 3.6 改稿与过期

board 台词/时长、plan 节点拆分、StyleProfile、CapabilityProfile 变化后，`scan` 用源 hash 把受影响条目标为 `stale`；创作文件被直接改动则标 `modified`。只重写/重绑受影响节点，复用 `prompt-ir diff` 做最小差异，未变化不重渲染、不重新生成。

## 4. 与 IR、模型门、text_diff 的边界

- 文件包是**创作与交接载体**，不替代既有硬规则：`prompt-ir validate --strict` 的引用/时长/人物只挂 C 等结构化校验、`plan-validator check-models` 的模型与参数门、写入后的 `text_diff` 与 `{{Mixed}}` 检查仍然有效。
- 走 IR 路线时：`render` 产出 RenderResult JSON（含 `text`/hash/`semantic_binding_plan`），需要本地正文再 `export`；`snapshot` 仍在写入节点后冻结。
- 走 Markdown 包路线时：正文规范由模型按 `reference-mode.md` 负责，`scan/bind` 保证文件、占位、时效与绑定可核查；不要把 `scan` 当成 IR 全量语义校验。
- 写入画布后以平台回读为准做 `text_diff`；`manifest.text_hash` 是预期正文 hash，可作为比对输入之一，但不替代归一化逐字比对。

## 5. 与 canvas 的交接约定

- 建节点前：若该节点在 `manifest` 中有 `ready/bound` 条目，执行侧直接取 `bound_path` 正文与已绑定引用；没有包条目时回退 `prompt-ir render` 或既有流程，并**建议**文本侧补包，而不是由执行模型临场创作正文。
- `prompt_package.enforce=false`（默认）时，缺包/未绑定只提示，不阻止已满足其他硬门的写入；`enforce=true` 时执行批次前应先 `scan --strict` 通过。
- 真实建节点、授权、回读与恢复规则仍归 `canvas` 与 `../canvas/references/text-integrity.md`、`../canvas/references/mcp-pitfalls.md`。

## 6. 配置（`project.yaml` 的 `prompt_package`）

```yaml
prompt_package:
  recommended: true      # 文档/报告提示这是推荐流程
  enforce: false         # true 时 check-package 未就绪才阻断
  layout: typed          # typed | bundle | free（工具以 manifest.path 为准）
  file_template: "{kind_lower}/{prefix}-{ep}-{node}.md"
  track_sources: [board, plan, style, capability]
```

工具核心零第三方依赖：manifest/映射均为 JSON；不直接解析 YAML 配置时，由调用方传入 JSON（`--project-config` 可传完整 project JSON，工具读取其中 `prompt_package`）。
