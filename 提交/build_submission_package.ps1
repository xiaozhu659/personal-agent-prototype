$ErrorActionPreference = 'Stop'

$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$Submit = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$Stage = Join-Path $Submit '包内容-关系试衣间-2026年12月'
$ZipPath = Join-Path $Submit '关系试衣间-2026年12月阶段考核提交包.zip'
$TempZip = Join-Path $Submit '关系试衣间-2026年12月阶段考核提交包.tmp.zip'

function Assert-UnderDirectory {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Parent
    )

    $parentPrefix = $Parent.TrimEnd('\') + '\'
    if (-not $Path.StartsWith($parentPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Path is outside the intended directory: $Path"
    }
}

function Remove-SafeDirectory {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    $resolved = (Resolve-Path -LiteralPath $Path).Path
    Assert-UnderDirectory -Path $resolved -Parent $Submit
    if ($resolved -eq $Submit) {
        throw 'Refusing to remove the submission directory itself.'
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}

function Remove-SafeFile {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    $resolved = (Resolve-Path -LiteralPath $Path).Path
    Assert-UnderDirectory -Path $resolved -Parent $Submit
    Remove-Item -LiteralPath $resolved -Force
}

function Copy-FilteredTree {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$Destination
    )

    $skipDirectories = @(
        '.venv',
        '.venv-graphiti-experiment',
        '__pycache__',
        '.pytest_cache'
    )
    $skipExtensions = @(
        '.pyc',
        '.pyo',
        '.log',
        '.sqlite',
        '.sqlite3',
        '.db',
        '.dpapi',
        '.tmp',
        '.lock'
    )

    $sourceRoot = (Resolve-Path -LiteralPath $Source).Path
    Get-ChildItem -LiteralPath $sourceRoot -Recurse -File -Force |
        Where-Object {
            $relative = $_.FullName.Substring($sourceRoot.Length).TrimStart('\')
            $parts = $relative -split '\\'
            $hasSkippedDirectory = @($parts | Where-Object { $skipDirectories -contains $_ }).Count -gt 0
            $hasSkippedExtension = $skipExtensions -contains $_.Extension.ToLowerInvariant()
            -not $hasSkippedDirectory -and -not $hasSkippedExtension
        } |
        ForEach-Object {
            $relative = $_.FullName.Substring($sourceRoot.Length).TrimStart('\')
            $target = Join-Path $Destination $relative
            $targetDirectory = Split-Path -Parent $target
            if (-not (Test-Path -LiteralPath $targetDirectory)) {
                New-Item -ItemType Directory -Path $targetDirectory -Force | Out-Null
            }
            Copy-Item -LiteralPath $_.FullName -Destination $target
        }
}

function Copy-RelativeFile {
    param([Parameter(Mandatory = $true)][string]$RelativePath)

    $source = Join-Path $Root $RelativePath
    $destination = Join-Path $Stage $RelativePath
    $destinationDirectory = Split-Path -Parent $destination
    if (-not (Test-Path -LiteralPath $destinationDirectory)) {
        New-Item -ItemType Directory -Path $destinationDirectory -Force | Out-Null
    }
    Copy-Item -LiteralPath $source -Destination $destination
}

Remove-SafeDirectory -Path $Stage
Remove-SafeFile -Path $TempZip

New-Item -ItemType Directory -Path $Stage | Out-Null

Copy-Item -LiteralPath (Join-Path $Submit 'README-提交包.md') -Destination (Join-Path $Stage 'README.md')
Copy-Item -LiteralPath (Join-Path $Submit '2026年12月阶段考核说明.md') -Destination $Stage
Copy-Item -LiteralPath (Join-Path $Root '项目进度汇报.docx') -Destination $Stage
Copy-Item -LiteralPath (Join-Path $Root 'GitHub技术调研与优先级.md') -Destination $Stage
Copy-Item -LiteralPath (Join-Path $Root 'GitHub开源内容使用清单.md') -Destination $Stage

Copy-Item -LiteralPath (Join-Path $Root '设计') -Destination $Stage -Recurse
$ReportDestination = Join-Path $Stage '报告'
New-Item -ItemType Directory -Path $ReportDestination | Out-Null
Copy-FilteredTree `
    -Source (Join-Path $Root '报告\测试数据') `
    -Destination (Join-Path $ReportDestination '测试数据')

$DeliveryDestination = Join-Path $Stage '交付'
New-Item -ItemType Directory -Path $DeliveryDestination | Out-Null
$SelectedDeliveryFiles = @(
    '阶段C-v15合成画像归因-v1.md',
    '阶段C-v15后续事实抽取支持性方案-v1.md',
    '阶段C-v16事实生命周期与逐条证据核验-v1.md',
    '阶段C-v17小批次严格语义核验-v1.md',
    '阶段C-v19全证据链语义集成-v1.md',
    '测试数据与图表汇总-v1.md',
    '当前核心卡点与后续路线-v1.md',
    '项目整体流程图-v1.md'
)
foreach ($name in $SelectedDeliveryFiles) {
    Copy-Item -LiteralPath (Join-Path $Root ('交付\' + $name)) -Destination $DeliveryDestination
}

$PrototypeDestination = Join-Path $Stage '原型'
New-Item -ItemType Directory -Path $PrototypeDestination | Out-Null
Get-ChildItem -LiteralPath (Join-Path $Root '原型') -File -Force |
    ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $PrototypeDestination $_.Name)
    }
Copy-FilteredTree -Source (Join-Path $Root '原型\tests') -Destination (Join-Path $PrototypeDestination 'tests')

$ExperimentDestination = Join-Path $PrototypeDestination '实验\开源分身'
New-Item -ItemType Directory -Path $ExperimentDestination -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $Root '原型\实验\开源分身\reranker_retrieval_diagnostic.py') -Destination $ExperimentDestination
Copy-Item -LiteralPath (Join-Path $Root '原型\实验\开源分身\real_profile_metadata_attribution.py') -Destination $ExperimentDestination
$SelectedExperiments = @(
    'third_party',
    'v8',
    'v8b',
    'v9',
    'v10',
    'v11',
    'v16',
    'v17',
    'v18',
    'v19'
)
foreach ($name in $SelectedExperiments) {
    Copy-FilteredTree `
        -Source (Join-Path $Root ('原型\实验\开源分身\' + $name)) `
        -Destination (Join-Path $ExperimentDestination $name)
}
$V15Destination = Join-Path $ExperimentDestination 'v15'
New-Item -ItemType Directory -Path $V15Destination -Force | Out-Null
foreach ($name in @('__init__.py', 'persona.py', 'README.md')) {
    Copy-Item -LiteralPath (Join-Path $Root ('原型\实验\开源分身\v15\' + $name)) -Destination $V15Destination
}
foreach ($name in @('persona', 'cases', 'artifacts')) {
    Copy-FilteredTree `
        -Source (Join-Path $Root ('原型\实验\开源分身\v15\' + $name)) `
        -Destination (Join-Path $V15Destination $name)
}
Copy-FilteredTree `
    -Source (Join-Path $Root '原型\实验\长期记忆') `
    -Destination (Join-Path $PrototypeDestination '实验\长期记忆')

Copy-Item -LiteralPath (Join-Path $Submit '原型-README-提交包.md') -Destination (Join-Path $PrototypeDestination 'README.md') -Force

$HistoricalAuditFiles = @(
    '原型\实验\开源分身\diagnostics\reranker_retrieval_validation_fresh_v3_once.json',
    '原型\实验\开源分身\artifacts\support-rerank-fresh-v4-once.json',
    '原型\实验\开源分身\v5\artifacts\atomic-claim-fresh-v5-once.json',
    '原型\实验\开源分身\v6\artifacts\atomic-scope-fresh-v6-once.json',
    '原型\实验\开源分身\v7\artifacts\condition-calibration-fresh-v7-once.json',
    '原型\实验\开源分身\v8c\artifacts\template-extraction-fresh-v8c-once.json',
    '原型\实验\开源分身\v12\artifacts\model-extraction-fresh-v12-20261209T031740Z.json',
    '原型\实验\开源分身\v13\artifacts\model-extraction-fresh-v13-20261209T034058Z.json',
    '原型\实验\开源分身\v14\artifacts\model-extraction-fresh-v14-20261209T081610Z.json'
)
foreach ($relativePath in $HistoricalAuditFiles) {
    Copy-RelativeFile -RelativePath $relativePath
}

Copy-FilteredTree `
    -Source (Join-Path $Root '评测\真实画像小样') `
    -Destination (Join-Path $Stage '评测\真实画像小样')

$manifestPath = Join-Path $Stage '提交包文件清单.csv'
$manifestRows = Get-ChildItem -LiteralPath $Stage -Recurse -File -Force |
    Where-Object { $_.FullName -ne $manifestPath } |
    Sort-Object FullName |
    ForEach-Object {
        [pscustomobject]@{
            Path = $_.FullName.Substring($Stage.Length + 1)
            Bytes = $_.Length
            SHA256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
        }
    }
$manifestRows | Export-Csv -LiteralPath $manifestPath -NoTypeInformation -Encoding UTF8

[IO.Compression.ZipFile]::CreateFromDirectory(
    $Stage,
    $TempZip,
    [IO.Compression.CompressionLevel]::Optimal,
    $false
)

Remove-SafeFile -Path $ZipPath
Move-Item -LiteralPath $TempZip -Destination $ZipPath

$archiveHash = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash
$archiveSize = (Get-Item -LiteralPath $ZipPath).Length
$archiveEntries = [IO.Compression.ZipFile]::OpenRead($ZipPath)
try {
    $entryCount = $archiveEntries.Entries.Count
}
finally {
    $archiveEntries.Dispose()
}

Write-Host "STAGE=$Stage"
Write-Host "ZIP=$ZipPath"
Write-Host "ENTRIES=$entryCount"
Write-Host "BYTES=$archiveSize"
Write-Host "SHA256=$archiveHash"
