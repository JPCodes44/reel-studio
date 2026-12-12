# Reference sheet: Qwaefy, "He proved EVERYONE wrong!" (trading skit)

Source: youtube.com/shorts/xd2c_cdnJdo, uploaded 2026-09-22, 132.6k views / 3.1k likes when measured (2026-12-10).
One video, so these are one sample, not a range. **M** = measured here (ffmpeg, whisper word times, frames I looked
at). **G** = Gemini's reading of ~1 frame a second, no sound. Re-measure with
`roblox-reference-breakdown/measure_reel.py` when more references arrive.

## Numbers

| thing | value | from |
|---|---|---|
| file | 720x720 (square, padded by the feed), 30 fps, 60.3 s | M |
| parts | skit 0-45.2 s, edit 45.2-58.4 s, end card 58.4-60.3 s | M |
| words | 108 in 45 s = 144 words a minute; first word at 0.06 s | M |
| lines | about 30; longest 13 words; hero about 20 words in 4 lines | M |
| cuts in first 3 s | 4 (0.80, 1.67, 2.17, 2.87 s) | M |
| skit shot length | median 1.2-1.4 s up to 30 s; then one 11.4 s two-shot (31.8-43.2 s) | M |
| edit shot length | 27 shots, median 0.47 s, longest 1.8 s | M |
| edit content | about 9 live-action clips in a 6.5 s set, played twice | M |
| speech gaps | 7.3-10.6 s, 19.6-20.8 s, 28.8-33.1 s, 38.9-41.6 s (cheer) | M |
| loudness | -20.5 LUFS overall; edit within 1 dB of the skit | M |
| title bar | white strip, black bold-italic text, on screen 0 to about 3 s | M |
| captions | centre of frame, white caps with glow, 3-6 words built up word by word | M |

## Shot by shot (skit)

| time | shot | line |
|---|---|---|
| 0.0-0.8 | Teacher, medium close-up, glaring at camera, whiteboard behind | "Are you trading in my..." |
| 0.8-1.7 | Low angle, teacher's legs walking down the aisle | "...class again?" |
| 1.7-2.2 | Laptop chart, whip-pan blur onto a glowing "$7,840" | |
| 2.2-2.9 | Blond rival in green points across the laptop | "He's trading again!" |
| 2.9-3.9 | Glasses kid leans in over the screen | "Wait!" |
| 3.9-5.2 | Hero, extreme close-up, smile turning to worry | PA: "All students report to the auditorium." |
| 5.2-6.7 | Hero's eyes, tighter | PA: "Our surprise guest speaker..." |
| 6.7-10.2 | Wide gym full of students; stage lights flare; expert walks out under a giant chart screen | "...has arrived." then no speech |
| 10.2-11.6 | Hero, extreme close-up, jaw dropped | "No way." |
| 11.6-12.9 | Expert, medium, mic, screen behind | "Anybody here actually trade?" |
| 12.9-15.1 | Rival pointing in the crowd, then hero's face reddening | "Him! He thinks he's you!" |
| 15.1-17.6 | Expert close-up; crowd turning; hero stands holding a notebook | "You. White shirt. Come up here." |
| 17.6-19.1 | Expert close-up, half smile; hero close-up | "What's that?" "My trading journal." |
| 19.1-20.5 | Insert: handwritten pages, charts, a thumb turning them | no speech |
| 20.5-22.9 | Expert extreme close-up, then hero extreme close-up | "You wrote all this?" "Every trade since freshman year." |
| 22.9-24.8 | Profile two-shot, hand on shoulder; then both from behind, tiny under the screen | "Then let's see if you actually learned anything." |
| 24.8-30.1 | Two-shot in front of the chart, expert gestures at it; then chart alone | "Don't touch anything. Just tell me what you would do." |
| 30.1-31.8 | Hero's eyes only, brow tightening; then a finger tracing a line over a dashed level | no speech |
| 31.8-43.2 | **One held two-shot**, chart above, both at the bottom. In order: hero points and answers; expert says "Good."; screen flashes red "-4,500%" (36.3-37.3); green fill sweeps the chart; crowd fists rise in the foreground; counter rolls to "+$31,600"; expert lifts the journal to the crowd | "I'd wait for the breakout, then enter on the retest." "Good." "I knew it." "Wait." (cheer) "You guys saw a kid who kept losing." |
| 43.2-45.2 | Hero, extreme close-up, stunned | "I saw someone who kept learning." |

## Things only Gemini said (not checked)

- The hero wears glasses in one classroom shot and not after (a generation slip, not a choice).
- Hero in white against a dark room and a dark-shirted expert is why he reads in every wide shot.

## Sound (Gemini, from the soundtrack alone; first and last lines matched the transcript)

Timings and descriptions are in SKILL.md "Sound". Song title: not identified. Tempo "about 95-100 BPM" is its
estimate by ear. It gave "I knew it" to the hero; the picture (rival was the doubter, hero's mouth closed) reads as
the rival, which is what the skill uses. Treat that attribution as my reading.

## Music against the cuts (measured with beatmap.py)

Steady pulse of 0.437 s through the edit (137 a minute; the tracker also offers 0.656 s / 91 and 0.875 s / 69, so
the felt tempo is not settled). The same 0.44 / 0.65 s periods show in the hold (28.8-33.1 s) and under the dialogue
(10.6-28.8 s), so it is one song throughout. Edit cuts: 26 detected, 5 within two frames of a pulse step (chance
would give about 8), 1 on the 0.875 s beat. The picture cut into the edit is at 45.13 s; the first strong hit is at
45.27-45.32 s. One pass of the clip set is 6.6 s, about 15 pulse steps.
