# Storyboards page

A page of Reel Studio for planning an AI reel (Higgsfield or any other generator) scene by scene before
anything is generated. Approved 2026-12-09.

## What the user sees

A **Storyboards** tab in the top nav. Three columns:

- **Left:** the storyboards, newest change first. New, rename (the title field), delete.
- **Middle:** the open storyboard's scenes, numbered. A scene is a text box (the scenario) and a row of
  photo holders. Add scene, remove scene, move up and down. "Copy storyboard" copies every scene as text
  with the paths of its photos, to paste to an agent or into a generator.
- **Right:** every image under `~/Pictures` and `~/Downloads` (subfolders too), newest added first, with a
  filter for All, Pictures or Downloads. A thumbnail drags onto a scene and becomes one of its photos.
  A photo's × takes it off the scene; a photo drags from one scene to another.

Everything saves by itself shortly after a change. The page calls no generator and spends no credits.

## Files

`<workspace>/storyboards/<slug>/board.json`:

```json
{"title": "Dog ad", "scenes": [{"id": "a1b2c3d4", "text": "…", "images": ["0123456789abcdef.png"]}]}
```

`<workspace>/storyboards/<slug>/images/<name>`: a **copy** of each dropped photo, named by the first 16 hex
digits of its SHA-1 plus its extension, so a storyboard survives a cleaned-out Downloads folder and the
same photo is stored once. A save removes copies no scene uses any more. Delete moves the storyboard's
folder to `<workspace>/.trash/storyboards/`.

## Server

`storyboards.py` holds the files and the image library (no HTTP); `api_storyboards.py` registers the routes.

| Route | Does |
| --- | --- |
| `GET /api/storyboards` | the list: slug, title, scene count, changed time |
| `GET /api/storyboard?slug=` | one board, and its folder on disk |
| `POST /api/storyboard/new {title}` | makes one with a single empty scene |
| `POST /api/storyboard/save {slug, title, scenes}` | replaces title and scenes, validated |
| `POST /api/storyboard/attach {slug, scene, source, rel}` | copies a library image in and adds it to a scene |
| `POST /api/storyboard/delete {slug}` | moves it to the trash |
| `GET /api/storyboard/library?source=&offset=&limit=` | library images, newest added first |
| `GET /api/storyboard/thumb?source=&rel=` | a library image's thumbnail |
| `GET /api/storyboard/image?slug=&name=[&thumb=1]` | a scene photo, or its thumbnail |

"Date added" is the file's birth time (`stat %W`), which stays put when a file is renamed and is the copy
time for a file copied in with an old modified time; the modified time stands in where there is none.

Library paths are `source` (`pictures` or `downloads`) plus a path relative to that folder; anything that
resolves outside the folder, is hidden, or is not an image is refused. Image names in a save must match
the stored-name pattern and exist. Writes go through `app.lock` and `atomic_write`.

Every route is listed in `mcp.ROUTES`, and `storyboards` is a page `ui_navigate` can show.

## Page

`ui/storyboards.js` registers `Pages.storyboards`. Typing never re-renders the scene list; structure
changes (add, remove, move, photos) do. Writes go through one queue so a save and an attach never cross.

## Tests

`tests/test_studio_storyboards.py`: create, save and reload; validation refusals; attach copies, dedupes
and survives the source being deleted; a save drops unused copies; delete; library order, filter, paging
and refusal of paths outside the folders.

## Added the same day

**Music.** One track per storyboard, copied to `<slug>/music/` and kept in `board.json` as
`"music": {"file", "name"}`. The sidebar's Audio tab lists the sounds under `~/Videos`, `~/Music` and
`~/Downloads`, newest added first; a track drags anywhere onto the storyboard. Routes:
`POST /api/storyboard/music {slug[, source, rel]}` (without a source: takes it off),
`GET /api/storyboard/music/file`, `GET /api/storyboard/audio`, and `kind=audio` on the library route.

**Setup.** The whole reel, written before any scene, kept as `"setup"` in `board.json`: ten text fields
(`idea`, `why`, `audience`, `hook`, `ending`, `where`, `look`, `tone`, `avoid`, `format`), `images` (reference
photos for the place and the look) and `characters` (`id`, `name`, `text`, `images`). The fields follow what
video briefs and AI-video guides agree on: message and audience before style, the hook in the first seconds,
and characters, place and look locked with reference images before any scene is generated. Photos attach to
a character by its id and to the setup with the slot id `refs`. A save without `setup` keeps the stored one.

