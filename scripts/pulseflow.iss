; PulseFlow: установщик Inno Setup 6 (UTF-8). Ставит виджет и службу датчиков PulseFlowSensors.
; Нужны права администратора (служба и драйвер PawnIO). Виджет запускается от пользователя.
#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif
#ifndef RepoRoot
  #define RepoRoot ".."
#endif
#ifndef BuildDir
  #define BuildDir RepoRoot + "\dist\PulseFlow"
#endif
#ifndef ServiceExe
  #define ServiceExe RepoRoot + "\resources\bin\PulseFlowSensors.exe"
#endif
#ifndef PawnIOSetup
  #define PawnIOSetup RepoRoot + "\resources\bin\PawnIO_setup.exe"
#endif
#ifndef OutputDir
  #define OutputDir RepoRoot + "\dist"
#endif
#define MyAppName "PulseFlow"
#define MyAppPublisher "PulseFlow"
#define MyAppURL "https://github.com/Untwo154/pulseflow"
#define MyAppExeName "PulseFlow.exe"
#define SvcName "PulseFlowSensors"
#pragma encoding "utf-8"

[Setup]
AppId={{8E3F5B71-2C4A-4D9E-A1B7-6F0C3D52E9A4}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
VersionInfoVersion={#MyAppVersion}
DefaultDirName={autopf}\PulseFlow
DefaultGroupName=PulseFlow
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir={#OutputDir}
OutputBaseFilename=PulseFlow-Setup-{#MyAppVersion}
SetupIconFile={#RepoRoot}\resources\icons\pulseflow.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ShowLanguageDialog=no
MinVersion=10.0

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "pawnio"; Description: "Установить драйвер датчиков PawnIO 2.2.0 (namazso, нужен для температуры ЦП)"; GroupDescription: "Датчики:"
Name: "autostart"; Description: "Запускать PulseFlow вместе с Windows"; GroupDescription: "Запуск:"

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#ServiceExe}"; DestDir: "{app}\service"; Flags: ignoreversion
Source: "{#PawnIOSetup}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Tasks: pawnio

[Icons]
Name: "{group}\PulseFlow"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Руководство по эксплуатации PulseFlow"; Filename: "{app}\_internal\resources\docs\manual.pdf"

[Registry]
; автозапуск виджета от текущего пользователя (HKCU\...\Run), без прав администратора при запуске
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PulseFlow"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
; PawnIO: официальный установщик, отдельное подтверждение (задача "pawnio" и вопрос ниже)
Filename: "{tmp}\PawnIO_setup.exe"; Parameters: "-install -silent"; StatusMsg: "Установка драйвера PawnIO..."; Flags: waituntilterminated; Tasks: pawnio; Check: ConfirmPawnIO
Filename: "{sys}\sc.exe"; Parameters: "create {#SvcName} binPath= ""\""{app}\service\PulseFlowSensors.exe\"""" start= auto obj= LocalSystem DisplayName= ""PulseFlow Sensors"""; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "description {#SvcName} ""PulseFlow: датчики температуры ЦП для виджета (общая память Global\PulseFlowSensors)"""; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "failure {#SvcName} reset= 86400 actions= restart/5000/restart/5000/none/0"; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "start {#SvcName}"; Flags: runhidden waituntilterminated
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить PulseFlow"; Flags: nowait postinstall skipifsilent runasoriginaluser
; обновление из самого виджета (параметр /RELAUNCH): после тихой установки запустить виджет снова от пользователя
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runasoriginaluser; Check: RelaunchRequested

[UninstallRun]
Filename: "{sys}\sc.exe"; Parameters: "stop {#SvcName}"; Flags: runhidden waituntilterminated; RunOnceId: "StopSvc"
Filename: "{sys}\sc.exe"; Parameters: "delete {#SvcName}"; Flags: runhidden waituntilterminated; RunOnceId: "DelSvc"

[Code]
function RelaunchRequested: Boolean;
var I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/RELAUNCH') = 0 then Result := True;
end;

function ConfirmPawnIO: Boolean;
begin
  if WizardSilent then begin Result := True; Exit; end;
  Result := MsgBox('Будет установлен драйвер PawnIO 2.2.0 (официальный установщик namazso/PawnIO.Setup).' + #13#10 +
    'Он нужен службе PulseFlowSensors для чтения температуры процессора.' + #13#10 + 'Продолжить установку драйвера?',
    mbConfirmation, MB_YESNO) = IDYES;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var R: Integer;
begin
  if CurStep = ssInstall then
  begin
    { обновление: остановить и удалить прежнюю службу, чтобы заменить exe }
    Exec(ExpandConstant('{sys}\sc.exe'), 'stop {#SvcName}', '', SW_HIDE, ewWaitUntilTerminated, R);
    Sleep(1500);
    Exec(ExpandConstant('{sys}\sc.exe'), 'delete {#SvcName}', '', SW_HIDE, ewWaitUntilTerminated, R);
  end;
end;
