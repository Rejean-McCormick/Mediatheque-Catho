#requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateSet('Test','Build','Status','Query','Detail','Forms')][string]$Command='Build',
    [string]$MediathequeRoot='C:\mycode\kOA_Mediatheque\mediatheque-catho',
    [switch]$NonCommercialResearch,
    [ValidateRange(1,1000000)][int]$MaxDocs=100000,
    [string]$Target='lemma:veritas',
    [ValidateRange(0,1000000)][int]$Doc=0,
    [ValidateRange(1,2147483647)][int]$Minimum=1,
    [ValidateRange(0,1000)][double]$Density=0,
    [ValidateRange(0,1)][double]$Coverage=0,
    [ValidateRange(0,200)][int]$PeakMin=0,
    [ValidateSet('count','density','coverage','peak','dispersion')][string]$Sort='density',
    [ValidateRange(1,1000000)][int]$Limit=10000,
    [switch]$Specificity
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$Launcher=Get-Command py -ErrorAction SilentlyContinue
if ($Launcher) { $Exe=$Launcher.Source; $Prefix=@('-3') } else { $Exe=(Get-Command python -ErrorAction Stop).Source; $Prefix=@() }
$Tool=Join-Path $PSScriptRoot 'tools\latin_mesh'
if ($Command -eq 'Test') {
    Push-Location $Tool
    try { & $Exe @Prefix -m unittest -v test_mesh test_stats } finally { Pop-Location }
} else {
    if (-not $NonCommercialResearch) { throw 'Recherche locale non commerciale uniquement : -NonCommercialResearch requis.' }
    $Invariant=[System.Globalization.CultureInfo]::InvariantCulture
    $Arguments=@($Command.ToLowerInvariant(),'--root',$PSScriptRoot,'--mediatheque',$MediathequeRoot,'--noncommercial-research','--max-docs',"$MaxDocs",'--target',$Target,'--doc',"$Doc",'--minimum',"$Minimum",'--density',$Density.ToString($Invariant),'--coverage',$Coverage.ToString($Invariant),'--peak-min',"$PeakMin",'--sort',$Sort,'--limit',"$Limit")
    if ($Specificity) { $Arguments+='--specificity' }
    & $Exe @Prefix (Join-Path $Tool 'stats.py') @Arguments
}
