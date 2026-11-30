<#
.SYNOPSIS
    Headless Bambu Studio CLI slicer for Bambu Lab X1C (0.4 mm nozzle).
    Arranges one or more STL files onto build plate(s), slices with X1C profiles,
    exports a ready-to-print .3mf, and reports exact print time, filament weight,
    plate count, and any slicer warnings.

.EXAMPLE
    .\scripts\bambu-slice.ps1 `
        -InputFiles exports\pvc-prop-stand\hub.stl, exports\pvc-prop-stand\leg.stl `
        -Counts 1, 4 `
        -Output3mf exports\pvc-prop-stand\pvc-prop-stand.3mf
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string[]]$InputFiles,

    [int[]]$Counts,

    [Parameter(Mandatory = $true)]
    [string]$Output3mf,

    [int]$WallLoops = 4,
    [int]$InfillPercent = 20,
    [string]$InfillPattern = "gyroid",
    [string]$BrimType = "no_brim",
    [switch]$EnableSupport,
    [double]$FilamentDensity = 1.24,
    [string]$BambuStudioPath = "C:\Program Files\Bambu Studio\bambu-studio.exe"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $BambuStudioPath)) {
    throw "Bambu Studio executable not found at: $BambuStudioPath"
}

$resolvedInputs = @()
foreach ($f in $InputFiles) {
    $rp = (Resolve-Path $f).Path
    if ([System.IO.Path]::GetExtension($rp).ToLower() -notin @(".stl", ".3mf", ".obj", ".amf")) {
        throw "Unsupported Bambu Studio CLI input format: $rp (convert .step to .stl first)"
    }
    $resolvedInputs += $rp
}

if (-not $Counts -or $Counts.Count -eq 0) {
    $Counts = @(for ($i = 0; $i -lt $resolvedInputs.Count; $i++) { 1 })
}
if ($Counts.Count -ne $resolvedInputs.Count) {
    throw "Counts length ($($Counts.Count)) must match InputFiles length ($($resolvedInputs.Count))."
}

$outFull = [System.IO.Path]::GetFullPath($Output3mf)
$outDir = Split-Path -Parent $outFull
$outName = Split-Path -Leaf $outFull
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

# Locate Bambu Studio X1C 0.4 mm system profiles
$profileRoot = Join-Path (Split-Path -Parent $BambuStudioPath) "resources\profiles\BBL"
$machineJson = Join-Path $profileRoot "machine\Bambu Lab X1 Carbon 0.4 nozzle.json"
$processJson = Join-Path $profileRoot "process\0.20mm Standard @BBL X1C.json"
$filamentJson = Join-Path $profileRoot "filament\Bambu PLA Basic @BBL X1C.json"

# Create temporary staging directory for overrides and intermediate slice outputs
$tmpDir = Join-Path $outDir ".bambu-slice-tmp"
if (Test-Path $tmpDir) { Remove-Item -Recurse -Force $tmpDir }
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null

try {
    # Build process override JSON inheriting from X1C 0.20mm Standard
    $procObj = Get-Content $processJson -Raw | ConvertFrom-Json
    $procObj | Add-Member -NotePropertyName "wall_loops" -NotePropertyValue "$WallLoops" -Force
    $procObj | Add-Member -NotePropertyName "sparse_infill_density" -NotePropertyValue "$InfillPercent%" -Force
    $procObj | Add-Member -NotePropertyName "sparse_infill_pattern" -NotePropertyValue $InfillPattern -Force
    $procObj | Add-Member -NotePropertyName "brim_type" -NotePropertyValue $BrimType -Force
    $procObj | Add-Member -NotePropertyName "enable_support" -NotePropertyValue ($(if ($EnableSupport) { "1" } else { "0" })) -Force
    $procOverridePath = Join-Path $tmpDir "process-override.json"
    $procObj | ConvertTo-Json -Depth 10 | Set-Content -Path $procOverridePath -Encoding UTF8

    # Build filament override JSON with explicit density so Bambu Studio computes grams
    $filaObj = Get-Content $filamentJson -Raw | ConvertFrom-Json
    $filaObj | Add-Member -NotePropertyName "filament_density" -NotePropertyValue @("$FilamentDensity") -Force
    $filaOverridePath = Join-Path $tmpDir "filament-override.json"
    $filaObj | ConvertTo-Json -Depth 10 | Set-Content -Path $filaOverridePath -Encoding UTF8

    $cloneArg = ($Counts -join ",")
    $cliArgs = @(
        "--load-settings", "$machineJson;$procOverridePath",
        "--load-filaments", "$filaOverridePath",
        "--clone-objects", $cloneArg,
        "--ensure-on-bed",
        "--arrange", "1",
        "--allow-rotations",
        "--slice", "0",
        "--export-3mf", $outName,
        "--outputdir", $tmpDir
    ) + $resolvedInputs

    $cliOutput = & $BambuStudioPath @cliArgs 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "Bambu Studio CLI failed (exit $LASTEXITCODE):`n$cliOutput"
    }

    $tmp3mf = Join-Path $tmpDir $outName
    if (-not (Test-Path $tmp3mf)) {
        throw "Expected .3mf output was not created: $tmp3mf`n$cliOutput"
    }
    Move-Item -Force -Path $tmp3mf -Destination $outFull

    # Parse result.json and gcode headers for exact metrics
    $resultPath = Join-Path $tmpDir "result.json"
    $resultData = Get-Content $resultPath -Raw | ConvertFrom-Json
    $plates = @()
    $totalSeconds = 0.0
    $totalGrams = 0.0
    $totalLengthMm = 0.0
    $warnings = @()

    foreach ($p in $resultData.sliced_plates) {
        $totalSeconds += [double]$p.total_predication
        if ($p.warning_message) { $warnings += $p.warning_message }

        $gcodePath = Join-Path $tmpDir ("plate_{0}.gcode" -f $p.id)
        $estTimeStr = ""
        $layers = 0
        $lenMm = 0.0
        $volMm3 = 0.0
        $grams = 0.0

        if (Test-Path $gcodePath) {
            $header = Get-Content $gcodePath -TotalCount 20
            foreach ($line in $header) {
                if ($line -match "total estimated time:\s*(.+)$") { $estTimeStr = $Matches[1].Trim() }
                if ($line -match "total layer number:\s*(\d+)") { $layers = [int]$Matches[1] }
                if ($line -match "total filament length \[mm\]\s*:\s*([\d\.]+)") { $lenMm = [double]$Matches[1] }
                if ($line -match "total filament volume \[cm\^3\]\s*:\s*([\d\.]+)") { $volMm3 = [double]$Matches[1] }
                if ($line -match "total filament weight \[g\]\s*:\s*([\d\.]+)") { $grams = [double]$Matches[1] }
            }
            if ($grams -le 0 -and $volMm3 -gt 0) {
                $grams = [math]::Round(($volMm3 / 1000.0) * $FilamentDensity, 2)
            }
        }

        $totalGrams += $grams
        $totalLengthMm += $lenMm
        $plates += [PSCustomObject]@{
            plate          = $p.id
            objects        = $p.objects.Count
            estimated_time = $estTimeStr
            layers         = $layers
            filament_g     = [math]::Round($grams, 1)
            filament_m     = [math]::Round($lenMm / 1000.0, 2)
            warning        = $p.warning_message
        }
    }

    $ts = [TimeSpan]::FromSeconds([math]::Round($totalSeconds))
    $summary = [PSCustomObject]@{
        output_3mf         = $outFull
        plates             = $plates.Count
        total_objects      = ($Counts | Measure-Object -Sum).Sum
        estimated_time     = ("{0}h {1}m {2}s" -f [int]$ts.TotalHours, $ts.Minutes, $ts.Seconds)
        total_filament_g   = [math]::Round($totalGrams, 1)
        total_filament_m   = [math]::Round($totalLengthMm / 1000.0, 2)
        wall_loops         = $resultData.wall_loops
        infill_percent     = $resultData.sparse_infill_density
        infill_pattern     = $InfillPattern
        supports_enabled   = [bool]$EnableSupport
        warnings           = $warnings
        plate_details      = $plates
    }

    $summary | ConvertTo-Json -Depth 5
}
finally {
    if (Test-Path $tmpDir) { Remove-Item -Recurse -Force $tmpDir }
}
