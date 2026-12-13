# Turning cinematography into AI-video prompts

AI video models understand film vocabulary. Write each shot the way a director briefs a camera operator.

## The shot prompt formula
**[Shot size + angle] + [lens] + [subject and action, with screen direction] + [camera move and when it happens] + [light] + [location and time] + [mood / grade] + [sound or line]**

Example (from this workspace's robot-race reel, shot 1):
> Medium close-up, eye level, 35mm. A young man in a frog beanie and a distressed knit sweater speaks to camera: "I'm about to race the fastest robot in the world." At about 1.9 seconds the camera whips right to reveal the humanoid robot beside him. Overcast daylight, soft and even. A running track with dense crowds behind black barriers holding up phones. Documentary realism.

## Vocabulary that works
| Want | Say |
|---|---|
| Size | "extreme wide shot", "wide", "full shot", "medium shot", "medium close-up", "close-up", "extreme close-up on her eyes" |
| Angle | "low angle looking up", "high angle", "top-down overhead", "dutch angle", "over-the-shoulder", "first-person POV" |
| Lens | "16mm wide lens", "35mm", "50mm", "85mm portrait lens", "telephoto compression", "macro", "anamorphic" |
| Focus | "shallow depth of field, creamy bokeh", "deep focus", "rack focus from X to Y" |
| Move | "static locked-off", "slow push-in", "pull-back reveal", "whip pan", "crash zoom", "tracking alongside", "orbit", "handheld", "gimbal glide", "drone rising", "dolly zoom", "tilt up to reveal" |
| Speed | "slow motion", "speed ramp into slow motion", "real time" |
| Light | "soft window light from camera left", "hard single top light", "rim light", "backlit by the sun", "practical lamps", "neon practicals", "low-key", "high-key", "golden hour", "blue hour", "overcast" |
| Look | "shot on ARRI ALEXA 35", "35mm film grain", "Kodak Portra", "16mm documentary", "teal and orange grade", "desaturated", "iPhone footage" |
| Energy | "documentary realism", "epic cinematic", "gritty", "dreamy" |

## Rules learnt in this workspace
1. **One shot per prompt.** Multi-shot prompts drift. Generate each shot of the storyboard separately and cut in Reel Studio.
2. **Time the move:** "at about 1.9 seconds the camera…" worked on Cinema Studio.
3. **Lock continuity text:** paste identical wardrobe, character, location and light descriptions into every shot; use the same reference images each time. Crop character photos to just the character.
4. **Say screen direction** for every moving subject and eyeline, and who's ahead in a race. A MAGI-2 clip put the robot in the lead and had to be dropped.
5. **Quote the dialogue** exactly; models then lip-sync it. Check with a transcript: stray words can appear (MAGI-2 added "one, two, three, four" at the start of one clip).
6. **No famous people, brands, logos or copyrighted footage** in prompts or references; Cinema Studio refused to edit a real reel (ip_detected). Describe generically; add logos later as overlays.
7. **AI defaults to flat, bright light.** Ask explicitly for contrast, shadows, practicals and a lighting ratio when the scene needs mood.
8. **Avoid readable text** inside generated frames; models warp it. Put text on in Reel Studio.
9. **Hands, fast limbs and crowds warp most:** favour framings that hide hands, and keep the main action in the middle of the frame.
10. **Fewer cuts, better pacing:** pick the best 1–3 seconds of each generation; the Cinema Studio-paced re-cut of the MAGI-2 reel beat the choppier first cut.

## Shot list template for a reel
| # | Time | Scene file | Shot | Move | Light | Line / sound |
|---|---|---|---|---|---|---|
| 1 | 0–3 s | hook-opener | MCU to camera | whip to reveal at 1.9 s | soft overcast | hook line |
| 2 | 3–7 s | action-and-sport | wide start | pan with motion blur | | "3, 2, 1!" |
| … | | | | | | |
