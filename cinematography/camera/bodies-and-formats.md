# Cameras: bodies, formats and looks

## Which camera for what
| Camera class | Strengths | Limits | Good for |
|---|---|---|---|
| **Phone** (iPhone, Pixel, Galaxy) | Always with you; computational HDR; log on recent iPhones (Apple Log) | Small sensor, no ND or aperture control; heats up | Vlogs, UGC, b-roll, POV, tight spaces |
| **Action cam** (GoPro, DJI Osmo Action, Insta360) | Mountable anywhere, stabilised, ultra-wide | Wide fisheye look; weak in low light | POV, sport, vehicles, snorricam |
| **Gimbal pocket cam** (DJI Osmo Pocket) | Built-in stabiliser, tiny | Small sensor | Walking vlogs, travel |
| **Mirrorless hybrid** (Sony A7S/FX3, Canon R-series, Panasonic S/GH, Fujifilm X) | Interchangeable lenses, log, good low light, affordable | Overheating on some bodies; rolling shutter | Most creators: the sweet spot |
| **Cinema camera** (Sony FX6/FX9/VENICE, Canon C70/C300, RED, ARRI ALEXA, Blackmagic) | Built-in ND (some), XLR audio, raw/ProRes, timecode, highest DR | Price, size, crew | Commercial, narrative, high-end |
| **Drone** (DJI Mini/Air/Mavic) | Aerial reveals and tracking | Regulations, weather, battery | Establishing and travel |

## Dynamic range (stops)
Manufacturers' rated numbers run high; lab measurements (CineD) come in lower.

| Camera | Measured | Rated |
|---|---|---|
| ARRI ALEXA 35 | 15.1 | 17 |
| ALEXA Mini LF | 13.4 | |
| Sony FX3 | | 15+ |
| iPhone 15 Pro (Apple Log) | 12 | |

Check CineD's lab test for any specific model.

## Frame rates and their look
| fps | Look |
|---|---|
| 24 | Film, cinematic motion blur |
| 25 | PAL TV; looks like 24 |
| 30 | TV, social, slightly more "video" |
| 48 | Hyper-real (*The Hobbit* HFR); rarely liked |
| 60 | Smooth "video game/sports" look at real speed; 2× slow motion on 30p |
| 120+ | Slow motion only |

## Codecs (the experienced bit)
- **Raw** (ProRes RAW, BRAW, R3D, ARRIRAW): most grade room; biggest files.
- **ProRes 422 HQ / 4444:** easy edit, big files, robust grade.
- **10-bit 4:2:2 H.264/H.265 (All-I or Long GOP):** good grade, small files, heavier to edit.
- **Bitrates (Mb/s at 4K-ish):** ProRes 422 ≈147, 422 HQ ≈220, 4444 ≈330, 4444 XQ ≈500; Sony FX3 XAVC S-I 240–600, XAVC HS (H.265) 100–280.
- **8-bit 4:2:0:** fine for Rec.709 delivery; bands and breaks in log grades. Don't shoot log in 8-bit.

## "Shot on" looks for AI prompts
AI models respond to camera and film-stock names as style tags:
- "shot on ARRI ALEXA 35, anamorphic" → film-grade cinema look, oval bokeh, horizontal flares.
- "shot on 35mm film, Kodak Portra 400" → warm, soft, grain.
- "16mm film" → nostalgic grain, documentary.
- "iPhone footage", "GoPro POV", "security camera footage", "VHS camcorder" → those specific amateur looks.
- "Super 8" → home-movie vintage.

These are style cues, not guarantees; check each model's output.
