#ifndef AppVersion
  #error AppVersion required
#endif
[Setup]
AppId={{D813580A-C48A-4FAF-9F52-13F15B742C32}
AppName=VitriFit 2 Preview
AppVersion={#AppVersion}
AppPublisher=Vo Khoa Bui
DefaultDirName={localappdata}\Programs\VitriFit2-Preview
DefaultGroupName=VitriFit 2 Preview
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=VitriFit2_Preview_Setup_x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\desktop\VitriFit2Desktop.exe
DisableProgramGroupPage=yes
CloseApplications=yes

[Files]
Source: "..\dist\VitriFit2\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\VitriFit 2 Preview"; Filename: "{app}\desktop\VitriFit2Desktop.exe"; WorkingDir: "{app}"
Name: "{group}\VitriFit 2 Preview (browser compatibility mode)"; Filename: "{app}\VitriFit2.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\desktop\VitriFit2Desktop.exe"; Description: "Launch VitriFit 2 Preview"; Flags: nowait postinstall skipifsilent
