"""Issue 4231 rig: real Cap desktop app recordings, arms interleaved, with a virtual-mic writer and a system player.

r.py record <cfg.json>    run recordings (GUI session, inside a hold)
r.py analyse <cfg.json>   measure each recorded track: 1 kHz (virtual mic) and 440 Hz (system playback) levels,
                          440 Hz dropouts, CPU

Stimulus per run:
  vmic   ffmpeg plays a 1000 Hz tone into the output side of the virtual mic device (BlackHole 2ch), like Hex
         writing processed speech into its sink. Nobody hears it; Cap's mic would read it from the input side.
  play   a second ffmpeg plays a 440 Hz tone to the default output (normal system playback).
"""
import glob, json, math, os, re, shutil, struct, subprocess, sys, threading, time

cfg = json.load(open(sys.argv[2]))
OUT = cfg["out"]
os.makedirs(OUT, exist_ok=True)
FF = "/opt/homebrew/bin/ffmpeg"
FP = "/opt/homebrew/bin/ffprobe"
AUDIODEV = cfg["audiodev"]
progress = open(os.path.join(OUT, "progress.log"), "a", buffering=1)
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def say(msg):
    progress.write(time.strftime("%H:%M:%S ") + msg + "\n")


def order(arms, pairs):
    seq = []
    for i in range(pairs):
        seq += arms if i % 2 == 0 else list(reversed(arms))
    return seq


def tree_ps(root):
    r = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,time="], capture_output=True, text=True).stdout
    rows, kids = {}, {}
    for line in r.splitlines():
        p = line.split()
        if len(p) < 3:
            continue
        pid, ppid, tm = int(p[0]), int(p[1]), p[2]
        d = 0
        if "-" in tm:
            d, tm = tm.split("-")
        sec = 0.0
        for x in tm.split(":"):
            sec = sec * 60 + float(x)
        rows[pid] = sec + int(d) * 86400
        kids.setdefault(ppid, []).append(pid)
    todo, total = [root], 0.0
    while todo:
        q = todo.pop()
        if q in rows:
            total += rows[q]
            todo += kids.get(q, [])
    return total


class Sampler:
    def __init__(self, pid):
        self.pid, self.samples, self.stop = pid, [], False
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        last = None
        while not self.stop:
            now = time.time()
            try:
                cpu = tree_ps(self.pid)
            except Exception:
                break
            if last:
                dt = now - last[0]
                self.samples.append({"t": now, "cpu": max(0.0, (cpu - last[1]) / dt) if dt > 0 else 0})
            last = (now, cpu)
            time.sleep(0.5)

    def mean(self, t0, t1):
        s = [x["cpu"] for x in self.samples if t0 <= x["t"] <= t1]
        return round(sum(s) / len(s), 3) if s else None


