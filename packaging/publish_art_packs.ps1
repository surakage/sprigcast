# Puts the games' picture packs a build made (packaging/build/art-packs) on the art-packs pre-release: only the ones not
# there yet, never replacing or deleting one. Then downloads each the way SprigCast does and checks it.
$ErrorActionPreference = "Stop"
$folder = Join-Path $PSScriptRoot "build\art-packs"
$listed = Get-Content (Join-Path $folder "packs.json") -Raw | ConvertFrom-Json
$packs = $listed.PSObject.Properties | ForEach-Object Value

$known = gh release list --limit 1000 --json tagName --jq '.[].tagName'
if ($LASTEXITCODE -ne 0) { throw "The releases couldn't be read" }
if (@($known) -notcontains "art-packs") {
    gh release create art-packs --prerelease --latest=false --title "Game pictures" `
        --notes "Pictures SprigCast's games download when you add them. SprigCast itself isn't here."
    if ($LASTEXITCODE -ne 0) { throw "The art-packs release couldn't be made" }
}
$there = @(gh release view art-packs --json assets --jq '.assets[].name')
if ($LASTEXITCODE -ne 0) { throw "The art-packs release couldn't be read" }
foreach ($pack in $packs) {
    if ($there -notcontains $pack.file) {
        gh release upload art-packs (Join-Path $folder $pack.file)
        if ($LASTEXITCODE -ne 0) { throw "$($pack.file) couldn't be uploaded" }
    }
    $got = Join-Path $env:RUNNER_TEMP $pack.file
    Invoke-WebRequest $pack.url -OutFile $got -MaximumRetryCount 5 -RetryIntervalSec 5
    if ((Get-FileHash $got -Algorithm SHA256).Hash -ne $pack.sha256) { throw "$($pack.file) isn't the file this build made" }
    Write-Host "$($pack.file): $([Math]::Round($pack.size / 1e6, 1)) MB, there and right"
    Remove-Item $got
}
