# Сборка PulseFlow на рабочем ПК. Ничего не устанавливает в систему, процессы пользователя не трогает.
# Требуется: resources\bin\PulseFlowSensors.exe (собирается на боксе: dotnet publish) и resources\bin\PawnIO_setup.exe.
param([switch]$NoInstaller)
$ErrorActionPreference = "Stop"
$Project = Split-Path -Parent $PSScriptRoot
Set-Location $Project
$env:PYTHONPATH = Join-Path $Project "src"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:QT_QPA_PLATFORM = "offscreen"
$Venv = Join-Path $Project ".venv"
if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) {
    & C:\Python314\python.exe -m venv --system-site-packages $Venv
}
$Py = Join-Path $Venv "Scripts\python.exe"
$ver = (& $Py -c "from pulseflow import __version__; print(__version__)").Trim()
Write-Host "VERSION $ver"
$Build = Join-Path $Project "build"; $Dist = Join-Path $Project "dist"
foreach ($d in @($Build, $Dist)) { if (Test-Path $d) { Remove-Item -LiteralPath $d -Recurse -Force } }

Write-Host "=== PYTEST ==="
& $Py -m pytest -q -p no:cacheprovider
if ($LASTEXITCODE -ne 0) { throw "pytest: $LASTEXITCODE" }

Write-Host "=== Руководство ==="
$ManDocx = Join-Path $Project "resources\docs\manual.docx"; $ManPdf = Join-Path $Project "resources\docs\manual.pdf"
if (Test-Path $ManPdf) { Remove-Item -LiteralPath $ManPdf -Force }
& $Py (Join-Path $Project "tools\make_manual.py") $ManDocx
if ($LASTEXITCODE -ne 0) { throw "manual docx" }
& (Join-Path $Project "tools\word_pdf.ps1") -Docx $ManDocx -Pdf $ManPdf

Write-Host "=== PyInstaller ==="
& $Py -m PyInstaller --noconfirm --clean --log-level WARN --distpath $Dist --workpath $Build (Join-Path $Project "scripts\pulseflow.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller: $LASTEXITCODE" }
$cli = Join-Path $Dist "PulseFlow\PulseFlow-cli.exe"
& $cli --self-test
if ($LASTEXITCODE -ne 0) { throw "self-test: $LASTEXITCODE" }

if ($NoInstaller) { Write-Host "BUILD $ver (без установщика) OK"; exit 0 }
Write-Host "=== Inno Setup ==="
$Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Iscc) { throw "ISCC.exe не найден" }
& $Iscc /Q "/DMyAppVersion=$ver" "/DRepoRoot=$Project" "/DBuildDir=$Dist\PulseFlow" "/DOutputDir=$Dist" (Join-Path $Project "scripts\pulseflow.iss")
if ($LASTEXITCODE -ne 0) { throw "ISCC: $LASTEXITCODE" }

Write-Host "=== Выпуск ==="
$RelRoot = Join-Path $Project "Выпуски"; $Rel = Join-Path $RelRoot "PulseFlow $ver"
New-Item -ItemType Directory -Force $RelRoot | Out-Null
# в «Выпуски» оставляем только последнюю версию
Get-ChildItem -LiteralPath $RelRoot -Directory | Where-Object { $_.Name -like "PulseFlow *" -and $_.Name -ne "PulseFlow $ver" } | Remove-Item -Recurse -Force
if (Test-Path $Rel) { Remove-Item -LiteralPath $Rel -Recurse -Force }
New-Item -ItemType Directory -Force $Rel | Out-Null
Copy-Item (Join-Path $Dist "PulseFlow-Setup-$ver.exe") $Rel
Copy-Item $ManPdf (Join-Path $Rel "Руководство по эксплуатации PulseFlow $ver.pdf")
Copy-Item (Join-Path $Project "README.md") (Join-Path $Rel "README.md")
$Notes = Join-Path $Project "docs\release-notes-$ver.md"
if (Test-Path $Notes) { Copy-Item $Notes $Rel }
$sums = Get-ChildItem -LiteralPath $Rel -File | ForEach-Object { "{0}  {1}" -f (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name }
[IO.File]::WriteAllLines((Join-Path $Rel "SHA256SUMS.txt"), $sums, (New-Object Text.UTF8Encoding($false)))
$sums
Write-Host "=== Чистка ==="
foreach ($d in @($Build, $Dist)) { if (Test-Path $d) { Remove-Item -LiteralPath $d -Recurse -Force } }
Get-ChildItem -LiteralPath $Project -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Write-Host "BUILD $ver OK"
