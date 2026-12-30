; Curator - Inno Setup installer script.
; Built by .github/workflows/installer.yml:
;   ISCC.exe /DAppVersion=1.1.1 installer\curator.iss
; Per-user install (no admin prompt) into %LocalAppData%\Programs\Curator.
; Self-contained: ..\build\python is a portable Python 3.11 (python-build-standalone)
; with Curator's packages already installed, so installing is only a file copy:
; no system Python, no pip, no internet needed. Layout matches the repo
; (curator\ next to VERSION), so auto-update works.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

#define AppName "Curator"
#define AppPublisher "PacketL0st"
#define AppURL "https://github.com/PacketL0st/Curator"

[Setup]
AppId={{6E0B7C2E-3E4F-4D2A-9B5A-7C1F4A9D2B10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=Curator-Setup-{#AppVersion}
SetupIconFile=..\curator\branding\curator.ico
UninstallDisplayIcon={app}\curator\branding\curator.ico
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
; The app itself (never config.json / tokens / appearance / snapshots - those
; belong to the user and are created by the app or the setup wizard).
Source: "..\curator\curator.py"; DestDir: "{app}\curator"; Flags: ignoreversion
Source: "..\curator\curator_gui.py"; DestDir: "{app}\curator"; Flags: ignoreversion
Source: "..\curator\listen_py.py"; DestDir: "{app}\curator"; Flags: ignoreversion
Source: "..\curator\setup_wizard.py"; DestDir: "{app}\curator"; Flags: ignoreversion
Source: "..\curator\config.example.json"; DestDir: "{app}\curator"; Flags: ignoreversion
Source: "..\curator\mic-check.ps1"; DestDir: "{app}\curator"; Flags: ignoreversion
Source: "..\curator\branding\*"; DestDir: "{app}\curator\branding"; Flags: ignoreversion recursesubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\SETUP.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\GUIDE.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\COMMANDS.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
; Ready-to-run Python + Curator's packages (built in CI, see installer.yml).
Source: "..\build\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\curator\curator_gui.py"""; WorkingDir: "{app}\curator"; IconFilename: "{app}\curator\branding\curator.ico"; Comment: "Curator - voice control for Spotify"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\curator\curator_gui.py"""; WorkingDir: "{app}\curator"; IconFilename: "{app}\curator\branding\curator.ico"; Comment: "Curator - voice control for Spotify"; Tasks: desktopicon
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\curator\curator_gui.py"""; WorkingDir: "{app}\curator"; Description: "Launch Curator (its setup wizard asks for your Spotify Client ID)"; Flags: postinstall nowait skipifsilent

[InstallDelete]
; clean up after older installers that created a .venv via install.ps1
Type: filesandordirs; Name: "{app}\.venv"
Type: files; Name: "{app}\install.ps1"
Type: files; Name: "{app}\install.log"

[UninstallDelete]
; the bundled runtime (incl. runtime __pycache__ files) and app caches
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\curator\__pycache__"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Cmd: String;
begin
  { stop a running Curator (window, tray or setup wizard) from this folder so
    the old files (e.g. a previous .venv) can be replaced cleanly }
  Cmd := '-NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like ''' +
         ExpandConstant('{app}') + '\*'' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Cmd, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
