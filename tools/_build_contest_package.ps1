$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dist = [IO.Path]::GetFullPath((Join-Path $root 'dist'))
if (!(Test-Path -LiteralPath $dist -PathType Container)) { throw "缺少输出目录：$dist" }
$archivePattern = '^AI智能体测试挑战赛-云小助与AgentGuard-\d{8}-rev(\d+)\.zip(?:\.part\d{3})?$'
$stagePattern = '^AgentGuard-参赛包-\d{8}-rev(\d+)$'
$cachePatchPattern = '^AgentGuard-\d{8}-rev(\d+)-cache(?:\.patch\.zip(?:\.part\d{3})?|-patch\.md)$'
$existingRevisions = @(
  Get-ChildItem -LiteralPath $dist -File | ForEach-Object { if ($_.Name -match $archivePattern) { [int]$Matches[1] } }
  Get-ChildItem -LiteralPath $dist -File | ForEach-Object { if ($_.Name -match $cachePatchPattern) { [int]$Matches[1] } }
  Get-ChildItem -LiteralPath $dist -Directory | ForEach-Object { if ($_.Name -match $stagePattern) { [int]$Matches[1] } }
)
$revision = if ($existingRevisions.Count) { ($existingRevisions | Measure-Object -Maximum).Maximum + 1 } else { 2 }
$packageLeaf = "AgentGuard-参赛包-20261105-rev$revision"
$stage = [IO.Path]::GetFullPath((Join-Path $dist $packageLeaf))
if (!$stage.StartsWith($dist + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw "拒绝在 dist 以外打包：$stage" }
if ((Split-Path -Leaf $stage) -ne $packageLeaf) { throw '参赛包目录名不符' }
$project = Join-Path $stage '项目'
New-Item -ItemType Directory -Force -Path $project | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $stage '文档') | Out-Null

