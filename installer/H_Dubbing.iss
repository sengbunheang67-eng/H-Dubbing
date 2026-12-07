; H Dubbing - Inno Setup script (online installer)
; Build with:  python tools/build_installer.py    (stages the files, then calls ISCC with the version)
;
; The Setup carries the app, ffmpeg and an embedded Python 3.11. The AI libraries (~3-5 GB) are
; downloaded during installation by installer\setup_env.ps1.
; Installs per-user into %LOCALAPPDATA%\Programs (no admin needed, and the app can write its
; workspace / settings / updates next to itself).

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef StageDir
  #define StageDir "..\build\installer_stage"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

#define MyAppName "H Dubbing"
#define MyAppPublisher "Seng Bunheang"
#define MyAppId "{{D883A588-A557-4DDB-AC9E-5DE2FFD5BAB5}"
#define MyAppUserModelID "h.dubbing.studio.app.v1"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppCopyright=© {#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} - Khmer AI Studio
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=H-Dubbing-Setup-v{#MyAppVersion}
SetupIconFile={#StageDir}\assets\icon.ico
UninstallDisplayIcon={app}\assets\icon.ico
UninstallDisplayName={#MyAppName} v{#MyAppVersion}
WizardStyle=modern
Compression=lzma2/ultra64
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ExtraDiskSpaceRequired=6442450944

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.InstallingLibs=Installing the AI libraries (3-5 GB download, 10-30 minutes)...
english.LibsFailed=The AI libraries could not be installed.%n%nCheck your internet connection, then open Start menu > "Repair H Dubbing".%n%nDetails: {app}\workspace\logs\install.log
english.RepairName=Repair H Dubbing (reinstall libraries)
english.RemoveUserData=Also delete your H Dubbing settings, API keys and work files (workspace)?%n%nYour finished videos (H_Dubbed folders next to your source videos) are NOT touched.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; App + ffmpeg + embedded Python (staged by tools/build_installer.py)
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{app}\workspace"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"; AppUserModelID: "{#MyAppUserModelID}"; Comment: "Khmer AI Dubbing Studio"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"; AppUserModelID: "{#MyAppUserModelID}"; Tasks: desktopicon
Name: "{autoprograms}\{cm:RepairName}"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\setup_env.ps1"" -AppDir ""{app}"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent; Check: LibsReady

[UninstallDelete]
; Libraries installed by pip and Python bytecode are not tracked by Setup
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\core\__pycache__"
Type: filesandordirs; Name: "{app}\ui\__pycache__"
Type: filesandordirs; Name: "{app}\ui\components\__pycache__"
Type: filesandordirs; Name: "{app}\ui\styles\__pycache__"
Type: filesandordirs; Name: "{app}\utils\__pycache__"
Type: filesandordirs; Name: "{app}\config\__pycache__"
Type: filesandordirs; Name: "{app}\tools\__pycache__"
Type: files; Name: "{app}\config\update_state.json"

[Code]
var
  LibsOk: Boolean;

function LibsReady: Boolean;
begin
  Result := LibsOk;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Params: String;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := CustomMessage('InstallingLibs');
    Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installer\setup_env.ps1') +
              '" -AppDir "' + ExpandConstant('{app}') + '"';
    LibsOk := Exec('powershell.exe', Params, ExpandConstant('{app}'), SW_SHOW, ewWaitUntilTerminated, ResultCode)
              and (ResultCode = 0);
    if not LibsOk then
      SuppressibleMsgBox(ExpandConstant(CustomMessage('LibsFailed')), mbError, MB_OK, IDOK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if (not UninstallSilent) and
       (MsgBox(CustomMessage('RemoveUserData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
    begin
      DelTree(ExpandConstant('{app}\workspace'), True, True, True);
      DeleteFile(ExpandConstant('{app}\.env'));
      DeleteFile(ExpandConstant('{app}\config\user_presets.json'));
      DeleteFile(ExpandConstant('{app}\config\ui_background.json'));
      DeleteFile(ExpandConstant('{app}\ui\styles\current_theme.txt'));
      RemoveDir(ExpandConstant('{app}\config'));
      RemoveDir(ExpandConstant('{app}'));
    end;
  end;
end;
