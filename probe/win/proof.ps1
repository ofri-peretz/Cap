param([string]$App, [string]$Out, [string]$Phases = "signin,start,editor")
. "$PSScriptRoot\lib.ps1"
New-Item -ItemType Directory -Force $Out | Out-Null
$report = Join-Path $Out "report.txt"
function Log($m) { $line = "[{0}] {1}" -f (Get-Date -Format HH:mm:ss), $m; Add-Content $report $line; Write-Host $line }

function NewProfile($name, $extra = "") {
    $dir = Join-Path $env:RUNNER_TEMP "dlp-$name"
    Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force "$dir\recordings", "$dir\logs" | Out-Null
    $store = '{"general_settings":{"serverUrl":"https://cap.so","hasCompletedOnboarding":true,"hasCompletedStartup":true,"enableNotifications":false,"enableTelemetry":false,"recordingCountdown":0}' + $extra + '}'
    [IO.File]::WriteAllText("$dir\store", $store)
    return $dir
}

function Launch($dir, $argsList = @(), $envs = @{}) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $App
    foreach ($a in $argsList) { $psi.ArgumentList.Add($a) }
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $false
    $psi.Environment["CAP_GPUI_APP_DATA_DIR"] = $dir
    $psi.Environment["CAP_GPUI_RECORDINGS_DIR"] = "$dir\recordings"
    $psi.Environment["CAP_GPUI_LOG_DIR"] = "$dir\logs"
    $psi.Environment["CAP_GPUI_NO_TRAY"] = "1"
    $psi.Environment["RUST_LOG"] = "cap_gpui=info"
    foreach ($k in $envs.Keys) { $psi.Environment[$k] = $envs[$k] }
    return [System.Diagnostics.Process]::Start($psi)
}

function SendLink($dir, $url) {
    $p = Launch $dir @($url)
    $p.WaitForExit(15000) | Out-Null
}

function Auth($dir) {
    $s = Get-Content "$dir\store" -Raw | ConvertFrom-Json
    if ($s.auth -and $s.auth.user_id) { return $s.auth.user_id } else { return "" }
}

function ActionLink($obj) {
    $json = $obj | ConvertTo-Json -Compress -Depth 6
    return "cap-desktop://action?value=" + [Uri]::EscapeDataString($json)
}

function CaptureBrowserUrl($since) {
    $f = "$env:RUNNER_TEMP\opened.txt"
    if (Test-Path $f) { $u = Get-Content $f | Where-Object { $_ -match "session/request" } | Select-Object -Last 1; if ($u) { return $u.Trim('"') } }
    foreach ($p in (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "session/request" })) {
        $m = [regex]::Match($p.CommandLine, 'https://[^ "]+session/request[^ "]*')
        if ($m.Success) { return $m.Value }
    }
    return $null
}

$token = $env:DL_PROOF_SESSION
$expectedUser = $env:DL_PROOF_USER