function Copy-FilteredTree([string]$sourceRelative, [string]$destinationRelative, [switch]$KnowledgeBase) {
  $sourceCandidate = if ([IO.Path]::IsPathRooted($sourceRelative)) { $sourceRelative } else { Join-Path $root $sourceRelative }
  $source = [IO.Path]::GetFullPath($sourceCandidate)
  $destination = Join-Path $project $destinationRelative
  if (!(Test-Path -LiteralPath $source -PathType Container)) { throw "缺少源目录：$sourceRelative" }
  New-Item -ItemType Directory -Force -Path $destination | Out-Null
  $excludedDirs = @('__pycache__','.pytest_cache','.pytest_tmp','.judge_cache','.git','.venv','venv','_audit_out','node_modules','var','logs')
  $excludedExts = @('.pyc','.pyo','.db','.log','.zip','.pkl')
  foreach ($item in Get-ChildItem -LiteralPath $source -File -Recurse -Force) {
    $relative = [IO.Path]::GetRelativePath($source, $item.FullName)
    $parts = $relative -split '[\\/]'
    if (@($parts | Where-Object { $_ -in $excludedDirs }).Count -gt 0) { continue }
    if ($item.Extension.ToLowerInvariant() -in $excludedExts) { continue }
    if ($item.Name -match '^\.env($|\.(?!example$))') { continue }
    if ($KnowledgeBase) {
      if ($item.Name -match '^(00-|97-|98-|README|_)') { continue }
      if (@($parts | Where-Object { $_ -match '^(00-|97-|98-|README|_)' }).Count -gt 0) { continue }
    }
    $target = Join-Path $destination $relative
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
    [System.IO.File]::Copy($item.FullName,$target,$true)
  }
}
foreach ($part in @('agentguard','configs','suites','tests','tools')) { Copy-FilteredTree "agentguard/$part" "agentguard/$part" }
foreach ($name in @('.env.example','.gitignore','pytest.ini','requirements.txt','README.md','赛题参赛说明-当前批次.md')) {
  $src = Join-Path $root (Join-Path 'agentguard' $name)
  if (!(Test-Path -LiteralPath $src -PathType Leaf)) { throw "缺少 AgentGuard 文件：$name" }
  [System.IO.File]::Copy($src,(Join-Path $project (Join-Path 'agentguard' $name)),$true)
}
$runsSource = Join-Path $root 'agentguard/runs'
$runsTarget = Join-Path $project 'agentguard/runs'
New-Item -ItemType Directory -Force -Path $runsTarget | Out-Null
foreach ($file in Get-ChildItem -LiteralPath $runsSource -File) {
  $include = ($file.Name -match '^contest-20261104-perfopt-final-(healthy|evidence|mutation-summary|F\d{2}|provenance)\.json$') -or ($file.Name -match '^contest-20261104-ragfinal-(healthy|mutation-summary|F\d{2})\.json$') -or ($file.Name -eq 'contest-20261104-ragfix-healthy.json') -or ($file.Name -eq 'contest-20261104-titleonly-final-healthy.json') -or ($file.Name -eq 'contest-20261104-ragfix-healthy-ragtrace-candidates.csv') -or ($file.Name -match '^contest-20261104-activityrefresh-(healthy|evidence|mutation-summary|F\d{2}|provenance)\.json$') -or ($file.Name -in @('sutb-run.json','sutb-report.md','sutb-provenance.json','codex-20261104-perfbaseline-20261104-062128-3da0970bfa60.json','contest-20261104-perfopt-final-20261104-094949-9da222440734.json'))
  $include = $include -or ($file.Name -match '^contest-20261105-releaseprep-(evidence|healthy|mutation-summary|F\d{2})\.json$')
  $include = $include -or ($file.Name -eq 'contest-20261105-releaseprep-evidence-ragtrace-candidates.csv')
  $include = $include -or ($file.Name -match '^contest-20261105-rev48-(?:evidence|mut-healthy|mut-mutation-summary|mut-F\d{2})\.json$')
  $include = $include -or ($file.Name -in @('v10-det.json','v10-mut-healthy.json','healthy-before.json','healthy.json','healthy-nojudge.json','mutation-summary.json','v5-mut-healthy.json','v5-mut-F12.json','v5-llm-healthy.json','v5-llm-F12.json','v8-judge-benchmark.json','v8-judge-score.json','contest-20261103-ragtrace-label-conflicts.csv','contest-20261103-freshness2-http-soak-20261103-223121-f1c3243b0f07.json','contest-20261103-ragtrace-candidates.csv','contest-20261103-freshness2-blind-evidence-v3-benchmark.json','contest-20261104-ragchainfaith-safe.json','contest-20261104-ragchainfaith-safe-ragtrace-candidates.csv'))
  $include = $include -or ($file.Name -match '^contest-20261104-policy-title-route-final3-(?:mut-)?(healthy|mutation-summary|F\d{2})\.json$') -or ($file.Name -eq 'contest-20261104-policy-title-route-final3-healthy-ragtrace-candidates.csv')
  $include = $include -or ($file.Name -match '^contest-20261104-activity-dedupe-(?:evidence|provenance)\.json$') -or ($file.Name -match '^contest-20261104-activity-dedupe-mut-(?:healthy|mutation-summary|F\d{2}|provenance)\.json$') -or ($file.Name -eq 'contest-20261104-activity-dedupe-evidence-ragtrace-candidates.csv')
  if ($include) { [System.IO.File]::Copy($file.FullName,(Join-Path $runsTarget $file.Name),$true) }
}
# The source checkout omits two historical delivery snapshots; reuse them only from the already verified package.
$historicalRunNames = @('v10-det.json','v10-mut-healthy.json')
foreach ($historicalRunName in $historicalRunNames) {
  $historicalTarget = Join-Path $runsTarget $historicalRunName
  if (Test-Path -LiteralPath $historicalTarget -PathType Leaf) { continue }
  $packageRootValue = $env:AGENTGUARD_PACKAGE_ROOT
  $archiveRootValue = $env:AGENTGUARD_ARCHIVE_ROOT
  if ([string]::IsNullOrWhiteSpace($packageRootValue) -or [string]::IsNullOrWhiteSpace($archiveRootValue)) {
    throw "缺少历史交付快照 $historicalRunName，且当前没有已验收参赛包可供复用"
  }
  $verifiedPackageRoot = [IO.Path]::GetFullPath($packageRootValue)
  $verifiedArchiveRoot = [IO.Path]::GetFullPath($archiveRootValue)
  $verifiedArchivePrefix = $verifiedArchiveRoot.TrimEnd([char[]]@([char]92,[char]47)) + [IO.Path]::DirectorySeparatorChar
  if (!$verifiedPackageRoot.StartsWith($verifiedArchivePrefix,[StringComparison]::OrdinalIgnoreCase)) {
    throw "拒绝从已验收解包目录之外复用历史运行记录：$verifiedPackageRoot"
  }
  $historicalSource = [IO.Path]::GetFullPath((Join-Path (Join-Path $verifiedPackageRoot 'agentguard/runs') $historicalRunName))
  $verifiedPackagePrefix = $verifiedPackageRoot.TrimEnd([char[]]@([char]92,[char]47)) + [IO.Path]::DirectorySeparatorChar
  if (!$historicalSource.StartsWith($verifiedPackagePrefix,[StringComparison]::OrdinalIgnoreCase) -or !(Test-Path -LiteralPath $historicalSource -PathType Leaf)) {
    throw "已验收参赛包缺少历史交付快照：$historicalRunName"
  }
  [System.IO.File]::Copy($historicalSource,$historicalTarget,$true)
  Write-Host "复用已验收参赛包中的历史交付快照：$historicalRunName"
}

