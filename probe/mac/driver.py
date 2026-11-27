#!/usr/bin/env python3
"""macOS real-app proof for the desktop link changes. Runs under CapRigLauncher."""
import http.server, json, os, re, shutil, subprocess, sys, threading, time, urllib.parse, urllib.request

APP = os.environ.get("DL_APP", os.path.expanduser("~/work/deeplink/CapDL.app"))
BUNDLE = "so.cap.desktop.dlprobe"
OUT = sys.argv[1]
PHASES = sys.argv[2].split(",")
TOOLS = os.environ.get("DL_TOOLS", os.path.expanduser("~/caprig/tools"))
TOKEN = open(os.environ.get("DL_TOKEN_FILE", os.path.expanduser("~/work/deeplink/token"))).read().strip()
EXPECTED = "crh3z4apcjda9wq"
os.makedirs(OUT, exist_ok=True)
REPORT = open(os.path.join(OUT, "report.txt"), "a")


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    REPORT.write(line + "\n")
    REPORT.flush()


def run(*args, **kw):
    try:
        return subprocess.run(list(args), capture_output=True, text=True, timeout=kw.pop("timeout", 30), **kw)
    except subprocess.TimeoutExpired:
        log(f"timeout: {args[0]}")
        return subprocess.CompletedProcess(args, 124, "", "")


def shot(name):
    path = os.path.join(OUT, name + ".png")
    run("screencapture", "-x", path)
    return path


def scale():
    out = run("osascript", "-l", "JavaScript", "-e", "ObjC.import('AppKit'); $.NSScreen.mainScreen.backingScaleFactor").stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 1.0


def find_text(path, needle, exact=False):
    out = run(os.path.join(TOOLS, "ocrfind"), path, needle).stdout
    hits = []
    for line in out.splitlines():
        parts = line.split("\t", 3)
        if len(parts) < 4:
            continue
        x, y, text = float(parts[0]), float(parts[1]), parts[3]
        if exact and text.strip().lower() != needle.lower():
            continue
        hits.append((x, y, text.strip()))
    return hits, out


def click_text(name, needle, exact=False, tries=20):
    for _ in range(tries):
        path = shot(name)
        hits, raw = find_text(path, needle, exact)
        if hits:
            s = scale()
            x, y, text = hits[-1]
            run(os.path.join(TOOLS, "click"), str(x / s), str(y / s))
            return text
        time.sleep(1)
    log(f"ocr did not find {needle!r}; last ocr: {raw[:300]!r}")
    return None


def visible(name, needle, tries=15):
    for _ in range(tries):
        path = shot(name)
        hits, _ = find_text(path, needle)
        if hits:
            return True
        time.sleep(1)
    return False


class Recorder(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        Recorder.seen.append(self.path)
        body = b"<html><body>ok</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 47555), Recorder)
threading.Thread(target=server.serve_forever, daemon=True).start()
SERVER = "http://127.0.0.1:47555"


def profile(name, extra=None, server_url=SERVER):
    d = os.path.join(OUT, "p-" + name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "recordings"))
    os.makedirs(os.path.join(d, "logs"))
    store = {"general_settings": {"serverUrl": server_url, "hasCompletedOnboarding": True, "hasCompletedStartup": True,
                                  "enableNotifications": False, "enableTelemetry": False, "recordingCountdown": 0}}
    store.update(extra or {})
    json.dump(store, open(os.path.join(d, "store"), "w"))
    return d


def launch(d, env=None):
    envs = dict(os.environ)
    envs.update({"CAP_GPUI_APP_DATA_DIR": d, "CAP_GPUI_RECORDINGS_DIR": d + "/recordings", "CAP_GPUI_LOG_DIR": d + "/logs",
                 "CAP_GPUI_NO_TRAY": "1", "RUST_LOG": "cap_gpui=info"})
    envs.update(env or {})
    logf = open(os.path.join(d, "app.log"), "ab")
    subprocess.Popen([APP + "/Contents/MacOS/cap-gpui"], env=envs, stdout=logf, stderr=logf, stdin=subprocess.DEVNULL)
    time.sleep(12)


def quit_app():
    run("pkill", "-f", "CapDL.app/Contents/MacOS/cap-gpui")
    time.sleep(3)


def send(url):
    run("open", "-b", BUNDLE, url)
    time.sleep(3)


def auth(d):
    s = json.load(open(os.path.join(d, "store")))
    return (s.get("auth") or {}).get("user_id", "")


def http_code(url):
    return run("curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", url).stdout


def capture_request():
    for _ in range(40):
        hits = [p for p in Recorder.seen if "session/request" in p]
        if hits:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(hits[-1]).query)
            return q.get("port", [""])[0], q.get("state", [""])[0], q.get("platform", [""])[0]
        time.sleep(0.5)
    return None, None, None


def cap_so(port, state, platform):
    url = f"https://cap.so/api/desktop/session/request?type=api_key&port={port}&platform={platform}&state={state}"
    r = run("curl", "-s", "-D", "-", "-H", f"Cookie: next-auth.session-token={TOKEN}", url)
    return r.stdout


def action(value):
    return "cap-desktop://action?value=" + urllib.parse.quote(json.dumps(value))


