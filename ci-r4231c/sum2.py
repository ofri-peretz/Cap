"""sum2.py <runs dir>: base vs head per case: tone levels per track (median over runs), dropouts, start latency,
CPU, frame colour pixels of the writer windows (red = hidden-sink writer, blue = visible-virtual writer)."""
import glob, json, os, statistics as st, subprocess, sys

root = sys.argv[1]
TONES = (440, 660, 1000, 1500)


def colours(png):
    if not os.path.exists(png):
        return None
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", png, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    red = blue = green = 0
    for i in range(0, len(raw) - 2, 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        if r > 200 and g < 60 and b < 60:
            red += 1
        elif b > 200 and r < 60 and g < 60:
            blue += 1
        elif g > 200 and r < 60 and b < 60:
            green += 1
    return red, blue, green


rows = {}
for rdir in sorted(glob.glob(os.path.join(root, "*", "*"))):
    case, run = rdir.split("/")[-2:]
    arm = run.split("-", 1)[1]
    t = json.load(open(os.path.join(rdir, "tones.json"))) if os.path.exists(os.path.join(rdir, "tones.json")) else {}
    rec = json.load(open(os.path.join(rdir, "rec.json")))
    r = rows.setdefault(case, {}).setdefault(arm, {"tracks": {}, "lat": [], "cpu": [], "frame": [], "export": [], "n": 0})
    r["n"] += 1
    if rec.get("start_latency_s") is not None:
        r["lat"].append(rec["start_latency_s"])
    if rec.get("cpu_cores_recording") is not None:
        r["cpu"].append(rec["cpu_cores_recording"])
    if rec.get("export"):
        r["export"].append(rec["export"]["rc"])
    c = colours(os.path.join(rdir, "frame.png"))
    c7 = colours(os.path.join(rdir, "frame7.png"))
    if c:
        r["frame"].append((c, c7))
    for k, v in (t.get("tracks") or {}).items():
        if not isinstance(v, dict) or "error" in v:
            continue
        tr = r["tracks"].setdefault(k, {f: [] for f in TONES} | {"drop": [], "max1k": []})
        for f in TONES:
            tr[f].append(v.get(f"{f}Hz_med", -200))
        tr["max1k"].append(v.get("1000Hz_max", -200))
        tr["drop"].append(v.get("dropout_windows", 0))

med = lambda x: round(st.median(x), 2) if x else None
for case, arms in rows.items():
    print(f"## {case}")
    for arm, r in sorted(arms.items()):
        print(f"  {arm:5s} n={r['n']} start {med(r['lat'])} s (all {r['lat']})  cpu {med(r['cpu'])} cores (all {r['cpu']})"
              f"  frames (red,blue,green)@4s/@7s {r['frame']}  export rc {r['export']}")
        for k, tr in sorted(r["tracks"].items()):
            lv = "  ".join(f"{f}:{med(tr[f]):7.1f}" for f in TONES)
            print(f"        {k:18s} {lv}   1k max {max(tr['max1k']) if tr['max1k'] else None}  dropouts {tr['drop']}")