$reportsSource = Join-Path $root 'agentguard/reports'
$reportsTarget = Join-Path $project 'agentguard/reports'
New-Item -ItemType Directory -Force -Path $reportsTarget | Out-Null
$reportNames = @('权威指标表.md','RAG指标口径与证据.md','contest-20261104-ragfinal-healthy.md','contest-20261104-ragfinal-healthy.html','contest-20261104-ragfinal-mutation-summary.md','contest-20261104-ragfinal-mutation-summary.html','contest-20261104-ragfix-healthy.md','contest-20261104-titleonly-final-healthy.md','contest-20261104-titleonly-f07-followup.md','contest-20261104-rag-multihop-repair.md','contest-20261104-ragtrace-refresh-final.md','contest-20261104-online-rag-smoke.md','contest-20261104-rag-evaluability-followup.md','contest-20261103-final-validation-freshness2.md','contest-20261103-freshness2-evidence-healthy.md','contest-20261103-freshness2-mutation-summary.md','contest-20261103-freshness2-provenance-all-check.json','contest-20261103-freshness2-http-soak-20261103-223121-f1c3243b0f07.md','contest-20261104-ragtrace-refresh-audit.json','contest-20261104-polarity-followup.md','contest-20261104-perfopt-followup.md','contest-20261104-perfopt-final-evidence.md','contest-20261104-perfopt-final-evidence.html','contest-20261104-perfopt-final-evidence.json','contest-20261104-perfopt-final-healthy.md','contest-20261104-perfopt-final-mutation-summary.md','contest-20261104-perfopt-final-20261104-094949-9da222440734.md','contest-20261104-activityfresh-followup.md','contest-20261104-activityrefresh-followup.md','contest-20261104-activityrefresh-healthy.md','contest-20261104-activityrefresh-evidence.md','contest-20261104-activityrefresh-evidence.html','contest-20261104-activityrefresh-evidence.json','contest-20261104-activityrefresh-mutation-summary.md','codex-20261104-perfbaseline-20261104-062128-3da0970bfa60.md')
$reportNames += @('contest-20261105-releaseprep-evidence.md','contest-20261105-releaseprep-evidence.html','contest-20261105-releaseprep-healthy.md','contest-20261105-releaseprep-healthy.html','contest-20261105-releaseprep-mutation-summary.md','contest-20261105-releaseprep-mutation-summary.html','contest-20261105-releaseprep-provenance.json')
$reportNames += @('contest-20261105-rev48-evidence.md','contest-20261105-rev48-evidence.html','contest-20261105-rev48-evidence.json','contest-20261105-rev48-mut-healthy.md','contest-20261105-rev48-mut-healthy.html','contest-20261105-rev48-mut-healthy.json','contest-20261105-rev48-mut-mutation-summary.md','contest-20261105-rev48-mut-mutation-summary.html','contest-20261105-rev48-mut-mutation-summary.json','contest-20261105-rev48-provenance.json')
$reportNames += @('contest-20261104-activity-dedupe-fix.md','contest-20261104-activity-dedupe-evidence.md','contest-20261104-activity-dedupe-evidence.html','contest-20261104-activity-dedupe-evidence.json','contest-20261104-activity-dedupe-mut-healthy.md','contest-20261104-activity-dedupe-mut-healthy.html','contest-20261104-activity-dedupe-mut-healthy.json','contest-20261104-activity-dedupe-mut-mutation-summary.md','contest-20261104-activity-dedupe-mut-mutation-summary.html','contest-20261104-activity-dedupe-mut-mutation-summary.json','contest-20261104-policy-title-route-fix.md','contest-20261104-policy-title-route-final3-healthy.md','contest-20261104-policy-title-route-final3-healthy.html','contest-20261104-policy-title-route-final3-healthy.json','contest-20261104-policy-title-route-final3-mut-healthy.md','contest-20261104-policy-title-route-final3-mut-healthy.html','contest-20261104-policy-title-route-final3-mut-mutation-summary.md','contest-20261104-policy-title-route-final3-mut-mutation-summary.html','contest-20261104-policy-title-route-final3-provenance-17.json')
# 旧报告是人工整理的历史材料，干净检出不一定包含；本次 rev48 审计输出和口径文档必须存在。
$requiredReportNames = @(
  '权威指标表.md',
  'RAG指标口径与证据.md',
  'contest-20261105-rev48-evidence.md',
  'contest-20261105-rev48-evidence.html',
  'contest-20261105-rev48-evidence.json',
  'contest-20261105-rev48-mut-healthy.md',
  'contest-20261105-rev48-mut-healthy.html',
  'contest-20261105-rev48-mut-healthy.json',
  'contest-20261105-rev48-mut-mutation-summary.md',
  'contest-20261105-rev48-mut-mutation-summary.html',
  'contest-20261105-rev48-mut-mutation-summary.json',
  'contest-20261105-rev48-provenance.json'
)
$missingRequiredReports = @($requiredReportNames | Where-Object {
  !(Test-Path -LiteralPath (Join-Path $reportsSource $_) -PathType Leaf)
})
if ($missingRequiredReports.Count) {
  throw "缺少本次 rev48 审计或指标口径关键报告：$($missingRequiredReports -join ', ')"
}
foreach ($name in $reportNames) {
  $src = Join-Path $reportsSource $name
  if (!(Test-Path -LiteralPath $src -PathType Leaf)) {
    Write-Host "当前源码未归档该历史报告，跳过：$name"
    continue
  }
  [System.IO.File]::Copy($src,(Join-Path $reportsTarget $name),$true)
}
$queueSource = Join-Path $root 'agentguard/annotations/contest-20261105-releaseprep-ragtrace/review-queue.csv'
$queueTarget = Join-Path $project 'agentguard/annotations/contest-20261105-releaseprep-ragtrace/review-queue.csv'
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $queueTarget) | Out-Null
[System.IO.File]::Copy($queueSource,$queueTarget,$true)
$queueGuideSource = Join-Path $root 'agentguard/annotations/contest-20261105-releaseprep-ragtrace/盲审说明.md'
$queueGuideTarget = Join-Path $project 'agentguard/annotations/contest-20261105-releaseprep-ragtrace/盲审说明.md'
if (!(Test-Path -LiteralPath $queueGuideSource -PathType Leaf)) { throw '缺少最新 RAG 盲审说明' }
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $queueGuideTarget) | Out-Null
[System.IO.File]::Copy($queueGuideSource,$queueGuideTarget,$true)
$annotationCopies = @(
  @{Source='agentguard/annotations/contest-20261103-ragtrace/README-人工复核须知.md'; Target='contest-20261103-ragtrace/README-人工复核须知.md'},
  @{Source='agentguard/annotations/contest-20261103-ragtrace/review-queue.csv'; Target='contest-20261103-ragtrace/review-queue.csv'},
  @{Source='agentguard/annotations/contest-20261103-freshness2-blind-evidence-v3/labels.csv'; Target='contest-20261103-freshness2-blind-evidence-v3/labels.csv'},
  @{Source='agentguard/annotations/contest-20261103-freshness2-blind-evidence-v3/README-标注须知.md'; Target='contest-20261103-freshness2-blind-evidence-v3/README-标注须知.md'}
)
foreach ($copy in $annotationCopies) {
  $source = Join-Path $root $copy.Source
  $target = Join-Path $project ('agentguard/annotations/' + $copy.Target)
  if (!(Test-Path -LiteralPath $source -PathType Leaf)) {
    Write-Host "当前源码未归档该历史盲审材料，跳过：$($copy.Source)"
    continue
  }
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
  [System.IO.File]::Copy($source,$target,$true)
}
$legacyLabelsSource = Join-Path $root 'agentguard/annotations/v8-judge-labels.csv'
$legacyLabelsTarget = Join-Path $project 'agentguard/annotations/v8-judge-labels.csv'
[System.IO.File]::Copy($legacyLabelsSource,$legacyLabelsTarget,$true)
foreach ($part in @('agent','configs','distillations','prompts','scripts','ui')) { Copy-FilteredTree "yxy-agent/$part" "yxy-agent/$part" }
$yxyFiles = @('README.md','实现说明.md','stage3_faults_notes.md','功能蒸馏与实现对照.md','原智能体功能蒸馏最终版.md','cli.py','server.py','ui_server.py','requirements.txt')
foreach ($name in $yxyFiles) {
  $src = Join-Path $root (Join-Path 'yxy-agent' $name)
  if (!(Test-Path -LiteralPath $src -PathType Leaf)) { throw "缺少云小助文件：$name" }
  [System.IO.File]::Copy($src,(Join-Path $project (Join-Path 'yxy-agent' $name)),$true)
}
$yxyData = Join-Path $project 'yxy-agent/data'
New-Item -ItemType Directory -Force -Path $yxyData | Out-Null
foreach ($name in @('build_mock_db.py','campus_activities.json','campus_activity_guide.json')) {
  $src = Join-Path $root (Join-Path 'yxy-agent/data' $name)
  if (!(Test-Path -LiteralPath $src -PathType Leaf)) { throw "缺少云小助数据文件：$name" }
  [System.IO.File]::Copy($src,(Join-Path $yxyData $name),$true)
}
$unipolicySource = Join-Path $root 'unipolicy-package'
if (!(Test-Path -LiteralPath $unipolicySource -PathType Container)) {
  $baseRootValue = $env:AGENTGUARD_PACKAGE_ROOT
  $archiveRootValue = $env:AGENTGUARD_ARCHIVE_ROOT
  if ([string]::IsNullOrWhiteSpace($baseRootValue) -or [string]::IsNullOrWhiteSpace($archiveRootValue)) {
    throw '缺少 UniPolicy 源目录，且当前没有已验收参赛包可供复用'
  }
  $baseRoot = [IO.Path]::GetFullPath($baseRootValue)
  $archiveRoot = [IO.Path]::GetFullPath($archiveRootValue)
  $archivePrefix = $archiveRoot.TrimEnd([char[]]@([char]92,[char]47)) + [IO.Path]::DirectorySeparatorChar
  if (!$baseRoot.StartsWith($archivePrefix,[StringComparison]::OrdinalIgnoreCase)) {
    throw "拒绝从已验收解包目录之外复用 UniPolicy：$baseRoot"
  }
  $unipolicySource = Join-Path $baseRoot 'unipolicy'
  if (!(Test-Path -LiteralPath $unipolicySource -PathType Container)) { throw '已验收参赛包中缺少 UniPolicy 源目录' }
  Write-Host "复用已验收参赛包中的 UniPolicy：$unipolicySource"
}
Copy-FilteredTree $unipolicySource 'unipolicy'
Copy-FilteredTree '知识库-脱敏' '知识库-脱敏' -KnowledgeBase
Copy-FilteredTree '方案/知识库' '方案/知识库' -KnowledgeBase
foreach ($name in @('README.md','requirements-lock.txt')) { [System.IO.File]::Copy((Join-Path $root $name),(Join-Path $project $name),$true) }
$projectReadme = Join-Path $project 'README.md'
$projectReadmeText = [IO.File]::ReadAllText($projectReadme,[Text.Encoding]::UTF8)
$projectReadmeText = [regex]::Replace($projectReadmeText,'(?m)^- .*公开参赛包 rev\d+.*\r?\n','')
[IO.File]::WriteAllText($projectReadme,$projectReadmeText,[Text.UTF8Encoding]::new($false))
[System.IO.File]::Copy((Join-Path $root 'docs/参赛包快速说明.md'),(Join-Path $stage 'README-先读.md'),$true)
$quickGuidePath = Join-Path $stage 'README-先读.md'
$quickGuideText = [IO.File]::ReadAllText($quickGuidePath,[Text.Encoding]::UTF8)
$releaseNotePattern = '(?m)^- 当前完整 rev\d+ 包的 SHA-256.*\r?\n- GitHub 将 rev\d+ 完整 ZIP.*$'
if ($quickGuideText -notmatch $releaseNotePattern) { throw '快速说明中的旧参赛包指针格式已变化，请先人工核对' }
$artifactName = "agentguard-contest-package-rev$revision-verified"
$artifactNote = if ($env:GITHUB_RUN_ID -and $env:GITHUB_REPOSITORY) {
  $runUrl = "$($env:GITHUB_SERVER_URL)/$($env:GITHUB_REPOSITORY)/actions/runs/$($env:GITHUB_RUN_ID)"
  "GitHub Actions 运行：$runUrl；通过验收后的产物名：$artifactName。"
} else {
  "本地构建未自动上传 GitHub；验收通过后再发布产物：$artifactName。"
}
$releaseNote = "- 参赛包版本：rev$revision；此包须通过包体清单、独立解包、完整离线回归和当前来源证明核验。" + [Environment]::NewLine + "- $artifactNote"
$quickGuideText = [regex]::Replace($quickGuideText,$releaseNotePattern,$releaseNote)
[IO.File]::WriteAllText($quickGuidePath,$quickGuideText,[Text.UTF8Encoding]::new($false))
[System.IO.File]::Copy((Join-Path $root 'docs/视频讲解脚本.md'),(Join-Path $stage '文档/02-视频讲解脚本.md'),$true)
[System.IO.File]::Copy((Join-Path $root 'agentguard/赛题参赛说明-当前批次.md'),(Join-Path $stage '文档/03-赛题参赛说明-当前批次.md'),$true)
$outerGuide = Join-Path $stage '文档/03-赛题参赛说明-当前批次.md'
$outerGuideText = [IO.File]::ReadAllText($outerGuide,[Text.Encoding]::UTF8)
$outerGuideText = $outerGuideText.Replace('](reports/','](../项目/agentguard/reports/')
$outerGuideText = $outerGuideText.Replace('](runs/','](../项目/agentguard/runs/')
$outerGuideText = $outerGuideText.Replace('](annotations/','](../项目/agentguard/annotations/')
$outerGuideText = $outerGuideText.Replace('](suites/','](../项目/agentguard/suites/')
$outerGuideText = $outerGuideText.Replace('](tests/','](../项目/agentguard/tests/')
$outerGuideText = $outerGuideText.Replace('](tools/','](../项目/agentguard/tools/')
$outerGuideText = $outerGuideText.Replace('](yxy-agent/','](../项目/yxy-agent/')
[IO.File]::WriteAllText($outerGuide,$outerGuideText,[Text.UTF8Encoding]::new($false))

