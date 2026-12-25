; Per-user setup of the VitriFit 3 test build. Its own id and folder, so VitriFit 2 stays as it is.
#ifndef AppVersion
  #error AppVersion required
#endif
[Setup]
AppId={{7C1F2B7E-6D0B-4E0B-9C57-3A7B2E9D41F3}
AppName=VitriFit 3 (test build)
AppVersion={#AppVersion}
AppPublisher=Vo Khoa Bui
DefaultDirName={localappdata}\Programs\VitriFit3-Test
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
InfoBeforeFile=TEST_BUILD.txt
SetupIconFile=..\desktop_v2\native\VitriFit.ico
OutputDir=..\dist
OutputBaseFilename=VitriFit3_Test_Setup_x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\VitriFit3.exe
DisableProgramGroupPage=yes
DisableDirPage=yes
CloseApplications=yes

[InstallDelete]
; Files of the build before must not stay beside the new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\VitriFit3\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "TEST_BUILD.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\source-commit.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\VitriFit 3 (test build)"; Filename: "{app}\VitriFit3.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\VitriFit 3 (test build)"; Filename: "{app}\VitriFit3.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\VitriFit3.exe"; Description: "Start VitriFit 3"; Flags: nowait postinstall skipifsilent
