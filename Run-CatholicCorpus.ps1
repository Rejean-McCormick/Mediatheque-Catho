#requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateSet('Test','Plan','Bulk','Review','All')][string]$Command = 'Plan',
    [switch]$NonCommercialResearch,
    [ValidateRange(1,8)][int]$Workers = 4,
    [switch]$Refresh
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$Root = $PSScriptRoot
$Tool = Join-Path $Root 'tools/catholiccorpus_lat'
if ($Command -in @('Bulk','All') -and -not $NonCommercialResearch) {
    throw 'Utiliser -NonCommercialResearch uniquement pour la recherche non commerciale locale. Redistribution non autorisee par ce script.'
}
$launcher = Get-Command py -ErrorAction SilentlyContinue
if ($launcher) { $exe = $launcher.Source; $prefix = @('-3') } else { $exe = (Get-Command python -ErrorAction Stop).Source; $prefix = @() }
if ($Command -eq 'Test') {
    Push-Location $Tool
    try { & $exe @prefix -m unittest -v test_corpus } finally { Pop-Location }
    exit 0
}
# Network commands use an isolated SDK environment; review is purely offline.
if ($Command -ne 'Review') {
    $Venv = Join-Path $Tool '.venv'
    $Python = Join-Path $Venv 'Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $Python)) { & $exe @prefix -m venv $Venv }
    $old = $PSNativeCommandUseErrorActionPreference
    try {
        $PSNativeCommandUseErrorActionPreference = $false
        & $Python -c 'import huggingface_hub' 2>$null
        $need = $LASTEXITCODE -ne 0
    } finally { $PSNativeCommandUseErrorActionPreference = $old }
    if ($need) { & $Python -m pip install --disable-pip-version-check -r (Join-Path $Tool 'requirements.txt') }
    $exe = $Python; $prefix = @()
    $env:HF_HUB_DISABLE_IMPLICIT_TOKEN = '1'
    $env:HF_HUB_DISABLE_TELEMETRY = '1'
}
$argv = @((Join-Path $Tool 'corpus.py'),$Command.ToLowerInvariant(),'--root',$Root,'--workers',[string]$Workers)
if ($NonCommercialResearch) { $argv += '--noncommercial-research' }
if ($Refresh) { $argv += '--refresh' }
& $exe @prefix @argv
