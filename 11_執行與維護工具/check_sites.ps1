# ASCII-only PowerShell 5.1 compatible diagnostic.
$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000'
function Get-JsonUtf8([string]$url) {
  $bytes = (New-Object System.Net.WebClient).DownloadData($url)
  return ([Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json)
}
Write-Host '1. Current configured coverage...' -ForegroundColor Cyan
$coverage=Get-JsonUtf8 "$base/api/official/coverage"
$coverage.directory_counts | Format-List
Write-Host ("Crawler sources: " + $coverage.configured_crawl_sites + "; checked: " + $coverage.checked_sites)
Write-Host '2. Synchronizing all enabled university site entries...' -ForegroundColor Cyan
$response=Get-JsonUtf8 "$base/api/official/announcements?fresh=true&limit=8"
$response.sync | Select-Object status,count,received,last_success,message | Format-List
Write-Host '3. Persistent source coverage results:' -ForegroundColor Cyan
$result=Get-JsonUtf8 "$base/api/official/coverage"
$result.items | Select-Object code,name,status,received,documents,reason | Format-Table -AutoSize -Wrap
Write-Host 'Notice: a listed site or a discovered link does not mean its full text has been verified.'
