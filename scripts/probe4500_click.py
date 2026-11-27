"""Probe 4500 (temporary): find the Settings "Refresh plan" button on screen
with tesseract and click it with real input. argv[1] is an output prefix."""

import csv
import io
import json
import os
import subprocess
import sys
import time

from PIL import Image

out = sys.argv[1]
before = out + "-before.png"
if os.name == "nt":
    from PIL import ImageGrab

    ImageGrab.grab().save(before)
    tesseract = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
else:
    raise_env = dict(os.environ, DISPLAY=":78")
    subprocess.run(
        ["xdotool", "search", "--name", "Cap Settings", "windowraise"],
        env=raise_env, check=False,
    )
    time.sleep(0.3)
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "x11grab",
         "-video_size", "1920x1080", "-i", ":78", "-frames:v", "1", before],
        check=True,
    )
    tesseract = "tesseract"

scale = 2
big = out + "-ocr.png"
image = Image.open(before)
image.resize((image.width * scale, image.height * scale)).save(big)
tsv = subprocess.run([tesseract, big, "stdout", "tsv"], capture_output=True, text=True).stdout
words = [row for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
         if (row.get("text") or "").strip()]
found = None
for index, row in enumerate(words):
    if "efresh" in row["text"].strip().lower():
        left = int(row["left"])
        top = int(row["top"])
        right = left + int(row["width"])
        bottom = top + int(row["height"])
        following = words[index + 1] if index + 1 < len(words) else None
        if following and all(following.get(k) == row.get(k) for k in ("block_num", "par_num", "line_num")):
            right = int(following["left"]) + int(following["width"])
            bottom = max(bottom, int(following["top"]) + int(following["height"]))
        found = ((left + right) // 2 // scale, (top + bottom) // 2 // scale)
        break

result = {"found": found, "words": [w["text"] for w in words][:400]}
if found:
    x, y = found
    for _ in range(2):
        if os.name == "nt":
            import ctypes

            user32 = ctypes.windll.user32
            user32.SetCursorPos(x, y)
            time.sleep(0.15)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            time.sleep(0.05)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
        else:
            env = dict(os.environ, DISPLAY=":78")
            subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "1"], env=env, check=False)
        time.sleep(1.0)
json.dump(result, open(out + ".json", "w"))
print(json.dumps({"found": found}))
