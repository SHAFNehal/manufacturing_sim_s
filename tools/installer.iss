[Setup]
AppName=Manufacturing Simulator (Small)
AppVersion=2.2.0a1
DefaultDirName={localappdata}\ManufacturingSimulator
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SimulatorSetup
Compression=lzma
[Files]
Source: "..\dist\Manufacturing Simulator\*"; DestDir: "{app}"; Flags: recursesubdirs
[Icons]
Name: "{userprograms}\Manufacturing Simulator"; Filename: "{app}\Manufacturing Simulator.exe"
Name: "{userdesktop}\Manufacturing Simulator"; Filename: "{app}\Manufacturing Simulator.exe"
