param([string]$App, [string]$Out, [string]$Phases = "signin,start,editor")
. "$PSScriptRoot\lib.ps1"
New-Item -ItemType Directory -Force $Out | Out-Null
$report = Join-Path $Out "report.txt"
function Log($m) { $line = "[{0}] {1}" -f (Get-Date -Format HH:mm:ss), $m; Add-Content $report $line; Write-Host $line }

function NewProfile($name, $extra = "", $server = "https://cap.so") {
    $dir = Join-Path $env:RUNNER_TEMP "dlp-$name"
    Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force "$dir\recordings", "$dir\logs" | Out-Null
    $store = '{"general_settings":{"serverUrl":"' + $server + '","hasCompletedOnboarding":true,"hasCompletedStartup":true,"enableNotifications":false,"enableTelemetry":false,"recordingCountdown":0}' + $extra + '}'
    [IO.File]::WriteAllText("$dir\store", $store)
    return $dir
}

function KillAll { Get-Process cap-gpui -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep 3 }

function Launch($dir, $argsList = @(), $envs = @{}) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $App
    foreach ($a in $argsList) { $psi.ArgumentList.Add($a) }
    $psi.UseShellExecute = $false
    $psi.Environment["CAP_GPUI_APP_DATA_DIR"] = $dir
    $psi.Environment["CAP_GPUI_RECORDINGS_DIR"] = "$dir\recordings"
    $psi.Environment["CAP_GPUI_LOG_DIR"] = "$dir\logs"
    $psi.Environment["CAP_GPUI_NO_TRAY"] = "1"
    $psi.Environment["RUST_LOG"] = "cap_gpui=info"
    foreach ($k in $envs.Keys) { $psi.Environment[$k] = $envs[$k] }
    $psi.RedirectStandardError = $true
    $psi.RedirectStandardOutput = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $log = "$dir\app.log"
    $p.add_OutputDataReceived({ param($s, $e) if ($e.Data) { [IO.File]::AppendAllText($log, $e.Data + "`n") } }.GetNewClosure())
    $p.add_ErrorDataReceived({ param($s, $e) if ($e.Data) { [IO.File]::AppendAllText($log, $e.Data + "`n") } }.GetNewClosure())
    $p.BeginOutputReadLine(); $p.BeginErrorReadLine()
    return $p
}

function SendLink($dir, $url) {
    $p = Launch $dir @($url)
    $p.WaitForExit(15000) | Out-Null
    Start-Sleep 2
}

function Auth($dir) {
    $s = Get-Content "$dir\store" -Raw | ConvertFrom-Json
    if ($s.auth -and $s.auth.user_id) { return $s.auth.user_id } else { return "" }
}

function ActionLink($obj) {
    $json = $obj | ConvertTo-Json -Compress -Depth 6
    return "cap-desktop://action?value=" + [Uri]::EscapeDataString($json)
}

function AppLog($dir, $pattern) { if (Test-Path "$dir\app.log") { Select-String -Path "$dir\app.log" -Pattern $pattern -SimpleMatch | Select-Object -Last 1 | ForEach-Object { $_.Line -replace '\x1b\[[0-9;]*m', '' } } }

function Windows($procIds) {
    $list = @()
    foreach ($w in [WinList]::Get()) { if ($procIds -contains $w.Pid) { $list += $w } }
    return $list
}

Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public class WinInfo { public int Pid; public IntPtr Handle; public string Title; public int X; public int Y; public int W; public int H; public override string ToString() { return string.Format("{0}|{1}|{2},{3} {4}x{5}", Pid, Title, X, Y, W, H); } }
public static class WinList {
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    public static List<WinInfo> Get() {
        var list = new List<WinInfo>();
        EnumWindows((h, l) => {
            if (!IsWindowVisible(h)) return true;
            int pid; GetWindowThreadProcessId(h, out pid);
            var sb = new StringBuilder(256); GetWindowText(h, sb, 256);
            RECT r; GetWindowRect(h, out r);
            list.Add(new WinInfo { Pid = pid, Handle = h, Title = sb.ToString(), X = r.L, Y = r.T, W = r.R - r.L, H = r.B - r.T });
            return true;
        }, IntPtr.Zero);
        return list;
    }
}
public static class Keys {
    [StructLayout(LayoutKind.Sequential)] public struct KEYBDINPUT { public ushort wVk; public ushort wScan; public uint dwFlags; public uint time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Explicit, Size = 40)] public struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KEYBDINPUT ki; }
    [DllImport("user32.dll")] static extern uint SendInput(uint n, INPUT[] i, int s);
    public static void Press(ushort vk) {
        var a = new INPUT[2];
        a[0].type = 1; a[0].ki.wVk = vk;
        a[1].type = 1; a[1].ki.wVk = vk; a[1].ki.dwFlags = 2;
        SendInput(2, a, Marshal.SizeOf(typeof(INPUT)));
    }
}
"@