**Pictures from a web page.** A picture dragged in from a browser (Google Images, any page) or the file manager
drops onto any holder row. The page offers the server its candidates, best first: the dropped file, the original
a Google Images result links to (`imgurl=`), then the picture as the page showed it (often a small preview).
`POST /api/storyboard/import {slug, scene, sources}` keeps the first that is a picture. Addresses are fetched
only from the public web (never this machine or the home network, redirects included), up to 25 MB; formats
the thumbnailer may not read (AVIF, TIFF) become PNG. This route alone takes a body over 1 MB.

**Scene fields.** A scene's `text` is what happens (one clear action). Beside it, seven short fields, all
optional: `length`, `camera` (shot size, angle, one move), `who`, `where` (and light, only what differs from
the setup), `says` (dialogue or voiceover), `sound`, `onscreen` (text the viewer reads). They are the
columns storyboard and shot-list guides share; transitions are left to the edit, as those guides do.

**Scenes left to the AI.** A scene's `ai: true` (the "Let AI imagine this scene" tick) leaves it for the AI
to invent; its own text and fields are kept but hidden. With every scene ticked, or none at all, the whole
reel is imagined from the setup alone. The page calls no AI itself: the flag changes what Copy storyboard
says and what an agent reads in `board.json`.

## Added 2026-12-10

**Reference reel.** `setup.reference` is the reel this one takes its format from: `{url, title, by, poster, page,
original}` or `null`. `url` is what an agent watches (a video file or a page); the other links must be http(s) or
empty. It sits at the top of the Setup: a trending format dragged from the left (or its Use button), a link dropped
on the spot, or a link pasted into it. Copy storyboard puts it first and tells the agent to watch it (the
`gemini-watch` skill, or any tool that watches video with sound) and to follow its hook, pacing and structure with
the storyboard's own idea, never its footage, people or words. The page itself watches nothing.

**Reference reels list.** Under the storyboard list: MakeViral's trending formats, most used first, with a search.
A card plays its example video on hover, straight from MakeViral (nothing is copied). `makeviral.py` reads only the
free, keyless `GET https://www.makeviral.ai/api/v1/templates` (`query`, `output=video`, `limit` up to 50; the API has
no second page, so "Show more" asks for 50). Answers are reused for 15 minutes; when MakeViral can't be reached or
asks for a pause (429), `GET /api/storyboard/trends?query=&limit=` still answers, with `error` and the last good
list if there is one. MakeViral gives no prompts or generation steps for a format, and nothing here signs in, runs
a template or spends credits.

**Creators (2026-12-11).** The Reference reels section has two tabs: Trending and Creators. Creators is a saved list of
Instagram user names (`<workspace>/creators.json`) and the chosen one's recent reels, newest or most viewed first,
with views and likes; a card plays on hover when Instagram gives a video address, and dragging one sets the
reference reel to the reel's page link (picture and video addresses expire). `creators.py` reads them with
Instagram's Business Discovery, as the account in `~/.config/reelcut/instagram-discovery.json` (a Facebook-login
token with `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement`, for an Instagram professional
account linked to a Facebook Page; separate from the posting token, never sent to the page). Only business and
creator accounts can be read; a creator is checked before it is added. Answers are reused for 30 minutes (about 200
lookups an hour are allowed); ↻ asks again. Routes: `GET`/`POST /api/storyboard/creators`,
`GET /api/storyboard/creator?username=&after=&fresh=`. Without the file the tab says so and the rest works.
Instagram has no API for the For You feed, so there is none here.

## Remix page (2026-12-11)

A storyboard's middle column has two pages, Storyboard and Remix (`#sb-page`, remembered in `rs.board.page`). Remix
remakes the reference reel with Higgsfield Genjutsu instead of planning scenes. It shares `setup.reference` with the
Storyboard page and saves its own `remix` object in `board.json`: `mode` (`motion`, `swap`, `style`), `resolution`
(480p, 720p, 1080p), the texts `part, who, background, lighting, voice, style, keep, avoid`, and `images` (photo slot
id `remix`). Reel Studio calls no AI and spends nothing: "Copy remix" writes the job for the agent, which must load
Higgsfield's `/genjutsu` steps, quote the credits and wait for a yes.

Checked against Higgsfield on 2026-12-11: Genjutsu's models (`hf_mult_motion_control[_flash]`,
`hf_mult_replace_object[_flash]`) take only a prompt, reference images, one video and a resolution; Genjutsu Styles
run through `execute_preset`. Background, lighting and voice are therefore prompt text, not settings, and a new voice
is a separate dubbing step.
