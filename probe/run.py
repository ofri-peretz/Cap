import hashlib
import json
import os
import subprocess
import sys


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
         "-show_entries", "stream=nb_read_frames:format=duration", "-of", "json", path],
        capture_output=True, text=True).stdout
    j = json.loads(out)
    return int(j["streams"][0]["nb_read_frames"]), float(j["format"]["duration"])


def frame_hash(path):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0", "-f", "framemd5", "-"],
                         capture_output=True, text=True).stdout
    lines = [l.split(",")[-1].strip() for l in out.splitlines() if l and not l.startswith("#")]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16], len(lines)


def main():
    project, cfg_dir, out_dir, base_bin, head_bin, reps = sys.argv[1:7]
    reps = int(reps)
    os.makedirs(out_dir, exist_ok=True)
    manifest = json.load(open(os.path.join(cfg_dir, "manifest.json")))
    results = []
    for name, case in manifest["cases"].items():
        n = reps if name in ("notrans", "control-30") else 1
        for rep in range(n):
            order = [("base", base_bin), ("head", head_bin)] if rep % 2 == 0 else [("head", head_bin), ("base", base_bin)]
            for arm, binary in order:
                out = os.path.join(out_dir, f"{name}-{arm}-{rep}.mp4")
                p = subprocess.run([binary, project, case["config"], out, str(case["fps"])],
                                   capture_output=True, text=True)
                row = {"case": name, "arm": arm, "rep": rep, "fps": case["fps"], "rc": p.returncode,
                       "timeline_seconds": case["timeline_seconds"],
                       "base_gap_frame_predicted": case["base_gap_frame_predicted"]}
                if p.returncode == 0:
                    info = json.loads(p.stdout.strip().splitlines()[-1])
                    frames, duration = probe(out)
                    h, decoded = frame_hash(out)
                    row.update({"total_frames": info["total_frames"], "export_ms": info["export_ms"],
                                "frames": frames, "duration": round(duration, 3), "frame_hash": h})
                    os.remove(out)
                else:
                    row["stderr"] = p.stderr[-800:]
                print(json.dumps(row), flush=True)
                results.append(row)
    json.dump(results, open(os.path.join(out_dir, "results.json"), "w"), indent=1)


main()
