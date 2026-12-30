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
var
  ModelPage: TInputOptionWizardPage;

procedure InitializeWizard;
begin
  { Voice recognition model: the same choice the first-run wizard (step 5) offers.
    Keep the sizes and the recommendation in sync with SPEECH_MODELS in
    curator\curator.py. The models are NOT bundled: this installer is the same
    size whichever one is picked - the size shown is the one-time download on
    first use (into the user's Hugging Face cache). }
  ModelPage := CreateInputOptionPage(wpSelectTasks,
    'Voice recognition model',
    'Which model should Curator use to turn your voice into text?',
    'Curator recognises speech on this PC - no account, no cloud. The model is downloaded once, the first time Curator listens, so this installer is the same size whichever one you pick. The sizes below are that one-time download. You can change this later in the app (Setup, or the first-run wizard).',
    True, False);
  ModelPage.Add('tiny.en  -  ~75 MB download  -  fastest (~0.3 s)  -  RECOMMENDED: best fit for short commands');
  ModelPage.Add('base.en  -  ~140 MB download  -  ~2x slower  -  copes better with noise and names');
  ModelPage.Add('small.en  -  ~465 MB download  -  ~4x slower  -  most accurate, heavy for short commands');
  ModelPage.Values[0] := True;   { tiny.en is the recommended default }
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigPath: String;
  Model: String;
  Choice: Integer;
begin
  if CurStep <> ssPostInstall then exit;
  { Remember a non-default choice for the first launch: the default (tiny.en) is
    already what config.example.json sets, so nothing is written for it. Silent
    installs write nothing, and an existing config.json is never touched
    (upgrades keep the user's settings). }
  if WizardSilent() then exit;
  Choice := ModelPage.SelectedValueIndex;
  if Choice = 1 then
    Model := 'base.en'
  else if Choice = 2 then
    Model := 'small.en'
  else
    exit;
  ConfigPath := ExpandConstant('{app}\curator\config.json');
  if FileExists(ConfigPath) then exit;
  SaveStringToFile(ConfigPath,
    '{"local_stt": {"enabled": true, "model": "' + Model + '"}}' + #13#10, False);
end;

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
