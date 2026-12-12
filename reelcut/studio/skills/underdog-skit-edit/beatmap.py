#!/usr/bin/env python3
"""Beat map for a song or a finished reel, and how well a cut list sits on it.

  uv run -q --with librosa python -I beatmap.py SONG_OR_VIDEO [--start S --end S] [--video CUT.mp4] [--json out.json]

--start/--end: the stretch where the beat is clear (the drop onward). The grid is extended over the whole file.
--video: also detect hard cuts in this video and report each cut's distance from the nearest step.
Prints: step (smallest regular pulse), beat candidates, grid times, and per-cut offsets in frames.
The tracker can lock to 2/3 or 3/2 of the felt tempo: trust the step, and pick the beat by ear or with gemini-watch.
"""
import argparse, json, re, subprocess, sys, tempfile, os
import numpy as np, librosa

ap = argparse.ArgumentParser()
ap.add_argument("media"); ap.add_argument("--start", type=float, default=0.0); ap.add_argument("--end", type=float)
ap.add_argument("--video"); ap.add_argument("--json"); ap.add_argument("--fps", type=float, default=30.0)
a = ap.parse_args()

wav = os.path.join(tempfile.mkdtemp(), "a.wav")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.media, "-ac", "1", "-ar", "22050", wav], check=True)
y, sr = librosa.load(wav, sr=22050)
dur = len(y) / sr
end = a.end or dur
seg = y[int(a.start * sr):int(end * sr)]
hop = 128
env = librosa.onset.onset_strength(y=seg, sr=sr, hop_length=hop)
fr = sr / hop

def comb(lo, hi):
    best = (0, 0, 0)
    for per in np.arange(lo, hi, 0.0005):
        n = int((end - a.start) / per)
        for ph in np.arange(0, per, 0.01):
            idx = ((ph + np.arange(n) * per) * fr).astype(int)
            idx = idx[idx < len(env)]
            s = env[idx].mean() if len(idx) else 0
            if s > best[0]:
                best = (s, per, ph)
    return best

_, beat, phase = comb(0.33, 1.0)           # 60-180 bpm
first = a.start + phase
step = beat / 2
print(f"beat {beat:.4f} s = {60/beat:.1f} bpm (also try {60/(beat*1.5):.1f} or {60/(beat/1.5):.1f}); step {step:.3f} s")
print(f"first beat at {first:.2f} s; a 4-beat bar is {beat*4:.2f} s")
k0 = int(np.floor((0 - first) / beat)); k1 = int(np.ceil((dur - first) / beat))
beats = [round(first + k * beat, 3) for k in range(k0, k1 + 1) if 0 <= first + k * beat <= dur]
print("beats:", " ".join(f"{b:.2f}" for b in beats))
out = {"beat_s": beat, "bpm": 60 / beat, "step_s": step, "first_beat": first, "beats": beats}

if a.video:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", a.video, "-vf", "select='gt(scene,0.25)',metadata=print:file=-",
                        "-an", "-f", "null", "-"], capture_output=True, text=True)
    cuts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stdout)]
    cuts = [c for c in cuts if a.start - 0.5 <= c <= end + 0.5]
    rows, hit_b, hit_s = [], 0, 0
    for c in cuts:
        ob = (c - first + beat / 2) % beat - beat / 2
        os_ = (c - first + step / 2) % step - step / 2
        hit_b += abs(ob) <= 2 / a.fps; hit_s += abs(os_) <= 2 / a.fps
        rows.append((c, ob, os_))
    print(f"cuts {len(cuts)}: on a beat (within 2 frames) {hit_b}, on a step {hit_s}"
          f"  [by chance about {len(cuts)*4/a.fps/beat:.0f} and {min(len(cuts), len(cuts)*4/a.fps/step):.0f}]")
    for c, ob, os_ in rows:
        print(f"  cut {c:6.2f}  from beat {ob*a.fps:+5.1f} fr   from step {os_*a.fps:+5.1f} fr")
    out["cuts"] = [{"t": c, "beat_off_s": ob, "step_off_s": os_} for c, ob, os_ in rows]
if a.json:
    json.dump(out, open(a.json, "w"), indent=1)
