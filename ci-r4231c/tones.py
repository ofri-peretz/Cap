"""tones.py <file> [<file> ...]: per audio stream, median and 10th-percentile level (dBFS) of each test tone
(440 Hz player, 660 Hz second player, 1000 Hz virtual-mic writer) over 100 ms windows, plus dropouts:
windows where the loudest tone present falls 20 dB under its own median (first and last 0.5 s skipped)."""
import json, subprocess, sys
import numpy as np

import shutil
FF, FP = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg", shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
TONES = (440, 660, 1000, 1500)
SR = 48000


def streams(path):
    if path.endswith(".f32"):
        return [None]
    r = subprocess.run([FP, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "json", path], capture_output=True, text=True)
    return list(range(len(json.loads(r.stdout or "{}").get("streams", []))))


def decode(path, si, ch=2):
    if path.endswith(".f32"):
        x = np.fromfile(path, dtype="<f4")
        return x.reshape(-1, ch).mean(axis=1) if len(x) >= ch else x
    raw = subprocess.run([FF, "-v", "error", "-i", path, "-map", f"0:a:{si}", "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, dtype="<f4")


def analyse(x):
    w = SR // 10
    n = (len(x) // w)
    if n < 12:
        return {"seconds": round(len(x) / SR, 2), "error": "too short"}
    win = np.hanning(w)
    levels = {f: [] for f in TONES}
    for i in range(5, n - 5):
        seg = x[i * w:(i + 1) * w] * win
        spec = np.abs(np.fft.rfft(seg)) * 2 / win.sum()
        for f in TONES:
            k = int(round(f * w / SR))
            a = spec[k - 1:k + 2].max()
            levels[f].append(20 * np.log10(a) if a > 1e-10 else -200.0)
    out = {"seconds": round(len(x) / SR, 2), "peak_dbfs": round(float(20 * np.log10(np.abs(x).max() + 1e-12)), 1),
           "rms_dbfs": round(float(10 * np.log10(np.mean(x[SR // 2:len(x) - SR // 2].astype(np.float64) ** 2) + 1e-24)), 1)}
    for f in TONES:
        l = np.array(levels[f])
        out[f"{f}Hz_med"] = round(float(np.median(l)), 1)
        out[f"{f}Hz_p10"] = round(float(np.percentile(l, 10)), 1)
        out[f"{f}Hz_max"] = round(float(l.max()), 1)
    loud = max(TONES, key=lambda f: out[f"{f}Hz_med"])
    if out[f"{loud}Hz_med"] > -60:
        l = np.array(levels[loud])
        out["dropout_windows"] = int((l < out[f"{loud}Hz_med"] - 20).sum())
        out["windows"] = len(l)
        out["dropout_tone"] = loud
    return out


res = {}
for p in sys.argv[1:]:
    ch = 2
    if ":" in p and p.endswith(".f32") is False and p.rsplit(":", 1)[1].isdigit():
        p, ch = p.rsplit(":", 1)[0], int(p.rsplit(":", 1)[1])
    for si in streams(p):
        res[p + (f"#a{si}" if si else "")] = analyse(decode(p, si, ch))
print(json.dumps(res, indent=1))
