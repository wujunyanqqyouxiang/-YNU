# UniPolicy Agent · 一键启动（Windows PowerShell）
#
#   .\start.ps1 build                          构建索引
#   .\start.ps1 ask "问题"                      单条问答
#   .\start.ps1 chain "本科学生学籍管理规定"      版本沿革
#   .\start.ps1 stats                          语料与索引统计
#   .\start.ps1 -Internal build                切到内部真实语料（需自备 config/internal.yaml）
#
# 依赖：Python 3.11+，以及 numpy 与 PyYAML（pip install numpy pyyaml）

param(
    [Parameter(Position = 0)] [string] $cmd = "ask",
    [Parameter(Position = 1, ValueFromRemainingArguments = $true)] [string[]] $rest,
    [switch] $Internal
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"

# ---- Python 解释器探测：优先环境变量，其次 py launcher，最后 PATH ----
function Resolve-Python {
    if ($env:UNIPOLICY_PYTHON -and (Test-Path $env:UNIPOLICY_PYTHON)) { return $env:UNIPOLICY_PYTHON }
    foreach ($c in @("python", "python3")) {
        $p = Get-Command $c -ErrorAction SilentlyContinue
        if ($p) { return $p.Source }
    }
    return "python"
}
$py = Resolve-Python

# ---- 默认交付配置（虚构演示语料）；-Internal 切内部配置 ----
# 注意：PowerShell 变量名不区分大小写，局部变量不能叫 $internal，
# 否则会与 [switch]$Internal 冲突（赋值字符串时触发 SwitchParameter 类型转换错误）。
$cfgArgs = @()
if ($Internal) {
    $internalCfg = Join-Path $PSScriptRoot "config/internal.yaml"
    if (-not (Test-Path $internalCfg)) {
        Write-Host "找不到 $internalCfg —— 内部配置不随交付包提供，请自行创建。" -ForegroundColor Yellow
        exit 1
    }
    $cfgArgs = @("--config", $internalCfg)
}

switch ($cmd) {
    "build" { & $py -m unipolicy.cli @cfgArgs build }
    "ask"   { & $py -m unipolicy.cli @cfgArgs ask ($rest -join " ") }
    "chain" { & $py -m unipolicy.cli @cfgArgs chain --title ($rest -join " ") }
    "stats" { & $py -m unipolicy.cli @cfgArgs stats }
    default {
        Write-Host "未知命令：$cmd" -ForegroundColor Yellow
        Write-Host "可用：build / ask / chain / stats（加 -Internal 切内部语料）"
    }
}
