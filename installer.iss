[Setup]
AppName=MeetScribe
AppVersion=1.0.0
AppPublisher=MeetScribe
DefaultDirName={localappdata}\MeetScribe
DefaultGroupName=MeetScribe
UninstallDisplayName=MeetScribe
OutputDir=installer_output
OutputBaseFilename=MeetScribeSetup
Compression=lzma2/ultra64
SolidCompression=yes
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
WizardStyle=modern

[Files]
Source: "dist\MeetScribe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MeetScribe"; Filename: "{app}\MeetScribe.exe"
Name: "{autodesktop}\MeetScribe"; Filename: "{app}\MeetScribe.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Run]
Filename: "{app}\MeetScribe.exe"; Description: "Launch MeetScribe"; Flags: nowait postinstall skipifsilent
