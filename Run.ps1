#requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Test','Plan','Acquire','Prepare','Index','Status','Review','AdmitSeeds','Bulk','GutenbergReview')][string]$Command,
    [string]$CorpusRoot = $PSScriptRoot,
    [string]$MediathequeRoot = 'C:\mycode\kOA_Mediatheque',
    [string]$Refs,
    [string]$Manifest,
    [string]$Catalog,
    [string]$Source = '',
    [ValidateRange(1,10000)][int]$MaxDocs = 100,
    [switch]$Network
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) { $exe = $py.Source; $prefix = @('-3') } else { $exe = (Get-Command python -ErrorAction Stop).Source; $prefix = @() }
$Indexer = Join-Path $MediathequeRoot 'thematic-indexer'
$Instance = Join-Path $MediathequeRoot 'mediatheque-catho'
if (-not $Refs) { $Refs = Join-Path $MediathequeRoot 'crawler-catho/exports/resolution/references_consolidees.jsonl' }
if (-not $Manifest) { $Manifest = Join-Path $CorpusRoot '03_IMPORTS/acquisition.csv' }
$Tool = Join-Path $PSScriptRoot 'tools/acquire.py'
$common = @($Tool,'--root',$CorpusRoot,'--indexer-root',$Indexer,'--manifest',$Manifest)
switch ($Command) {
    'Test' {
        $env:CATHOLICA_INDEXER_ROOT = $Indexer
        Push-Location (Join-Path $PSScriptRoot 'tools')
        try { & $exe @prefix -m unittest -v test_acquire } finally { Pop-Location }
    }
    'Plan' { & $exe @prefix @common --refs $Refs plan }
    'Acquire' {
        $args2 = @('--max-docs',"$MaxDocs")
        if ($Source) { $args2 += @('--source',$Source) }
        if ($Network) { $args2 += '--network' }
        & $exe @prefix @common @args2 acquire
    }
    'Prepare' { & $exe @prefix @common prepare }
    'Review' { & $exe @prefix @common review }
    'GutenbergReview' {
        if (-not $Catalog) { throw '-Catalog required: local RDF tar archive' }
        & $exe @prefix @common --catalog $Catalog gutenberg-review
    }
    'AdmitSeeds' { & $exe @prefix @common admit-seeds }
    'Bulk' {
        $limit = if ($PSBoundParameters.ContainsKey('MaxDocs')) { $MaxDocs } else { 10000 }
        $args2 = @('--max-docs',"$limit")
        if ($Source) { $args2 += @('--source',$Source) }
        if ($Network) { $args2 += '--network' }
        & $exe @prefix @common @args2 acquire
        & $exe @prefix @common prepare
        & $exe @prefix @common review
    }
    'Status' { & $exe @prefix @common status }
    'Index' {
        if (-not (Test-Path (Join-Path $Instance 'mediatheque.instance.toml'))) { throw "Instance introuvable : $Instance" }
        # Distinct local-first index: avoid counting historical remote hits twice.
        $Db = Join-Path $Instance '01_DB/thematic-local.sqlite'
        $Out = Join-Path $Instance '04_EXPORTS/thematic-local-en'
        $Local = Join-Path $CorpusRoot '04_EXPORTS/local-manifest.csv'
        $Bible = Join-Path $CorpusRoot '04_EXPORTS/bible-passages.jsonl'
        & $exe @prefix @common prepare
        $ic = @((Join-Path $Indexer 'indexer.py'),'--charter',(Join-Path $Indexer 'charter-proposal.json'),'--db',$Db)
        # Only local inputs: no -Network flag.
        & $exe @prefix @ic scan --manifest $Local --max-docs $MaxDocs
        if ((Get-Item $Bible).Length -gt 0) { & $exe @prefix @ic passages --input $Bible }
        & $exe @prefix @ic export --out $Out
        & $exe @prefix @ic query --notion immaculate-conception --out (Join-Path $Out 'query-immaculate-conception.csv')
    }
}
