param(
    [ValidateSet("v3", "v31", "v32")][string]$Version = "v3",
    [ValidatePattern("^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")][string[]]$Inherit,
    [ValidateRange(1,60)][int]$Attempts = 12,
    [ValidateRange(1,8)][int]$Jobs = 8,
    [ValidateRange(1,8)][int[]]$Cases = (1..8),
    [ValidateRange(1,1000000)][int]$Budget = 60000
)
$ErrorActionPreference = 'Stop'
$tag = $Version + '-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $out = "/mnt/d/RTL_optimizer/runs/$tag"
    $ids = $Cases -join " "
    $history = ""
    if ($Inherit) {
        if ($Version -eq "v3") { throw "Archive search requires v31 or v32" }
        $paths = $Inherit | ForEach-Object { "/mnt/d/RTL_optimizer/runs/$_" }
        $history = "--inherit " + ($paths -join " ")
    }
    $cmd = "set -ea; source ./tools.env; set +a; python3 -u -m scripts.benchmark_d_v2 --version $Version --mode balanced --out $out --attempts $Attempts --jobs $Jobs --budget $Budget --cases $ids $history; python3 -m scripts.recheck_d_v2 --runs $out --out $out-check; python3 -m scripts.report_v3 --runs $out --check $out-check"
    & wsl.exe -d Ubuntu-SRTP -- bash -c $cmd
    if ($LASTEXITCODE) { throw "V3 failed ($LASTEXITCODE), see $out" }
    Write-Output "D:\RTL_optimizer\runs\$tag-check\verified_summary.json"
} finally {
    Pop-Location
}
