# AI video in this workspace: models, costs, pipeline

Notes from real reels made here. Prices are Higgsfield credits as of 12 Dec 2026; always get a quote (`get_cost`) and the user's approval before spending.

## Models
| Model | Output | Cost | Strengths | Watch for |
|---|---|---|---|---|
| **Cinema Studio 4.0** (`cinematic_studio_video_4_0`) | 720p | ~7 credits/s | Best cinematic camera work and pacing; omni-reference mode for a character | Refuses real/IP footage (ip_detected); upscale after |
| **MAGI-2** (`magi_2`) | 1080p only, 25 fps, 4–30 s | ~2.5 credits/s | Cheap, long takes; image/video references, start image | Pacing choppier; check who leads and stray words |
| **Wan 3.0** (`wan3_0`) | 480p/720p/1080p | ~8.75 per 5 s at 720p | Default per the higgsfield-rules skill; native audio; start/end frames | Rejects start_image + audio_references together |
| **Wan 2.7** (`wan2_7`) | 720p+ | ~1.5 credits/s | Lip-sync from a start frame with an audio reference | Pad the audio to the exact clip length |
| **Genjutsu Lite** swap/motion (`hf_mult_replace_object_flash`, `hf_mult_motion_control_flash`) | 24 fps | varies | Swap your character into an existing reel | Cuts drift 50–160 ms; run `reelcut remix-finish` |
| **Topaz upscale** (`upscale_video`) to 2160p | 4K | ~19–31 credits per ~21 s, no quote available | Clean 4K finish | Odd output fps; re-wrap to 30 fps and re-mux audio |

## Pipeline
1. **Plan:** pick the scene files, write a shot list (`ai-video/prompting-cinematography.md`).
2. **Storyboard** in Reel Studio (storyboards/<slug>), one card per shot.
3. **Generate** each shot; review frames and a transcript of each clip.
4. **Assemble:** trim to the best seconds, scale to 1080×1920, 30 fps, loudness −14 LUFS.
5. **Upscale** the final cut once (cheaper than upscaling every shot).
6. **Reel spec** in reels/<slug>/spec.json, lint, draft render, check frames; on-screen text added here, not in the generation.
7. **Remix jobs:** use the full reel length unless a part is named; `reelcut remix-finish <source-cut> <result> -o <out>` syncs and smooths.

## Example: "I raced the fastest robot in the world"
- **Cinema Studio version:** 7 shots, 21.6 s, cuts at 3.12 / 7.03 / 8.17 / 11.07 / 12.77 / 14.94 s. Hook MCU with whip reveal → countdown wide → start → tracking race → finish → win line → medal close-up with crowd. ~253 credits + 31 Topaz.
- **MAGI-2 version:** 8 shots for 90 credits + Topaz; better after re-cutting to the Cinema Studio timing.
- Reels: `reels/robot-race-my-character`, `reels/robot-race-magi2`.
