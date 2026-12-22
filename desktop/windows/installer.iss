; Installeur Windows de Clipdeck (Inno Setup 6). Généré par build.py :
;   iscc /DAppVersion=0.2.0 /DSourceDir=...\dist\Clipdeck /DOutputDir=...\release windows\installer.iss
; Installation par utilisateur : aucun droit administrateur requis.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8C4E2B7A-6F1D-4C9B-9E2A-3D5F7A1B2C40}
AppName=Clipdeck
AppVersion={#AppVersion}
AppPublisher=Clipdeck
DefaultDirName={localappdata}\Programs\Clipdeck
DefaultGroupName=Clipdeck
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=Clipdeck-{#AppVersion}-Windows-Setup
SetupIconFile={#SourceDir}\..\..\build\icons\icon.ico
UninstallDisplayIcon={app}\Clipdeck.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Clipdeck"; Filename: "{app}\Clipdeck.exe"
Name: "{autodesktop}\Clipdeck"; Filename: "{app}\Clipdeck.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Clipdeck.exe"; Description: "{cm:LaunchProgram,Clipdeck}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Les vidéos (Vidéos\Clipdeck) et la base (AppData\Local\Clipdeck) sont conservées volontairement
Type: filesandordirs; Name: "{app}"
