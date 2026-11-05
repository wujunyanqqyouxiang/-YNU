param(
    [string]$PartDirectory = $PSScriptRoot,
    [string]$OutputPath = (Join-Path $PSScriptRoot 'AI智能体测试挑战赛-云小助与AgentGuard-20261105-rev44-reassembled.zip'),
    [switch]$VerifyOnly
)

$ErrorActionPreference = 'Stop'
$archiveName = 'AI智能体测试挑战赛-云小助与AgentGuard-20261105-rev44.zip'
$expectedSha256 = '4cc950510b3e815d72ae1cd630757c5ae3f16067c786367ca87dae9d0dea81e2'
$expectedSizes = @(8388608, 8388608, 8388608, 8388608, 8388608, 8388608, 6310864)
$partPaths = @()

for ($i = 1; $i -le $expectedSizes.Count; $i++) {
    $partName = '{0}.part{1:D3}' -f $archiveName, $i
    $partPath = Join-Path $PartDirectory $partName
    if (-not (Test-Path -LiteralPath $partPath -PathType Leaf)) {
        throw "缺少分卷：$partName"
    }
    $actualSize = (Get-Item -LiteralPath $partPath).Length
    if ($actualSize -ne $expectedSizes[$i - 1]) {
        throw "分卷大小不符：$partName；预期 $($expectedSizes[$i - 1]) 字节，实际 $actualSize 字节"
    }
    $partPaths += $partPath
}

if ($VerifyOnly) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $buffer = New-Object byte[] 1048576
    try {
        foreach ($partPath in $partPaths) {
            $inputStream = [IO.File]::OpenRead($partPath)
            try {
                while (($read = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                    [void]$sha.TransformBlock($buffer, 0, $read, $buffer, 0)
                }
            }
            finally {
                $inputStream.Dispose()
            }
        }
        $empty = New-Object byte[] 0
        [void]$sha.TransformFinalBlock($empty, 0, 0)
        $actualSha256 = [BitConverter]::ToString($sha.Hash).Replace('-', '').ToLowerInvariant()
    }
    finally {
        $sha.Dispose()
    }
    if ($actualSha256 -ne $expectedSha256) {
        throw "分卷 SHA-256 不符：$actualSha256"
    }
    Write-Output "分卷校验通过；总字节数：$([int64](($expectedSizes | Measure-Object -Sum).Sum))"
    Write-Output "SHA-256：$actualSha256"
    return
}

if (-not [IO.Path]::IsPathRooted($OutputPath)) {
    $OutputPath = Join-Path (Get-Location).Path $OutputPath
}
$OutputPath = [IO.Path]::GetFullPath($OutputPath)
if (Test-Path -LiteralPath $OutputPath) {
    throw "输出文件已存在，为避免覆盖请另选路径：$OutputPath"
}

$outputStream = [IO.File]::Open($OutputPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
try {
    foreach ($partPath in $partPaths) {
        $inputStream = [IO.File]::OpenRead($partPath)
        try {
            $inputStream.CopyTo($outputStream)
        }
        finally {
            $inputStream.Dispose()
        }
    }
}
finally {
    $outputStream.Dispose()
}

$actualSha256 = (Get-FileHash -LiteralPath $OutputPath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualSha256 -ne $expectedSha256) {
    throw "合并后 SHA-256 不符：$actualSha256"
}

Write-Output "合并成功：$OutputPath"
Write-Output "SHA-256：$actualSha256"
