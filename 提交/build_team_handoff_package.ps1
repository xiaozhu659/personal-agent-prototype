[CmdletBinding()]
param(
    [string]$ReleaseDate = '20261221',
    [switch]$KeepStage
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem

$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$OutputDirectory = [IO.Path]::GetFullPath((Join-Path $Root '交付\团队完整分享版'))
$BundleName = "软创项目-团队完整分享版-$ReleaseDate"
$ZipPath = Join-Path $OutputDirectory "$BundleName.zip"
$HashPath = "$ZipPath.sha256.txt"
$TempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$WorkDirectory = Join-Path $TempRoot ("soft-project-team-share-" + [guid]::NewGuid().ToString('N'))
$Stage = Join-Path $WorkDirectory $BundleName
$TempZip = Join-Path $WorkDirectory "$BundleName.tmp.zip"
$Script:SelectedWorkspaceFiles = [System.Collections.Generic.List[string]]::new()
$Script:SelectedExternalFiles = [System.Collections.Generic.List[string]]::new()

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

function Remove-SafeTempDirectory {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }
    $resolved = (Resolve-Path -LiteralPath $Path).Path
    Assert-UnderDirectory -Path $resolved -Parent $TempRoot
    if ($resolved -eq $TempRoot) {
        throw 'Refusing to remove the system temporary directory itself.'
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}

function Copy-OneFile {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$Destination
    )

    $parent = Split-Path -Parent $Destination
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    Copy-Item -LiteralPath $Source -Destination $Destination -Force
}

function Copy-SelectedWorkspaceFiles {
    $excludedDirectoryNames = @(
        '.git',
        '.venv',
        '.venv-graphiti-experiment',
        '__pycache__',
        '.pytest_cache',
        '.mypy_cache',
        '.ruff_cache',
        'node_modules',
        '.codex-build'
    )
    $excludedFileExtensions = @('.pyc', '.pyo')
    $excludedRelativePrefix = '交付\团队完整分享版\'
    $excludedRootFileName = 'C' + [char]0xF03A + 'UsersyangqAppDataLocalTempsoft-project-cloc-byfile.csv'

    Get-ChildItem -LiteralPath $Root -Recurse -File -Force | ForEach-Object {
        $relative = $_.FullName.Substring($Root.Length + 1)
        $parts = $relative -split '\\'
        $blockedDirectory = @($parts | Where-Object { $excludedDirectoryNames -contains $_ }).Count -gt 0
        $blockedOutput = $relative.StartsWith($excludedRelativePrefix, [StringComparison]::OrdinalIgnoreCase)
        $blockedExtension = $excludedFileExtensions -contains $_.Extension.ToLowerInvariant()
        $blockedName = (
            $_.Name -eq '.env' -or
            $_.Name.StartsWith('.env.', [StringComparison]::OrdinalIgnoreCase) -or
            $_.Extension.ToLowerInvariant() -in @('.pem', '.key', '.pfx', '.p12', '.dpapi') -or
            ($relative -eq $excludedRootFileName)
        )
        if ($blockedDirectory -or $blockedOutput -or $blockedExtension -or $blockedName) {
            return
        }

        $destination = Join-Path $Stage $relative
        Copy-OneFile -Source $_.FullName -Destination $destination
        $Script:SelectedWorkspaceFiles.Add($relative)
    }
}

function Copy-ExternalRuntimeMaterials {
    $externalRoot = Join-Path $env:LOCALAPPDATA 'DormAgent'
    if (-not (Test-Path -LiteralPath $externalRoot -PathType Container)) {
        return
    }

    $destinationRoot = Join-Path $Stage '团队交接材料\本机运行材料\DormAgent'

    # These are model-generated reports, ledgers, databases, screenshots and
    # machine-bound evidence. No API key or participant credential vault is copied.
    $development = Join-Path $externalRoot 'development'
    if (Test-Path -LiteralPath $development -PathType Container) {
        Get-ChildItem -LiteralPath $development -Recurse -File -Force | ForEach-Object {
            $relative = $_.FullName.Substring($externalRoot.Length + 1)
            Copy-OneFile -Source $_.FullName -Destination (Join-Path $destinationRoot $relative)
            $Script:SelectedExternalFiles.Add($relative)
        }
    }

    Get-ChildItem -LiteralPath $externalRoot -File -Force | Where-Object {
        $_.Extension -ne '.marker'
    } | ForEach-Object {
        $relative = $_.Name
        Copy-OneFile -Source $_.FullName -Destination (Join-Path $destinationRoot $relative)
        $Script:SelectedExternalFiles.Add($relative)
    }

    $roomData = Join-Path $externalRoot 'relationship-fitting-room'
    if (Test-Path -LiteralPath $roomData -PathType Container) {
        Get-ChildItem -LiteralPath $roomData -Recurse -File -Force | Where-Object {
            $_.Extension -ne '.dpapi' -and $_.Extension -ne '.lock'
        } | ForEach-Object {
            $relative = $_.FullName.Substring($externalRoot.Length + 1)
            Copy-OneFile -Source $_.FullName -Destination (Join-Path $destinationRoot $relative)
            $Script:SelectedExternalFiles.Add($relative)
        }
    }
}

