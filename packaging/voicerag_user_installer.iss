; VoiceRag Zero-Admin Per-User Installer (Inno Setup 6)
; Installs read-only application files into %LOCALAPPDATA%\VoiceRag\App
; All mutable databases, Qdrant storage, uploads, logs, and .env stay in %LOCALAPPDATA%\VoiceRag\

#define MyAppName "VoiceRag"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "VoiceRag"
#define SourceBundleDir "..\dist\VoiceRag-Portable"

[Setup]
AppId={{8F9D4A1E-5E7B-4B9E-A3D8-1C2E3F4A5B6C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\VoiceRag\App
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=VoiceRag-User-Setup
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
DisableDirPage=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceBundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Start VoiceRag"; Filename: "{app}\Start-VoiceRag.bat"; WorkingDir: "{app}"
Name: "{group}\Stop VoiceRag"; Filename: "{app}\Stop-VoiceRag.bat"; WorkingDir: "{app}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Start VoiceRag"; Filename: "{app}\Start-VoiceRag.bat"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Start-VoiceRag.bat"; Description: "Launch VoiceRag now"; Flags: postinstall nowait skipifsilent unchecked
