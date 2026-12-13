# Camera settings and exposure

## New to it
1. **Set in this order:** frame rate → shutter → aperture (for depth of field) → ISO last. If it's still wrong, add light or ND; don't touch the shutter. (No Film School)
2. **180° shutter:** shutter = 1/(2 × fps). Use the nearest available: 1/50 for 24p and 25p, 1/60 for 30p, 1/100 for 50p, 1/120–1/125 for 60p, 1/240–1/250 for 120p.
3. **Pick fps from delivery:** 24 for the film look, 30 for TV and social, 60 for 2× slow motion, 120 for 4×. Slow-motion factor = capture fps ÷ timeline fps. High fps costs stops of light.
4. **Kill flicker:** under 50 Hz mains lighting use 1/50 or 1/100; under 60 Hz use 1/60 or 1/120. Test under the real lights.
5. **Stay at base ISO** for least noise and most dynamic range.
6. **Bright day? ND, not a fast shutter.** Density 0.3 = 1 stop: ND0.3 = 1, ND0.6 = 2, ND0.9 = 3, ND1.2 = 4 stops.
7. **Set white balance manually** in Kelvin so it can't drift mid-shot (see `lighting/color-temperature.md`).
8. **Expose with zebras, not the LCD:** a zebra at 70% just appearing on lighter skin, a second at 90–95% to warn of clipping.
9. **Phones:** lock shutter, ISO and white balance (tapping re-meters); use a clip-on or variable ND outdoors since there's no aperture; apps like Blackmagic Camera give a shutter-angle control.

### ND needed to shoot f/2.8 at 1/50 (worked out from the Sunny 16 rule, not a published table)
| Light | Stops of ND |
|---|---|
| Bright sun | 6 (up to 9 at ISO 800) |
| Light overcast | 5–8 |
| Overcast | 4–7 |
| Open shade | 2–5 |

Practitioners report about 6 stops as the usual sunny-day pick, up to 10 at midday.

## Where things sit on a waveform (IRE)
| IRE | What |
|---|---|
| 100 | Clipping (Rec.709) |
| 92 | Highlight zebra 90–95% |
| 70 | Lighter skin, Rec.709 (zebra 70%) |
| 61 | S-Log3 90% white card |
| ~57 | Darker skin, Rec.709 (≈50–65) |
| ~50 | S-Log3 skin (48–52) |
| 41 | S-Log3 middle grey |
| 39 | ARRI LogC3 18% grey |
| 28 | ALEXA 35 LogC4 grey |

Rec.709 values from StudioBinder, Canon, Adorama and RED docs; log values from Sony, ProVideo Coalition (ARRI FAQ) and Newsshooter. Log monitoring sits roughly 10–25 points lower than 709.

## Experienced: log and dual base ISO
- **Switch base, don't add gain.** Sony's rule: once you'd need more than +6 dB or double the base, jump to the high base. ISO 12,800 is cleaner than 10,000 on an FX3.
- **Dual base pairs:** Sony FX3/FX6 (S-Log3) 800 / 12,800; FX9 800 / 4,000; VENICE 500 / 2,500; Panasonic S-series (V-Log) 640 / 4,000 (model-dependent).
- **S-Log3 targets:** middle grey 41%, 90% white card 61%, skin 48–52%. Sony says FX3/FX6/FX9 need no offset; "a little brighter" beats a little dark for skin.
- **Alister Chapman:** older bodies (FS7, FS5, original A7S) want 1–1.5 stops over; newer bodies at the 12,800 high base want 1–2 stops over. S-Log3 has only ~6 stops above grey, so 2 over leaves little headroom, and the multi-meter reads high in log.
- **ETTR is disputed for cinema.** It cleans shadows, but shot-by-shot ETTR breaks matching. Compromise (Wolfcrow, Kodak): over-expose the whole scene uniformly, about +1 stop, and pull down in the grade.
- **ALEXA 35 LogC4 grey sits near 28%,** so generic monitor false colour (assuming 45–52) misreads it. Use the camera's own zones.
- **Bend the shutter on purpose:** narrow (≈1/125) for staccato action like *Saving Private Ryan*'s Omaha Beach; wider for low light; 1/100 at 60p under 50 Hz light.
- **Variable ND is two polarisers:** past its range you get a dark X. Prefer hard stops or split ranges (2–5, 6–9); cheap strong NDs leak infrared and shift colour.