function Write-Utf8Lines {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][string[]]$Lines
    )

    $parent = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    [IO.File]::WriteAllLines($Path, $Lines, [Text.UTF8Encoding]::new($false))
}

function Write-EnvironmentFreeze {
    $environmentDirectory = Join-Path $Stage '团队交接材料\环境依赖'
    New-Item -ItemType Directory -Path $environmentDirectory -Force | Out-Null

    $environments = @(
        @{
            Name = '原型主环境'
            Python = Join-Path $Root '原型\.venv\Scripts\python.exe'
        },
        @{
            Name = 'Graphiti实验环境'
            Python = Join-Path $Root '原型\.venv-graphiti-experiment\Scripts\python.exe'
        }
    )
    foreach ($environment in $environments) {
        if (-not (Test-Path -LiteralPath $environment.Python -PathType Leaf)) {
            continue
        }
        $versionLines = @(& $environment.Python --version 2>&1)
        if ($LASTEXITCODE -ne 0) {
            throw "Unable to read Python version for $($environment.Name)."
        }
        $freezeLines = @(& $environment.Python -m pip freeze --all 2>&1)
        if ($LASTEXITCODE -ne 0) {
            throw "Unable to freeze packages for $($environment.Name)."
        }
        Write-Utf8Lines `
            -Path (Join-Path $environmentDirectory "$($environment.Name)-版本.txt") `
            -Lines ([string[]]$versionLines)
        Write-Utf8Lines `
            -Path (Join-Path $environmentDirectory "$($environment.Name)-pip-freeze.txt") `
            -Lines ([string[]]$freezeLines)
    }
}

