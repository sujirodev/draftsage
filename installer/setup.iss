; Copyright (C) 2026 Matheus Alves
; SPDX-License-Identifier: GPL-3.0-only
;
; Instalador do draftsage (spec 04). Inno Setup 7.1.1, por maquina, x64.
; Compilar (ver scripts/build-installer.ps1):
;   ISCC.exe /DPayloadDir=<dir> /DOutputDirectory=<dir> /DMyAppVersion=<x.y.z> installer\setup.iss
; Payload (spec 04 4.6): daemon\ (onedir do PyInstaller), draftsage-core.dll,
; draftsage-boot.dll, panel\ (index.js, manifest.json), config.default.toml, licenses\.
;
; Silencioso: setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS="injector,sources,autostart"
;   tarefas: injector | pengu | nomode (exclusivas), sources, autostart.
; Desinstalacao silenciosa: unins000.exe /VERYSILENT /SUPPRESSMSGBOXES [/PURGEDATA]

#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif
#ifndef PayloadDir
  #define PayloadDir "..\build\payload"
#endif
#ifndef OutputDirectory
  #define OutputDirectory "..\build\installer"
#endif

[Setup]
AppId={{CF5A0285-7FA7-4B47-99B5-81A56B54F78C}
AppName=draftsage
AppVersion={#MyAppVersion}
AppVerName=draftsage {#MyAppVersion}
AppPublisher=Matheus Alves
AppCopyright=Copyright (C) 2026 Matheus Alves
VersionInfoProductName=draftsage
VersionInfoTextVersion={#MyAppVersion}
VersionInfoProductTextVersion={#MyAppVersion}
VersionInfoDescription=Instalador do draftsage
; Caminhos fixos: o boot so aceita ponteiro dentro de C:\Program Files\draftsage\versions (C-05).
DefaultDirName={commonpf64}\draftsage
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
PrivilegesRequired=admin
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Nunca fechar o client do League pelo Restart Manager: DLL em uso e renomeada (MoveAside).
CloseApplications=no
RestartApplications=no
LicenseFile=policy-pt-BR.txt
InfoBeforeFile=..\PRIVACY.md
SetupIconFile=..\daemon\src\draftsage\launcher\icon.ico
UninstallDisplayIcon={app}\daemon\draftsage.exe
UninstallDisplayName=draftsage
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir={#OutputDirectory}
OutputBaseFilename=draftsage-{#MyAppVersion}-setup
UsePreviousTasks=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "injector"; Description: "Ativar o injetor do draftsage (altera o registro: valor Debugger do LeagueClientUx.exe em Image File Execution Options)"; GroupDescription: "Painel dentro do client do League:"; Flags: exclusive
Name: "pengu"; Description: "Usar o Pengu Loader ja instalado (copia o painel para a pasta de plugins do Pengu e devolve o registro ao Pengu)"; GroupDescription: "Painel dentro do client do League:"; Flags: exclusive unchecked
Name: "nomode"; Description: "Nao mexer no client agora (da para ligar o injetor depois, pela bandeja)"; GroupDescription: "Painel dentro do client do League:"; Flags: exclusive unchecked
Name: "sources"; Description: "Buscar builds e estatisticas em servicos de terceiros (Lolalytics, OP.GG, Mobalytics, Meraki). Desmarcado, o draftsage nao consulta esses servicos (Data Dragon e CommunityDragon continuam sendo usados para dados e imagens do jogo)"; GroupDescription: "Privacidade:"
Name: "autostart"; Description: "Iniciar o draftsage com o Windows"; GroupDescription: "Inicializacao:"

[InstallDelete]
Type: filesandordirs; Name: "{app}\daemon"
Type: files; Name: "{app}\draftsage-boot.dll.old-*"
Type: files; Name: "{app}\versions\{#MyAppVersion}\draftsage-core.dll.old-*"
Type: files; Name: "{commonappdata}\draftsage\draftsage-boot.dll.old-*"

[Files]
Source: "{#PayloadDir}\daemon\*"; DestDir: "{app}\daemon"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#PayloadDir}\draftsage-core.dll"; DestDir: "{app}\versions\{#MyAppVersion}"; Flags: ignoreversion
Source: "{#PayloadDir}\panel\*"; DestDir: "{app}\versions\{#MyAppVersion}\panel"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#PayloadDir}\draftsage-boot.dll"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\draftsage-boot.dll"; DestDir: "{commonappdata}\draftsage"; Flags: ignoreversion
Source: "{#PayloadDir}\config.default.toml"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PayloadDir}\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\draftsage"; Filename: "{app}\daemon\draftsage.exe"; Comment: "Daemon e icone na bandeja do draftsage"

[Run]
; Passos por usuario (config, ponteiro do injetor, HKCU Run): o instalador nao grava HKCU nem
; %LOCALAPPDATA% direto (spec 04 ADR-11). BeforeInstall ajusta o IFEO antes.
Filename: "{app}\daemon\draftsage-cli.exe"; Parameters: "setup-user --mode {code:ModeParam} --sources {code:OnOff|sources} --autostart {code:OnOff|autostart}"; StatusMsg: "Configurando o draftsage para o seu usuario..."; BeforeInstall: ApplyIfeo; Flags: runhidden runasoriginaluser waituntilterminated
; O daemon nunca roda elevado (RNF-01): o explorer.exe abre o programa com o token da sessao,
; mesmo quando o setup foi iniciado ja elevado (caso em que runasoriginaluser nao tem efeito).
Filename: "{win}\explorer.exe"; Parameters: """{app}\daemon\draftsage.exe"""; Description: "Iniciar o draftsage agora"; Flags: postinstall nowait runasoriginaluser

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
Type: filesandordirs; Name: "{commonappdata}\draftsage"

[Code]
const
  IfeoKey = 'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe';
  OwnKey = 'SOFTWARE\draftsage';
  DaemonMutex = 'Local\draftsage-daemon';

function OurDebugger: String;
begin
  Result := 'rundll32 "' + ExpandConstant('{commonappdata}\draftsage\draftsage-boot.dll') + '", #6000';
end;

function ReadDebugger(var Value: String): Boolean;
begin
  Result := RegQueryStringValue(HKLM64, IfeoKey, 'Debugger', Value) and (Trim(Value) <> '');
end;

function IsOurs(Value: String): Boolean;
begin
  Result := CompareText(Trim(Value), OurDebugger) = 0;
end;

{ Caminho entre as primeiras aspas do valor (a DLL do rundll32). }
function DllOf(Value: String): String;
var
  P: Integer;
begin
  Result := '';
  P := Pos('"', Value);
  if P = 0 then Exit;
  Value := Copy(Value, P + 1, Length(Value));
  P := Pos('"', Value);
  if P > 0 then Result := Copy(Value, 1, P - 1);
end;

{ IFEO so por reg.exe (escrita direta por API em IFEO dispara heuristica de antivirus). }
function Reg(Params: String): Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\reg.exe'), Params, '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  Log(Format('reg.exe %s -> %d', [Params, Code]));
end;

function SetDebugger(Value: String): Boolean;
begin
  StringChangeEx(Value, '"', '\"', True);
  Result := Reg('add "HKLM\' + IfeoKey + '" /v Debugger /t REG_SZ /d "' + Value + '" /f /reg:64');
end;

{ Liga o nosso boot e guarda o Debugger de outro programa (ex.: Pengu) para a desinstalacao. }
procedure ActivateIfeo;
var
  Current: String;
begin
  if ReadDebugger(Current) and not IsOurs(Current) then
  begin
    RegWriteStringValue(HKLM64, OwnKey, 'IfeoBackup', Current);
    Log('Backup do Debugger anterior: ' + Current);
  end;
  if not SetDebugger(OurDebugger) then
    Log('Falha ao gravar o IFEO');
end;

{ So mexe no valor se for o nosso: volta o backup (se a DLL dele existir) ou apaga (C-04). }
procedure RestoreIfeo;
var
  Current, Backup: String;
begin
  if not (ReadDebugger(Current) and IsOurs(Current)) then Exit;
  if RegQueryStringValue(HKLM64, OwnKey, 'IfeoBackup', Backup) and (Trim(Backup) <> '')
     and FileExists(DllOf(Backup)) then
  begin
    if SetDebugger(Backup) then
      Log('IFEO restaurado do backup: ' + Backup);
  end
  else
  begin
    Reg('delete "HKLM\' + IfeoKey + '" /v Debugger /f /reg:64');
    RegDeleteKeyIfEmpty(HKLM64, IfeoKey);
    Log('IFEO: valor do draftsage removido');
  end;
end;

procedure ApplyIfeo;
begin
  if WizardIsTaskSelected('injector') then
    ActivateIfeo
  else if WizardIsTaskSelected('pengu') then
    RestoreIfeo;
end;

function ModeParam(Param: String): String;
begin
  if WizardIsTaskSelected('injector') then
    Result := 'injector'
  else if WizardIsTaskSelected('pengu') then
    Result := 'pengu'
  else
    Result := 'keep';
end;

function OnOff(Task: String): String;
begin
  if WizardIsTaskSelected(Task) then Result := 'on' else Result := 'off';
end;

{ DLL carregada pelo client aberto nao pode ser sobrescrita nem apagada, mas pode ser movida
  no mesmo volume. Vai para a pasta Temp do Windows e uma copia volta na hora para o lugar:
  o IFEO e o ponteiro nunca apontam para um arquivo ausente, mesmo se o setup falhar ou for
  cancelado antes do [Files], e a copia nao esta em uso, entao o [Files] a sobrescreve. O
  original e apagado agora ou, se em uso, no proximo reinicio. A remocao agendada nao pode
  ficar nas pastas instaladas: o Inno recusa instalar por cima dela. }
procedure MoveAside(FileName, Tag: String);
var
  Old: String;
  InTemp: Boolean;
begin
  if not FileExists(FileName) then Exit;
  Old := ExpandConstant('{win}\Temp\draftsage-') + Tag + '-' + ExtractFileName(FileName) + '.old-' +
    GetDateTimeString('yyyymmddhhnnss', #0, #0);
  InTemp := RenameFile(FileName, Old);
  if not InTemp then
  begin
    { Outro volume: renomeia no lugar; o proximo setup apaga ([InstallDelete]). }
    Old := FileName + '.old-' + GetDateTimeString('yyyymmddhhnnss', #0, #0);
    if not RenameFile(FileName, Old) then Exit;
  end;
  if not CopyFile(Old, FileName, False) then
    Log('Falha ao repor a copia de ' + FileName);
  if not DeleteFile(Old) and InTemp then
    RestartReplace(Old, '');
  Log('Afastado: ' + Old);
end;

procedure MoveAsideBinaries;
begin
  MoveAside(ExpandConstant('{commonappdata}\draftsage\draftsage-boot.dll'), 'programdata');
  MoveAside(ExpandConstant('{app}\draftsage-boot.dll'), 'app');
  MoveAside(ExpandConstant('{app}\versions\{#MyAppVersion}\draftsage-core.dll'), 'app');
end;

{ Pasta do boot: dono Administradores e DACL protegida (SYSTEM e Administradores total,
  Users leitura), para ninguem sem admin plantar DLL ao lado do boot (mesmo que o
  scripts/injector-common.ps1 Protect-BootDir). }
procedure ProtectBootDir;
var
  Dir: String;
  Code: Integer;
begin
  Dir := ExpandConstant('{commonappdata}\draftsage');
  ForceDirectories(Dir);
  Exec(ExpandConstant('{sys}\icacls.exe'), '"' + Dir + '" /setowner *S-1-5-32-544 /T /C /Q', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\icacls.exe'), '"' + Dir + '" /reset /Q', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\icacls.exe'), '"' + Dir + '" /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F *S-1-5-32-545:(OI)(CI)RX /Q', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Log(Format('icacls %s -> %d', [Dir, Code]));
end;

{ Pede para o daemon desta sessao sair (evento nomeado) e espera o mutex sumir. }
function StopDaemon: Boolean;
var
  Cli: String;
  Code, I: Integer;
begin
  Cli := ExpandConstant('{app}\daemon\draftsage-cli.exe');
  if FileExists(Cli) then
    Exec(Cli, 'stop --timeout 20', '', SW_HIDE, ewWaitUntilTerminated, Code);
  for I := 1 to 20 do
  begin
    if not CheckForMutexes(DaemonMutex) then
    begin
      Result := True;
      Exit;
    end;
    Sleep(500);
  end;
  Result := not CheckForMutexes(DaemonMutex);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not StopDaemon then
    Result := 'O draftsage ainda esta aberto. Feche pelo icone na bandeja (Sair) e tente de novo.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    ProtectBootDir;
    MoveAsideBinaries;
  end;
end;

function InitializeUninstall: Boolean;
begin
  Result := True;
  if not StopDaemon then
  begin
    SuppressibleMsgBox('O draftsage ainda esta aberto. Feche pelo icone na bandeja (Sair) e tente de novo.', mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

function PurgeRequested: Boolean;
begin
  Result := Pos('/PURGEDATA', Uppercase(GetCmdTail)) > 0;
  if not Result and not UninstallSilent then
    Result := MsgBox('Apagar tambem as suas configuracoes, cache e logs em ' +
      ExpandConstant('{localappdata}\draftsage') + ' e a chave da Anthropic salva no ' +
      'Gerenciador de Credenciais?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Cli, Params: String;
  Code: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    { Limpeza por usuario (HKCU Run, ponteiro, painel no Pengu e, se pedido, os dados).
      ExecAsOriginalUser nao existe na desinstalacao: roda como o usuario do desinstalador. }
    Cli := ExpandConstant('{app}\daemon\draftsage-cli.exe');
    Params := 'uninstall-cleanup';
    if PurgeRequested then Params := Params + ' --purge';
    if FileExists(Cli) then
      Exec(Cli, Params, '', SW_HIDE, ewWaitUntilTerminated, Code);
    { Primeiro o registro, depois os arquivos: o IFEO nunca aponta para um boot apagado. }
    RestoreIfeo;
    RegDeleteKeyIncludingSubkeys(HKLM64, OwnKey);
    MoveAsideBinaries;
  end;
end;
