; Inno Setup 6 Script for Personal AI Desktop Assistant (M11)
; Produces self-contained Windows installer: PersonalAI-Setup-0.1.0.exe

#define MyAppName "Personal AI Desktop Assistant"
#define MyAppShortName "PersonalAI"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Personal AI Team"
#define MyAppURL "https://github.com/example/personal-ai-assistant"
#define MyAppExeName "PersonalAI.exe"

[Setup]
; Basic Application Info
AppId={{9B7E35E4-47FA-4A2B-8C61-5975A9C03F1E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

; Per-User Installation (Zero UAC administrative rights needed)
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#MyAppShortName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes

; Output and Compression
OutputDir=..\dist
OutputBaseFilename=PersonalAI-Setup-{#MyAppVersion}
SetupIconFile=..\assets\icons\app.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

; Architectural Requirements
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startmenuicon"; Description: "Create Start Menu shortcut"; GroupDescription: "{cm:AdditionalIcons}"
Name: "runonstartup"; Description: "Start Personal AI automatically when Windows starts"; GroupDescription: "Windows Integration"; Flags: unchecked

[Files]
Source: "..\dist\PersonalAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Note: User databases and settings in %LOCALAPPDATA%\PersonalAI are managed at runtime and never overwritten by installer.

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startmenuicon
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"; Tasks: startmenuicon
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Optional autorun on Windows login
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppShortName}"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: runonstartup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