try {
    New-Item -ItemType Directory -Path $Stage -Force | Out-Null
    Copy-SelectedWorkspaceFiles
    Copy-ExternalRuntimeMaterials
    Write-EnvironmentFreeze

    $handoffSource = Join-Path $Root '交付\团队完整分享版-先读我.md'
    if (-not (Test-Path -LiteralPath $handoffSource -PathType Leaf)) {
        throw "Missing handoff guide: $handoffSource"
    }
    Copy-OneFile -Source $handoffSource -Destination (Join-Path $Stage '先读我-团队完整分享版.md')

    $inventoryRelative = '团队交接材料\文件清单.csv'
    $inventoryPath = Join-Path $Stage $inventoryRelative
    $checksumsRelative = '团队交接材料\SHA256SUMS.txt'
    $checksumsPath = Join-Path $Stage $checksumsRelative
    $metadataRelative = '团队交接材料\打包元数据.json'
    $metadataPath = Join-Path $Stage $metadataRelative
    $metadataFiles = @($inventoryRelative, $checksumsRelative, $metadataRelative)

    $inventoryRows = Get-ChildItem -LiteralPath $Stage -Recurse -File -Force | Where-Object {
        $relative = $_.FullName.Substring($Stage.Length + 1)
        $metadataFiles -notcontains $relative
    } | Sort-Object { $_.FullName.Substring($Stage.Length + 1) } | ForEach-Object {
        $relative = $_.FullName.Substring($Stage.Length + 1)
        $normalized = $relative.Replace('\', '/')
        $source = if ($normalized.StartsWith('团队交接材料/本机运行材料/DormAgent/')) {
            'localappdata:DormAgent'
        } elseif ($normalized.StartsWith('团队交接材料/环境依赖/')) {
            'generated:environment'
        } else {
            'workspace'
        }
        [pscustomobject]@{
            Path = $normalized
            Bytes = $_.Length
            SHA256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
            Source = $source
        }
    }
    $inventoryRows | Export-Csv -LiteralPath $inventoryPath -NoTypeInformation -Encoding utf8

    $workspaceCount = @($inventoryRows | Where-Object Source -eq 'workspace').Count
    $externalCount = @($inventoryRows | Where-Object Source -eq 'localappdata:DormAgent').Count
    $generatedCount = @($inventoryRows | Where-Object Source -like 'generated:*').Count
    $totalBytes = ($inventoryRows | Measure-Object Bytes -Sum).Sum
    $metadata = [ordered]@{
        format = 'soft-project-team-handoff-v1'
        bundle_name = $BundleName
        generated_at = (Get-Date).ToString('o')
        source_workspace = $Root
        workspace_files_in_inventory = $workspaceCount
        local_runtime_files_in_inventory = $externalCount
        generated_files_in_inventory = $generatedCount
        inventory_files = $inventoryRows.Count
        inventory_bytes = $totalBytes
        includes = @(
            'current workspace materials, including profiles, holdout, evaluation, reports, deliverables and existing archives',
            'materials from %LOCALAPPDATA%\\DormAgent\\development',
            'top-level runtime reports, ledgers and databases under %LOCALAPPDATA%\\DormAgent',
            'non-credential relationship-fitting-room state and databases',
            'Python package freezes from the local main and Graphiti environments'
        )
        excluded = @(
            '.git metadata',
            '.venv and .venv-graphiti-experiment environments',
            '__pycache__, .pyc/.pyo and tool caches',
            '%LOCALAPPDATA%\\DormAgent\\models model weights',
            '%LOCALAPPDATA%\\DormAgent\\credentials API credential vault',
            'participant credential vaults and lock files',
            'top-level one-time runtime marker files under %LOCALAPPDATA%\\DormAgent',
            '.env, .pem, .key, .pfx and .p12 credential material in the workspace',
            'the malformed root-level temporary CLOC CSV'
        )
        note = 'Some included .dpapi files are machine-bound evidence records, not importable credentials. They cannot be decrypted by another Windows user.'
    }
    Write-Utf8Lines -Path $metadataPath -Lines ([string[]](@($metadata | ConvertTo-Json -Depth 5) -split "`r?`n"))

    $checksumLines = Get-ChildItem -LiteralPath $Stage -Recurse -File -Force | Where-Object {
        $_.FullName.Substring($Stage.Length + 1) -ne $checksumsRelative
    } | Sort-Object { $_.FullName.Substring($Stage.Length + 1) } | ForEach-Object {
        $relative = $_.FullName.Substring($Stage.Length + 1).Replace('\', '/')
        $hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        "$hash  $relative"
    }
    Write-Utf8Lines -Path $checksumsPath -Lines ([string[]]$checksumLines)

    New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
    if (Test-Path -LiteralPath $TempZip) {
        Remove-Item -LiteralPath $TempZip -Force
    }
    [IO.Compression.ZipFile]::CreateFromDirectory(
        $Stage,
        $TempZip,
        [IO.Compression.CompressionLevel]::Optimal,
        $true
    )
    if (Test-Path -LiteralPath $ZipPath) {
        Remove-Item -LiteralPath $ZipPath -Force
    }
    Move-Item -LiteralPath $TempZip -Destination $ZipPath

    $archiveHash = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $archiveSize = (Get-Item -LiteralPath $ZipPath).Length
    Write-Utf8Lines -Path $HashPath -Lines ([string[]]@("$archiveHash  $BundleName.zip"))

    $archive = [IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        $entryCount = $archive.Entries.Count
    } finally {
        $archive.Dispose()
    }

    Write-Host "BUNDLE=$BundleName"
    Write-Host "ZIP=$ZipPath"
    Write-Host "ZIP_BYTES=$archiveSize"
    Write-Host "ZIP_SHA256=$archiveHash"
    Write-Host "ZIP_ENTRIES=$entryCount"
    Write-Host "INVENTORY_FILES=$($inventoryRows.Count)"
    Write-Host "WORKSPACE_FILES=$workspaceCount"
    Write-Host "LOCAL_RUNTIME_FILES=$externalCount"
    Write-Host "GENERATED_FILES=$generatedCount"
    Write-Host "INVENTORY_BYTES=$totalBytes"
    Write-Host "HASH_FILE=$HashPath"
} finally {
    if ($KeepStage) {
        Write-Host "STAGE=$Stage"
    } else {
        Remove-SafeTempDirectory -Path $WorkDirectory
    }
}
