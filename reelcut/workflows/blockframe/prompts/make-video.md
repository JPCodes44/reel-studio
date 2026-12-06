Make a new BlockFrame Roblox story video with the BlockFrame Starter Kit. Use the blockframe-video skill and follow it exactly.

SETUP
- Work in {{KIT}}. Read its CLAUDE.md first and build on the kit: never start from scratch, never write a new character system, never download models or asset packs.
- Blender is set in config/pipeline.json (5.0.1 in ~/tools/blender-dl passed the kit's test render). If a script fails on a Blender 5.2+ API, download the current Blender into ~/tools/blender-dl, update config/pipeline.json, and tell me.
- Render locally on the RTX 5070 with Eevee on the GPU. Ask me before using any paid cloud render.
- Put this video in {{KIT}}/stories/<slug>/ (slug from the title). One narration sentence per line in script.txt.

THE STORY
- Idea / hook: {{IDEA}}
- Style: {{GENRE}} · Length: about {{LENGTH}} s ({{WORDS}} words) · Narrator: {{NARRATOR}} · Ending: {{ENDING}}
- Cast: {{CAST}}
{{CAST_DESIGNS}}
- World: {{WORLD}}
{{WORLD_DESIGN}}
- Voiceover MP3: {{MP3}}

If there's no script below, write one first with the blockframe-story skill (hook in the first sentence, build-up, twist, payoff; short spoken sentences) and wait for my OK.
If there's no MP3, make the voice after I approve the script: an original narrator at a natural storytelling pace (about 140–160 words a minute, not sped up) that fits the style. Use the roblox-narrator-voice skill's providers (Fish free model, or Higgsfield after I OK the cost under higgsfield-rules). Save it into the story folder as voiceover.mp3. The MP3 is then the master timeline: never change it.

THE LOOK (the kit's house style, plus these rules)
- Blocky Roblox R6 characters built with the kit's builder: rectangular head, torso, two arms, two legs; each part one rigid block that rotates at the joint and never bends; flat 2D faces on the head; flat hands with no fingers. Not LEGO, not realistic humans. Textured clothing: seams, folds, pockets, drawstrings; never plain plastic.
- Turn each design above into a JSON spec in assets/characters/ (closest kit hair, template and colours, hex codes exact) so they look identical in every shot and every episode.
- Eevee, Standard view transform (not AgX or Filmic), vibrant rich colours, real 3D light. Never fake brightness with exposure. Night scenes stay visible through street lights, window light, moonlight and bloom.
- Dense, living worlds: no empty planes. Build new worlds as reusable modules in pipeline/environment/.
- Movement: realistic and physically logical. Check every walk, run, turn, sit and reach: no twisted joints, floating, or sliding feet.
- Vertical 1080x1920, 30 fps. Plan the camera per scene: eye-level tracking, dramatic close-ups, wide aerials, over-the-shoulder and forward-moving shots. A cut every 2–4 s; mix close-ups, medium, wide, aerial and tracking shots; make the first 3 s especially eye-catching; reaction close-ups at emotional beats; keep the action inside the vertical frame.
- Never: static shots while the narrator talks, frozen characters, clipping, walking through objects, sliding feet, unnatural spinning, repeated animations.
- Sound effects from the kit's procedural SFX, at least 18 dB under the voice. No music unless I approve it.

WORKFLOW (approval-gated: never skip a gate)
A. Analysis: put the MP3 in the story folder, run scripts/analyze_voiceover.py, write storyboard.json (shots anchored to [line, word]) and run storyboard_report.py. Show me STORYBOARD.md: every shot with its time, location, cast, camera and action.
B. Characters: build the cast specs and render a turnaround lineup (front, side, 3/4, back) plus each character standing in the story's world. STOP and wait for my approval. For any new world, also show four environment previews (wide establishing, street level, aerial, main building) and wait for my OK.
C. 10 preview images: write shots.py and render about 10 key stills (--stills --res 540x960 --samples 12 --tag check): the main character first, the key moments, the climax and the final scene. Show them to me as images. STOP. Fix what I say and repeat until I approve.
D. Short test: render a polished 10–15 s section of the real story with narration, moving characters and cuts. Show it to me. STOP until I approve.
E. Final: render all shots at 1080x1920 with --samples 32 --tag final, in chunks with --shots, and report progress (shots done and estimated time left). Leave a working render running; don't restart it.
F. Assemble with scripts/assemble_story.py, then run scripts/qa_story.py and the roblox-render-qa checklist on a contact sheet. Run the gemini-watch skill (Gemini through the agy CLI) on the final for sync, pacing and anything broken, and confirm what it says in frames. Fix single shots and re-render only those.

DELIVER
- Copy the final MP4 to ~/Videos/Roblox stories/<slug>/<slug>_vN.mp4, with a NEW file name every time (Reelcut shows a black preview when a file is overwritten).
- In Reelcut: make <slug>.reel with that clip, transcribe it, and add word-by-word captions that don't cover faces or action (set_captions, then preview_frame to check). If the window has unsaved edits, check get_app_state first, then app_backend_save and app_backend_open_file; never discard unsaved work. Screenshot to confirm.
- Give me a cover frame suggestion and, using the blockframe-publish skill, captions for TikTok, YouTube Shorts and Instagram.
- Never post or schedule unless I say so.

SCRIPT
{{SCRIPT}}

EXTRA GUIDANCE
{{EXTRA}}
