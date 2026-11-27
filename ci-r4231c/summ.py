"""summ.py <runs dir>: per run, tone levels for every audio track (system audio, mic, instant output) + CPU."""
import glob, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.environ.get("TONES_PY", os.path.expanduser("~/caprig/venv/bin/python"))
root = sys.argv[1]
rows = []
for rdir in sorted(glob.glob(os.path.join(root, "*", "*"))):
    rec_p = os.path.join(rdir, "rec.json")
    if not os.path.exists(rec_p):
        continue
    rec = json.load(open(rec_p))
    caps = glob.glob(os.path.join(rdir, "profile", "recordings", "*.cap"))
    files = []
    if caps:
        c = caps[0]
        files = sorted(glob.glob(os.path.join(c, "content", "segments", "*", "*.m4a")))
        files += sorted(glob.glob(os.path.join(c, "content", "segments", "*", "*.ogg")))
        out = os.path.join(c, "content", "output.mp4")
        if os.path.exists(out):
            files.append(out)
    if os.path.exists(os.path.join(rdir, "export.mp4")):
        files.append(os.path.join(rdir, "export.mp4"))
    tracks = {}
    if files:
        r = subprocess.run([PY, os.path.join(HERE, "tones.py"), *files], capture_output=True, text=True)
        try:
            for k, v in json.loads(r.stdout).items():
                tracks[os.path.basename(k)] = v
        except Exception:
            tracks = {"error": r.stderr[-300:]}
    row = {"run": os.path.relpath(rdir, root), "cpu": rec.get("cpu_cores_recording"), "marks": sorted(rec["marks"]),
           "gaps": rec.get("audio_gap_lines"), "errors": rec.get("errors"), "tracks": tracks}
    json.dump(row, open(os.path.join(rdir, "tones.json"), "w"), indent=1)
    rows.append(row)
    short = {k.split("/")[-1]: (v.get("seconds"), v.get("peak_dbfs"), v.get("rms_dbfs"), v.get("440Hz_med"),
                                v.get("dropout_windows")) for k, v in tracks.items() if isinstance(v, dict)} or tracks
    print(f"{row['run']:40} cpu {row['cpu']} gaps {row['gaps']} err {row['errors']} "
          f"[secs, peak, rms, 440 med, dropouts] {short}")
json.dump(rows, open(os.path.join(root, "summary.json"), "w"), indent=1)
