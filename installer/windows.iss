; The Windows installer, see build.py. It needs no administrator: everything goes into the folder of the user.
; An update runs it silently with /WAITPID (the PaneChorus that has to end first), /AGAIN (the program to start afterwards) and /ARGS.

[Setup]
AppId={{6E0B4C0B-6B1F-4C0E-9C55-3F1B1C7D0A52}
AppName=PaneChorus
AppVersion={#Version}
AppVerName=PaneChorus {#Version}
AppPublisher=PaneChorus
AppPublisherURL=https://github.com/Arnav123-s/PaneChorus
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\PaneChorus
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename=PaneChorus-setup
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\PaneChorus.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Such as a copy that another AI app started to hand over tasks: it would keep the files busy.
CloseApplications=force
RestartApplications=no

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"

[InstallDelete]
; Nothing of the last version may stay between the parts of the new one.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#App}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\PaneChorus"; Filename: "{app}\PaneChorus.exe"
Name: "{autodesktop}\PaneChorus"; Filename: "{app}\PaneChorus.exe"; Tasks: desktopicon; Check: not IsUpdate

[Run]
Filename: "{app}\PaneChorus.exe"; Description: "Open PaneChorus"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM PaneChorus.exe"; Flags: runhidden; RunOnceId: "StopPaneChorus"

[Code]
function OpenProcess(Access: LongWord; Inherit: LongBool; Id: LongWord): THandle; external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: LongWord): LongWord; external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): LongBool; external 'CloseHandle@kernel32.dll stdcall';

function IsUpdate(): Boolean;
begin
  Result := ExpandConstant('{param:AGAIN|}') <> '';
end;

function InitializeSetup(): Boolean;
var
  Old: THandle;
begin
  Old := OpenProcess($00100000, False, StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0));
  if Old <> 0 then
  begin
    WaitForSingleObject(Old, 30000);
    CloseHandle(Old);
  end;
  Result := True;
end;

{ Also if it could not install: then the version from before starts again. }
procedure DeinitializeSetup();
var
  Code: Integer;
begin
  if IsUpdate() then
    Exec(ExpandConstant('{param:AGAIN|}'), ExpandConstant('{param:ARGS|}'), '', SW_SHOWNORMAL, ewNoWait, Code);
end;