if ($Phases -match "signin") {
    Log "== sign-in"
    New-Item -Force -Path "HKCU:\Software\Classes\https\shell\open\command" | Out-Null
    $handler = "cmd.exe /c echo %1>>`"$env:RUNNER_TEMP\opened.txt`""
    Set-ItemProperty -Path "HKCU:\Software\Classes\https\shell\open\command" -Name "(default)" -Value $handler
    Remove-Item -Recurse -Force "HKCU:\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice" -ErrorAction SilentlyContinue

    $P = NewProfile "signin"
    $app = Launch $P @() @{ CAP_GPUI_AUTO_SETTINGS = "general" }
    Start-Sleep 20
    Shot "$Out\signin-1-settings.png"
    DumpTree $app.Id "$Out\signin-uia.txt"
    $btn = FindByName $app.Id "^(Sign In|Click to sign in)$"
    if (-not $btn) { Log "sign-in button not found in UIA tree"; } else { Log ("pressed sign-in via " + (Press $btn)) }
    $url = WaitFor 30 { CaptureBrowserUrl }
    Get-Process msedge, chrome -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    if (-not $url) { Log "FAIL no browser URL captured"; Shot "$Out\signin-2-nourl.png" } else {
        $u = [Uri]$url
        $q = [System.Web.HttpUtility]::ParseQueryString($u.Query)
        $port = $q["port"]; $state = $q["state"]
        Log ("browser URL host={0} path={1} platform={2} port={3} state_len={4}" -f $u.Host, $u.AbsolutePath, $q["platform"], $port, $state.Length)

        foreach ($forged in @("", "&state=wrong-state-value-000000")) {
            $code = & curl.exe -s -o NUL -w "%{http_code}" "http://127.0.0.1:$port/?type=api_key&api_key=forged-key&user_id=forged-user$forged"
            Log ("forged loopback state='{0}' -> {1}; signed in as '{2}'" -f ($forged -replace '&state=', ''), $code, (Auth $P))
        }
        foreach ($forged in @("", "&state=wrong-state-value-000000")) {
            SendLink $P "cap-desktop://signin?type=api_key&api_key=forged-key&user_id=forged-user$forged"
            Start-Sleep 3
            Log ("forged deep link state='{0}' -> signed in as '{1}'" -f ($forged -replace '&state=', ''), (Auth $P))
        }

        $req = "https://cap.so/api/desktop/session/request?type=api_key&port=$port&platform=desktop&state=$state"
        $page = & curl.exe -s -H "Cookie: __Secure-next-auth.session-token=$token; next-auth.session-token=$token" $req
        $m = [regex]::Match($page, 'cap-desktop://signin\?[^"\\]+')
        if (-not $m.Success) { Log "FAIL redirect page had no deep link" } else {
            $deep = $m.Value -replace '\\u0026', '&' -replace '&amp;', '&'
            $dq = [System.Web.HttpUtility]::ParseQueryString(([Uri]$deep).Query)
            Log ("cap.so deep link carries state={0}" -f ($dq["state"] -eq $state))
            SendLink $P $deep
            $who = WaitFor 20 { $a = Auth $P; if ($a) { $a } }
            Log ("real deep link -> signed in as expected user: {0}" -f ($who -eq $expectedUser))
        }
    }
    Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep 2
}

if ($Phases -match "start") {
    Log "== start link"
    $saved = ',"recording_settings":{"micName":"Saved Mic","cameraId":null}'
    $P = NewProfile "start" $saved
    $app = Launch $P
    Start-Sleep 15
    $before = (Get-Content "$P\store" -Raw | ConvertFrom-Json).recording_settings.micName
    $target = $env:DL_PROOF_WINDOW
    $link = ActionLink @{ start_recording = @{ capture_mode = @{ window = $target }; camera = $null; mic_label = $null; capture_system_audio = $false; mode = "studio" } }

    SendLink $P $link
    $dlg = WaitFor 20 { FindByName $app.Id "^Start recording$" }
    Shot "$Out\start-1-confirm.png"
    DumpTree $app.Id "$Out\start-uia.txt"
    Log ("confirm dialog shown: {0}" -f [bool]$dlg)
    $cancel = FindByName $app.Id "^Cancel$"
    if ($cancel) { Log ("cancel via " + (Press $cancel)) }
    Start-Sleep 4
    $after = (Get-Content "$P\store" -Raw | ConvertFrom-Json).recording_settings.micName
    $projects = @(Get-ChildItem "$P\recordings" -Filter *.cap -ErrorAction SilentlyContinue).Count
    Log ("after cancel: projects={0} saved mic unchanged={1} ('{2}')" -f $projects, ($after -eq $before), $after)

    SendLink $P $link
    $dlg = WaitFor 20 { FindByName $app.Id "^Start recording$" }
    Log ("confirm dialog shown again: {0}" -f [bool]$dlg)
    if ($dlg) { Log ("start via " + (Press $dlg)) }
    $warn = WaitFor 15 { FindByName $app.Id "^Record without microphone$" }
    Shot "$Out\start-2-no-mic-check.png"
    Log ("no-mic check shown after confirm: {0}" -f [bool]$warn)
    if ($warn) { Log ("record without mic via " + (Press $warn)) }
    $proj = WaitFor 30 { Get-ChildItem "$P\recordings" -Filter *.cap -ErrorAction SilentlyContinue | Select-Object -First 1 }
    Start-Sleep 6
    Shot "$Out\start-3-recording.png"
    SendLink $P (ActionLink "stop_recording")
    Start-Sleep 10
    if ($proj) {
        $meta = Get-Content (Join-Path $proj.FullName "recording-meta.json") -Raw -ErrorAction SilentlyContinue
        $mp4 = @(Get-ChildItem $proj.FullName -Recurse -Include *.mp4, *.m4s -ErrorAction SilentlyContinue | Measure-Object -Sum Length)
        Log ("recording made: {0} media bytes={1} status={2}" -f $proj.Name, $mp4.Sum, ([regex]::Match($meta, '"status":\{[^}]*\}|"status":"[^"]*"').Value))
        Copy-Item $proj.FullName "$env:RUNNER_TEMP\local-bundle.cap" -Recurse -Force
    } else { Log "FAIL no recording after confirm" }
    Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep 2
}

if ($Phases -match "editor") {
    Log "== open editor"
    $P = NewProfile "editor"
    $app = Launch $P
    Start-Sleep 15
    $bundle = "$env:RUNNER_TEMP\local-bundle.cap"
    $wins0 = @(AppElements $app.Id | Where-Object { $_.Current.ControlType.ProgrammaticName -eq "ControlType.Window" }).Count

    $share = "\\127.0.0.1\" + ($bundle.Substring(0, 1)) + "$" + $bundle.Substring(2)
    Log ("UNC path reachable from this box: {0}" -f (Test-Path (Join-Path $share "recording-meta.json")))
    Get-SmbConnection -ErrorAction SilentlyContinue | Remove-SmbConnection -Force -ErrorAction SilentlyContinue
    foreach ($remote in @($share, "\\?\UNC\127.0.0.1\" + ($bundle.Substring(0, 1)) + "$" + $bundle.Substring(2), "//127.0.0.1/" + ($bundle.Substring(0, 1)) + "$" + ($bundle.Substring(2) -replace '\\', '/'))) {
        SendLink $P (ActionLink @{ open_editor = @{ project_path = $remote } })
        Start-Sleep 6
        $smb = @(Get-SmbConnection -ErrorAction SilentlyContinue | Where-Object { $_.ServerName -eq "127.0.0.1" }).Count
        $wins = @(AppElements $app.Id | Where-Object { $_.Current.ControlType.ProgrammaticName -eq "ControlType.Window" }).Count
        Log ("UNC open_editor {0}: new windows={1} smb sessions to host={2}" -f ($remote -replace '[A-Za-z]:\\.*|[A-Za-z]\$.*', '...'), ($wins - $wins0), $smb)
    }
    Shot "$Out\editor-1-after-unc.png"
    SendLink $P (ActionLink @{ open_editor = @{ project_path = $bundle } })
    $opened = WaitFor 30 { $w = @(AppElements $app.Id | Where-Object { $_.Current.ControlType.ProgrammaticName -eq "ControlType.Window" }).Count; if ($w -gt $wins0) { $w } }
    Start-Sleep 5
    Shot "$Out\editor-2-local.png"
    Log ("local bundle open_editor: editor window opened={0}" -f [bool]$opened)
    Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue
}
Log "done"
