---
name: blockframe-movie-workflow
description: The "BlockFrame Roblox movie" workflow (step 5, make the video) as a storyboard style - a 3D Roblox-style story video made with the BlockFrame Starter Kit in Blender. Use when a storyboard or reel names this skill.
---

# BlockFrame Roblox movie (workflow as a style skill)

This skill stands for the **BlockFrame Roblox movie** card of Reel Studio's Workflows page. Ticking it on a storyboard does what
running that card does: the agent gets the card's whole prompt, with the storyboard as the story. The prompt text
lives in Reel Studio (one copy, shared with the Workflows page), not in this file.

## What to do

1. **If your message already contains the card's prompt** (Reel Studio's "Copy storyboard" puts it first, and the
   storyboard follows under its last heading), follow that prompt exactly. Nothing else is needed from this file.
2. **If you only have the storyboard** (it names this skill but the long prompt is missing), fetch the prompt and
   then follow it exactly:
   - Reel Studio MCP: `workflow_render` with `id: "blockframe"` and `values: {"which": "video", "extra": "<the storyboard text>"}`.
   - No MCP: ask the user to press "Copy storyboard" in Reel Studio with this skill ticked, or to open the
     Workflows page. Do not rebuild the prompt from memory.
3. **The storyboard is the story.** Keep every scene the user wrote, in order, with its photos and music. Where the
   storyboard states something the card has a default for (length, voice, cast, ending), the storyboard wins. A
   scene marked "left to you" is yours to invent so it fits.
4. The card's own gates stay: show the script and wait for the user's OK before voicing, quote any paid generation
   first, never post or schedule unless told to.

## Card fields

`extra` carries the storyboard. Other fields (idea, genre, world, length, narrator, ending, mp3, cast, otherCast, script; `which` picks another step of the course (the storyboard copy uses `video`)) keep the card's defaults; pass them in `values`
only when the user asks for something the storyboard does not say. `workflows_list` shows every field and option.

## Skills the card's prompt leans on

`blockframe-video`, `blockframe-story`, `blockframe-publish`, `roblox-render-qa`, `gemini-watch`. If one is missing on this machine, say so before starting.
