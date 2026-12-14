#requires -Version 7.0
[CmdletBinding()]
param([switch]$Apply, [string]$Catalog)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) { $exe = $py.Source; $prefix = @('-3') } else { $exe = (Get-Command python -ErrorAction Stop).Source; $prefix = @() }
$args2 = @((Join-Path $PSScriptRoot 'tools/apply_gutenberg_batch.py'),'--root',$PSScriptRoot)
if ($Catalog) { if (-not (Test-Path -LiteralPath $Catalog -PathType Leaf)) { throw "Catalogue introuvable : $Catalog" }; $args2 += @('--catalog',$Catalog) }
if ($Apply) { if (-not $Catalog) { throw '-Catalog obligatoire avec -Apply' }; $args2 += '--apply' }
& $exe @prefix @args2
