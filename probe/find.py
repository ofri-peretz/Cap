import json
import random
import sys

MIN = 0.05


def eff(segs, trans, i):
    if i == 0 or i >= len(segs):
        return None
    d = trans.get(i)
    if d is None:
        return None
    dur = lambda s: (s[1] - s[0]) / s[2]
    m = min(dur(segs[i - 1]), dur(segs[i])) / 2.0
    if m < MIN:
        return None
    return min(max(d, MIN), m)


def mapped(segs, trans, t, fixed):
    dur = lambda s: (s[1] - s[0]) / s[2]
    start = 0.0
    incoming = None
    for i, s in enumerate(segs):
        inc = incoming or 0.0
        if incoming is not None:
            if start <= t < start + incoming:
                return True
        nxt = eff(segs, trans, i + 1)
        nd = nxt or 0.0
        single = start + inc
        end = start + (dur(s) - nd) if fixed else start + dur(s) - nd
        if single <= t < end:
            return True
        start = end if fixed else start + (dur(s) - nd)
        incoming = nxt
    return False


def total(segs, trans):
    dur = lambda s: (s[1] - s[0]) / s[2]
    return sum(dur(s) for s in segs) - sum(eff(segs, trans, i) or 0.0 for i in range(1, len(segs)))


def first_gap(segs, trans, fps, fixed):
    n = int(total(segs, trans) * fps)
    for f in range(n):
        if not mapped(segs, trans, f / fps, fixed):
            return f
    return None


def main():
    clip_len = float(sys.argv[1])
    rng = random.Random(int(sys.argv[2]))
    out = []
    tries = 0
    while len(out) < 6 and tries < 200000:
        tries += 1
        fps = rng.choice([30, 60])
        grid = rng.choice([30, 60, 100])
        n = rng.randint(3, 6)
        cuts = sorted(rng.sample(range(1, int(clip_len * grid)), 2 * n))
        segs = [(cuts[2 * k] / grid, cuts[2 * k + 1] / grid, 1.0) for k in range(n)]
        if any((b - a) < 1.2 for a, b, _ in segs):
            continue
        trans = {i: 0.5 for i in range(1, n)}
        base = first_gap(segs, trans, fps, False)
        head = first_gap(segs, trans, fps, True)
        if base is not None and head is None:
            out.append({"fps": fps, "segs": segs, "base_gap_frame": base, "frames": int(total(segs, trans) * fps), "duration": total(segs, trans)})
    pr = [(0.0, 3.1, 1.0), (4.1, 5.5, 1.0), (6.5, 10.5, 1.0)]
    print(json.dumps({"pr_case": {"base": first_gap(pr, {1: 0.5, 2: 0.5}, 30, False), "head": first_gap(pr, {1: 0.5, 2: 0.5}, 30, True)}, "found": out, "tries": tries}, indent=1))


main()
