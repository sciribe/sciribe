; The Windows installer (PLAN.md Phase 12), made with Inno Setup 6:
;     iscc packaging\windows\sciribe.iss
; Installs for the current user only (no administrator rights) in
; %LOCALAPPDATA%\Programs\Sciribe, with a Start menu entry and an uninstaller. Installs
; Microsoft's WebView2 runtime (which draws Sciribe's window) when it is missing.

#define Version "0.1.1"
#define Root "..\.."

[Setup]
AppId={{2FCBDCBF-BBBA-4D07-906D-16CE8E814E7C}
AppName=Sciribe
AppVersion={#Version}
AppVerName=Sciribe {#Version}
AppPublisher=Quantile AS
AppPublisherURL=https://sciribe.org
AppSupportURL=https://sciribe.org
VersionInfoVersion={#Version}
VersionInfoCompany=Quantile AS
VersionInfoDescription=Sciribe installer
DefaultDirName={autopf}\Sciribe
DefaultGroupName=Sciribe
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile={#Root}\packaging\icons\sciribe.ico
UninstallDisplayIcon={app}\Sciribe.exe
UninstallDisplayName=Sciribe
OutputDir={#Root}\build\release
OutputBaseFilename=Sciribe-{#Version}-windows-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#Root}\build\dist\Sciribe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Root}\build\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView2

[InstallDelete]
; An earlier version's files, so that nothing old is left beside the new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Sciribe"; Filename: "{app}\Sciribe.exe"
Name: "{autodesktop}\Sciribe"; Filename: "{app}\Sciribe.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 (draws Sciribe's window)..."; Check: NeedsWebView2; Flags: waituntilterminated
Filename: "{app}\Sciribe.exe"; Description: "Open Sciribe"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Key = '\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

// WebView2 is part of Windows 11 and of most Windows 10 computers; installed when missing.
function NeedsWebView2: Boolean;
begin
  Result := not (HasVersion(HKLM, 'SOFTWARE\WOW6432Node' + WebView2Key)
    or HasVersion(HKLM, 'SOFTWARE' + WebView2Key)
    or HasVersion(HKCU, 'Software' + WebView2Key));
end;
