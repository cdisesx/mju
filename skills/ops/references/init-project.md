# init：在空目录初始化一个漫剧项目（agent 操练流程）

> 这是「初始化新项目」动作的唯一细则。目标：在用户指定的**空目录**里，用**本机已安装的 mju 包**复制公用配置与目录骨架，生成可直接开工的 `project.yaml`。
>
> 三条铁律：**不联网拉取**（模板只来自本地 `MJU_HOME`）、**不覆盖已有文件**（尤其 `project.yaml`）、**不编造平台硬值**（模型、spaceId、token、真实节点 ID 一律留空/`null`）。

## 0. 什么时候走这里

- 用户说「初始化项目 / init / 新建一个漫剧项目 / 在这个空目录搭好结构」。
- 当前目录没有 `project.yaml`，或只有 `.git`、`README.md`、`.gitignore`、`LICENSE` 这类初始文件。
- 已经有 `project.yaml` 的目录不是 init，是「接手/迁移」：只做体检与差异提示，不重新铺模板（见第 7 节）。

## 1. 定位 MJU_HOME（本机安装源，禁止现场 clone）

按顺序确定 mju 安装目录：

1. 环境变量 `MJU_HOME`（若设置）。
2. Windows 默认 `%USERPROFILE%\.agents\skills\mju`；macOS/Linux 默认 `~/.agents/skills/mju`。

校验下面几项存在：

```text
<MJU_HOME>/project.example.yaml
<MJU_HOME>/templates/project/directories.txt
<MJU_HOME>/templates/project/.gitignore
<MJU_HOME>/templates/project/README.md
<MJU_HOME>/skills/ops/SKILL.md
<MJU_HOME>/tools
<MJU_HOME>/schemas
```

- 缺失：**停止 init**，提示用户先按《快速上手》运行 `install.ps1`（或 `python publish.py`）把包装到本地；**不要**在用户项目里 `git clone`，也不要从聊天记录/记忆里拼配置。
- 用户显式给了另一个完整源码目录（含 `publish.py` 与上述文件）时，可把它作为 `MJU_HOME`，但要在结果里写明实际来源路径。

## 2. 确认目标目录与最小参数

- **目标目录**：默认当前工作目录；用户指定路径则用指定路径。不存在可创建，但要把绝对路径回读给用户确认。
- **空目录检查**：列出除 `.git/.gitignore/README.md/LICENSE` 外的条目；若已有 `project.yaml`、`source/`、`storyboard/` 等任何业务产物，停止覆盖式 init，转第 7 节。
- 只收集两个最小参数，其余配置保持模板注释与 `null`：
  - `project_id`：稳定唯一标识。默认取目录名转 slug（小写、非 `[a-z0-9]+` 转 `-`、去首尾 `-`），如 `my-comic-01`；用户有明确 ID 用用户的。
  - 项目显示名（仅写入 README 标题，可缺省用 `project_id`）。
- **不要**在 init 阶段追问或填写：默认图片/视频模型（留空，运行时按 CapabilityProfile 与 `model_preferences` 解析）、LibTV `space_id`、授权、账号、token。

## 3. 复制配置与骨架（PowerShell）

在**目标项目目录**执行。先设置变量：

```powershell
$MJU_HOME = if ($env:MJU_HOME) { $env:MJU_HOME } else { Join-Path $env:USERPROFILE ".agents\skills\mju" }
$id = "my-comic-01"   # 替换为第 2 节确定的 project_id
```

### 3.1 project.yaml（仅当不存在）

```powershell
if (Test-Path .\project.yaml) {
  Write-Host "project.yaml 已存在，跳过，不覆盖"
} else {
  $txt = Get-Content (Join-Path $MJU_HOME "project.example.yaml") -Raw -Encoding UTF8
  $txt = $txt.Replace('project_id: "replace-me"', ('project_id: "{0}"' -f $id))
  Set-Content .\project.yaml -Value $txt -Encoding UTF8 -NoNewline
}
```

> 模板里 `profile_version: "1"`、`schema_version` 与各 `paths` 已给可用默认值；`runtime.model_preferences`、`canvas_policy.libtv_space` 等保持出厂空值，不要替用户编。

### 3.2 目录骨架（按 directories.txt，幂等）

```powershell
Get-Content (Join-Path $MJU_HOME "templates/project/directories.txt") | ForEach-Object {
  $d = $_.Trim()
  if ($d) {
    New-Item -ItemType Directory -Force -Path $d | Out-Null
    $keep = Join-Path $d ".gitkeep"
    if (-not (Test-Path $keep)) { New-Item -ItemType File -Path $keep | Out-Null }
  }
}
```

