#ifndef AppName
  #define AppName "ADBRUN"
#endif
#ifndef AppVersion
  #error "AppVersion must be provided by build_release.py"
#endif
#define AppPublisher "ADBRUN"
#define AppExeName "ADBRUN.exe"
#define BuildRoot "."
#define DistDir BuildRoot + "\dist\ADBRUN"
#define IconFile BuildRoot + "\favicon.ico"

[Setup]
AppId={{6A223F7D-5C4D-47DF-9B80-3DE17F87BFF8}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\{#AppName}
; 首次安装保留目录选择页，后续升级默认沿用上次安装目录并跳过该页面。
DisableDirPage=auto
UsePreviousAppDir=yes
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#BuildRoot}\installer-dist
OutputBaseFilename={#AppName}-{#AppVersion}-Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional tasks:"; Flags: unchecked

[Files]
; 安装包不携带用户快捷指令数据，由用户在本地新建或导入 JSON。
; 排除 _internal 下残留的 terminal_app JSON，升级时才不会重新种回去。
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "logs\*,_internal\terminal_app\*.json"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
