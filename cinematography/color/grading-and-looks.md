# Colour: grading and looks

## Pipeline (node-based, DaVinci Wide Gamut)
1. **Input CST:** camera log → DaVinci Wide Gamut / Intermediate, per clip group.
2. **Balance:** exposure, then white balance.
3. **Grade:** contrast, secondaries, windows in the working space.
4. **Look:** creative LUT built for DWG in and out.
5. **Output CST:** DWG → Rec.709 gamma 2.4, tone mapping 10,000 → 100 nits.

Rec.709 clips that look blown out and oversaturated were probably transformed twice. (Frame.io)

## New to it
- **Rec.709** bakes in a display look; **log** stores a flat curve for more range; **raw** also leaves debayering to post.
- **A colour space** is gamut + gamma + white point. SDR TV: Rec.709, gamma 2.4, D65. Cinema: DCI-P3, gamma 2.6. Work large, shrink only at delivery.
- **Technical LUTs convert** (LogC → 709); **creative LUTs** are looks that only work on the input they expect.
- **Skin of every ethnicity sits on one vectorscope line,** about 11 o'clock between red and yellow. Crop to a patch of skin to read it.
- **Grey, washed-out footage** means you shot log: apply a Rec.709 conversion or grade it.

## Experienced
- **Dynamic range:** about 12 stops at SNR=2 gives roughly 8 usable stops of latitude. Trust latitude tests over headline counts.
- **10-bit buys grading headroom;** 4:2:2 mostly helps keying. Sky banding shows in 8-bit (MPB) but delivered differences are "nearly impossible" to see (Lensrentals).
- **Film emulation:** Cullen Kelly says LUTs alone don't get there; most people only target the print stock (Kodak 2383). No Film School's four elements: colour, luminance-driven grain, red-orange halation, subtle gate weave.
- **Anamorphic:** 2× gives the strongest oval bokeh and flares; 1.3× and 1.5× are subtler. Black Pro-Mist 1/4 is the common diffusion sweet spot.
- **Calibrate:** SDR reference is Rec.709, D65, BT.1886 gamma 2.4, 100 nits.

## Looks and what they say
| Look | Feel | How / prompt words |
|---|---|---|
| **Teal and orange** | Blockbuster, punchy | Cool shadows, warm skin; "teal and orange grade" |
| **Bleach bypass** | Gritty, war, desaturated contrast | "bleach bypass, desaturated, high contrast" |
| **Warm film** | Nostalgic, friendly | Lifted blacks, warm mids, grain; "Kodak Portra film look" |
| **Cool desaturated** | Sad, cold, thriller | "cold blue desaturated grade" |
| **High-key pastel** | Fun, light, lifestyle | "bright pastel colours, airy" |
| **Neon night** | Cyberpunk, party | "neon magenta and cyan, deep blacks" |
| **Black and white** | Timeless, serious | "black and white, high contrast" |

Reel Studio also has its own `look` values (filters); the list is in the `reelcut context` pack.
