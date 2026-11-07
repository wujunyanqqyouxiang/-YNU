param(
    [Parameter(Mandatory = $true)]
    [string]$PackageDirectory,
    [string]$PartDirectory = $PSScriptRoot
)

$ErrorActionPreference = 'Stop'
$patchArchiveName = 'AgentGuard-20261105-rev45-cache.patch.zip'
$patchExpectedSha256 = '1acb228dbb928cc88078960c5a24ec99ac65aa5aaf9f4b666015bb37dc8f193a'
$patchExpectedSizes = @(20000, 20000, 20000, 20000, 20000, 20000, 20000, 20000, 1938)
$expectedEntries = @(
    'README-先读.md',
    'SHA256SUMS.txt',
    '项目/unipolicy/var/index-synthetic/index.pkl',
    '项目/unipolicy/var/index-synthetic/version_graph.json'
)

$PackageDirectory = [IO.Path]::GetFullPath($PackageDirectory)
$PartDirectory = [IO.Path]::GetFullPath($PartDirectory)
if (-not (Test-Path -LiteralPath $PackageDirectory -PathType Container)) {
    throw 'PackageDirectory does not exist.'
}
foreach ($required in @('README-先读.md', 'SHA256SUMS.txt', '项目/agentguard/pytest.ini')) {
    if (-not (Test-Path -LiteralPath (Join-Path $PackageDirectory $required) -PathType Leaf)) {
        throw "The package root is incomplete: $required"
    }
}

$tempName = 'agentguard-rev45-cache-' + [Guid]::NewGuid().ToString('N') + '.zip'
$tempZip = Join-Path ([IO.Path]::GetTempPath()) $tempName
$output = $null
try {
    $output = [IO.File]::Open(
        $tempZip, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    $buffer = New-Object byte[] 1048576
    for ($i = 0; $i -lt $patchExpectedSizes.Count; $i++) {
        $partName = '{0}.part{1:D3}' -f $patchArchiveName, ($i + 1)
        $partPath = Join-Path $PartDirectory $partName
        if (-not (Test-Path -LiteralPath $partPath -PathType Leaf)) {
            throw "Missing cache patch part: $partName"
        }
        $actualSize = (Get-Item -LiteralPath $partPath).Length
        if ($actualSize -ne $patchExpectedSizes[$i]) {
            throw "Wrong cache patch part size for $partName."
        }
        $input = [IO.File]::OpenRead($partPath)
        try {
            $input.CopyTo($output)
        }
        finally {
            $input.Dispose()
        }
    }
    $output.Dispose()
    $output = $null

    $actualSha256 = (Get-FileHash -LiteralPath $tempZip -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualSha256 -ne $patchExpectedSha256) {
        throw 'Cache patch SHA-256 does not match the recorded release metadata.'
    }

    Add-Type -AssemblyName System.IO.Compression
    $zip = [IO.Compression.ZipFile]::OpenRead($tempZip)
    try {
        $entries = @($zip.Entries)
        $names = @($entries | ForEach-Object { $_.FullName })
        if ($names.Count -ne $expectedEntries.Count -or
            (@($names | Sort-Object -Unique).Count -ne $expectedEntries.Count)) {
            throw 'Cache patch contains missing or duplicate entries.'
        }
        foreach ($name in $names) {
            if ($name -notin $expectedEntries) {
                throw 'Cache patch contains an unexpected entry.'
            }
            $normalized = $name.Replace('\', '/')
            $segments = $normalized.Split('/')
            if ([IO.Path]::IsPathRooted($normalized) -or
                $normalized.Contains(':') -or
                ($segments | Where-Object { $_ -in @('', '.', '..') })) {
                throw 'Cache patch contains an unsafe path.'
            }

            $destination = [IO.Path]::GetFullPath(
                (Join-Path $PackageDirectory ($normalized.Replace('/', [IO.Path]::DirectorySeparatorChar))))
            $rootPrefix = $PackageDirectory.TrimEnd([IO.Path]::DirectorySeparatorChar) +
                [IO.Path]::DirectorySeparatorChar
            if (-not $destination.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'Cache patch entry escaped the package directory.'
            }
            $parent = Split-Path -Parent $destination
            [IO.Directory]::CreateDirectory($parent) | Out-Null
            $entry = $zip.GetEntry($name)
            $source = $entry.Open()
            $target = [IO.File]::Open(
                $destination, [IO.FileMode]::Create, [IO.FileAccess]::Write, [IO.FileShare]::None)
            try {
                $source.CopyTo($target)
            }
            finally {
                $target.Dispose()
                $source.Dispose()
            }
        }
    }
    finally {
        $zip.Dispose()
    }

    $manifestPath = Join-Path $PackageDirectory 'SHA256SUMS.txt'
    $manifestRows = [IO.File]::ReadAllLines($manifestPath, [Text.Encoding]::UTF8)
    $expected = @{}
    foreach ($line in ($manifestRows | Select-Object -Skip 1)) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        $match = [regex]::Match($line, '^(?<sha>[0-9a-fA-F]{64})  (?<path>.+)$')
        if (-not $match.Success) { throw 'The package checksum manifest has an invalid row.' }
        $relative = $match.Groups['path'].Value.Replace('\', '/')
        $segments = $relative.Split('/')
        if ([IO.Path]::IsPathRooted($relative) -or $relative.Contains(':') -or
            ($segments | Where-Object { $_ -in @('', '.', '..') })) {
            throw 'The package checksum manifest contains an unsafe path.'
        }
        if ($expected.ContainsKey($relative)) { throw 'The package checksum manifest has duplicate paths.' }
        $expected[$relative] = $match.Groups['sha'].Value.ToLowerInvariant()

        $path = [IO.Path]::GetFullPath(
            (Join-Path $PackageDirectory ($relative.Replace('/', [IO.Path]::DirectorySeparatorChar))))
        $rootPrefix = $PackageDirectory.TrimEnd([IO.Path]::DirectorySeparatorChar) +
            [IO.Path]::DirectorySeparatorChar
        if (-not $path.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase) -or
            -not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "A manifest payload is missing: $relative"
        }
        $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($hash -ne $expected[$relative]) {
            throw "A manifest payload hash does not match: $relative"
        }
    }

    $actualFiles = @(Get-ChildItem -LiteralPath $PackageDirectory -File -Recurse -Force |
        ForEach-Object {
            $_.FullName.Substring($PackageDirectory.Length).TrimStart([IO.Path]::DirectorySeparatorChar).Replace('\', '/')
        } | Where-Object { $_ -ne 'SHA256SUMS.txt' })
    $extra = @($actualFiles | Where-Object { -not $expected.ContainsKey($_) })
    $missing = @($expected.Keys | Where-Object { $_ -notin $actualFiles })
    if ($extra.Count -or $missing.Count) {
        throw 'The package payload set does not match its checksum manifest.'
    }

    Write-Output ("Synthetic UniPolicy cache patch verified; {0} payload hashes match." -f $expected.Count)
}
finally {
    if ($output) { $output.Dispose() }
    if (Test-Path -LiteralPath $tempZip -PathType Leaf) {
        Remove-Item -LiteralPath $tempZip -Force
    }
}
