# PulseFlow 0.2.0

Прозрачный виджет мониторинга ПК для Windows 10/11 (PulseFlow): загрузка и температура ЦП, загрузка и температура видеокарты NVIDIA, активность диска с наибольшей записью, загрузка Ethernet по физическим адаптерам.

## Состав
- `src/pulseflow/` — виджет (Python 3.14, PySide6). Источники: PDH (`PdhAddEnglishCounterW`), NVML, общая память службы.
- `service/PulseFlowSensors/` — служба датчиков (C# .NET 8, LibreHardwareMonitorLib 0.9.6, драйвер PawnIO). Пишет `Global\PulseFlowSensors` (формат v1 описан в `SharedLayout.cs`), пользователи только читают.
- `scripts/` — `build.ps1` (сборка на ПК), `pulseflow.spec` (PyInstaller), `pulseflow.iss` (Inno Setup: виджет, служба, PawnIO с отдельным подтверждением, автозапуск HKCU\...\Run).
- `tests/` — pytest, offscreen. `tools/` — руководство (docx → PDF через скрытый Word).

## Сборка
1. Служба (на боксе, .NET 8 SDK): `dotnet publish service/PulseFlowSensors -c Release -r win-x64 --self-contained -p:PublishSingleFile=true -p:EnableCompressionInSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true`, результат в `resources\bin\PulseFlowSensors.exe`.
2. `resources\bin\PawnIO_setup.exe` — официальный PawnIO 2.2.0 (github.com/namazso/PawnIO.Setup), SHA256 1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032.
3. `powershell -ExecutionPolicy Bypass -File scripts\build.ps1` — venv в `.venv` (с системными пакетами), pytest, руководство, PyInstaller, `--self-test` собранного exe, установщик, выпуск в `Выпуски\PulseFlow <версия>\`, чистка `build\`/`dist\`.

## Ключи
- `PulseFlow-cli.exe --self-test | --probe | --render DIR | --version`, `PulseFlow.exe --demo`
- `PulseFlowSensors.exe --probe | --console [--seconds N]`

Настройки: `%APPDATA%\PulseFlow\config.json`.

## Что нового в 0.2.0
- Окно настроек с живым предпросмотром (вид, расположение, ширина, масштаб, шрифт, прозрачность, показатели и порядок, пороги, сеть, слой, монитор, автоскрытие, автозапуск), кнопка руководства.
- Автоскрытие (GetCursorPos каждые 150 мс), пункты трея «Монитор», «Автоскрытие», «Автозапуск», «Настройки».
- Опрос источников отдельным потоком; возврат виджета после Win+D.
- Сеть: суммарная скорость по всем адаптерам с трафиком (включая Wi-Fi), составной график, легенда, кольцо из сегментов; причина «0 %» в 0.1.0: 205 КБ/с по каналу 1 Гбит/с = 0,16 %, округлялось до нуля, график был плоским.
- Оперативная память и файл подкачки.