def start_sign_in(d, tag):
    Recorder.seen.clear()
    launch(d, {"CAP_GPUI_AUTO_SETTINGS": "general"})
    clicked = click_text(f"{tag}-1-settings", "Sign In", exact=True)
    log(f"{tag}: clicked {clicked!r}")
    port, state, platform = capture_request()
    for browser in ("Safari", "Google Chrome", "Microsoft Edge"):
        run("killall", browser)
    log(f"{tag}: browser opened session/request platform={platform} port={port} state_len={len(state or '')}")
    return port, state


if "signin" in PHASES:
    log("== sign-in, deep link path")
    d = profile("signin-deep")
    port, state = start_sign_in(d, "signin-deep")
    if port:
        for forged in ["", "&state=wrong-state-value-000000"]:
            code = http_code(f"http://127.0.0.1:{port}/?type=api_key&api_key=forged-key&user_id=forged-user{forged}")
            log(f"forged loopback state={forged.replace('&state=', '')!r} -> {code}; signed in as {auth(d)!r}")
        for forged in ["", "&state=wrong-state-value-000000"]:
            send(f"cap-desktop://signin?type=api_key&api_key=forged-key&user_id=forged-user{forged}")
            log(f"forged deep link state={forged.replace('&state=', '')!r} -> signed in as {auth(d)!r}")
        page = cap_so(port, state, "desktop")
        m = re.search(r'cap-desktop://signin\?[^"<]+', page)
        if m:
            deep = m.group(0).replace("\\u0026", "&").replace("&amp;", "&")
            q = urllib.parse.parse_qs(urllib.parse.urlparse(deep).query)
            log(f"cap.so deep link echoes state: {q.get('state', [''])[0] == state}")
            send(deep)
            for _ in range(20):
                if auth(d):
                    break
                time.sleep(0.5)
            log(f"real deep link -> signed in as expected user: {auth(d) == EXPECTED}")
        else:
            log("FAIL cap.so page had no deep link")
    quit_app()

    log("== sign-in, loopback path")
    d = profile("signin-loop")
    port, state = start_sign_in(d, "signin-loop")
    if port:
        head = cap_so(port, state, "web")
        loc = re.search(r"(?im)^location:\s*(\S+)", head)
        target = loc.group(1) if loc else ""
        q = urllib.parse.parse_qs(urllib.parse.urlparse(target).query)
        log(f"cap.so redirect to loopback echoes state: {q.get('state', [''])[0] == state}")
        log(f"real loopback callback -> {http_code(target)}")
        for _ in range(20):
            if auth(d):
                break
            time.sleep(0.5)
        log(f"loopback -> signed in as expected user: {auth(d) == EXPECTED}")
    quit_app()

if "start" in PHASES:
    log("== start link")
    screen = run("osascript", "-l", "JavaScript", "-e", "ObjC.import('AppKit'); $.NSScreen.mainScreen.localizedName.js").stdout.strip()
    log(f"screen name {screen!r}")
    d = profile("start", {"recording_settings": {"micName": "Saved Mic", "cameraId": None}}, "https://cap.so")
    launch(d)
    link = action({"start_recording": {"capture_mode": {"screen": screen}, "camera": None, "mic_label": None,
                                       "capture_system_audio": False, "mode": "studio"}})
    send(link)
    log(f"confirm dialog shown: {visible('start-1-confirm', 'A link wants to start a recording')}")
    log(f"cancel clicked: {click_text('start-1b', 'Cancel', exact=True)!r}")
    time.sleep(3)
    s = json.load(open(os.path.join(d, "store")))
    projects = [p for p in os.listdir(os.path.join(d, "recordings")) if p.endswith(".cap")]
    log(f"after cancel: projects={len(projects)} micName={(s.get('recording_settings') or {}).get('micName')!r}")
    send(link)
    log(f"confirm shown again: {visible('start-2-confirm', 'A link wants to start a recording')}")
    log(f"start clicked: {click_text('start-2b', 'Start recording', exact=True)!r}")
    log(f"no-mic check shown: {visible('start-3-nomic', 'Record without microphone')}")
    log(f"record without mic clicked: {click_text('start-3b', 'Record without microphone')!r}")
    time.sleep(8)
    shot("start-4-recording")
    send(action("stop_recording"))
    time.sleep(10)
    shot("start-5-stopped")
    for p in os.listdir(os.path.join(d, "recordings")):
        full = os.path.join(d, "recordings", p)
        size = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(full) for f in fs)
        meta = open(os.path.join(full, "recording-meta.json")).read() if os.path.exists(os.path.join(full, "recording-meta.json")) else ""
        st = re.search(r'"status":\s*(\{[^}]*\}|"[^"]*")', meta)
        log(f"recording {p} bytes={size} status={st.group(1) if st else '?'}")
        shutil.copytree(full, os.path.join(OUT, "local-bundle.cap"), dirs_exist_ok=True)
    quit_app()

if "editor" in PHASES:
    log("== open editor, local bundle")
    d = profile("editor", None, "https://cap.so")
    launch(d)
    send(action({"open_editor": {"project_path": os.path.join(OUT, "local-bundle.cap")}}))
    time.sleep(10)
    shot("editor-1-local")
    opened = "editor window opened" in open(os.path.join(d, "app.log"), errors="ignore").read()
    log(f"local bundle open_editor -> editor opened: {opened}")
    quit_app()

log("done")
server.shutdown()