def device_index(name):
    r = subprocess.run([FF, "-hide_banner", "-f", "lavfi", "-i", "anullsrc", "-t", "0.05", "-f", "audiotoolbox",
                        "-list_devices", "true", "-"], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        m = re.search(r"\[(\d+)\]\s+(.+?), ", line)
        if m and m.group(2).strip() == name:
            return int(m.group(1))
    raise RuntimeError(f"no output device {name}")


STIM = os.environ.get("STIM", "/Volumes/CapGPUIBuild/r4231/stim")


class LsApp:
    """A tone app launched by LaunchServices: its own responsible process, like a music player."""
    def __init__(self, app):
        self.app, self.pid = app, None


def tone(app, device, freq, layout="none"):
    """Launches a tone app through LaunchServices, so it is its own responsible process like a real app."""
    subprocess.run(["open", "-n", "-g", "-a", os.path.join(STIM, f"{app}.app"), "--args", device, str(freq), "600", layout])
    return LsApp(app)


def audiodev(*args):
    return subprocess.run([AUDIODEV, *args], capture_output=True, text=True).stdout.strip()


def write_store(profile, case):
    store = {"general_settings": {"hasCompletedStartup": True, "hasCompletedOnboarding": True,
                                  "enableNotifications": False, "enableTelemetry": False,
                                  "recordingCountdown": 0, "disableAutoOpenLinks": True},
             "recording_start_safety": {"confirmBeforeRecordingWithoutMicrophone": False}}
    if case["mode"] == "instant":
        store["general_settings"]["serverUrl"] = cfg["server"]
        store["auth"] = {"secret": {"api_key": "rc-api-key"}, "user_id": "rc-owner",
                         "plan": {"upgraded": True, "manual": True}, "organizations": []}
    json.dump(store, open(os.path.join(profile, "store"), "w"))


def kill(proc):
    if isinstance(proc, LsApp):
        subprocess.run(["pkill", "-x", proc.app])
        return
    subprocess.run(["pkill", "-KILL", "-P", str(proc.pid)])
    try:
        proc.kill()
        proc.wait(10)
    except Exception:
        pass


def record_one(case, arm, n, rdir):
    a = cfg["arms"][arm]
    os.makedirs(rdir, exist_ok=True)
    profile = os.path.join(rdir, "profile")
    shutil.rmtree(profile, ignore_errors=True)
    os.makedirs(os.path.join(profile, "recordings"))
    os.makedirs(os.path.join(profile, "logs"))
    write_store(profile, case)
    out_dev = case.get("default_out", cfg["default_out"])
    audiodev("set-output", out_dev)
    audiodev("set-input", case.get("default_in", cfg["default_in"]))
    devs = audiodev("get")
    secs = case.get("secs", cfg["secs"])
    env = dict(os.environ)
    env.update({"CAP_GPUI_APP_DATA_DIR": profile, "CAP_GPUI_RECORDINGS_DIR": os.path.join(profile, "recordings"),
                "CAP_GPUI_LOG_DIR": os.path.join(profile, "logs"), "RUST_LOG": "info",
                "CAP_GPUI_AUTO_RECORD": f"{case['mode']}:{secs}"})
    env.update(a.get("env", {}))
    if not case.get("mic"):
        env["CAP_GPUI_AUTO_NO_MIC"] = "1"
    if case.get("sysaudio"):
        env["CAP_GPUI_AUTO_SYSTEM_AUDIO"] = "1"
    stims = [tone(x["app"], x["device"], x["freq"], x.get("layout", "none")) for x in case.get("stims", cfg.get("stims", []))]
    time.sleep(cfg.get("stim_settle", 3))
    logf = open(os.path.join(rdir, "app.log"), "wb")
    t_launch = time.time()
    proc = subprocess.Popen([a["app"]], env=env, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            start_new_session=True)
    samp = Sampler(proc.pid)
    marks, pos, buf = {}, 0, b""
    want = {"auto-record start requested": "start_req", "recording started": "started",
            "auto-record stop requested": "stop_req", "recording finished": "finished",
            "auto-record could not start": "could_not_start", "panicked at": "panic"}
    deadline = t_launch + secs + 90
    while time.time() < deadline:
        time.sleep(0.05)
        with open(os.path.join(rdir, "app.log"), "rb") as fh:
            fh.seek(pos)
            chunk = fh.read()
        if chunk:
            pos += len(chunk)
            buf += chunk
            *lines, buf = buf.split(b"\n")
            for raw in lines:
                line = ANSI.sub("", raw.decode("utf-8", "replace"))
                for key, name in want.items():
                    if key in line and name not in marks:
                        marks[name] = time.time()
        if (cfg.get("procs") and "started" in marks and "procs" not in marks
                and time.time() - marks["started"] > 3):
            marks["procs"] = time.time()
            r = subprocess.run([cfg["procs"]], capture_output=True, text=True)
            open(os.path.join(rdir, "procs.txt"), "w").write(r.stdout + f"\ncap pid {proc.pid}\n")
        if cfg.get("shot_at") and "shot" not in marks and time.time() - t_launch > cfg["shot_at"]:
            marks["shot"] = time.time()
            subprocess.run(["screencapture", "-x", os.path.join(rdir, "shot.png")])
        if "finished" in marks and time.time() - marks["finished"] > 4:
            break
        if "could_not_start" in marks or proc.poll() is not None:
            break
    samp.stop = True
    kill(proc)
    for s in stims:
        kill(s)
    logf.close()
    text = ANSI.sub("", open(os.path.join(rdir, "app.log"), "rb").read().decode("utf-8", "replace"))
    lines = text.splitlines()
    t0 = marks.get("started", t_launch)
    t1 = marks.get("stop_req", time.time())
    res = {"case": case["name"], "arm": arm, "n": n, "devices": devs,
           "marks": {k: round(v - t_launch, 2) for k, v in marks.items()},
           "cpu_cores_recording": samp.mean(t0 + 1, t1),
           "panics": text.count("panicked at"),
           "errors": sum(1 for l in lines if " ERROR " in l),
           "warns": sum(1 for l in lines if " WARN " in l),
           "audio_gap_lines": sum(1 for l in lines if "Audio gap" in l or "inserting silence" in l
                                  or "dropping frames" in l or "dropped buffers" in l),
           "warn_kinds": sorted({re.sub(r"^\S+\s+(WARN|ERROR)\s+", "", l)[:110] for l in lines
                                 if " WARN " in l or " ERROR " in l})[:30]}
    if "start_req" in marks and "started" in marks:
        res["start_latency_s"] = round(marks["started"] - marks["start_req"], 3)
    caps = glob.glob(os.path.join(profile, "recordings", "*.cap"))
    if caps:
        vid = os.path.join(caps[0], "content", "output.mp4")
        if not os.path.exists(vid):
            vid = os.path.join(caps[0], "content", "segments", "segment-0", "display.mp4")
        subprocess.run([FF, "-v", "error", "-y", "-ss", "4", "-i", vid, "-frames:v", "1", os.path.join(rdir, "frame.png")])
        subprocess.run([FF, "-v", "error", "-y", "-ss", "7", "-i", vid, "-frames:v", "1", os.path.join(rdir, "frame7.png")])
        if case.get("export") and a.get("cli"):
            t = time.time()
            r = subprocess.run([a["cli"], "export", caps[0], "-o", os.path.join(rdir, "export.mp4")],
                               capture_output=True, text=True, timeout=300)
            res["export"] = {"rc": r.returncode, "seconds": round(time.time() - t, 1), "err": r.stderr[-300:]}
    json.dump(res, open(os.path.join(rdir, "rec.json"), "w"), indent=1)
    say(f"{case['name']} {n:02} {arm}: marks {sorted(marks)} cpu {res['cpu_cores_recording']} devs {devs!r}")


def cmd_record():
    arms = cfg.get("order", list(cfg["arms"]))
    for case in cfg["cases"]:
        if cfg.get("only") and case["name"] not in cfg["only"]:
            continue
        for n, arm in enumerate(order(arms, cfg["pairs"])):
            rdir = os.path.join(OUT, case["name"], f"{n:02}-{arm}")
            if os.path.exists(os.path.join(rdir, "rec.json")):
                continue
            try:
                record_one(case, arm, n, rdir)
            except Exception as e:
                say(f"{case['name']} {n} {arm}: driver error {e!r}")
            time.sleep(cfg.get("gap", 2))
    audiodev("set-output", cfg["default_out"])
    say("record done")


def band_db(path, freq, stream):
    r = subprocess.run([FF, "-hide_banner", "-nostats", "-i", path, "-map", f"0:a:{stream}", "-af",
                        f"{mono_pan(path, stream)},bandpass=f={freq}:width_type=h:w={freq * 0.1},"
                        "astats=measure_overall=RMS_level+Peak_level:measure_perchannel=none",
                        "-f", "null", "-"], capture_output=True, text=True)
    rms = re.findall(r"RMS level dB: (\S+)", r.stderr)
    return float(rms[-1]) if rms and rms[-1] not in ("-inf", "nan") else -200.0


def mono_pan(path, stream):
    r = subprocess.run([FP, "-v", "error", "-select_streams", f"a:{stream}", "-show_entries", "stream=channels",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    ch = int((r.stdout.strip() or "1").split()[0])
    return "pan=mono|c0=0.5*c0+0.5*c1" if ch >= 2 else "pan=mono|c0=c0"


def dropouts(path, freq, stream):
    """Counts 20 ms windows where the 440 Hz tone falls 20 dB under its median (skips the first and last 0.5 s)."""
    pan = mono_pan(path, stream)
    raw = subprocess.run([FF, "-hide_banner", "-v", "error", "-i", path, "-map", f"0:a:{stream}", "-af",
                          f"{pan},bandpass=f={freq}:width_type=h:w={freq * 0.1}", "-ar", "8000", "-f", "s16le",
                          "-"], capture_output=True).stdout
    n = len(raw) // 2
    if n < 8000 * 2:
        return {"seconds": round(n / 8000, 2)}
    samples = struct.unpack(f"<{n}h", raw[:n * 2])
    w = 160
    levels = []
    for i in range(4000, n - 4000 - w, w):
        seg = samples[i:i + w]
        rms = math.sqrt(sum(s * s for s in seg) / w) / 32768
        levels.append(20 * math.log10(rms) if rms > 0 else -200)
    med = sorted(levels)[len(levels) // 2]
    low = sum(1 for l in levels if l < med - 20)
    return {"seconds": round(n / 8000, 2), "median_db": round(med, 1), "low_windows": low, "windows": len(levels)}


def audio_streams(path):
    r = subprocess.run([FP, "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index,codec_name,channels,sample_rate:format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except Exception:
        return {}


def analyse_one(rdir):
    caps = glob.glob(os.path.join(rdir, "profile", "recordings", "*.cap"))
    res = {}
    if not caps:
        res["error"] = "no project"
    else:
        proj = caps[0]
        files = sorted(f for f in glob.glob(os.path.join(proj, "**", "*"), recursive=True)
                       if os.path.isfile(f) and f.endswith((".m4a", ".mp4", ".ogg", ".wav", ".aac")))
        res["tracks"] = {}
        for f in files:
            info = audio_streams(f)
            streams = info.get("streams", [])
            for si, s in enumerate(streams):
                key = os.path.relpath(f, proj) + (f"#a{si}" if len(streams) > 1 else "")
                res["tracks"][key] = {"stream": s, "vmic_1k_db": round(band_db(f, 1000, si), 1),
                                      "play_440_db": round(band_db(f, 440, si), 1),
                                      "play_440_dropouts": dropouts(f, 440, si)}
        meta = os.path.join(proj, "recording-meta.json")
        if os.path.exists(meta):
            res["meta"] = json.load(open(meta))
    json.dump(res, open(os.path.join(rdir, "ana.json"), "w"), indent=1)
    summary = {k: (v["vmic_1k_db"], v["play_440_db"]) for k, v in res.get("tracks", {}).items()}
    say(f"analysed {rdir}: {summary}")
    if cfg.get("delete_media") and caps:
        shutil.rmtree(caps[0], ignore_errors=True)


def cmd_analyse():
    for rdir in sorted(glob.glob(os.path.join(OUT, "*", "*"))):
        if os.path.exists(os.path.join(rdir, "rec.json")) and not os.path.exists(os.path.join(rdir, "ana.json")):
            try:
                analyse_one(rdir)
            except Exception as e:
                say(f"analyse {rdir}: error {e!r}")
    say("analyse done")


{"record": cmd_record, "analyse": cmd_analyse}[sys.argv[1]]()
