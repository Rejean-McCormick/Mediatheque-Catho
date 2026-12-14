#requires -Version 7.0
[CmdletBinding()]
param([ValidateSet('Test','Build')][string]$Command='Build',[string]$GFRoot='C:\mycode\Grammatical-Framework',[int]$Chunk=24)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$Python=Get-Command py -ErrorAction SilentlyContinue
if ($Python) { $Exe=$Python.Source; $Prefix=@('-3') } else { $Exe=(Get-Command python -ErrorAction Stop).Source; $Prefix=@() }
$Tool=Join-Path $PSScriptRoot 'tools\latin_lexicon'
if ($Command -eq 'Test') {
    Push-Location $Tool
    try { & $Exe @Prefix -m unittest -v test_lexicon } finally { Pop-Location }
} else {
    & $Exe @Prefix (Join-Path $Tool 'build_lexicon.py') --root $PSScriptRoot --gf-root $GFRoot --chunk $Chunk
}
