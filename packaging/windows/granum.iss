; Granum for Windows: one Setup.exe that installs the self-contained app for the current user.
; Built by packaging/windows/build-installer.ps1, which passes AppVersion, SourceDir and OutputDir.
;
; Installs into %LOCALAPPDATA%\Programs\Granum without administrator rights. Projects, reviews,
; runs and model weights live under the user's project root (default %USERPROFILE%\granum) and
; are never touched by installing, upgrading or uninstalling.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\build\windows\Granum"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

[Setup]
AppId={{3F40157B-CFB6-4957-9595-CC915B2DAC3C}
AppName=Granum
AppVersion={#AppVersion}
AppVerName=Granum {#AppVersion}
AppPublisher=Siddharth Umakarthikeyan and Melvin Jacob
AppCopyright=Copyright (c) 2026 Siddharth Umakarthikeyan and Melvin Jacob
VersionInfoVersion={#AppVersion}
VersionInfoDescription=Granum installer
DefaultDirName={localappdata}\Programs\Granum
DefaultGroupName=Granum
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
SetupIconFile={#SourceDir}\granum.ico
UninstallDisplayIcon={app}\granum.ico
UninstallDisplayName=Granum
LicenseFile={#SourceDir}\LICENSE.txt
OutputDir={#OutputDir}
OutputBaseFilename=Granum-{#AppVersion}-Setup
; ultra64's 1.5 GB dictionary exhausts the 32-bit compiler; ultra (64 MB) in a 64-bit
; helper process compresses nearly as well.
Compression=lzma2/ultra
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
; Refuse replacement while Granum is running; never force-stop training during an upgrade.
CloseApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; Replace the previous version's files completely, so no stale package survives an upgrade.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\resources"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Granum"; Filename: "{app}\Granum.exe"; \
  WorkingDir: "{app}"; IconFilename: "{app}\granum.ico"; AppUserModelID: "Granum.Granum"; \
  Comment: "Inspect, review and improve computer-vision datasets"
Name: "{autodesktop}\Granum"; Filename: "{app}\Granum.exe"; \
  WorkingDir: "{app}"; IconFilename: "{app}\granum.ico"; AppUserModelID: "Granum.Granum"; Tasks: desktopicon
Name: "{autoprograms}\Granum terminal"; Filename: "{cmd}"; Parameters: "/K ""{app}\granum-terminal.cmd"""; \
  WorkingDir: "{userdocs}"; IconFilename: "{app}\granum.ico"; Comment: "Granum CLI, imports, automation and headless service"

[Run]
Filename: "{app}\Granum.exe"; WorkingDir: "{app}"; \
  Description: "Open Granum"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Bytecode caches written after installation.
Type: filesandordirs; Name: "{app}"

[Code]
{ Inspect only. A running engine or worker must finish before its files can be replaced. }
function GranumIsStopped(): Boolean;
var
  Folder, Command: String;
  Code: Integer;
begin
  Folder := AddBackslash(ExpandConstant('{app}'));
  StringChangeEx(Folder, '''', '''''', True);
  Command := '-NoProfile -NonInteractive -Command "' +
    '$running = @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith(''' + Folder + ''', ''OrdinalIgnoreCase'') ' +
    '-and $_.ProcessName -notlike ''unins*'' }); if ($running.Count -gt 0) { exit 10 }; exit 0"';
  Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Command, '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Result then Result := Code = 0;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  if GranumIsStopped() then Result := ''
  else Result := 'Granum is still running, or its process state could not be checked. Finish or cancel active jobs, close the desktop, and run "granum app stop" from the Granum terminal before retrying. No process has been force-stopped.';
end;

function InitializeUninstall(): Boolean;
begin
  Result := GranumIsStopped();
  if not Result and not UninstallSilent() then
    MsgBox('Finish or cancel active jobs, close Granum, and run "granum app stop" from the Granum terminal before uninstalling. The installation has been kept.', mbError, MB_OK);
end;
