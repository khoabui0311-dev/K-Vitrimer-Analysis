#ifndef AppVersion
  #error AppVersion required
#endif
[Setup]
AppId={{D813580A-C48A-4FAF-9F52-13F15B742C32}
AppName=VitriFit 2 Preview
AppVersion={#AppVersion}
AppVerName=VitriFit 2.1 Owner Preview ({#AppVersion})
UninstallDisplayName=VitriFit 2.1 Owner Preview ({#AppVersion})
VersionInfoVersion=2.1.0.3
VersionInfoProductTextVersion={#AppVersion}
InfoBeforeFile=OWNER_PREVIEW_2.1.txt
AppPublisher=Vo Khoa Bui
DefaultDirName={localappdata}\Programs\VitriFit2-Preview
DefaultGroupName=VitriFit 2 Preview
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=VitriFit_2.1_OwnerPreview_Setup_x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\desktop\VitriFit2Desktop.exe
DisableProgramGroupPage=yes
CloseApplications=yes

[Files]
Source: "..\dist\VitriFit2\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "OWNER_PREVIEW_2.1.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\source-commit.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; The separate test library keeps the default library of VitriFit 2 Preview out of the test.
Name: "{group}\VitriFit 2.1 Owner Preview (separate test library)"; Filename: "{app}\desktop\VitriFit2Desktop.exe"; Parameters: "--data-dir ""{%USERPROFILE}\VitriFit-2.1-Owner-Test"""; WorkingDir: "{app}"
Name: "{group}\VitriFit 2 Preview"; Filename: "{app}\desktop\VitriFit2Desktop.exe"; WorkingDir: "{app}"
Name: "{group}\VitriFit 2 Preview (browser compatibility mode)"; Filename: "{app}\VitriFit2.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\desktop\VitriFit2Desktop.exe"; Parameters: "--data-dir ""{%USERPROFILE}\VitriFit-2.1-Owner-Test"""; Description: "Launch VitriFit 2.1 with a separate test library"; Flags: nowait postinstall skipifsilent
