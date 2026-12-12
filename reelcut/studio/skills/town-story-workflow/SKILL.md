---
name: town-story-workflow
description: The "Town story" workflow as a storyboard style - an "In this town" story reel made in the Town Story Engine (Blender) with the house voice, music and render settings. Use when a storyboard or reel names this skill.
---

# Town story (workflow as a style skill)

This skill stands for the **Town story** card of Reel Studio's Workflows page. Ticking it on a storyboard does what
running that card does: the agent gets the card's whole prompt, with the storyboard as the story. The prompt text
lives in Reel Studio (one copy, shared with the Workflows page), not in this file.

## What to do

1. **If your message already contains the card's prompt** (Reel Studio's "Copy storyboard" puts it first, and the
   storyboard follows under its last heading), follow that prompt exactly. Nothing else is needed from this file.
2. **If you only have the storyboard** (it names this skill but the long prompt is missing), fetch the prompt and
   then follow it exactly:
   - Reel Studio MCP: `workflow_render` with `id: "town"` and `values: {"story": "<the storyboard text>"}`.
   - No MCP: ask the user to press "Copy storyboard" in Reel Studio with this skill ticked, or to open the
     Workflows page. Do not rebuild the prompt from memory.
3. **The storyboard is the story.** Keep every scene the user wrote, in order, with its photos and music. Where the
   storyboard states something the card has a default for (length, voice, cast, ending), the storyboard wins. A
   scene marked "left to you" is yours to invent so it fits.
4. The card's own gates stay: show the script and wait for the user's OK before voicing, quote any paid generation
   first, never post or schedule unless told to.

## Card fields

`story` carries the storyboard. Other fields (none besides the story) keep the card's defaults; pass them in `values`
only when the user asks for something the storyboard does not say. `workflows_list` shows every field and option.

## Skills the card's prompt leans on

the Town Story Engine's own skills (`town-story-scripts` and the rest in the engine repo), `gemini-watch`. If one is missing on this machine, say so before starting.