默认创建：`source canon state registry storyboard plans prompts media runs`，与 `project.yaml.paths` 对齐。用户改了 `paths` 时，以 `project.yaml` 为准增删目录，并提示同步 `profile_version`。

### 3.3 .gitignore 与项目 README（不覆盖已有）

```powershell
if (-not (Test-Path .\.gitignore)) {
  Copy-Item (Join-Path $MJU_HOME "templates/project/.gitignore") .\.gitignore
}
if (-not (Test-Path .\README.md)) {
  $r = Get-Content (Join-Path $MJU_HOME "templates/project/README.md") -Raw -Encoding UTF8
  $r = $r.Replace("__PROJECT_ID__", $id)
  Set-Content .\README.md -Value $r -Encoding UTF8 -NoNewline
}
```

若目录已有 `README.md`，保留原文件；可把模板 README 另存为 `README.mju-template.md` 供参考，不强行合并。

## 4. 可选：git 初始化

仅当用户要求、且当前不是 git 仓库时执行 `git init`；否则只提示命令，不自动初始化、不自动提交：

```powershell
# 可选
git init
git add .
git commit -m "chore: init mju comic project"
```

## 5. 验收（agent 必须逐项确认）

1. `project.yaml` 存在，`project_id` 已不是 `replace-me`，`paths` 九个目录与实际目录一致。
2. 九个目录已建（空目录含 `.gitkeep`）；`.gitignore`、`README.md` 到位或被明确保留的旧文件替代。
3. 没有写入任何编造的模型 id、spaceId、token、真实节点/资产 ID。
4. 可选地验证安装包本身完整（在 `MJU_HOME` 跑，不在项目里跑）：

   ```powershell
   python (Join-Path $MJU_HOME "tests/run_tests.py")
   ```

   预期 `OK`。若失败，说明安装损坏，提示重跑 `install.ps1`，不要在项目里临时改 mju 源码。
5. 输出一份简短交接：目标绝对路径、`project_id`、创建/跳过的文件清单、哪些值仍待用户后续提供（画风、模型偏好、LibTV 空间与授权）。

## 6. 交接第一个任务

初始化只搭骨架，**不自动开始创作**。建议用户的第一条指令范围要窄，例如：

> 读 `<MJU_HOME>/skills/ops/SKILL.md`，用当前目录的 `project.yaml`，只完成原文入库与 EV/PU 结构，不进入分镜、不生成图片。

后续阶段入口、授权三层与动作索引都在 `skills/ops/`；提示词落盘见 `skills/prompt/references/package-workflow.md`。

## 7. 非空 / 已有项目怎么办

- 已有 `project.yaml`：不覆盖。读取并核对 `schema_version`、`paths`、`project_id`；缺的目录按 `paths` 幂等补齐（只新建、不移动旧文件）；配置缺段时，对照 `MJU_HOME/project.example.yaml` 给出**差异清单与建议片段**，由用户确认后手动合并，不整文件替换。
- 目录里有旧版结构（如 `p4/prompt`、`prompts/video` 混用）：不搬迁、不重命名；在交接里指出与当前 `paths`/提示词包布局的差异，迁移另走单独任务。
- 安装版本与项目 `schema_version` 跨度大时，只提示风险与变更位置，不自动迁移数据。

## 8. macOS / Linux 等价命令（bash 速查）

```bash
MJU_HOME="${MJU_HOME:-$HOME/.agents/skills/mju}"
ID="my-comic-01"
[ -f project.yaml ] || { sed "s/project_id: \"replace-me\"/project_id: \"$ID\"/" \
  "$MJU_HOME/project.example.yaml" > project.yaml; }
while read -r d; do [ -n "$d" ] && mkdir -p "$d" && touch "$d/.gitkeep"; done \
  < "$MJU_HOME/templates/project/directories.txt"
[ -f .gitignore ] || cp "$MJU_HOME/templates/project/.gitignore" .gitignore
[ -f README.md ] || sed "s/__PROJECT_ID__/$ID/g" "$MJU_HOME/templates/project/README.md" > README.md
```

## 9. 边界

- init 只做本地文件复制与目录创建，不调用 LibTV、不产生外部写入或计费。
- 不复制 `tests/`、`tools/`、`schemas/` 进项目：工具与契约统一从 `MJU_HOME` 调用，避免每个项目一份漂移副本。
- 不把用户的真实项目路径、账号、剧名写回 mju 安装目录或模板。
