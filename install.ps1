#requires -Version 5.1
<#
  通用漫剧技能（mju）一键安装到当前用户技能目录。

  默认安装到：%USERPROFILE%\.agents\skills\mju
  做法：有本地源码就用本地；否则浅克隆到临时缓存，再调用 publish.py 整包同步。
  publish 只逐文件覆盖、不删除目标独有文件（例如容器入口卡）。

  示例：
    .\install.ps1                         # 用脚本旁源码安装到默认目录
    .\install.ps1 -Test                   # 安装后在目标目录跑回归
    .\install.ps1 -Target D:\skills\mju   # 自定义目标
    .\install.ps1 -Source Y:\mju-src      # 指定本地源码
#>
[CmdletBinding()]
param(
    [string]$Target = $(Join-Path $env:USERPROFILE ".agents" "skills" "mju"),
    [string]$Repo   = "https://github.com/cdisesx/mju.git",
    [string]$Ref    = "main",
    [string]$Source = "",
    [switch]$Test
)

$ErrorActionPreference = "Stop"
function Info($msg) { Write-Host "[mju-install] $msg" -ForegroundColor Cyan }
function Die($msg)  { Write-Host "[mju-install] $msg" -ForegroundColor Red; exit 1 }

# 1) 确定源码：显式 -Source > 脚本所在目录（含 publish.py）> 临时克隆
if (-not $Source) {
    $here = $PSScriptRoot
    if ($here -and (Test-Path (Join-Path $here "publish.py"))) {
        $Source = $here
    }
}

if ($Source) {
    if (-not (Test-Path (Join-Path $Source "publish.py"))) {
        Die "Source 无效，缺少 publish.py：$Source"
    }
    Info "使用本地源码：$Source"
}
else {
    $git = Get-Command git -ErrorAction SilentlyContinue
    if (-not $git) { Die "未找到 git。请先安装 Git，或克隆仓库后用 -Source <目录> 运行。" }

    $cache = Join-Path $env:TEMP "mju-src-$Ref"
    if (Test-Path (Join-Path $cache ".git")) {
        Info "更新缓存仓库：$cache"
        git -C $cache fetch --depth 1 origin $Ref
        if ($LASTEXITCODE -ne 0) { Die "git fetch 失败" }
        git -C $cache reset --hard "origin/$Ref" | Out-Null
    }
    else {
        Info "浅克隆 $Repo#$Ref -> $cache"
        git clone --depth 1 --branch $Ref $Repo $cache
        if ($LASTEXITCODE -ne 0) { Die "git clone 失败（私有仓库请确认已登录，或改用 -Source 本地源码）" }
    }
    $Source = $cache
}

# 2) 目标目录必须存在（publish.py 的约束），创建后整包发布
New-Item -ItemType Directory -Force -Path $Target | Out-Null
$TargetFull = (Resolve-Path $Target).Path
$SourceFull = (Resolve-Path $Source).Path
if ($TargetFull.TrimEnd('\') -eq $SourceFull.TrimEnd('\')) {
    Die "源码与目标是同一目录（$TargetFull）。请从克隆/解压的源目录运行，或用 -Target 指定独立安装目录。"
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { Die "未找到 python（需要 Python 3.11+）。" }

Info "安装到：$TargetFull"
$pubArgs = @((Join-Path $SourceFull "publish.py"), "--target", $TargetFull)
if ($Test) { $pubArgs += "--test" }
& python @pubArgs
if ($LASTEXITCODE -ne 0) { Die "publish 失败（exit $LASTEXITCODE）" }

# 3) 校验关键公用资源随包到位（init 时直接本地复制，不再联网拉取）
$mustHave = @("project.example.yaml", "templates/project/directories.txt", "templates/project/.gitignore", "templates/project/README.md", "skills/ops/SKILL.md", "tools")
foreach ($rel in $mustHave) {
    if (-not (Test-Path (Join-Path $TargetFull $rel))) { Die "安装后缺少 $rel，请检查 publish 输出。" }
}

Info "安装完成。MJU_HOME=$TargetFull"
Write-Host ""
Write-Host "下一步：新建并进入一个空项目目录，让 agent 执行初始化，例如：" -ForegroundColor Green
Write-Host "  读 `"$TargetFull\skills\ops\SKILL.md`"，执行 init 初始化当前项目（模板用本地 MJU_HOME，不要联网拉取）。" -ForegroundColor Green
