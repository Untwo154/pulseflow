# docx -> pdf через отдельный скрытый экземпляр Word (Visible=false, DisplayAlerts=0), закрываем только свой PID.
param([Parameter(Mandatory)][string]$Docx, [Parameter(Mandatory)][string]$Pdf)
$ErrorActionPreference = "Stop"
$before = @(Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object Id)
$w = New-Object -ComObject Word.Application
$mine = @(Get-Process WINWORD -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | ForEach-Object Id)
try {
    $w.Visible = $false; $w.DisplayAlerts = 0
    $doc = $w.Documents.Open($Docx, $false, $true)
    $doc.ExportAsFixedFormat($Pdf, 17)
    $doc.Close(0)
} finally {
    try { $w.Quit() } catch {}
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($w)
    Start-Sleep -Milliseconds 800
    foreach ($id in $mine) { Get-Process -Id $id -ErrorAction SilentlyContinue | Stop-Process -Force }
}
if (-not (Test-Path -LiteralPath $Pdf)) { throw "PDF не создан" }