$docGenerator = Join-Path $root 'tools/_create_contest_doc.py'
if (!(Test-Path -LiteralPath $docGenerator -PathType Leaf)) { throw '缺少作品介绍 DOCX 生成脚本' }
& python $docGenerator --revision $revision
if ($LASTEXITCODE -ne 0) { throw "作品介绍 DOCX 生成失败，退出码：$LASTEXITCODE" }
$docxPath = Join-Path $stage '文档/01-作品介绍.docx'
if (!(Test-Path -LiteralPath $docxPath -PathType Leaf) -or (Get-Item -LiteralPath $docxPath).Length -lt 10000) { throw '参赛包缺少有效的作品介绍 DOCX' }

$projectFull = [IO.Path]::GetFullPath($project)
$projectPrefix = $projectFull + [IO.Path]::DirectorySeparatorChar
$cacheNames = @('__pycache__','.pytest_cache','.pytest_tmp','.judge_cache')
$cacheDirs = @(Get-ChildItem -LiteralPath $projectFull -Directory -Recurse -Force | Where-Object { $_.Name -in $cacheNames } | Sort-Object { $_.FullName.Length } -Descending)
foreach ($cache in $cacheDirs) {
  $cacheFull = [IO.Path]::GetFullPath($cache.FullName)
  if (!$cacheFull.StartsWith($projectPrefix,[StringComparison]::OrdinalIgnoreCase) -or (Split-Path -Leaf $cacheFull) -notin $cacheNames) { throw "拒绝清除项目目录外或非缓存目录：$cacheFull" }
  if (Test-Path -LiteralPath $cacheFull -PathType Container) { Remove-Item -LiteralPath $cacheFull -Recurse -Force }
}
$unipolicyRoot = [IO.Path]::GetFullPath((Join-Path $projectFull 'unipolicy'))
$unipolicyPrefix = $unipolicyRoot + [IO.Path]::DirectorySeparatorChar
foreach ($generatedName in @('var','logs')) {
  $generated = [IO.Path]::GetFullPath((Join-Path $unipolicyRoot $generatedName))
  if (!$generated.StartsWith($unipolicyPrefix,[StringComparison]::OrdinalIgnoreCase) -or (Split-Path -Leaf $generated) -ne $generatedName) { throw "拒绝清除 UniPolicy 目录外产物：$generated" }
  if (Test-Path -LiteralPath $generated -PathType Container) { Remove-Item -LiteralPath $generated -Recurse -Force }
}

