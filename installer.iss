; build.bat and the release workflow pass the version in with /DAppVersion=x.y.z
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppName=Storage Cleaner
AppVersion={#AppVersion}
AppPublisher=FlandyKumara
DefaultDirName={autopf}\Storage Cleaner
DefaultGroupName=Storage Cleaner
OutputDir=dist
OutputBaseFilename=StorageCleaner-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\StorageCleaner.exe
LicenseFile=LICENSE

[Files]
Source: "dist\StorageCleaner.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Storage Cleaner"; Filename: "{app}\StorageCleaner.exe"
Name: "{autodesktop}\Storage Cleaner"; Filename: "{app}\StorageCleaner.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Run]
Filename: "{app}\StorageCleaner.exe"; Description: "Open Storage Cleaner"; Flags: postinstall nowait skipifsilent
