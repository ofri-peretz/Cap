import copy
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from find import eff, first_gap, total  # noqa: E402


def timeline_json(segs, transitions, clip):
    return {
        "segments": [
            {"recordingSegment": clip, "timescale": t, "start": a, "end": b} for a, b, t in segs
        ],
        "transitions": [
            {"segmentIndex": i, "type": "cross-fade", "duration": d} for i, d in sorted(transitions.items())
        ],
        "zoomSegments": [],
    }


def main():
    project, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    base_config = json.load(open(os.path.join(project, "project-config.json")))
    meta = json.load(open(os.path.join(project, "recording-meta.json")))
    clip_len = float(sys.argv[3])
    cases = {}
    cases["notrans"] = (copy.deepcopy(base_config), 30)
    pr = [(0.0, 3.1, 1.0), (4.1, 5.5, 1.0), (6.5, 10.5, 1.0)]
    cases["pr-case-30"] = (pr, {1: 0.5, 2: 0.5}, 30)
    rng = random.Random(11)
    found = 0
    tries = 0
    while found < 4 and tries < 300000:
        tries += 1
        fps = 30 if found % 2 == 0 else 60
        grid = rng.choice([30, 60, 100])
        n = rng.randint(3, 5)
        cuts = sorted(rng.sample(range(1, int(clip_len * grid)), 2 * n))
        segs = [(cuts[2 * k] / grid, cuts[2 * k + 1] / grid, 1.0) for k in range(n)]
        if any((b - a) < 1.2 for a, b, _ in segs):
            continue
        trans = {i: 0.5 for i in range(1, n)}
        if first_gap(segs, trans, fps, False) is not None and first_gap(segs, trans, fps, True) is None:
            cases[f"gap-{found}-{fps}"] = (segs, trans, fps)
            found += 1
    control = [(0.0, 4.0, 1.0), (5.0, 9.0, 1.0), (10.0, clip_len - 0.5, 1.0)]
    assert first_gap(control, {1: 0.5, 2: 0.5}, 30, False) is None
    cases["control-30"] = (control, {1: 0.5, 2: 0.5}, 30)
    manifest = {}
    for name, case in cases.items():
        if name == "notrans":
            cfg, fps = case
            expected = None
        else:
            segs, trans, fps = case
            cfg = copy.deepcopy(base_config)
            cfg["timeline"] = timeline_json(segs, trans, 0)
            expected = total(segs, trans)
            manifest_gap = first_gap(segs, trans, fps, False)
        path = os.path.join(out_dir, f"{name}.json")
        json.dump(cfg, open(path, "w"))
        manifest[name] = {
            "config": path,
            "fps": fps,
            "timeline_seconds": expected,
            "base_gap_frame_predicted": None if name == "notrans" else manifest_gap,
        }
    json.dump({"clip_len": clip_len, "segments_in_recording": len(meta.get("segments", [])), "cases": manifest}, open(os.path.join(out_dir, "manifest.json"), "w"), indent=1)
    print(json.dumps(manifest, indent=1))


main()
