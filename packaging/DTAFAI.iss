#define MyAppVersion "2.1.1"
[Setup]
AppId={{4A73A51A-0C49-4DA8-9B28-084E32C92D84}
AppName=DTAFAI
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\DTAFAI
DefaultGroupName=DTAFAI
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=DTAFAI-Setup
SetupIconFile=..\dtafai\data\DTAFAI.ico
UninstallDisplayIcon={app}\DTAFAI.exe
Compression=lzma2
SolidCompression=yes
[Tasks]
Name: desktopicon; Description: "Create a Desktop shortcut"; Flags: unchecked
[Files]
Source: "..\dist\DTAFAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\DTAFAI"; Filename: "{app}\DTAFAI.exe"
Name: "{autodesktop}\DTAFAI"; Filename: "{app}\DTAFAI.exe"; Tasks: desktopicon
