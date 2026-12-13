# Cinematography library

Use this library to plan high-impact shots for reels, real or AI-generated. Every number in it comes from the research behind the Videography field guide (12 Dec 2026, sources in `sources.md`), or from what was learned making AI reels in this workspace (`ai-video/`).

## How to use it (for Claude)

When the user describes a reel or a scene:

1. Match the scene to the scenes table below and read that **scene file** first. It names the hero shots, the lens, the movement, the light and the cut rhythm, and links to the technique files it relies on.
2. Read the **technique files** that file points to (shots, camera, lighting and so on) only as needed.
3. For an AI video, also read `ai-video/prompting-cinematography.md` and `ai-video/reelstudio-pipeline.md`.
4. For vertical short-form, always check `composition/vertical-9x16.md` and `scenes/hook-opener.md`.

## Where to look, by the kind of request

| The user… | Open |
|---|---|
| describes a scene or reel ("a race that ends in a win") | the scenes table below, then the scene file; its last section lists the directors and famous scenes to study for it |
| names a director or a film ("make it feel like Wong Kar-wai", "the Goodfellas walk") | `directors/<name>.md` or `scene-breakdowns/`; `index/by-director.md`, `index/films.md` |
| wants a mood ("dreamy", "dread", "epic") | `index/by-mood.md` |
| wants a technique ("long take", "dolly zoom", "neon", "freeze frame") | `index/by-technique.md`, then `index/techniques-a-z.md` for every director's version |
| asks about a topic (lighting, camera moves, editing…) | `index/by-topic.md`: the notes plus the directors strongest in it |
| mentions a term ("ND", "J-cut", "negative fill") | `index/keywords-a-z.md` |
| wants something from a part of the world ("Japanese style", "Bollywood energy") | `index/by-region.md` |
| wants a scene recreated | `scene-breakdowns/`: each ends with a 4–8 shot 9:16 shot list and an AI prompt |

All indexes are listed in `index/README.md`.

## Directors and scene breakdowns

- **`directors/`:** 58 directors and cinematographers from North America, Latin America, Europe, Japan, East Asia, India, Iran, Senegal and Thailand, plus music-video directors (Gondry, Jonze, Murai, Meyers, Glazer). Each has a one-line style, 8–12 signature techniques (what it looks like, the effect, where in which film, how to recreate it on a phone or mirrorless camera, AI-prompt words), 2–3 scene analyses, ways to borrow it for a reel, and sources.
- **`scene-breakdowns/`:** 15 famous scenes beat by beat (Jaws dolly zoom, Goodfellas Copacabana, Psycho shower, Leone standoff, Oldboy corridor, Seven Samurai rain battle, In the Mood for Love, Children of Men car ambush, Baby Driver opening, Parasite flood, RRR "Naatu Naatu", City of God chicken chase, Mad Max crosshair framing, Whiplash finale, Spirited Away train).
- **Sourcing:** researched 12 Dec 2026 by eight research agents. Details the sources didn't give are marked "unclear"; points that rest only on a search-result summary are marked in each file's Sources. The thinnest files (mostly Wikipedia, because the web-search limit ran out) are Shinkai, Haneke, Glazer, and parts of Kitano, Leone, Godard, Kieślowski, Eisenstein, Wes Anderson, Wenders and Sorrentino.

## Adding to the library

Copy `directors/_TEMPLATE.md`, use tags from `index/tags.md`, then rerun `python3 tools/build_index.py` (from this folder) to rebuild every index and the director lists at the end of each scene file.

## Scenes: what the user says, and which file to read

| The user says something like… | Read |
|---|---|
| "the opening", "hook", "first second", "grab attention" | `scenes/hook-opener.md` |
| talking to camera, vlog, explainer, podcast clip, POV rant | `scenes/talking-head.md` |
| two people talking, argument, interview, date, confrontation | `scenes/dialogue.md` |
| race, chase, fight, sport, running, car, skate, dance battle | `scenes/action-and-sport.md` |
| crowd, event, concert, stadium, launch, big public moment | `scenes/crowd-and-spectacle.md` |
| winning, celebration, medal, payoff, victory lap, ending | `scenes/victory-and-payoff.md` |
| reveal, before/after, glow-up, transformation, unboxing twist | `scenes/reveal-and-transformation.md` |
| sad, heartfelt, lonely, nostalgic, romantic, quiet moment | `scenes/emotional-moment.md` |
| scary, creepy, suspense, thriller, something's wrong | `scenes/tension-and-horror.md` |
| skit, meme, joke, prank, awkward moment, reaction | `scenes/comedy-and-skit.md` |
| product, food, gadget, ad, object hero shot | `scenes/product-and-object.md` |
| city, travel, nature, place intro, establishing, b-roll | `scenes/establishing-and-travel.md` |
| night, neon, street at night, moonlight, low light, party | `scenes/night-and-low-light.md` |

Scenes mix. For "a race at night that ends in a win", read action, then night, then victory.

## Technique folders

| Folder | What's in it |
|---|---|
| `shots/` | `high-impact-shots.md` (the shot library: hero angle, whip pan, push-in, crash zoom, dolly zoom, oner, POV and more), `shot-sizes.md`, `angles.md` |
| `camera/` | `settings-and-exposure.md`, `lenses.md`, `movement.md`, `bodies-and-formats.md` (phone vs mirrorless vs cinema camera, frame rates, "shot on" looks), `rigs-and-support.md` |
| `composition/` | `framing-and-depth.md`, `continuity-rules.md` (180°, 30°, coverage), `vertical-9x16.md` |
| `lighting/` | `fundamentals.md`, `looks-by-mood.md` (ready-made lighting recipes), `color-temperature.md` |
| `color/` | `grading-and-looks.md` |
| `editing/` | `pacing-and-cuts.md` |
| `sound/` | `audio.md` |
| `ai-video/` | `prompting-cinematography.md` (turning all of the above into prompt words), `reelstudio-pipeline.md` (models, costs and lessons from this workspace) |
| `workflow/` | `mistakes-gear-practice.md` (pre-production, mistakes and fixes, gear order, 30-day practice plan) |
| (top level) | `disputes.md` (17 points where experts disagree), `sources.md` (every source URL) |

## Five rules that apply to every reel

1. **Hook in 3 seconds.** State the idea in the first 3 s and land it within 6 (TikTok guidance).
2. **Every move needs a reason.** "If the camera moves it's got to be for a reason" (Roger Deakins).
3. **Change shot size to show what matters.** If every shot is the same size, nothing reads as important.
4. **Cut for emotion first.** Emotion is 51% of Murch's rule of six, worth more than the other five combined.
5. **Light the space, not just the face.** Give the light a believable source and keep contrast on purpose.