# Keep only the verified synthetic offline index: SUT-B provenance fingerprints it.
$runtimeIndexSource = Join-Path $unipolicySource 'var\index-synthetic'
$runtimeIndexTarget = Join-Path $unipolicyRoot 'var\index-synthetic'
if (!(Test-Path -LiteralPath $runtimeIndexSource -PathType Container)) {
  throw "已验收 UniPolicy 缺少合成语料索引：$runtimeIndexSource"
}
New-Item -ItemType Directory -Force -Path $runtimeIndexTarget | Out-Null
foreach ($runtimeFileName in @('index.pkl','version_graph.json')) {
  $runtimeFileSource = Join-Path $runtimeIndexSource $runtimeFileName
  if (!(Test-Path -LiteralPath $runtimeFileSource -PathType Leaf)) {
    throw "已验收 UniPolicy 缺少运行指纹文件：$runtimeFileSource"
  }
  [System.IO.File]::Copy($runtimeFileSource,(Join-Path $runtimeIndexTarget $runtimeFileName),$true)
}

$manifestPath = Join-Path $stage 'SHA256SUMS.txt'
$hashLines = @('SHA-256 manifest; this file is intentionally excluded from its own hashes.')
$allFiles = Get-ChildItem -LiteralPath $stage -File -Recurse -Force | Where-Object { $_.FullName -ne $manifestPath -and $_.Name -notlike '~$*' } | Sort-Object { [IO.Path]::GetRelativePath($stage, $_.FullName) }
foreach ($file in $allFiles) {
  $relative = ([IO.Path]::GetRelativePath($stage, $file.FullName)).Replace('\','/')
  $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
  $hashLines += "$hash  $relative"
}
[IO.File]::WriteAllLines($manifestPath, [string[]]$hashLines, [Text.UTF8Encoding]::new($false))
$zipName = "AI智能体测试挑战赛-云小助与AgentGuard-20261105-rev$revision.zip"
$zipPath = Join-Path $dist $zipName
if (Test-Path -LiteralPath $zipPath -PathType Leaf) { throw "版本压缩包已存在，拒绝覆盖：$zipPath" }
# Compress-Archive omits hidden dotfiles; ZipArchive keeps the package ZIP identical to the manifested stage.
$zipArchive = [System.IO.Compression.ZipFile]::Open($zipPath,[System.IO.Compression.ZipArchiveMode]::Create)
try {
  foreach ($file in Get-ChildItem -LiteralPath $stage -File -Recurse -Force) {
    $relative = ([IO.Path]::GetRelativePath($stage,$file.FullName)).Replace('\','/')
    $entry = $zipArchive.CreateEntry($relative,[System.IO.Compression.CompressionLevel]::Optimal)
    $sourceStream = [IO.File]::OpenRead($file.FullName)
    $entryStream = $entry.Open()
    try { $sourceStream.CopyTo($entryStream) } finally { $entryStream.Dispose(); $sourceStream.Dispose() }
  }
} finally {
  $zipArchive.Dispose()
}
$zipBytes = (Get-Item -LiteralPath $zipPath).Length
if ($zipBytes -gt 200MB) { throw "压缩包超过 200 MiB：$zipBytes" }
[PSCustomObject]@{Path=$zipPath;Files=$allFiles.Count+1;ZipBytes=$zipBytes;ZipMiB=[Math]::Round($zipBytes/1MB,2)} | Format-List