function CapIds { @(Get-Process cap-gpui -ErrorAction SilentlyContinue | ForEach-Object { $_.Id }) }
function LogWindows($tag) { foreach ($w in (Windows (CapIds))) { Log ("  window {0}: {1}" -f $tag, $w) } }

function FindDialogButton($pattern) {
    foreach ($id in (CapIds)) { $b = FindByName $id $pattern; if ($b) { return $b } }
    return $null
}

$seenFile = "$env:RUNNER_TEMP\seen.txt"
Remove-Item $seenFile -ErrorAction SilentlyContinue
$server = Start-Process python -ArgumentList @("$PSScriptRoot\recorder.py", $seenFile) -PassThru -WindowStyle Hidden
Start-Sleep 2

$token = $env:DL_PROOF_SESSION
$expectedUser = $env:DL_PROOF_USER
$SERVER = "http://127.0.0.1:47555"

if ($Phases -match "signin") {
    Log "== sign-in"
    KillAll
    $P = NewProfile "signin" "" $SERVER
    $null = Launch $P @() @{ CAP_GPUI_AUTO_SETTINGS = "general" }
    Start-Sleep 20
    LogWindows "settings"
    $settings = Windows (CapIds) | Sort-Object { $_.W * $_.H } -Descending | Select-Object -First 1
    Shot "$Out\signin-1-settings.png"
    $x = $settings.X + 113; $y = $settings.Y + $settings.H - 28
    Log "clicking Sign In at $x,$y"
    [Inp]::Click($x, $y)
    $req = WaitFor 40 {
        $hit = $null
        if (Test-Path $seenFile) { $hit = Get-Content $seenFile | Where-Object { $_ -match "session/request" } | Select-Object -Last 1 }
        if (-not $hit) {
            foreach ($pr in (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "session/request" })) {
                $mm = [regex]::Match($pr.CommandLine, '/api/desktop/session/request[^ "]*'); if ($mm.Success) { $hit = $mm.Value }
            }
        }
        $hit
    }
    Start-Sleep 2
    Get-Process msedge, chrome -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Shot "$Out\signin-2-pending.png"
    if (-not $req) { Log "FAIL sign-in request never reached the server" } else {
        $q = [System.Web.HttpUtility]::ParseQueryString(([Uri]("http://x" + $req)).Query)
        $port = $q["port"]; $state = $q["state"]
        Log ("browser opened session/request platform={0} port={1} state_len={2}" -f $q["platform"], $port, $state.Length)
        foreach ($forged in @("", "&state=wrong-state-value-000000")) {
            $code = & curl.exe -s -o NUL -w "%{http_code}" "http://127.0.0.1:$port/?type=api_key&api_key=forged-key&user_id=forged-user$forged"
            Log ("forged loopback state='{0}' -> {1}; signed in as '{2}'" -f ($forged -replace '&state=', ''), $code, (Auth $P))
        }
        foreach ($forged in @("", "&state=wrong-state-value-000000")) {
            SendLink $P "cap-desktop://signin?type=api_key&api_key=forged-key&user_id=forged-user$forged"
            Log ("forged deep link state='{0}' -> signed in as '{1}'" -f ($forged -replace '&state=', ''), (Auth $P))
        }
        $page = & curl.exe -s -H "Cookie: next-auth.session-token=$token" "https://cap.so/api/desktop/session/request?type=api_key&port=$port&platform=desktop&state=$state"
        $m = [regex]::Match(($page -join "`n"), 'cap-desktop://signin\?[^"\\<]+')
        if (-not $m.Success) { Log "FAIL cap.so page had no deep link" } else {
            $deep = $m.Value -replace '\\u0026', '&' -replace '&amp;', '&'
            $dq = [System.Web.HttpUtility]::ParseQueryString(([Uri]$deep).Query)
            Log ("cap.so deep link echoes state: {0}" -f ($dq["state"] -eq $state))
            SendLink $P $deep
            $who = WaitFor 20 { $a = Auth $P; if ($a) { $a } }
            Log ("real deep link via second instance -> signed in as expected user: {0}" -f ($who -eq $expectedUser))
        }
    }
    KillAll
}

