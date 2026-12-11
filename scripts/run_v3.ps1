param(
    [ValidateSet("v3", "v31", "v32", "v33", "v34", "v35", "v4", "v4-direct")][string]$Version = "v3",
    [ValidatePattern("^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")][string[]]$Inherit,
    [switch]$RenameRtl,
    [ValidateRange(1,60)][int]$Attempts = 12,
    [ValidateRange(1,8)][int]$Jobs = 8,
    [ValidateRange(1,8)][int[]]$Cases = (1..8),
    [ValidateRange(1,1000000)][int]$Budget = 60000,
    [ValidatePattern("^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")][string]$Model,
    [ValidateSet("none", "low", "high", "max")][string]$ReasoningEffort,
    [ValidateRange(1,120000)][int]$MaxOutputTokens,
    [ValidateRange(1,600)][int]$RequestTimeoutSeconds
)
$ErrorActionPreference = 'Stop'
$tag = $Version + '-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $out = "/mnt/d/RTL_optimizer/runs/$tag"
    $ids = $Cases -join " "
    $settings = ""
    if ($RenameRtl) {
        if ($Version -notin "v4", "v4-direct") { throw "Identifier probe requires V4" }
        $settings = " --rename-rtl"
    }
    if ($Inherit) {
        if ($Version -notin "v31", "v32", "v33", "v34") { throw "Archive search requires v31, v32, v33 or v34" }
        $paths = $Inherit | ForEach-Object { "/mnt/d/RTL_optimizer/runs/$_" }
        $settings += " --inherit " + ($paths -join " ")
    }
    $modelConfig = @(
        if ($Model) { "DEEPSEEK_MODEL=$Model" }
        if ($ReasoningEffort) { "DEEPSEEK_REASONING_EFFORT=$ReasoningEffort" }
        if ($MaxOutputTokens) { "LLM_MAX_TOKENS=$MaxOutputTokens" }
        if ($RequestTimeoutSeconds) { "LLM_TIMEOUT_SECONDS=$RequestTimeoutSeconds" }
    ) -join ' '
    $cmd = "set -ea; source ./tools.env; set +a; $modelConfig python3 -u -m scripts.benchmark_d_v2 --version $Version --mode balanced --out $out --attempts $Attempts --jobs $Jobs --budget $Budget --cases $ids$settings; python3 -m scripts.recheck_d_v2 --runs $out --out $out-check; python3 -m scripts.report_v3 --runs $out --check $out-check"
    & wsl.exe -d Ubuntu-SRTP -- bash -c $cmd
    if ($LASTEXITCODE) { throw "V3 failed ($LASTEXITCODE), see $out" }
    Write-Output "D:\RTL_optimizer\runs\$tag-check\verified_summary.json"
} finally {
    Pop-Location
}
