; Netlab Windows x64 installer (Inno Setup 6)
; Build prerequisites:
;   1) python -m PyInstaller --clean --noconfirm netlab.spec
;   2) ISCC.exe tools\packaging\netlab.iss
; Output: dist\installer\NetLab-Setup-3.20.2-win-x64.exe
;
; User data locations are deliberately outside {app} and are never removed:
;   %APPDATA%\Netlab\NetlabDesktop\window.json   (window state)
;   %USERPROFILE%\.netlab\plugin_data\             (plugin data)
;   project folders chosen by the user
; An upgrade with the same AppId keeps the existing install directory and settings.

#define AppName "Netlab"
#define AppVersion "3.20.2"
#define AppPublisher "Netlab"
#define AppId "{{8E4B6C2A-7D31-4F5A-9C6E-2B7A1D0F3A55}"
#define AppExeName "netlab.exe"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
OutputDir=..\..\dist\installer
OutputBaseFilename=NetLab-Setup-{#AppVersion}-win-x64
SetupIconFile=..\..\tools\packaging\netlab.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion=3.20.2.0
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoDescription={#AppName} Desktop Installer
VersionInfoCompany={#AppPublisher}

[Languages]
Name: "chinesesimp"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加快捷方式"; Languages: chinesesimp
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts"; Languages: english

[Files]
Source: "..\..\dist\netlab\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"; Languages: chinesesimp
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"; Languages: english
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "启动 {#AppName}"; WorkingDir: "{app}"; Languages: chinesesimp; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; WorkingDir: "{app}"; Languages: english; Flags: nowait postinstall skipifsilent