if ($Phases -match "start") {
    Log "== start link"
    KillAll
    $P = NewProfile "start" ',"recording_settings":{"micName":"Saved Mic","cameraId":null}'
    $null = Launch $P
    Start-Sleep 15
    $before = (Get-Content "$P\store" -Raw | ConvertFrom-Json).recording_settings.micName
    $link = ActionLink @{ start_recording = @{ capture_mode = @{ window = $env:DL_PROOF_WINDOW }; camera = $null; mic_label = $null; capture_system_audio = $false; mode = "studio" } }

    SendLink $P $link
    Start-Sleep 4
    Shot "$Out\start-1-after-link.png"
    LogWindows "after-link"
    $dlg = FindDialogButton "^Start recording$"
    $recNow = @(Get-ChildItem "$P\recordings" -Filter *.cap -ErrorAction SilentlyContinue).Count
    Log ("after link: confirm dialog button found={0}; projects already={1}" -f [bool]$dlg, $recNow)
    if ($dlg) {
        $c = FindDialogButton "^Cancel$"
        if ($c) { Log ("cancel via " + (Press $c)) } else { [Keys]::Press(0x1B); Log "cancel via escape" }
        Start-Sleep 4
        $after = (Get-Content "$P\store" -Raw | ConvertFrom-Json).recording_settings.micName
        Log ("after cancel: projects={0} saved mic unchanged={1}" -f @(Get-ChildItem "$P\recordings" -Filter *.cap -ErrorAction SilentlyContinue).Count, ($after -eq $before))
        SendLink $P $link
        Start-Sleep 4
        $dlg = FindDialogButton "^Start recording$"
        Log ("confirm shown again: {0}" -f [bool]$dlg)
        if ($dlg) { Log ("start via " + (Press $dlg)) }
        Start-Sleep 5
        Shot "$Out\start-2-no-mic-check.png"
        LogWindows "no-mic"
        $main = Windows (CapIds) | Where-Object { $_.W -lt 500 -and $_.H -gt 300 } | Select-Object -First 1
        if ($main) {
            $x = $main.X + [int]($main.W / 2); $y = $main.Y + 256
            Log "clicking Record without microphone at $x,$y"
            [Inp]::Click($x, $y)
        }
    }
    $proj = WaitFor 30 { Get-ChildItem "$P\recordings" -Filter *.cap -ErrorAction SilentlyContinue | Select-Object -First 1 }
    Start-Sleep 6
    Shot "$Out\start-3-recording.png"
    SendLink $P (ActionLink "stop_recording")
    Start-Sleep 10
    if ($proj) {
        $meta = Get-Content (Join-Path $proj.FullName "recording-meta.json") -Raw -ErrorAction SilentlyContinue
        $bytes = (Get-ChildItem $proj.FullName -Recurse -File | Measure-Object -Sum Length).Sum
        Log ("recording made: bytes={0} status={1}" -f $bytes, ([regex]::Match($meta, '"status":\s*(\{[^}]*\}|"[^"]*")').Groups[1].Value))
        Copy-Item $proj.FullName "$env:RUNNER_TEMP\share\local-bundle.cap" -Recurse -Force
    } else { Log "no recording made" }
    Log ("app log: " + (AppLog $P "recording finished"))
    KillAll
}

if ($Phases -match "editor") {
    Log "== open editor"
    KillAll
    $P = NewProfile "editor"
    $null = Launch $P
    Start-Sleep 15
    $bundle = "$env:RUNNER_TEMP\share\local-bundle.cap"
    Log ("local bundle exists: {0}" -f (Test-Path "$bundle\recording-meta.json"))
    $n0 = @(Windows (CapIds)).Count
    $unc1 = "\\127.0.0.1\dlshare\local-bundle.cap"
    $unc2 = "\\?\UNC\127.0.0.1\dlshare\local-bundle.cap"
    $unc3 = "//127.0.0.1/dlshare/local-bundle.cap"
    foreach ($remote in @($unc1, $unc2, $unc3)) {
        Get-SmbConnection -ErrorAction SilentlyContinue | Remove-SmbConnection -Force -Confirm:$false -ErrorAction SilentlyContinue
        $sess0 = @(Get-SmbSession -ErrorAction SilentlyContinue).Count
        SendLink $P (ActionLink @{ open_editor = @{ project_path = $remote } })
        Start-Sleep 6
        $sess = @(Get-SmbSession -ErrorAction SilentlyContinue).Count
        $conn = @(Get-SmbConnection -ErrorAction SilentlyContinue | Where-Object { $_.ServerName -eq "127.0.0.1" }).Count
        $n = @(Windows (CapIds)).Count
        Log ("open_editor {0}: new windows={1} smb connections from client={2} server sessions {3}->{4}" -f $remote, ($n - $n0), $conn, $sess0, $sess)
        Log ("  app log: " + (AppLog $P "deep link"))
        $n0 = $n
    }
    Shot "$Out\editor-1-after-unc.png"
    SendLink $P (ActionLink @{ open_editor = @{ project_path = $bundle } })
    Start-Sleep 15
    Shot "$Out\editor-2-local.png"
    Log ("local bundle open_editor: editor log line: " + (AppLog $P "editor window opened"))
    KillAll
}
Log "done"
Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
