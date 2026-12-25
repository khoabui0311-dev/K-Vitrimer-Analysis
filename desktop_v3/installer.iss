; Per-user setup of VitriFit 3. Its own id and folder, so VitriFit 2 stays as it is. The id is that of the test build, which it replaces.
#ifndef AppVersion
  #error AppVersion required
#endif
[Setup]
AppId={{7C1F2B7E-6D0B-4E0B-9C57-3A7B2E9D41F3}
AppName=VitriFit 3
AppVersion={#AppVersion}
AppPublisher=Vo Khoa Bui
DefaultDirName={localappdata}\Programs\VitriFit3
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
InfoBeforeFile=ABOUT.txt
SetupIconFile=..\desktop_v2\native\VitriFit.ico
OutputDir=..\dist
OutputBaseFilename=VitriFit3_Setup_x64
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
; The test build, by the names of its own files. Anything else in its folder stays.
Type: filesandordirs; Name: "{localappdata}\Programs\VitriFit3-Test\_internal"
Type: files; Name: "{localappdata}\Programs\VitriFit3-Test\VitriFit3.exe"
Type: files; Name: "{localappdata}\Programs\VitriFit3-Test\TEST_BUILD.txt"
Type: files; Name: "{localappdata}\Programs\VitriFit3-Test\source-commit.txt"
Type: files; Name: "{localappdata}\Programs\VitriFit3-Test\unins000.*"
Type: dirifempty; Name: "{localappdata}\Programs\VitriFit3-Test"
Type: files; Name: "{autoprograms}\VitriFit 3 (test build).lnk"
Type: files; Name: "{autodesktop}\VitriFit 3 (test build).lnk"

[Files]
Source: "..\dist\VitriFit3\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "ABOUT.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\source-commit.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\VitriFit 3"; Filename: "{app}\VitriFit3.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\VitriFit 3"; Filename: "{app}\VitriFit3.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\VitriFit3.exe"; Description: "Start VitriFit 3"; Flags: nowait postinstall skipifsilent
