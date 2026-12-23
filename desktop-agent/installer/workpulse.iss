; Installer for the WorkPulse agent. Build it with installer/build.ps1 on Windows.
#ifndef AppVersion
  #error Pass the version with /DAppVersion=1.2.3
#endif

[Setup]
AppId={{6F0B7C0E-6B0B-4C55-9E0B-5C0C5B1C7A41}
AppName=WorkPulse Agent
AppVersion={#AppVersion}
AppPublisher=WorkPulse AI
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\WorkPulse
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\artifacts\installer
OutputBaseFilename=WorkPulseAgent-{#AppVersion}
SetupIconFile=..\src\WorkPulse.Agent.Windows\workpulse.ico
UninstallDisplayIcon={app}\WorkPulseAgent.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
; An update closes the running agent in order and starts it again afterwards.
CloseApplications=yes
RestartApplications=yes

[Messages]
WelcomeLabel2=This installs the WorkPulse agent on this computer.%n%nThe agent shows an icon next to the clock while it runs. It records nothing until the computer is linked, and it shows what is recorded before that happens.
FinishedLabel=Setup has installed the WorkPulse agent. It starts when you sign in to Windows.%n%nWorkPulse opens now and shows what your organization wants to record. Nothing is recorded before you agree.

[Files]
Source: "..\artifacts\publish\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
#ifdef Updates
Source: "update-task.xml"; DestDir: "{app}"; Flags: ignoreversion
Source: "start-task.xml"; DestDir: "{app}"; Flags: ignoreversion
#endif

[Icons]
Name: "{autoprograms}\WorkPulse"; Filename: "{app}\WorkPulseAgent.exe"

[Registry]
; An ordinary startup entry. Windows lists it under Settings, Apps, Startup.
Root: HKLM; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
  ValueName: "WorkPulse"; ValueData: """{app}\WorkPulseAgent.exe"" --startup"; Flags: uninsdeletevalue

[Run]
#ifdef Updates
; Windows looks for a signed update when the computer starts, and every four hours. An employee sees both
; tasks in the Task Scheduler under WorkPulse.
Filename: "{sys}\schtasks.exe"; Parameters: "/Create /F /TN WorkPulse\Update /XML ""{app}\update-task.xml"""; Flags: runhidden
Filename: "{sys}\schtasks.exe"; Parameters: "/Create /F /TN WorkPulse\Start /XML ""{app}\start-task.xml"""; Flags: runhidden
#endif
; A file from the web application has a link at its end. The agent reads it there, as the user who started setup.
Filename: "{app}\WorkPulseAgent.exe"; Parameters: "--setup ""{srcexe}"""; Description: "Open WorkPulse now"; \
  Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallDelete]
Type: filesandordirs; Name: "{autopf}\WorkPulse Updates"

[UninstallRun]
#ifdef Updates
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN WorkPulse\Update"; Flags: runhidden; RunOnceId: "UpdateTask"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN WorkPulse\Start"; Flags: runhidden; RunOnceId: "StartTask"
#endif
; The agent of this user stops in order. Agents of other signed-in users can only be ended.
Filename: "{app}\WorkPulseAgent.exe"; Parameters: "--quit"; RunOnceId: "Quit"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM WorkPulseAgent.exe"; Flags: runhidden; RunOnceId: "End"
