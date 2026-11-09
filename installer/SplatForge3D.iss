; Inno Setup script for SplatForge3D
; Build the app first (python build.py runs both steps), or manually:
;   pyinstaller main.spec --noconfirm --clean
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=1.1.0 installer\SplatForge3D.iss
;
; Everything the app needs (Python runtime, PyTorch + CUDA libraries,
; Gaussian Splatting CUDA kernels, COLMAP, FFmpeg, Qt) is inside
; dist\SplatForge3D, so the user only runs the installer.
; The NVIDIA display driver cannot be bundled; it is only needed for normal
; mode, the slow mode runs on the CPU alone.
;
; Optional: put Microsoft's vc_redist.x64.exe in installer\redist\ and it
; will be installed silently when the VC++ runtime is missing.

#include "common.iss"

#define DistDir "..\dist\SplatForge3D"

[Setup]
AppId={#AppIdValue}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppName}
AppMutex={#AppMutexName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=Output
OutputBaseFilename={#AppName}-Setup
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
; torch + CUDA is several GB: split into setup.exe + .bin slices
Compression=lzma2/fast
SolidCompression=no
DiskSpanning=yes
; GitHub Releases menolak file 2 GiB ke atas
DiskSliceSize=2000000000

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifexist "redist\vc_redist.x64.exe"
Source: "redist\vc_redist.x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
#ifexist "redist\vc_redist.x64.exe"
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /quiet /norestart"; \
    StatusMsg: "Installing Microsoft Visual C++ runtime..."; Check: NeedsVCRedist; Flags: waituntilterminated
#endif
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
function NeedsVCRedist: Boolean;
begin
  Result := not FileExists(ExpandConstant('{sys}\msvcp140.dll')) or
            not FileExists(ExpandConstant('{sys}\vcruntime140_1.dll'));
end;

function InitializeSetup: Boolean;
begin
  Result := True;
  // nvcuda.dll ships with the NVIDIA driver; without it only slow mode works
  if not FileExists(ExpandConstant('{sys}\nvcuda.dll')) then
    SuppressibleMsgBox(
      'VGA NVIDIA tidak terdeteksi.' #13#10 #13#10 +
      'SplatForge3D tetap dapat dipakai dalam Mode Lambat (hanya CPU). ' +
      'Untuk Mode Normal dibutuhkan VGA NVIDIA (GTX 10xx / RTX atau lebih baru, ' +
      'disarankan 6 GB VRAM) dengan driver terbaru dari nvidia.com.',
      mbInformation, MB_OK, IDOK);
end;
