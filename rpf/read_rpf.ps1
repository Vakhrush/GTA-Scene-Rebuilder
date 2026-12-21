param(
    [Parameter(Mandatory=$true)][string]$Archive,
    [Parameter(Mandatory=$true)][string]$CodeWalker,
    [Parameter(Mandatory=$true)][string]$Job,
    [string]$GtaRoot,
    [switch]$Extract
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
[Reflection.Assembly]::LoadFrom((Join-Path $CodeWalker 'SharpDX.Mathematics.dll')) | Out-Null
[Reflection.Assembly]::LoadFrom((Join-Path $CodeWalker 'CodeWalker.Core.dll')) | Out-Null

function Read-Archive {
    $rpf = [CodeWalker.GameFiles.RpfFile]::new($Archive, [IO.Path]::GetFileName($Archive))
    $errors = [Collections.Generic.List[string]]::new()
    $rpf.ScanStructure([Action[string]]{}, [Action[string]]{ param($msg) $errors.Add($msg) })
    if ($errors.Count) { throw "RPF scan failed: $($errors -join ' | ')" }
    if (!$rpf.AllEntries) { throw "No entries found in the archive." }
    $rpf
}

function Get-Tree($rpf) {
    $rpf
    foreach ($child in $rpf.Children) { Get-Tree $child }
}

function Read-Bytes($entry) {
    $bytes = $entry.File.ExtractFile($entry)
    if (!$bytes -or !$bytes.Length) { throw "Empty or unreadable asset: $($entry.Path)" }
    return ,$bytes
}

try { $root = Read-Archive }
catch {
    if (!$GtaRoot -or !(Test-Path -LiteralPath (Join-Path $GtaRoot 'GTA5.exe'))) { throw }
    Write-Output 'Retrying RPF scan with the configured local GTA V Legacy installation.'
    [CodeWalker.GameFiles.GTA5Keys]::LoadFromPath($GtaRoot, $false, $null)
    $root = Read-Archive
}
$entries = @(foreach ($rpf in (Get-Tree $root)) {
    foreach ($entry in $rpf.AllEntries) {
        if ($entry -is [CodeWalker.GameFiles.RpfFileEntry]) { $entry }
    }
})

if (!$Extract) {
    $inventory = @(foreach ($entry in $entries) {
        $ext = [IO.Path]::GetExtension($entry.Name).ToLowerInvariant()
        $doc = ''
        $issue = ''
        try {
            if ($ext -in @('.ytyp','.ymap','.ymf','.ycd','.ymt','.rel')) {
                $xmlName = ''
                $doc = [CodeWalker.GameFiles.MetaXml]::GetXml($entry, (Read-Bytes $entry), [ref]$xmlName, $null)
                if (!$doc) { throw "No XML available" }
            } elseif ($ext -eq '.ytd') {
                $ytd = [CodeWalker.GameFiles.YtdFile]::new()
                $ytd.Load((Read-Bytes $entry), $entry)
                $doc = ($ytd.TextureDict.Dict.Values | ForEach-Object { $_.Name }) -join " "
            } elseif ($ext -in @('.xml','.meta','.txt','.dat','.json','.ini','.cfg','.csv','.ymt.xml','.lua','.ide','.ipl','.xml2')) {
                $doc = [Text.Encoding]::UTF8.GetString((Read-Bytes $entry))
            }
        } catch { $issue = $_.Exception.Message }
        [ordered]@{path=$entry.Path; name=$entry.Name; document=$doc; issue=$issue}
    })
    [IO.File]::WriteAllText($Job, (ConvertTo-Json -InputObject $inventory -Depth 7 -Compress))
    exit
}

$request = [IO.File]::ReadAllText($Job) | ConvertFrom-Json
$byPath = @{}
foreach ($entry in $entries) { if ($byPath.ContainsKey($entry.Path)) { throw "Duplicate RPF path: $($entry.Path)" }; $byPath[$entry.Path] = $entry }
$outputRoot = [IO.Path]::GetFullPath($request.output).TrimEnd('\') + '\'
foreach ($item in $request.files) {
    $entry = $byPath[$item.path]
    if (!$entry) { throw "Asset disappeared from the archive: $($item.path)" }
    $destination = [IO.Path]::GetFullPath((Join-Path $outputRoot $item.file))
    if (!$destination.StartsWith($outputRoot, [StringComparison]::OrdinalIgnoreCase)) { throw 'Asset output escapes the job directory.' }
    $directory = [IO.Path]::GetDirectoryName($destination)
    [IO.Directory]::CreateDirectory($directory) | Out-Null
    $bytes = Read-Bytes $entry
    $binary = $bytes
    if ($entry -is [CodeWalker.GameFiles.RpfResourceFileEntry]) {
        $binary = [CodeWalker.GameFiles.ResourceBuilder]::AddResourceHeader($entry, [CodeWalker.GameFiles.RpfFile]::CompressBytes($bytes))
    }
    if ([IO.File]::Exists($destination)) {
        $sha = [Security.Cryptography.SHA256]::Create()
        try {
            $digest = [BitConverter]::ToString($sha.ComputeHash($binary))
            $previous = (Get-FileHash -Algorithm SHA256 -LiteralPath $destination).Hash
            if ($digest.Replace('-', '') -ne $previous) { throw "Different assets share the output filename: $($item.file) ($($item.path))" }
        } finally { $sha.Dispose() }
        continue
    }
    [IO.File]::WriteAllBytes($destination, $binary)
    # Sollumz's folder search uses loose DDS files. Use CodeWalker's YTD exporter.
    if ($destination.EndsWith('.ytd', [StringComparison]::OrdinalIgnoreCase)) {
        $ytd = [CodeWalker.GameFiles.YtdFile]::new()
        $ytd.Load($bytes, $entry)
        foreach ($texture in $ytd.TextureDict.Dict.Values) {
            if (!$texture.Name -or $texture.Name -match '[<>:"/\\|?*\x00-\x1f]' -or
                $texture.Name -match '^(CON|PRN|NUL|AUX|COM[1-9]|LPT[1-9])(\.|$)') {
                throw "Invalid texture name in $($entry.Name)"
            }
        }
        $xmlName = ''
        $xml = [CodeWalker.GameFiles.MetaXml]::GetXml($entry, $bytes, [ref]$xmlName, $directory)
        if (!$xml) { throw "Failed to extract DDS textures from $($entry.Path)" }
    }
}
