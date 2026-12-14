#requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateSet('Test','Scan','Status','Query')][string]$Command='Scan',
    [string]$MediathequeRoot='C:\mycode\kOA_Mediatheque\mediatheque-catho',
    [switch]$NonCommercialResearch,
    [ValidateRange(1,1000000)][int]$MaxDocs=100000,
    [string]$Target='notion:immaculate-conception',
    [ValidateRange(1,100000)][int]$Limit=500
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$Launcher=Get-Command py -ErrorAction SilentlyContinue
if ($Launcher) { $Exe=$Launcher.Source; $Prefix=@('-3') } else { $Exe=(Get-Command python -ErrorAction Stop).Source; $Prefix=@() }
$Tool=Join-Path $PSScriptRoot 'tools\latin_mesh'
if ($Command -eq 'Test') {
    Push-Location $Tool
    try { & $Exe @Prefix -m unittest -v test_mesh } finally { Pop-Location }
} else {
    if (-not $NonCommercialResearch) { throw 'Recherche locale non commerciale uniquement : -NonCommercialResearch requis.' }
    & $Exe @Prefix (Join-Path $Tool 'mesh.py') $Command.ToLowerInvariant() --root $PSScriptRoot --mediatheque $MediathequeRoot --noncommercial-research --max-docs $MaxDocs --target $Target --limit $Limit
}
