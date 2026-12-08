param(
 [string]$ResultRoot='G:\Projecten\2025\Release_LHM433\modelruns\runs_LWKM\LWKM_run_resultaten_totaal',
 [string]$InputRoot='',
 [string]$OutputRoot=''
)
$ErrorActionPreference='Stop'
$work=$PSScriptRoot
$stamp=Get-Date -Format 'yyyyMMdd_HHmmss_fff'
$report=Join-Path $work ('report_'+$stamp)
New-Item -ItemType Directory -Path $report | Out-Null
if(!$OutputRoot){$OutputRoot=Join-Path $ResultRoot ('modflow\bdgwel_reconstructed_v02_'+$stamp)}
$code=0
try {
 foreach($f in @('Reader.cs','Reconstruct.cs','geometry.csv','runs.csv','records.csv','timeseries.bin','preparation.json')){if(!(Test-Path -LiteralPath (Join-Path $work $f))){throw "Missing package member: $f"}}
 foreach($line in (Get-Content -LiteralPath (Join-Path $work 'SHA256SUMS.txt'))){
  $parts=$line -split '  ',2
  if($parts.Count -ne 2){throw 'Invalid checksum manifest'}
  $actual=(Get-FileHash -LiteralPath (Join-Path $work $parts[1]) -Algorithm SHA256).Hash
  if($actual -ne $parts[0]){throw "Checksum mismatch: $($parts[1])"}
 }
 Copy-Item (Join-Path $work 'SHA256SUMS.txt') $report
 Copy-Item (Join-Path $work 'preparation.json') $report
 $paths=@( (Join-Path $work 'Reader.cs'), (Join-Path $work 'Reconstruct.cs') )
 Add-Type -Path $paths -ErrorAction Stop
 [Reconstruct]::SelfTest($report)
 [Reconstruct]::Execute($work,$ResultRoot,$InputRoot,$OutputRoot,$report)
 if(!(Test-Path (Join-Path $report 'production_complete.txt'))){$code=2}
} catch { $_ | Out-String | Set-Content (Join-Path $report 'ERROR.txt'); Write-Host $_; $code=1 }
finally {
 $zip=Join-Path $work ('wel_reconstruct_'+$stamp+'.zip')
 Compress-Archive -Path (Join-Path $report '*') -DestinationPath $zip -Force
 Write-Host "Report: $zip"
}
exit $code
